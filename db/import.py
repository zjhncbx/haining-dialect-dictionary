# -*- coding: utf-8 -*-
"""把「基础数据填报模板」灌进数据库。

填报表是编纂者填的，schema 是机器认的，两者之间原本只有人手写 SQL 这条路。
本脚本补齐这一段，并且**默认只检查不写库**（要写加 --apply）。

    python db/import.py 填报.xlsx               # 体检：逐表报能进多少、哪些行会被拦
    python db/import.py 填报.xlsx --apply       # 真的写库
    python db/import.py 填报.xlsx --apply --replace   # 先清掉该辞典的地域与音系，再重导

连接串取环境变量 DICT_DSN，缺省用 docker compose 那套：
    host=127.0.0.1 port=5432 user=dict password=dict_dev_only dbname=dict

设计上的三条取舍：

1. **先本地校验，再动手写库。** 库里的触发器报错是给开发者看的（「不能把
   initial(x) 标为缺席：基准集里没有这一项……」），编纂者读不懂也不知道改哪一行。
   所以所有能预判的错都在这里先拦一遍，报到「哪张表第几行、为什么」。

2. **按 code 挂关系，不按名字。** 地域树的「上级」按名字找（那是唯一能互指的东西），
   其余一律 code：音系项、组摄、韵书。名字只是给人看的。

3. **中古音三张表是全局的，upsert。** dict_mc_phonology / dict_mc_group /
   dict_rhyme_book 不挂辞典，全平台一套坐标，重复导入就是覆盖同一批行。
   地域与音系挂辞典，重复导入会撞唯一索引，所以要么 --replace，要么报错让你选。
"""
import os
import sys

REC_SEP = "·"

# ---------------------------------------------------------------- 列位置
# 表头按模板 v1.40；用列号而不是表头文字，是因为表头偶尔会被编辑者改字。
# 改了模板的列顺序，这里必须跟着改——两边都在版本库里，diff 看得出来。
COL = {
    "01": dict(code=None, name_t=2, name_s=3, parent=4, kind=5, level=6,
               admin=7, lon=8, lat=9, note=10),
    "0203": dict(code=2, ipa=3, note=4),
    "04": dict(code=2, name_t=3, name_s=4, tone=5, note=6),
    "05": dict(point=2, type=3, code=4, action=5, value=6, note=7),
    "06": dict(code=1, name_t=2, name_s=3, group=4, note=5),
    "07": dict(code=1, name_t=2, name_s=3, group=4, note=5),
    "08": dict(code=1, name_t=2, name_s=3, note=4),
    "09": dict(code=1, name_t=2, name_s=3, era=4, note=5),
    "10": dict(code=1, type=2, name_t=3, name_s=4, note=5),
}

KIND = {"方言点": "point", "县级": "county", "归类": "group"}
PTYPE = {"声母": "initial", "韵母": "final", "调类": "tone"}
MCTYPE = {"声母组": "initial", "韵摄": "final"}
ACTION_REWRITE, ACTION_ABSENT, ACTION_KEEP = "改写", "缺席", "完全继承"

SHEET_CODES = {
    "01-方言点清单": "01", "02-声母": "0203", "03-韵母": "0203", "04-调类": "04",
    "05-方言点差异": "05", "06-中古音-声母": "06", "07-中古音-韵母": "07",
    "08-中古音-调类": "08", "09-韵书清单": "09", "10-中古音分组": "10",
}


class Issues:
    def __init__(self):
        self.items = []          # (severity, sheet, row, msg)

    def err(self, sheet, row, msg):
        self.items.append(("错误", sheet, row, msg))

    def warn(self, sheet, row, msg):
        self.items.append(("提示", sheet, row, msg))

    @property
    def errors(self):
        return [x for x in self.items if x[0] == "错误"]

    def dump(self):
        for sev, sheet, row, msg in self.items:
            where = f"{sheet} 第 {row} 行" if row else sheet
            print(f"  [{sev}] {where}：{msg}")


def txt(ws, r, c):
    """单元格取文本：去空白，数字转成不带 .0 的字符串。"""
    if c is None:
        return None
    v = ws.cell(row=r, column=c).value
    if v is None:
        return None
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    s = str(v).strip()
    return s or None


def num(ws, r, c):
    s = txt(ws, r, c)
    if s is None:
        return None
    try:
        return float(s)
    except ValueError:
        return s          # 交给调用方报错，别在这里悄悄丢掉


# ---------------------------------------------------------------- 解析各表
def read_regions(ws, iss):
    """01 → [(行号, 名称繁, 名称简, 上级名, kind, 手填层级, 经度, 纬度, 备注, 行政区)]"""
    out = []
    for r in range(2, ws.max_row + 1):
        name_t, name_s = txt(ws, r, COL["01"]["name_t"]), txt(ws, r, COL["01"]["name_s"])
        if not name_t and not name_s:
            continue
        kind_cn = txt(ws, r, COL["01"]["kind"])
        if kind_cn not in KIND:
            iss.err("01-方言点清单", r,
                    f"「类型」填的是「{kind_cn or '空'}」，只能是：方言点 / 县级 / 归类")
            continue
        out.append(dict(
            row=r, name_t=name_t or name_s, name_s=name_s or "",
            parent=txt(ws, r, COL["01"]["parent"]), kind=KIND[kind_cn],
            level=txt(ws, r, COL["01"]["level"]),
            lon=num(ws, r, COL["01"]["lon"]), lat=num(ws, r, COL["01"]["lat"]),
            note=txt(ws, r, COL["01"]["note"]), admin=txt(ws, r, COL["01"]["admin"]),
        ))

    # 重名与被挂在树外的「上级」
    by_name = {}
    for x in out:
        for n in {x["name_s"], x["name_t"]}:
            if n and n in by_name and by_name[n] is not x:
                iss.err("01-方言点清单", x["row"], f"名称「{n}」在表里出现了两次，树会挂岔")
            by_name.setdefault(n, x)
    for x in out:
        if x["parent"] and x["parent"] not in by_name:
            iss.err("01-方言点清单", x["row"],
                    f"上级「{x['parent']}」在 01 表里找不到（要和「名称（简）」一字不差）")

    # 算两条深度：root=1 的绝对层级（入库顺序用），leaf=1 的高度（与手填「层级」对照）
    children = {id(x): [] for x in out}
    roots = []
    for x in out:
        p = by_name.get(x["parent"]) if x["parent"] else None
        if p and p is not x:
            children[id(p)].append(x)
        else:
            roots.append(x)

    level, height, seen = {}, {}, set()

    def walk(node, lv):
        level[id(node)] = lv
        seen.add(id(node))
        for ch in children[id(node)]:
            if id(ch) in seen:
                iss.err("01-方言点清单", ch["row"], "上级关系成环，树挂不起来")
                continue
            walk(ch, lv + 1)

    for rt in roots:
        walk(rt, 1)

    def h(node, stack=()):
        if id(node) in height:
            return height[id(node)]
        v = 1 + max((h(ch, stack + (id(node),)) for ch in children[id(node)]
                     if id(ch) not in stack), default=0)
        height[id(node)] = v
        return v

    for x in out:
        h(x)
        if not x["level"]:
            iss.warn("01-方言点清单", x["row"],
                     f"「{x['name_s'] or x['name_t']}」没填层级（只是给人看的，库里由触发器算，不影响入库）")
        elif str(height[id(x)]) != str(x["level"]).split(".")[0]:
            iss.warn("01-方言点清单", x["row"],
                     f"「{x['name_s'] or x['name_t']}」层级填 {x['level']}，按上级推算应为 {height[id(x)]}"
                     f"（{REC_SEP} 不影响入库，库里的深度由触发器按父链算）")
        if x["admin"]:
            # dict_region 没有「行政区」列（名称本身往往就是行政区名），但这一栏填的
            # 常是「覆盖哪几个街道/村」这种有用的东西，丢掉不如并进备注。
            x["note"] = "；".join(v for v in (f"行政区：{x['admin']}", x["note"]) if v)
            iss.warn("01-方言点清单", x["row"],
                     f"「{x['name_s'] or x['name_t']}」的所属行政区「{x['admin']}」"
                     f"库中没有独立列，已并入 note")
        x["_level"] = level.get(id(x), 1)

    order = sorted(out, key=lambda x: (x["_level"], x["row"]))
    return order


def read_phon_base(ws_initial, ws_final, iss):
    out = []
    for sheet, ws, ptype in (("02-声母", ws_initial, "initial"), ("03-韵母", ws_final, "final")):
        seen = set()
        for r in range(2, ws.max_row + 1):
            code = txt(ws, r, COL["0203"]["code"])
            ipa = txt(ws, r, COL["0203"]["ipa"])
            if not code:
                if ipa:
                    iss.err(sheet, r, "填了 IPA 却没有拼音字母——拼音字母是这一项的编号，必须有")
                continue
            if code in seen:
                iss.err(sheet, r, f"拼音字母「{code}」重复")
                continue
            seen.add(code)
            if not ipa:
                iss.warn(sheet, r, f"「{code}」没有 IPA（能入库，但声韵调表上会是空的）")
            out.append(dict(type=ptype, code=code, name_t="", name_s="",
                            ipa=ipa, tone=None, note=txt(ws, r, COL["0203"]["note"]),
                            sort=10 * len(out) + 10))
    return out


def read_tones(ws, iss):
    out, seen = [], set()
    for r in range(2, ws.max_row + 1):
        code = txt(ws, r, COL["04"]["code"])
        if not code:
            continue
        if code in seen:
            iss.err("04-调类", r, f"调号「{code}」重复")
            continue
        seen.add(code)
        tone = txt(ws, r, COL["04"]["tone"])
        if not tone:
            iss.err("04-调类", r, f"调号「{code}」没有调值——调值才是音值，调号只是编号")
        out.append(dict(type="tone", code=code, name_t=txt(ws, r, COL["04"]["name_t"]) or "",
                        name_s=txt(ws, r, COL["04"]["name_s"]) or "",
                        ipa=None, tone=tone, note=txt(ws, r, COL["04"]["note"]),
                        sort=10 * len(out) + 10))
    return out


def read_diffs(ws, regions, base, iss):
    point_kind = {r["name_s"] or r["name_t"]: r for r in regions}
    base_keys = {(x["type"], x["code"]) for x in base}
    out, seen = [], set()
    for r in range(2, ws.max_row + 1):
        point = txt(ws, r, COL["05"]["point"])
        if not point:
            continue
        type_cn = txt(ws, r, COL["05"]["type"])
        code = txt(ws, r, COL["05"]["code"])
        action = txt(ws, r, COL["05"]["action"])
        value = txt(ws, r, COL["05"]["value"])

        reg = point_kind.get(point)
        if reg is None:
            iss.err("05-方言点差异", r, f"方言点「{point}」不在 01 表里")
            continue
        if reg["kind"] != "point":
            iss.err("05-方言点差异", r,
                    f"「{point}」在 01 表里是 {reg['kind']}，不是方言点：音系差异只能挂在方言点上")
            continue
        if type_cn not in PTYPE:
            iss.err("05-方言点差异", r, f"「类别」填的是「{type_cn or '空'}」，只能是：声母 / 韵母 / 调类")
            continue
        ptype = PTYPE[type_cn]
        if not code:
            iss.err("05-方言点差异", r, "「音系项」空着")
            continue
        if (ptype, code) not in base_keys:
            iss.err("05-方言点差异", r,
                    f"基准集（02/03/04）里没有 {type_cn}「{code}」——差异行只能调整基准项，不能扩充音系")
            continue
        if (point, ptype, code) in seen:
            iss.err("05-方言点差异", r, f"「{point}」的 {type_cn}「{code}」在前面已经写过一行")
            continue
        seen.add((point, ptype, code))

        if action == ACTION_KEEP:
            iss.warn("05-方言点差异", r, "「完全继承」不用写行，已跳过（留空即继承）")
            continue
        if action not in (ACTION_REWRITE, ACTION_ABSENT):
            iss.err("05-方言点差异", r, f"「处理」填的是「{action or '空'}」，只能是：改写 / 缺席")
            continue
        if action == ACTION_ABSENT and value:
            iss.err("05-方言点差异", r,
                    f"标「缺席」却在「本点 IPA/调值」写了「{value}」——缺席只说没有，不描述音值")
            continue
        if action == ACTION_REWRITE and not value:
            iss.err("05-方言点差异", r, "标「改写」却没写本点音值")
            continue
        if action == ACTION_REWRITE and ptype != "tone" and value.replace(".", "").isdigit():
            iss.err("05-方言点差异", r, f"声母/韵母的改写要填 IPA，填的是数字「{value}」——像是把调值写错行了")
            continue

        out.append(dict(region=point, type=ptype, code=code,
                        absent=(action == ACTION_ABSENT),
                        ipa=value if (ptype != "tone" and action == ACTION_REWRITE) else None,
                        tone=value if (ptype == "tone" and action == ACTION_REWRITE) else None,
                        note=txt(ws, r, COL["05"]["note"])))
    return out


def read_mc_groups(ws, iss):
    out, seen = [], set()
    for r in range(2, ws.max_row + 1):
        code = txt(ws, r, COL["10"]["code"])
        if not code:
            continue
        type_cn = txt(ws, r, COL["10"]["type"])
        if type_cn not in MCTYPE:
            iss.err("10-中古音分组", r, f"「类型」填的是「{type_cn or '空'}」，只能是：声母组 / 韵摄")
            continue
        if code in seen:
            iss.err("10-中古音分组", r, f"代号「{code}」重复")
            continue
        seen.add(code)
        out.append(dict(code=code, type=MCTYPE[type_cn],
                        name_t=txt(ws, r, COL["10"]["name_t"]) or "",
                        name_s=txt(ws, r, COL["10"]["name_s"]) or "",
                        note=txt(ws, r, COL["10"]["note"]), sort=10 * len(out) + 10))
    return out


def read_mc_phon(ws_i, ws_f, ws_t, groups, iss):
    """06/07/08 → 中古音基准行。组、摄按名字换成代号。"""
    gmap = {(g["type"], g["name_s"] or g["name_t"]): g["code"] for g in groups}
    out = []
    for sheet, ws, ptype, has_group in (
            ("06-中古音-声母", ws_i, "initial", True),
            ("07-中古音-韵母", ws_f, "final", True),
            ("08-中古音-调类", ws_t, "tone", False)):
        seen = set()
        for r in range(2, ws.max_row + 1):
            code = txt(ws, r, COL["06"]["code"])
            if not code:
                continue
            if code in seen:
                iss.err(sheet, r, f"编号「{code}」重复——它是库里引用的锚点，不能撞")
                continue
            seen.add(code)
            name_t = txt(ws, r, COL["06"]["name_t"]) or ""
            if not name_t:
                iss.err(sheet, r, f"「{code}」没有名称（繁体）——这一列库里不能为空")
                continue
            parent = None
            if has_group:
                gname = txt(ws, r, COL["06"]["group"])
                if not gname:
                    iss.err(sheet, r, f"「{name_t}」没填{'组' if ptype == 'initial' else '摄'}")
                    continue
                parent = gmap.get((ptype, gname))
                if not parent:
                    iss.err(sheet, r, f"{'组' if ptype == 'initial' else '摄'}「{gname}」不在 10 表里")
                    continue
            out.append(dict(type=ptype, code=code, name_t=name_t,
                            name_s=txt(ws, r, COL["06"]["name_s"]) or "",
                            parent=parent, note=txt(ws, r, COL["06"]["note"]),
                            sort=10 * len(out) + 10))
    return out


def read_books(ws, iss):
    out, seen = [], set()
    for r in range(2, ws.max_row + 1):
        code = txt(ws, r, COL["09"]["code"])
        if not code:
            continue
        if code in seen:
            iss.err("09-韵书清单", r, f"代号「{code}」重复")
            continue
        seen.add(code)
        name_t = txt(ws, r, COL["09"]["name_t"])
        if not name_t:
            iss.err("09-韵书清单", r, f"「{code}」没有名称（繁体）")
            continue
        out.append(dict(code=code, name_t=name_t, name_s=txt(ws, r, COL["09"]["name_s"]) or "",
                        era=txt(ws, r, COL["09"]["era"]), note=txt(ws, r, COL["09"]["note"]),
                        sort=10 * len(out) + 10))
    return out


# ---------------------------------------------------------------- 入库
def pick_sheet(wb, prefix):
    for name in wb.sheetnames:
        if name.startswith(prefix):
            return wb[name]
    return None


def ensure_dictionary(cur, slug, name_t):
    cur.execute("SELECT id FROM dict_dictionary WHERE slug = %s", (slug,))
    row = cur.fetchone()
    if row:
        return row[0], False
    tenant = "海宁市潮百相公益发展协会"
    cur.execute("SELECT id FROM dict_tenant WHERE name = %s", (tenant,))
    row = cur.fetchone()
    if row:
        tid = row[0]
    else:
        cur.execute("INSERT INTO dict_tenant (name, type, note) VALUES (%s, 'org', '') RETURNING id",
                    (tenant,))
        tid = cur.fetchone()[0]
    cur.execute("SELECT id FROM dict_brand WHERE tenant_id = %s AND name_t = '潮人语'", (tid,))
    row = cur.fetchone()
    bid = row[0] if row else None
    if bid is None:
        cur.execute("INSERT INTO dict_brand (tenant_id, name_t, name_s, ownership, owner_note) "
                    "VALUES (%s, '潮人语', '潮人语', 'own', '') RETURNING id", (tid,))
        bid = cur.fetchone()[0]
    cur.execute("""INSERT INTO dict_dictionary
                     (tenant_id, brand_id, name_t, name_s, slug, intro_t, intro_s,
                      license_code, is_public, allow_submission)
                   VALUES (%s, %s, %s, %s, %s, '', '', 'CC-BY-NC-SA-4.0', false, true)
                   RETURNING id""", (tid, bid, name_t, name_t, slug))
    return cur.fetchone()[0], True


def apply_db(data, dsn, slug, name_t, replace):
    import psycopg2
    conn = psycopg2.connect(dsn)
    conn.autocommit = False
    cur = conn.cursor()
    stats = {}
    try:
        dict_id, created = ensure_dictionary(cur, slug, name_t)
        stats["辞典"] = ("新建" if created else "沿用", dict_id)

        # 地域与音系挂辞典、又是自增 id，重复导入没有天然主键可对齐——
        # 所以只在空库上导。已有的库要么 --replace 清掉重来，要么别导。
        # 悄悄追加是最坏的一种：页面看着正常，某个点底下却有两套音系。
        cur.execute("SELECT count(*) FROM dict_region WHERE dictionary_id = %s", (dict_id,))
        n_region = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM dict_phonology WHERE dictionary_id = %s", (dict_id,))
        n_phon = cur.fetchone()[0]
        if (n_region or n_phon) and not replace:
            raise RuntimeError(
                f"这部辞典里已经有 {n_region} 个地域、{n_phon} 条音系。"
                f"地域与音系没有天然主键，重复导入会叠出两套。"
                f"确认要覆盖就加 --replace（删掉该辞典的地域与音系后重导，"
                f"已有读音对这些 id 的引用会断）。")

        if replace:
            for sql in ("DELETE FROM dict_phonology WHERE dictionary_id = %s",
                        "DELETE FROM dict_region     WHERE dictionary_id = %s"):
                cur.execute(sql, (dict_id,))
            stats["清空旧数据"] = ("已清", n_region + n_phon)

        # 全局表：中古音分组 → 声韵调 → 韵书
        for g in data["groups"]:
            cur.execute("""INSERT INTO dict_mc_group (code, type, name_t, name_s, sort_order, note)
                           VALUES (%s, %s, %s, %s, %s, %s)
                           ON CONFLICT (code) DO UPDATE
                             SET type = EXCLUDED.type, name_t = EXCLUDED.name_t,
                                 name_s = EXCLUDED.name_s, sort_order = EXCLUDED.sort_order,
                                 note = EXCLUDED.note""",
                        (g["code"], g["type"], g["name_t"], g["name_s"], g["sort"], g["note"]))
        stats["10 中古音分组"] = ("upsert", len(data["groups"]))

        for m in data["mc"]:
            cur.execute("""INSERT INTO dict_mc_phonology
                             (type, code, name_t, name_s, parent_code, sort_order, note)
                           VALUES (%s, %s, %s, %s, %s, %s, %s)
                           ON CONFLICT (type, code) DO UPDATE
                             SET name_t = EXCLUDED.name_t, name_s = EXCLUDED.name_s,
                                 parent_code = EXCLUDED.parent_code,
                                 sort_order = EXCLUDED.sort_order, note = EXCLUDED.note""",
                        (m["type"], m["code"], m["name_t"], m["name_s"], m["parent"],
                         m["sort"], m["note"]))
        stats["06/07/08 中古音"] = ("upsert", len(data["mc"]))

        for b in data["books"]:
            cur.execute("""INSERT INTO dict_rhyme_book (code, name_t, name_s, era, sort_order, note)
                           VALUES (%s, %s, %s, %s, %s, %s)
                           ON CONFLICT (code) DO UPDATE
                             SET name_t = EXCLUDED.name_t, name_s = EXCLUDED.name_s,
                                 era = EXCLUDED.era, sort_order = EXCLUDED.sort_order,
                                 note = EXCLUDED.note""",
                        (b["code"], b["name_t"], b["name_s"], b["era"], b["sort"], b["note"]))
        stats["09 韵书"] = ("upsert", len(data["books"]))

        # 地域：按 root→leaf 顺序插，父先于子；depth 由触发器算，不手填
        ids = {}
        for x in data["regions"]:
            parent_id = None
            if x["parent"]:
                p = ids.get(x["parent"])
                if p is None:
                    raise RuntimeError(f"01 第 {x['row']} 行：上级「{x['parent']}」还没插进去（顺序错）")
                parent_id = p
            cur.execute("""INSERT INTO dict_region
                             (dictionary_id, region_name_t, region_name_s, parent_id,
                              region_kind, longitude, latitude, note)
                           VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                        (dict_id, x["name_t"], x["name_s"], parent_id, x["kind"],
                         x["lon"], x["lat"], x["note"]))
            rid = cur.fetchone()[0]
            ids[x["name_s"] or x["name_t"]] = rid
            ids[x["name_t"]] = rid
        stats["01 地域"] = ("insert", len(data["regions"]))

        # 音系基准
        for p in data["base"]:
            cur.execute("""INSERT INTO dict_phonology
                             (dictionary_id, region_id, type, code, name_t, name_s,
                              ipa, roman, tone_value, sort_order, note)
                           VALUES (%s, NULL, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                           ON CONFLICT (dictionary_id, region_id, type, code) DO UPDATE
                             SET name_t = EXCLUDED.name_t, name_s = EXCLUDED.name_s,
                                 ipa = EXCLUDED.ipa, roman = EXCLUDED.roman,
                                 tone_value = EXCLUDED.tone_value,
                                 sort_order = EXCLUDED.sort_order, note = EXCLUDED.note""",
                        (dict_id, p["type"], p["code"], p["name_t"], p["name_s"],
                         p["ipa"], p["code"], p["tone"], p["sort"], p["note"]))
        stats["02/03/04 音系基准"] = ("upsert", len(data["base"]))

        # 方言点差异
        for d in data["diffs"]:
            cur.execute("""INSERT INTO dict_phonology
                             (dictionary_id, region_id, type, code, ipa, tone_value,
                              is_absent, sort_order, note)
                           VALUES (%s, %s, %s, %s, %s, %s, %s, 0, %s)
                           ON CONFLICT (dictionary_id, region_id, type, code) DO UPDATE
                             SET ipa = EXCLUDED.ipa, tone_value = EXCLUDED.tone_value,
                                 is_absent = EXCLUDED.is_absent, note = EXCLUDED.note""",
                        (dict_id, ids[d["region"]], d["type"], d["code"],
                         d["ipa"], d["tone"], d["absent"], d["note"]))
        stats["05 差异行"] = ("upsert", len(data["diffs"]))

        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return stats


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 1
    path = argv[1]
    do_apply = "--apply" in argv
    replace = "--replace" in argv
    slug = "haining"
    name_t = "海宁方言辞典"
    for i, a in enumerate(argv):
        if a == "--slug" and i + 1 < len(argv):
            slug = argv[i + 1]
        if a == "--name" and i + 1 < len(argv):
            name_t = argv[i + 1]

    try:
        from openpyxl import load_workbook
    except ImportError:
        print("需要 openpyxl：pip install openpyxl")
        return 1

    wb = load_workbook(path, data_only=True)
    iss = Issues()
    need = {"01": "01", "02": "02", "03": "03", "04": "04", "05": "05",
            "06": "06", "07": "07", "08": "08", "09": "09", "10": "10"}
    sheets = {}
    for key, prefix in need.items():
        ws = pick_sheet(wb, prefix)
        if ws is None:
            iss.err("整本", 0, f"找不到「{prefix}-」开头的表")
        sheets[key] = ws
    if iss.errors:
        iss.dump()
        return 2

    regions = read_regions(sheets["01"], iss)
    base = read_phon_base(sheets["02"], sheets["03"], iss) + read_tones(sheets["04"], iss)
    diffs = read_diffs(sheets["05"], regions, base, iss)
    groups = read_mc_groups(sheets["10"], iss)
    mc = read_mc_phon(sheets["06"], sheets["07"], sheets["08"], groups, iss)
    books = read_books(sheets["09"], iss)

    print(f"读入：{path}")
    print(f"  01 地域 {len(regions)} · 02/03 声韵 {len(base) - sum(1 for b in base if b['type']=='tone')}"
          f" · 04 调类 {sum(1 for b in base if b['type']=='tone')} · 05 差异 {len(diffs)}")
    print(f"  06 声母 {sum(1 for m in mc if m['type']=='initial')}"
          f" · 07 韵 {sum(1 for m in mc if m['type']=='final')}"
          f" · 08 调 {sum(1 for m in mc if m['type']=='tone')}"
          f" · 09 韵书 {len(books)} · 10 分组 {len(groups)}")
    print()

    if iss.items:
        print("发现的问题：")
        iss.dump()
        print()
    print(f"结论：阻塞 {len(iss.errors)} 项，提示 {len(iss.items) - len(iss.errors)} 项")

    if iss.errors:
        print("\n上面标「错误」的行库也接不住（会撞触发器或唯一索引），先改表再来。什么都没写库。")
        return 2

    data = dict(regions=regions, base=base, diffs=diffs, groups=groups, mc=mc, books=books)
    if not do_apply:
        print("\n（未加 --apply，什么都没写库。加上它才会真导。）")
        return 0

    dsn = os.environ.get("DICT_DSN",
                         "host=127.0.0.1 port=5432 user=dict password=dict_dev_only dbname=dict")
    try:
        stats = apply_db(data, dsn, slug, name_t, replace)
    except ImportError:
        print("需要 psycopg2：pip install psycopg2-binary")
        return 1
    except Exception as e:
        print(f"\n写库失败，已回滚：{type(e).__name__}: {e}")
        return 3

    print("\n已写库：")
    for k, v in stats.items():
        print(f"  {k}: {v[0]} {v[1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
