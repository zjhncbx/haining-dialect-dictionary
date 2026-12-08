# -*- coding: utf-8 -*-
"""把「条目填报表」灌进数据库。

    python db/import_entries.py 条目填报.xlsx              # 体检，不写库
    python db/import_entries.py 条目填报.xlsx --apply      # 真写库
    python db/import_entries.py 条目填报.xlsx --apply --verbose

和三张表的关系（详见 docs/templates/潮人语辞典-条目填报表.xlsx 的填写须知）：

    21-条目  → dict_base_character（底层字位，缺则补）+ dict_character
    22-读音  → dict_variant_reading（异读，按方言点）+ dict_pron + dict_pron_syllable
    23-释义  → dict_meaning（挂异读下；同字同异读序号的所有点各挂一份）

设计取舍：

1. **按「字头（繁）+ 同形序号」关联**，不另编条目号。同一部辞典 char_key 唯一，
   字头本身就是最稳的键；编号要靠人维护，抄错一位就把读音挂到别的字上。
2. **拼音与 IPA 由声韵调拼**，编纂者只填三个字母。拼法与页面一致：
   roman = 声母.roman + 韵母.roman + 调号，零声母跳过第一段；IPA 末尾挂调值上标。
3. **能预判的错在写库前拦**。触发器报的是「ck_phonology_absent_scope」这类话，
   编纂者看不懂也不知道改哪一行，所以先按 v_phonology_effective 查一遍
   「这个点有没有这个音」，报到「第几行、哪个点缺哪个音」。
4. **重导是幂等的**：条目按 (dictionary_id, char_key, homoform_order) 认，
   异读按 (character_id, region_id, serial) 认，读音按 (variant, region, serial) 认。
   重复导入只更新，不新建。修订只在「条目第一次出现」时写 version_no=1。

不做的（这一版）：

- 多字与熟语（跳过异读层，链路不同，等 T13 导入接口）
- 又音（同一异读下多条读音，本版每个异读只写 serial=1）
- 例句（dict_sentence，表结构已留，等这一版跑稳再补）
- 图片、音频、书证指针（dict_citation / dict_pron_corpus），这些靠页面录
"""
import os
import sys
import json

import psycopg2
from psycopg2.extras import Json
from openpyxl import load_workbook

DSN = os.environ.get(
    "DICT_DSN", "host=127.0.0.1 port=5432 user=dict password=dict_dev_only dbname=dict"
)

MAP_ORIGIN = {"本字": "benzi", "借字": "borrowed"}
MAP_BORROW = {"音借": "phonetic", "音义合借": "phono_semantic", "训读": "semantic_reading"}
MAP_SRC = {"文献": "document", "田野": "fieldwork", "本站首发": "original", "待考": "unknown", "": "unknown"}
MAP_VTYPE = {"无": "none", "文读": "literary", "白读": "colloquial", "旁读": "peripheral", "惯读": "habitual", "": "none"}
SUP = dict(zip("0123456789", "\u2070\u00b9\u00b2\u00b3\u2074\u2075\u2076\u2077\u2078\u2079"))

SHEET_E, SHEET_P, SHEET_M = "21-条目", "22-读音", "23-释义"
FIRST_ROW = 3          # 第 1 行表头、第 2 行填写提示、第 3 行起是数据
EXAMPLE_MARK = "示例"


class Report:
    def __init__(self):
        self.items = []
        self.skipped = 0

    def err(self, sheet, row, msg):
        self.items.append(("错误", sheet, row, msg))

    def warn(self, sheet, row, msg):
        self.items.append(("提示", sheet, row, msg))

    def dump(self):
        bad = [x for x in self.items if x[0] == "错误"]
        for sev, sheet, row, msg in self.items:
            where = "%s 第 %d 行" % (sheet, row) if row else sheet
            print("  [%s] %s：%s" % (sev, where, msg))
        print()
        print("结论：阻塞 %d 项，提示 %d 项" % (len(bad), len(self.items) - len(bad)))
        return len(bad)


def cell(ws, r, c):
    v = ws.cell(row=r, column=c).value
    if v is None:
        return ""
    if isinstance(v, float) and v == int(v):
        return str(int(v))
    return str(v).strip()


def as_int(s, default=None):
    s = (s or "").strip()
    if not s:
        return default
    try:
        return int(float(s))
    except ValueError:
        return None


class Book:
    """读进来的三张表，保持行序，便于报「第几行」。"""

    def __init__(self):
        self.entries = []   # dict
        self.prons = []
        self.meanings = []
        self.rep = Report()


def read_book(path):
    wb = load_workbook(path, data_only=True)
    for need in (SHEET_E, SHEET_P, SHEET_M):
        if need not in wb.sheetnames:
            raise SystemExit("找不到工作表「%s」——请用 tools/make_entry_template.py 生成的模板" % need)

    b = Book()

    ws = wb[SHEET_E]
    for r in range(FIRST_ROW, ws.max_row + 1):
        t = cell(ws, r, 1)
        s = cell(ws, r, 2)
        if not t and not s:
            continue
        if cell(ws, r, 10) == EXAMPLE_MARK:
            b.rep.skipped += 1
            continue
        b.entries.append(
            dict(
                row=r, t=t, s=s or t,
                homo=as_int(cell(ws, r, 3), 1) or 1,
                origin=cell(ws, r, 4) or "本字",
                borrow=cell(ws, r, 5),
                section=cell(ws, r, 6),
                section_order=as_int(cell(ws, r, 7)),
                source=cell(ws, r, 8) or "待考",
                source_note=cell(ws, r, 9),
                note=cell(ws, r, 10),
            )
        )

    ws = wb[SHEET_P]
    for r in range(FIRST_ROW, ws.max_row + 1):
        t = cell(ws, r, 1)
        if not t:
            continue
        if cell(ws, r, 12) == EXAMPLE_MARK:
            b.rep.skipped += 1
            continue
        b.prons.append(
            dict(
                row=r, t=t,
                homo=as_int(cell(ws, r, 2), 1) or 1,
                point=cell(ws, r, 3),
                serial=as_int(cell(ws, r, 4), 1) or 1,
                vtype=cell(ws, r, 5) or "无",
                initial=cell(ws, r, 6),
                final=cell(ws, r, 7),
                tone=cell(ws, r, 8),
                sandhi=cell(ws, r, 9),
                ipa=cell(ws, r, 10),
                source=cell(ws, r, 11) or "待考",
                note=cell(ws, r, 12),
            )
        )

    ws = wb[SHEET_M]
    for r in range(FIRST_ROW, ws.max_row + 1):
        t = cell(ws, r, 1)
        if not t:
            continue
        if cell(ws, r, 8) == EXAMPLE_MARK:
            b.rep.skipped += 1
            continue
        b.meanings.append(
            dict(
                row=r, t=t,
                homo=as_int(cell(ws, r, 2), 1) or 1,
                serial=as_int(cell(ws, r, 3), 1) or 1,
                meaning_serial=as_int(cell(ws, r, 4), 1) or 1,
                text=cell(ws, r, 5),
                mclass=cell(ws, r, 6),
                source=cell(ws, r, 7) or "待考",
                source_note=cell(ws, r, 8),
            )
        )
    return b


def load_context(cur, slug="haining"):
    cur.execute("select id from dict_dictionary where slug = %s", (slug,))
    row = cur.fetchone()
    if not row:
        raise SystemExit("库里没有 slug='%s' 的辞典，先跑 db/import.py 灌基础数据" % slug)
    did = row[0]

    cur.execute(
        "select id, region_name_t, region_name_s from dict_region where dictionary_id = %s and region_kind = 'point'",
        (did,),
    )
    regions = {}
    for rid, rt, rs in cur.fetchall():
        regions[rt] = rid
        regions[rs] = rid

    cur.execute(
        """select region_id, type, code, ipa, tone_value, is_active, phonology_id
             from v_phonology_effective where dictionary_id = %s""",
        (did,),
    )
    effective = {}
    for rid, typ, code, ipa, tone_value, active, pid in cur.fetchall():
        effective.setdefault(rid, {})[(typ, code)] = dict(
            ipa=ipa, tone_value=tone_value, active=active, phonology_id=pid)
    return did, regions, effective


def ph_lookup(effective, rid, typ, code):
    """先找本点（改写），再找基准集。缺失返回 None。"""
    own = effective.get(rid, {})
    if (typ, code) in own:
        return own[(typ, code)]
    return effective.get(None, {}).get((typ, code))


def sup(s):
    return "".join(SUP.get(ch, ch) for ch in str(s or ""))


def build_roman_ipa(effective, rid, p, rep):
    """由声韵调三码拼出 roman / roman_no_tone / ipa。缺项返回 None 并报错。"""
    fin = ph_lookup(effective, rid, "final", p["final"])
    tone = ph_lookup(effective, rid, "tone", p["tone"])
    ini = ph_lookup(effective, rid, "initial", p["initial"]) if p["initial"] else None

    bad = []
    if not ini and p["initial"]:
        bad.append("声母「%s」" % p["initial"])
    if not fin:
        bad.append("韵母「%s」" % p["final"])
    if not tone:
        bad.append("调类「%s」" % p["tone"])
    if bad:
        rep.err(SHEET_P, p["row"], "「%s」%s：本点有效音系里没有 %s"
                % (p["point"], "、".join(bad), "、".join(bad)))
        return None

    ini_roman = p["initial"] if ini else ""
    roman_no_tone = ini_roman + p["final"]
    roman = roman_no_tone + p["tone"]
    if p["ipa"]:
        ipa = p["ipa"]
    else:
        ini_ipa = (ini["ipa"] or p["initial"]) if ini else ""
        ipa = ini_ipa + (fin["ipa"] or p["final"]) + sup(tone["tone_value"])
    return roman, roman_no_tone, ipa


def check(b, cur, did, regions, effective):
    rep = b.rep
    seen = set()
    for e in b.entries:
        if not e["t"]:
            rep.err(SHEET_E, e["row"], "字头（繁）空着")
            continue
        key = (e["t"], e["homo"])
        if key in seen:
            rep.err(SHEET_E, e["row"], "「%s」（同形序号 %d）重复出现" % (e["t"], e["homo"]))
        seen.add(key)
        if e["origin"] not in MAP_ORIGIN:
            rep.err(SHEET_E, e["row"], "用字性质「%s」不认识，只能填 本字 / 借字" % e["origin"])
        if e["origin"] == "借字" and e["borrow"] not in MAP_BORROW:
            rep.err(SHEET_E, e["row"], "借字必须填借字方式（音借 / 音义合借 / 训读）")
        if e["source"] not in MAP_SRC:
            rep.err(SHEET_E, e["row"], "来源类型「%s」不认识，只能填 文献 / 田野 / 本站首发 / 待考" % e["source"])

    entry_keys = set((e["t"], e["homo"]) for e in b.entries)
    reading_keys = set()
    good_reading = set()   # 只有声韵调都查得到的才算「有读音」，否则释义挂不上去
    for p in b.prons:
        if (p["t"], p["homo"]) not in entry_keys:
            rep.err(SHEET_P, p["row"], "字头「%s」（同形序号 %d）没在 21-条目 里出现" % (p["t"], p["homo"]))
        if p["point"] not in regions:
            cur.execute("""select region_name_s from dict_region
                            where dictionary_id = %s and region_kind = 'point' order by 1""", (did,))
            known = "、".join(x[0] for x in cur.fetchall())
            rep.err(SHEET_P, p["row"], "方言点「%s」不在库里（现有：%s）" % (p["point"], known))
            continue
        if p["vtype"] not in MAP_VTYPE:
            rep.err(SHEET_P, p["row"], "异读类型「%s」不认识，只能填 无 / 文读 / 白读 / 旁读 / 惯读" % p["vtype"])
        if not p["final"]:
            rep.err(SHEET_P, p["row"], "韵母空着——每一条读音至少要有韵母与调类")
        if not p["tone"]:
            rep.err(SHEET_P, p["row"], "调类空着——拼音末尾的调号来自这里")
        if p["final"] and p["tone"]:
            if build_roman_ipa(effective, regions[p["point"]], p, rep):
                good_reading.add((p["t"], p["homo"]))
        k = (p["t"], p["homo"], p["point"], p["serial"])
        if k in reading_keys:
            rep.err(SHEET_P, p["row"], "同一个字、同一个点、异读序号 %d 出现了两次" % p["serial"])
        reading_keys.add(k)

    has_reading = good_reading
    for m in b.meanings:
        if (m["t"], m["homo"]) not in entry_keys:
            rep.err(SHEET_M, m["row"], "字头「%s」（同形序号 %d）没在 21-条目 里出现" % (m["t"], m["homo"]))
        if not m["text"]:
            rep.err(SHEET_M, m["row"], "释义空着")
        if (m["t"], m["homo"]) not in has_reading:
            rep.err(SHEET_M, m["row"], "「%s」一条读音都没有，释义在页面上无处可挂" % m["t"])
        if m["source"] not in MAP_SRC:
            rep.err(SHEET_M, m["row"], "来源类型「%s」不认识" % m["source"])

    for e in b.entries:
        if (e["t"], e["homo"]) not in has_reading:
            rep.warn(SHEET_E, e["row"], "「%s」没有读音，导入后页面只有字头" % e["t"])
    return len([x for x in rep.items if x[0] == "错误"])


def ensure_user(cur):
    cur.execute("select id from dict_user where username = %s", ("_import",))
    row = cur.fetchone()
    if row:
        return row[0]
    cur.execute(
        """insert into dict_user (username, display_name, password_hash, is_active, bio)
           values ('_import', '历史数据导入', '!', false, '非登录账号：只用来承载批量导入的 created_by')
           returning id"""
    )
    return cur.fetchone()[0]


def apply(b, cur, did, regions, effective, verbose=False):
    uid = ensure_user(cur)
    stat = dict(base=0, char=0, vr=0, pron=0, syl=0, mean=0, rev=0)

    for e in b.entries:
        # 1) 底层字位（全平台一份，按 繁+简 认）
        cur.execute(
            "select id from dict_base_character where char_t = %s and char_s = %s and coalesce(mc_text,'') = ''",
            (e["t"], e["s"]),
        )
        row = cur.fetchone()
        if row:
            base_id = row[0]
        else:
            cur.execute(
                """insert into dict_base_character (char_t, char_s, mc_status, mc_text, status, created_by)
                   values (%s, %s, 'unknown', '', 'approved', %s) returning id""",
                (e["t"], e["s"], uid),
            )
            base_id = cur.fetchone()[0]
            stat["base"] += 1

        # 2) 条目
        cur.execute("select dict_char_key(%s)", (e["t"],))
        char_key = cur.fetchone()[0]
        cur.execute("select dict_char_key(%s)", (e["s"],))
        char_key_s = cur.fetchone()[0]

        cur.execute(
            "select id from dict_character where dictionary_id = %s and char_key = %s and homoform_order = %s",
            (did, char_key, e["homo"]),
        )
        row = cur.fetchone()
        if row:
            char_id = row[0]
        else:
            cur.execute(
                """insert into dict_character
                     (dictionary_id, base_character_id, standard_character_t, standard_character_s,
                      char_key, char_key_s, homoform_order, character_type, section_name, section_order,
                      char_origin_type, borrow_method, source_type, source_note, created_by)
                   values (%s,%s,%s,%s,%s,%s,%s,'single',%s,%s,%s,%s,%s,%s,%s)
                   returning id""",
                (did, base_id, e["t"], e["s"], char_key, char_key_s, e["homo"],
                 e["section"] or None, e["section_order"],
                 MAP_ORIGIN[e["origin"]], MAP_BORROW.get(e["borrow"]) or None,
                 MAP_SRC[e["source"]], e["source_note"] or None, uid),
            )
            char_id = cur.fetchone()[0]
            stat["char"] += 1

        # 3) 读音：异读 → 读音 → 音节
        for p in [x for x in b.prons if (x["t"], x["homo"]) == (e["t"], e["homo"])]:
            rid = regions[p["point"]]
            built = build_roman_ipa(effective, rid, p, b.rep)
            if not built:
                continue
            roman, roman_no_tone, ipa = built
            vtype = MAP_VTYPE[p["vtype"]]
            note = p["note"] or ""

            cur.execute(
                """insert into dict_variant_reading
                     (dictionary_id, character_id, region_id, variant_reading_serial, variant_reading_type,
                      note_t, note_s, source_type, created_by)
                   values (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                   on conflict (character_id, region_id, variant_reading_serial)
                   do update set variant_reading_type = excluded.variant_reading_type
                   returning id""",
                (did, char_id, rid, p["serial"], vtype, note, note, MAP_SRC[p["source"]], uid),
            )
            vr_id = cur.fetchone()[0]
            stat["vr"] += 1

            cur.execute(
                """insert into dict_pron
                     (dictionary_id, variant_reading_id, region_id, pron_serial,
                      roman_complete, roman_no_tone, ipa, source_type, created_by)
                   values (%s,%s,%s,1,%s,%s,%s,%s,%s)
                   on conflict (variant_reading_id, region_id, pron_serial)
                   do update set roman_complete = excluded.roman_complete,
                                 roman_no_tone  = excluded.roman_no_tone,
                                 ipa            = excluded.ipa
                   returning id""",
                (did, vr_id, rid, roman, roman_no_tone, ipa, MAP_SRC[p["source"]], uid),
            )
            pron_id = cur.fetchone()[0]
            stat["pron"] += 1

            ini = ph_lookup(effective, rid, "initial", p["initial"]) if p["initial"] else None
            fin = ph_lookup(effective, rid, "final", p["final"])
            tone = ph_lookup(effective, rid, "tone", p["tone"])
            ini_id = ini["phonology_id"] if ini else None
            fin_id = fin["phonology_id"] if fin else None
            tone_id = tone["phonology_id"] if tone else None
            cur.execute(
                """insert into dict_pron_syllable
                     (dictionary_id, pron_id, seq, char_id, surface_t, surface_s,
                      initial_id, final_id, tone_id, roman, roman_no_tone, ipa)
                   values (%s,%s,1,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                   on conflict (pron_id, seq) do update set
                     initial_id = excluded.initial_id, final_id = excluded.final_id,
                     tone_id = excluded.tone_id, roman = excluded.roman,
                     roman_no_tone = excluded.roman_no_tone, ipa = excluded.ipa""",
                (did, pron_id, char_id, e["t"], e["s"],
                 ini_id, fin_id, tone_id, roman, roman_no_tone, ipa),
            )
            stat["syl"] += 1

        # 4) 释义：同字同异读序号的所有点各挂一份
        for m in [x for x in b.meanings if (x["t"], x["homo"]) == (e["t"], e["homo"])]:
            cur.execute(
                """select id from dict_variant_reading
                    where character_id = %s and variant_reading_serial = %s""",
                (char_id, m["serial"]),
            )
            vrs = [x[0] for x in cur.fetchall()]
            if not vrs:
                b.rep.err(SHEET_M, m["row"], "异读序号 %d 没有对应读音，释义挂不上去" % m["serial"])
                continue
            for vr_id in vrs:
                cur.execute(
                    """insert into dict_meaning
                         (dictionary_id, variant_reading_id, meaning_serial, meaning_class,
                          meaning_main_t, meaning_main_s, source_type, source_note, created_by)
                       values (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                       on conflict (variant_reading_id, meaning_serial) do update set
                         meaning_class = excluded.meaning_class,
                         meaning_main_t = excluded.meaning_main_t,
                         meaning_main_s = excluded.meaning_main_s""",
                    (did, vr_id, m["meaning_serial"], m["mclass"] or None,
                     m["text"], m["text"], MAP_SRC[m["source"]], m["source_note"] or None, uid),
                )
                stat["mean"] += 1

        # 5) 首版修订（只在没有版本时写）
        cur.execute("select count(*) from dict_revision where character_id = %s", (char_id,))
        if cur.fetchone()[0] == 0:
            cur.execute(
                """select vr.id, vr.variant_reading_serial, vr.variant_reading_type, p.roman_complete,
                          p.ipa, r.region_name_s
                     from dict_variant_reading vr
                     join dict_pron p on p.variant_reading_id = vr.id
                     join dict_region r on r.id = vr.region_id
                    where vr.character_id = %s order by vr.variant_reading_serial, r.region_name_s""",
                (char_id,),
            )
            variants = [
                dict(serial=s, type=vt, roman=ro, ipa=ip, region=rg)
                for _vid, s, vt, ro, ip, rg in cur.fetchall()
            ]
            snapshot = dict(
                character=dict(t=e["t"], s=e["s"], homoform_order=e["homo"], char_key=char_key,
                               origin=MAP_ORIGIN[e["origin"]], section=e["section"] or None),
                variants=variants,
                source="import_entries",
            )
            cur.execute(
                """insert into dict_revision
                     (dictionary_id, character_id, version_no, status, summary,
                      source_variant, snapshot, created_by)
                   values (%s,%s,1,'approved',%s,'t',%s,%s)""",
                (did, char_id, "条目导入：首次录入（import_entries.py）", Json(snapshot), uid),
            )
            stat["rev"] += 1

    return stat


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    do_apply = "--apply" in sys.argv
    verbose = "--verbose" in sys.argv
    if not args:
        raise SystemExit(__doc__)

    path = args[0]
    print("读入：%s" % path)
    b = read_book(path)
    print("  21 条目 %d · 22 读音 %d · 23 释义 %d%s"
          % (len(b.entries), len(b.prons), len(b.meanings),
             "（跳过示例行 %d）" % b.rep.skipped if b.rep.skipped else ""))
    print()

    conn = psycopg2.connect(DSN)
    conn.autocommit = False
    cur = conn.cursor()
    did, regions, effective = load_context(cur)
    print("辞典 id=%s · 方言点 %d 个 · 音系 %d 条（基准 + 各点改写）"
          % (did, len(set(regions.values())), sum(len(v) for v in effective.values())))
    print()

    nbad = check(b, cur, did, regions, effective)
    b.rep.dump()
    if nbad:
        conn.rollback()
        print("\n有错误，什么都没写库。")
        return 1

    if not do_apply:
        conn.rollback()
        print("\n（未加 --apply，什么都没写库。加上它才会真导。）")
        return 0

    stat = apply(b, cur, did, regions, effective, verbose)
    if b.rep.dump():
        conn.rollback()
        print("\n写库过程中发现错误，已整体回滚。")
        return 1
    conn.commit()
    print("\n已写库：")
    print("  底层字位 新增 %(base)d" % stat)
    print("  条目     新增 %(char)d" % stat)
    print("  异读     写入 %(vr)d" % stat)
    print("  读音     写入 %(pron)d" % stat)
    print("  音节     写入 %(syl)d" % stat)
    print("  释义     写入 %(mean)d" % stat)
    print("  首版修订 新增 %(rev)d" % stat)
    return 0


if __name__ == "__main__":
    sys.exit(main())
