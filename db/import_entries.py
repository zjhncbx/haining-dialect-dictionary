# -*- coding: utf-8 -*-
"""把「条目填报表」灌进数据库。

    python db/import_entries.py 条目填报.xlsx              # 体检，不写库
    python db/import_entries.py 条目填报.xlsx --apply      # 真写库
    python db/import_entries.py 条目填报.xlsx --apply --verbose

和五张表的关系（详见 docs/templates/潮人语辞典-条目填报表.xlsx 的填写须知）：

    21-条目  → dict_base_character（单字底层字位，缺则补）+ dict_character（多字不建底座）
    22-读音  → dict_variant_reading（异读，辞典层面，不分方言点）+ dict_pron（按方言点）+ dict_pron_syllable（单字）
    23-释义  → dict_meaning（挂异读下；同字同异读序号挂一份）+ dict_variant_character（「其他写法」）
    24-文献  → dict_document（参考文献库：文献号唯一，书名等工作语言简体不分繁简）
    25-引用  → dict_citation（文献引用/脚注，挂 条目 / 读音 / 释义）
    26-例句  → dict_sentence（方言例句，挂释义；本表可整张留空）

设计取舍：

1. **按「字头（繁）+ 同形序号」关联**，不另编条目号。同一部辞典 char_key 唯一，
   字头本身就是最稳的键；编号要靠人维护，抄错一位就把读音挂到别的字上。
   24-文献 用「文献号」作键，25-引用 靠文献号挂书。
2. **填表只填「完整拼音」**（含调号），声母/韵母/调类由导入器按本点生效音系
   最长匹配自动拆出并回填音节表，再按音系表拼 IPA（IPA 手填则可覆盖）。
   旧版填报表（声母/韵母/调类分列）仍照常识别，按老路径拼。
3. **能预判的错在写库前拦**。触发器报的是「ck_phonology_absent_scope」这类话，
   编纂者看不懂也不知道改哪一行，所以先按 v_phonology_effective 查一遍
   「这个点有没有这个音」，报到「第几行、哪个点缺哪个音」。
4. **来源类型不手填，按凭据推导**：有文献引用＝文献；读音另有语料＝田野；
   都没有＝本站首发。人只填凭据（25-引用），标签由这里算。
5. **重导是幂等的**：条目按 (dictionary_id, char_key, homoform_order) 认，
   异读按 (character_id, serial) 认（辞典层面，不分方言点），读音按 (variant, region, serial) 认，
   文献按 (dictionary_id, code) 认，引用按目标整组替换（见下）。重复导入只更新，不新建。
   修订只在「条目第一次出现」时写 version_no=1。

不做的（这一版）：

- 又音（同一异读下多条读音，本版每个异读只写 serial=1）
- 例句的文献引用（25-引用 暂只支持 条目 / 读音 / 释义，例句暂不单独挂脚注）
- 图片、音频、语料（dict_pron_corpus）；语料证据在页面录。
- 25-引用 以表为准：表里出现的对象（同目标），其 dict_citation 整组替换为表里的行
  （按表内行序排 sort_order）；表里没出现的对象不动。页面另挂在同目标上的引用会被覆盖。
"""
import os
import re
import sys
import datetime

import psycopg2
from psycopg2.extras import Json
from openpyxl import load_workbook

try:
    from opencc import OpenCC
    _T2S = OpenCC("t2s")
except Exception:
    _T2S = None

DSN = os.environ.get(
    "DICT_DSN", "host=127.0.0.1 port=5432 user=dict password=dict_dev_only dbname=dict"
)

# v1.60 起库里的值域就是简体中文，这几张表只用于校验「填的字认不认识」，不再翻译
MAP_ORIGIN = {"本字": "本字", "借用字": "借用字"}
MAP_BORROW = {"假借": "假借", "形声": "形声", "训读": "训读"}
CTYPES = ("单字", "多字")
MAP_VTYPE = {"无": "无", "文读": "文读", "白读": "白读", "旁读": "旁读", "惯读": "惯读", "": "无"}
LICENSE_TYPES = ("已授权", "公有领域", "未授权", "未知")
LICENSE_SCOPES = ("全文引用", "仅格式", "仅参考")
TARGETS = ("条目", "读音", "释义")
QUOTES = ("直引", "参见", "争鸣")
SUP = dict(zip("0123456789", "\u2070\u00b9\u00b2\u00b3\u2074\u2075\u2076\u2077\u2078\u2079"))

SHEET_E, SHEET_P, SHEET_M = "21-条目", "22-读音", "23-释义"
SHEET_D, SHEET_C, SHEET_S = "24-文献", "25-引用", "26-例句"
SENTENCE_TYPES = ("现代", "文言")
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


def date_cell(ws, r, c):
    """日期格：Excel 日期 / 字符串都认；认不出的原样返回字符串，交给体检报错。"""
    v = ws.cell(row=r, column=c).value
    if v is None:
        return ""
    if hasattr(v, "year") and hasattr(v, "month") and hasattr(v, "day"):
        try:
            return datetime.date(int(v.year), int(v.month), int(v.day))
        except Exception:
            return str(v).strip()
    s = str(v).strip()
    if not s:
        return ""
    try:
        parts = s.replace("/", "-").split(" ")[0].split("-")
        if len(parts) == 3:
            return datetime.date(int(parts[0]), int(parts[1]), int(parts[2]))
    except Exception:
        pass
    return s


def as_int(s, default=None):
    s = (s or "").strip()
    if not s:
        return default
    try:
        return int(float(s))
    except ValueError:
        return None


def split_variants(s):
    """把「其他写法」一格拆成多个写法（、，,；;/ 都认），去掉重复与空值。"""
    out, seen = [], set()
    for part in re.split(r"[、，,；;/]+", s or ""):
        v = part.strip()
        if v and v not in seen:
            seen.add(v)
            out.append(v)
    return out


class Book:
    """读进来的五张表，保持行序，便于报「第几行」。"""

    def __init__(self):
        self.entries = []   # 21-条目
        self.prons = []     # 22-读音
        self.meanings = []  # 23-释义
        self.documents = []  # 24-文献
        self.citations = []  # 25-引用
        self.sentences = []  # 26-例句
        self.rep = Report()


def read_book(path):
    wb = load_workbook(path, data_only=True)
    missing = [s for s in (SHEET_E, SHEET_P, SHEET_M, SHEET_D, SHEET_C) if s not in wb.sheetnames]
    if missing:
        raise SystemExit("找不到工作表：%s——请用 tools/make_entry_template.py 重新生成的模板"
                         % "、".join("「%s」" % s for s in missing))

    b = Book()

    ws = wb[SHEET_E]
    for r in range(FIRST_ROW, ws.max_row + 1):
        t = cell(ws, r, 1)
        s = cell(ws, r, 2)
        if not t and not s:
            continue
        if cell(ws, r, 8) == EXAMPLE_MARK:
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
                note=cell(ws, r, 8),
                ctype=cell(ws, r, 9) or "单字",
                variants=cell(ws, r, 10),
            )
        )

    ws = wb[SHEET_P]
    # v1.78 起 22-读音 只填「完整拼音」；旧表（第 6 列是「声母」）仍按旧列号读
    legacy_pron = cell(ws, 1, 6) == "声母"
    for r in range(FIRST_ROW, ws.max_row + 1):
        t = cell(ws, r, 1)
        if not t:
            continue
        if cell(ws, r, 11 if legacy_pron else 8) == EXAMPLE_MARK:
            b.rep.skipped += 1
            continue
        base = dict(
            row=r, t=t,
            homo=as_int(cell(ws, r, 2), 1) or 1,
            point=cell(ws, r, 3),
            serial=as_int(cell(ws, r, 4), 1) or 1,
            vtype=cell(ws, r, 5) or "无",
        )
        if legacy_pron:
            base.update(
                initial=cell(ws, r, 6),
                final=cell(ws, r, 7),
                tone=cell(ws, r, 8),
                sandhi=cell(ws, r, 9),
                ipa=cell(ws, r, 10),
                note=cell(ws, r, 11),
                roman_full=cell(ws, r, 12),
                legacy=True,
            )
        else:
            base.update(
                initial="", final="", tone="", sandhi="",
                roman_full=cell(ws, r, 6),
                ipa=cell(ws, r, 7),
                note=cell(ws, r, 8),
                legacy=False,
            )
        b.prons.append(base)

    ws = wb[SHEET_M]
    # v1.79 起「释义分类」移到「释义」前；旧表按表头识别兼容
    class_first = cell(ws, 1, 5) == "释义分类"
    for r in range(FIRST_ROW, ws.max_row + 1):
        t = cell(ws, r, 1)
        if not t:
            continue
        if cell(ws, r, 7) == EXAMPLE_MARK:
            b.rep.skipped += 1
            continue
        b.meanings.append(
            dict(
                row=r, t=t,
                homo=as_int(cell(ws, r, 2), 1) or 1,
                serial=as_int(cell(ws, r, 3), 1) or 1,
                meaning_serial=as_int(cell(ws, r, 4), 1) or 1,
                text=cell(ws, r, 6 if class_first else 5),
                mclass=cell(ws, r, 5 if class_first else 6),
                note=cell(ws, r, 7),
                variants=cell(ws, r, 8),
            )
        )

    ws = wb[SHEET_D]
    for r in range(FIRST_ROW, ws.max_row + 1):
        code = cell(ws, r, 1)
        title = cell(ws, r, 2)
        if not code and not title:
            continue
        if cell(ws, r, 17) == EXAMPLE_MARK:
            b.rep.skipped += 1
            continue
        b.documents.append(
            dict(
                row=r, code=code, title=title,
                author=cell(ws, r, 3), publisher=cell(ws, r, 4),
                publish_year=cell(ws, r, 5), edition=cell(ws, r, 6),
                volume=cell(ws, r, 7), total_pages=cell(ws, r, 8),
                series=cell(ws, r, 9), language=cell(ws, r, 10),
                holding_url=cell(ws, r, 11),
                license_type=cell(ws, r, 12), license_holder=cell(ws, r, 13),
                license_scope=cell(ws, r, 14), license_expire=date_cell(ws, r, 15),
                source_url=cell(ws, r, 16), note=cell(ws, r, 17),
            )
        )

    ws = wb[SHEET_C]
    for r in range(FIRST_ROW, ws.max_row + 1):
        # 一行引用至少要有「挂在」和「字头」
        if not cell(ws, r, 1) and not cell(ws, r, 2):
            continue
        if cell(ws, r, 12) == EXAMPLE_MARK:
            b.rep.skipped += 1
            continue
        b.citations.append(
            dict(
                row=r, target=cell(ws, r, 1), t=cell(ws, r, 2),
                homo=as_int(cell(ws, r, 3), 1) or 1,
                vserial=cell(ws, r, 4), point=cell(ws, r, 5), mserial=cell(ws, r, 6),
                doc=cell(ws, r, 7), page_from=cell(ws, r, 8), page_to=cell(ws, r, 9),
                quote=cell(ws, r, 10) or "直引", excerpt=cell(ws, r, 11),
                note=cell(ws, r, 12),
            )
        )

    # 26-例句 是后加的页，旧填报表没有这张表也照常导入
    if SHEET_S in wb.sheetnames:
        ws = wb[SHEET_S]
        for r in range(FIRST_ROW, ws.max_row + 1):
            t = cell(ws, r, 1)
            if not t:
                continue
            if cell(ws, r, 9) == EXAMPLE_MARK:
                b.rep.skipped += 1
                continue
            b.sentences.append(
                dict(
                    row=r, t=t,
                    homo=as_int(cell(ws, r, 2), 1) or 1,
                    serial=as_int(cell(ws, r, 3), 1) or 1,
                    meaning_serial=as_int(cell(ws, r, 4), 1) or 1,
                    sentence_serial=as_int(cell(ws, r, 5), 1) or 1,
                    main=cell(ws, r, 6),
                    explanation=cell(ws, r, 7),
                    stype=cell(ws, r, 8) or "现代",
                    note=cell(ws, r, 9),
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
        "select id, region_name_t, region_name_s from dict_region where dictionary_id = %s and region_kind = '方言点'",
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
    fin = ph_lookup(effective, rid, "韵母", p["final"])
    tone = ph_lookup(effective, rid, "调类", p["tone"])
    ini = ph_lookup(effective, rid, "声母", p["initial"]) if p["initial"] else None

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


def ph_codes(effective, rid, typ):
    """本点生效音系里 type=typ 的可用编码：本点改写覆盖基准，active=false 表示缺席。"""
    out = {}
    for (t, c), rec in effective.get(None, {}).items():
        if t == typ and rec.get("active", True):
            out[c] = rec
    for (t, c), rec in effective.get(rid, {}).items():
        if t == typ:
            if rec.get("active", True):
                out[c] = rec
            else:
                out.pop(c, None)
    return out


def parse_roman(effective, rid, roman, rep, row, point, soft=False):
    """把完整拼音（含调号）按本点生效音系最长匹配拆成逐音节声韵调。

    返回 [{initial, final, tone, roman, ipa, ini_id, fin_id, tone_id}]；拆不出返回 None。
    soft=True 时只报提示（用于本行已手填 IPA、不依赖自动拼读的兼容情形）。
    """
    say = rep.warn if soft else rep.err
    parts = [x for x in re.split(r"[\s\-·]+", (roman or "").strip()) if x]
    if not parts:
        say(SHEET_P, row, "「%s」完整拼音空着" % point)
        return None
    initials = ph_codes(effective, rid, "声母")
    finals = ph_codes(effective, rid, "韵母")
    tones = ph_codes(effective, rid, "调类")
    ini_sorted = sorted(initials, key=len, reverse=True)
    out = []
    for part in parts:
        m = re.match(r"^(.*?)([1-8])$", part)
        if not m:
            say(SHEET_P, row, "「%s」音节「%s」末尾缺调类号（1–8）" % (point, part))
            return None
        body, tone = m.group(1), m.group(2)
        if tone not in tones:
            say(SHEET_P, row, "「%s」调类「%s」在本点有效音系里没有" % (point, tone))
            return None
        match = None
        for ini in ini_sorted:
            if body.startswith(ini) and body[len(ini):] in finals:
                match = (ini, body[len(ini):])
                break
        if not match and body in finals:
            match = ("", body)
        if not match:
            say(SHEET_P, row, "「%s」音节「%s」拆不出声母+韵母：卡在本点有效音系，请按本点声母/韵母拼法改写" % (point, part))
            return None
        ini, fin = match
        ini_rec, fin_rec, tone_rec = initials.get(ini), finals[fin], tones[tone]
        ipa = ((ini_rec["ipa"] if ini_rec else None) or ini) + (fin_rec["ipa"] or fin) + sup(tone_rec["tone_value"])
        out.append(dict(
            initial=ini, final=fin, tone=tone, roman=part, ipa=ipa,
            ini_id=ini_rec["phonology_id"] if ini_rec else None,
            fin_id=fin_rec["phonology_id"], tone_id=tone_rec["phonology_id"],
        ))
    return out


def check_documents(b, rep):
    doc_codes = set()
    for d in b.documents:
        if not d["code"]:
            rep.err(SHEET_D, d["row"], "文献号空着——引用时靠它指代这本书")
            continue
        if d["code"] in doc_codes:
            rep.err(SHEET_D, d["row"], "文献号「%s」在本页出现了两次" % d["code"])
        doc_codes.add(d["code"])
        if not d["title"]:
            rep.err(SHEET_D, d["row"], "书名空着")
        if d["license_type"] and d["license_type"] not in LICENSE_TYPES:
            rep.err(SHEET_D, d["row"], "授权类型「%s」不认识，只能填 已授权 / 公有领域 / 未授权 / 未知" % d["license_type"])
        if d["license_scope"] and d["license_scope"] not in LICENSE_SCOPES:
            rep.err(SHEET_D, d["row"], "引用范围「%s」不认识，只能填 全文引用 / 仅格式 / 仅参考" % d["license_scope"])
        for label, raw in (("出版年", d["publish_year"]), ("总页数", d["total_pages"])):
            if raw and as_int(raw) is None:
                rep.err(SHEET_D, d["row"], "%s「%s」不是数字" % (label, raw))
        if isinstance(d["license_expire"], str) and d["license_expire"]:
            rep.err(SHEET_D, d["row"], "授权到期「%s」不是日期，写成 2030-12-31 这种（或留空）" % d["license_expire"])
    return doc_codes


def check_citations(b, rep, regions, entry_keys, good_reading_keys, meaning_keys, doc_codes):
    for c in b.citations:
        tgt = c["target"]
        t = c["t"]
        homo = c["homo"]
        if tgt not in TARGETS:
            rep.err(SHEET_C, c["row"], "「挂在」填「%s」不认识，只能填 条目 / 读音 / 释义" % tgt)
            continue
        if not t:
            rep.err(SHEET_C, c["row"], "字头空着")
            continue
        if (t, homo) not in entry_keys:
            rep.err(SHEET_C, c["row"], "字头「%s」（同形序号 %d）没在 21-条目 里出现" % (t, homo))
            continue
        if not c["doc"]:
            rep.err(SHEET_C, c["row"], "文献号空着——25-引用 每一行都要指向 24-文献 里的一本书")
        elif c["doc"] not in doc_codes:
            rep.err(SHEET_C, c["row"], "文献号「%s」不在 24-文献 里（先在那页登记这本书）" % c["doc"])
        if c["quote"] not in QUOTES:
            rep.err(SHEET_C, c["row"], "引用方式「%s」不认识，只能填 直引 / 参见 / 争鸣" % c["quote"])

        pf = as_int(c["page_from"])
        pt = as_int(c["page_to"])
        if c["page_from"] and (pf is None or pf <= 0):
            rep.err(SHEET_C, c["row"], "起页「%s」不是正整数" % c["page_from"])
        if c["page_to"] and (pt is None or pt <= 0):
            rep.err(SHEET_C, c["row"], "止页「%s」不是正整数" % c["page_to"])
        if pf and pt and pf > pt:
            rep.err(SHEET_C, c["row"], "起页 %d 大于止页 %d" % (pf, pt))
        c["page_from_n"], c["page_to_n"] = pf, pt

        vs = as_int(c["vserial"], 1)
        ms = as_int(c["mserial"], 1)
        if c["vserial"] and vs is None:
            rep.err(SHEET_C, c["row"], "异读序号「%s」不是整数" % c["vserial"])
        if c["mserial"] and ms is None:
            rep.err(SHEET_C, c["row"], "义项序号「%s」不是整数" % c["mserial"])
        c["vs_n"], c["ms_n"] = vs or 1, ms or 1

        if tgt == "条目":
            if c["vserial"] or c["point"] or c["mserial"]:
                rep.err(SHEET_C, c["row"], "挂在「条目」时，异读序号 / 方言点 / 义项序号 留空")
        elif tgt == "读音":
            if c["mserial"]:
                rep.err(SHEET_C, c["row"], "挂在「读音」时，义项序号 留空")
            if not c["point"]:
                rep.err(SHEET_C, c["row"], "挂在「读音」时必须填方言点")
            elif c["point"] not in regions:
                rep.err(SHEET_C, c["row"], "方言点「%s」不在库里" % c["point"])
            elif (t, homo, c["point"], c["vs_n"]) not in good_reading_keys:
                rep.err(SHEET_C, c["row"], "22-读音 里没有「%s」%s（异读序号 %d）这条读音"
                        % (t, c["point"], c["vs_n"]))
        elif tgt == "释义":
            if c["point"]:
                rep.err(SHEET_C, c["row"], "挂在「释义」时，方言点 留空")
            if not c["mserial"]:
                rep.err(SHEET_C, c["row"], "挂在「释义」时必须填义项序号")
            elif (t, homo, c["vs_n"], c["ms_n"]) not in meaning_keys:
                rep.err(SHEET_C, c["row"], "23-释义 里没有「%s」异读序号 %d、义项序号 %d 这条释义"
                        % (t, c["vs_n"], c["ms_n"]))


def check(b, cur, did, regions, effective):
    rep = b.rep
    doc_codes = check_documents(b, rep)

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
            rep.err(SHEET_E, e["row"], "用字性质「%s」不认识，只能填 本字 / 借用字" % e["origin"])
        if e["origin"] == "借用字" and e["borrow"] not in MAP_BORROW:
            rep.err(SHEET_E, e["row"], "借用字必须填借用方式（假借 / 形声 / 训读）")
        if e["ctype"] not in CTYPES:
            rep.err(SHEET_E, e["row"], "条目类型「%s」不认识，只能填 单字 / 多字" % e["ctype"])
        if e["ctype"] == "多字" and len(e["t"]) < 2:
            rep.err(SHEET_E, e["row"], "条目类型填了「多字」，但字头只有一个字")

    entry_ctype = {(e["t"], e["homo"]): e["ctype"] for e in b.entries}
    entry_keys = set((e["t"], e["homo"]) for e in b.entries)
    reading_keys = set()
    good_reading_keys = set()   # 声韵调都查得到、能落库的读音行
    good_reading = set()        # 有至少一条可用读音的条目
    for p in b.prons:
        if (p["t"], p["homo"]) not in entry_keys:
            rep.err(SHEET_P, p["row"], "字头「%s」（同形序号 %d）没在 21-条目 里出现" % (p["t"], p["homo"]))
        if p["point"] not in regions:
            cur.execute("""select region_name_s from dict_region
                            where dictionary_id = %s and region_kind = '方言点' order by 1""", (did,))
            known = "、".join(x[0] for x in cur.fetchall())
            rep.err(SHEET_P, p["row"], "方言点「%s」不在库里（现有：%s）" % (p["point"], known))
            continue
        if p["vtype"] not in MAP_VTYPE:
            rep.err(SHEET_P, p["row"], "异读类型「%s」不认识，只能填 无 / 文读 / 白读 / 旁读 / 惯读" % p["vtype"])
        ctype = entry_ctype.get((p["t"], p["homo"]))
        if ctype == "单字" and p.get("legacy"):
            # 旧版填报表：声母 / 韵母 / 调类分列
            if not p["final"]:
                rep.err(SHEET_P, p["row"], "韵母空着——每一条读音至少要有韵母与调类")
            if not p["tone"]:
                rep.err(SHEET_P, p["row"], "调类空着——拼音末尾的调号来自这里")
            if p["final"] and p["tone"]:
                if build_roman_ipa(effective, regions[p["point"]], p, rep):
                    good_reading.add((p["t"], p["homo"]))
                    good_reading_keys.add((p["t"], p["homo"], p["point"], p["serial"]))
        else:
            # v1.78 起统一填「完整拼音」，由生效音系最长匹配拆出声韵调
            if not p["roman_full"]:
                rep.err(SHEET_P, p["row"], "「完整拼音」空着，单字如 tshaon1，多字整词如 zon2 tshy3")
            else:
                syls = parse_roman(effective, regions[p["point"]], p["roman_full"],
                                   rep, p["row"], p["point"], soft=bool(p["ipa"]))
                if syls:
                    p["syllables"] = syls
                if syls or p["ipa"]:
                    good_reading.add((p["t"], p["homo"]))
                    good_reading_keys.add((p["t"], p["homo"], p["point"], p["serial"]))
        k = (p["t"], p["homo"], p["point"], p["serial"])
        if k in reading_keys:
            rep.err(SHEET_P, p["row"], "同一个字、同一个点、异读序号 %d 出现了两次" % p["serial"])
        reading_keys.add(k)

    has_reading = good_reading
    meaning_keys = set()
    for m in b.meanings:
        if (m["t"], m["homo"]) not in entry_keys:
            rep.err(SHEET_M, m["row"], "字头「%s」（同形序号 %d）没在 21-条目 里出现" % (m["t"], m["homo"]))
        if not m["text"]:
            rep.err(SHEET_M, m["row"], "释义空着")
        if (m["t"], m["homo"]) not in has_reading:
            rep.err(SHEET_M, m["row"], "「%s」一条读音都没有，释义在页面上无处可挂" % m["t"])
        meaning_keys.add((m["t"], m["homo"], m["serial"], m["meaning_serial"]))

    sentence_keys = set()
    for s in b.sentences:
        mk = (s["t"], s["homo"], s["serial"], s["meaning_serial"])
        if mk not in meaning_keys:
            rep.err(SHEET_S, s["row"], "23-释义 里没有「%s」异读序号 %d、义项序号 %d 这条释义，例句挂不上去"
                    % (s["t"], s["serial"], s["meaning_serial"]))
        if not s["main"]:
            rep.err(SHEET_S, s["row"], "例句正文空着")
        if s["stype"] not in SENTENCE_TYPES:
            rep.err(SHEET_S, s["row"], "例句类型「%s」不认识，只能填 现代 / 文言" % s["stype"])
        sk = mk + (s["sentence_serial"],)
        if sk in sentence_keys:
            rep.err(SHEET_S, s["row"], "同一义项下例句序号 %d 重复" % s["sentence_serial"])
        sentence_keys.add(sk)

    for e in b.entries:
        if (e["t"], e["homo"]) not in has_reading:
            rep.warn(SHEET_E, e["row"], "「%s」没有读音，导入后页面只有字头" % e["t"])

    check_citations(b, rep, regions, entry_keys, good_reading_keys, meaning_keys, doc_codes)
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
    stat = dict(doc=0, cite=0, base=0, char=0, vr=0, pron=0, syl=0, mean=0, var=0, sent=0, rev=0)

    # 0) 24-文献：按 (dictionary_id, code) upsert
    doc_ids = {}
    for d in b.documents:
        cur.execute(
            """insert into dict_document
                 (dictionary_id, code, title, author, publisher, publish_year, edition, volume,
                  total_pages, series, holding_url, language, note,
                  license_type, license_holder, license_scope, license_expire, source_url, created_by)
               values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               on conflict (dictionary_id, code) do update set
                 title = excluded.title, author = excluded.author,
                 publisher = excluded.publisher, publish_year = excluded.publish_year,
                 edition = excluded.edition, volume = excluded.volume,
                 total_pages = excluded.total_pages, series = excluded.series,
                 holding_url = excluded.holding_url, language = excluded.language,
                 note = excluded.note, license_type = excluded.license_type,
                 license_holder = excluded.license_holder, license_scope = excluded.license_scope,
                 license_expire = excluded.license_expire, source_url = excluded.source_url
               returning id""",
            (did, d["code"], d["title"], d["author"] or None, d["publisher"] or None,
             as_int(d["publish_year"]), d["edition"] or None, d["volume"] or None,
             as_int(d["total_pages"]), d["series"] or None, d["holding_url"] or None,
             d["language"] or None, d["note"] or None,
             d["license_type"] or "未知", d["license_holder"] or None,
             d["license_scope"] or "仅参考",
             d["license_expire"] if isinstance(d["license_expire"], datetime.date) else None,
             d["source_url"] or None, uid),
        )
        doc_ids[d["code"]] = cur.fetchone()[0]
        stat["doc"] += 1

    entry_ids = {}     # (字头, 同形) -> character.id
    pron_ids = {}      # (字头, 同形, 方言点, 异读序号) -> pron.id
    meaning_ids = {}   # (字头, 同形, 异读序号, 义项序号) -> meaning.id
    sent_ids = set()   # 本表写入的例句 id，供推导来源类型

    for e in b.entries:
        is_multi = e["ctype"] == "多字"
        # 1) 底层字位（单字全平台一份，按 繁+简 认；多字没有底层字位）
        base_id = None
        if not is_multi:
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
                       values (%s, %s, '尚未查证', '', '已通过', %s) returning id""",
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
                     (dictionary_id, base_character_id,
                      char_key, char_key_s, homoform_order, character_type, section_name, section_order,
                      char_origin_type, borrow_method, created_by)
                   values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                   returning id""",
                (did, base_id, char_key, char_key_s, e["homo"], e["ctype"],
                 e["section"] or None, e["section_order"],
                 MAP_ORIGIN[e["origin"]], MAP_BORROW.get(e["borrow"]) or None, uid),
            )
            char_id = cur.fetchone()[0]
            stat["char"] += 1
        entry_ids[(e["t"], e["homo"])] = char_id

        # 3) 读音：异读 → 读音 → 逐音节（由完整拼音最长匹配拆出）
        for p in [x for x in b.prons if (x["t"], x["homo"]) == (e["t"], e["homo"])]:
            rid = regions[p["point"]]
            if not is_multi and p.get("legacy"):
                built = build_roman_ipa(effective, rid, p, b.rep)
                if not built:
                    continue
                roman, ipa = built[0], built[2]
                ini = ph_lookup(effective, rid, "声母", p["initial"]) if p["initial"] else None
                fin = ph_lookup(effective, rid, "韵母", p["final"])
                tone = ph_lookup(effective, rid, "调类", p["tone"])
                syls = [dict(ini_id=ini["phonology_id"] if ini else None,
                             fin_id=fin["phonology_id"], tone_id=tone["phonology_id"],
                             roman=roman, ipa=ipa)]
            else:
                syls = p.get("syllables") or []
                if syls:
                    roman = " ".join(s["roman"] for s in syls) if is_multi else syls[0]["roman"]
                    ipa = p["ipa"] or (" ".join(s["ipa"] for s in syls) if is_multi else syls[0]["ipa"])
                elif p["ipa"]:
                    # 拼音拆不出但手填了 IPA：保留手填读音，音节表留待校正后补
                    roman, ipa = p["roman_full"], p["ipa"]
                else:
                    continue
            vtype = MAP_VTYPE[p["vtype"]]
            note = p["note"] or ""

            # 异读是辞典层面的读法分类，不分方言点：同一个 (字, serial) 只有一条，
            # 各点的读音挂在它下面。先查再改/增：多字重导时 insert ... on conflict
            # 会先触发 trg_variant_reading_scope（BEFORE INSERT）而误判为新增第二个异读。
            cur.execute(
                """select id from dict_variant_reading
                    where character_id = %s and variant_reading_serial = %s""",
                (char_id, p["serial"]),
            )
            row = cur.fetchone()
            if row:
                vr_id = row[0]
                cur.execute(
                    """update dict_variant_reading
                          set variant_reading_type = %s, note_t = %s, note_s = %s
                        where id = %s""",
                    (vtype, note, note, vr_id),
                )
            else:
                cur.execute(
                    """insert into dict_variant_reading
                         (dictionary_id, character_id, variant_reading_serial, variant_reading_type,
                          note_t, note_s, source_type, created_by)
                       values (%s,%s,%s,%s,%s,%s,'本站首发',%s)
                       returning id""",
                    (did, char_id, p["serial"], vtype, note, note, uid),
                )
                vr_id = cur.fetchone()[0]
            stat["vr"] += 1

            cur.execute(
                """insert into dict_pron
                     (dictionary_id, variant_reading_id, region_id, pron_serial,
                      roman_complete, ipa, note_t, note_s, note_t_status, note_s_status,
                      source_type, created_by)
                   values (%s,%s,%s,1,%s,%s,%s,%s,%s,%s,'本站首发',%s)
                   on conflict (variant_reading_id, region_id, pron_serial)
                   do update set roman_complete = excluded.roman_complete,
                                 ipa            = excluded.ipa,
                                 note_t         = excluded.note_t,
                                 note_s         = excluded.note_s,
                                 note_t_status  = excluded.note_t_status,
                                 note_s_status  = excluded.note_s_status
                   returning id""",
                (did, vr_id, rid, roman, ipa, note, note,
                 '已改' if note else '自动', '已改' if note else '自动', uid),
            )
            pron_id = cur.fetchone()[0]
            pron_ids[(e["t"], e["homo"], p["point"], p["serial"])] = pron_id
            stat["pron"] += 1

            for seq, s in enumerate(syls, start=1):
                cur.execute(
                    """insert into dict_pron_syllable
                         (dictionary_id, pron_id, seq, char_id, surface_t, surface_s,
                          initial_id, final_id, tone_id, roman, ipa)
                       values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                       on conflict (pron_id, seq) do update set
                         initial_id = excluded.initial_id, final_id = excluded.final_id,
                         tone_id = excluded.tone_id, roman = excluded.roman,
                         ipa = excluded.ipa""",
                    (did, pron_id, seq, None if is_multi else char_id,
                     e["t"][seq - 1] if seq - 1 < len(e["t"]) else "",
                     e["s"][seq - 1] if seq - 1 < len(e["s"]) else "",
                     s["ini_id"], s["fin_id"], s["tone_id"], s["roman"], s["ipa"]),
                )
                stat["syl"] += 1

        # 4) 释义：同字同异读序号挂一份（异读已不分方言点，一个序号一条）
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
                          meaning_main_t, meaning_main_s, meaning_main_t_status, meaning_main_s_status,
                          source_type, source_note, created_by)
                       values (%s,%s,%s,%s,%s,%s,'已改','已改','本站首发',%s,%s)
                       on conflict (variant_reading_id, meaning_serial) do update set
                         meaning_class = excluded.meaning_class,
                         meaning_main_t = excluded.meaning_main_t,
                         meaning_main_s = excluded.meaning_main_s,
                         meaning_main_t_status = '已改',
                         meaning_main_s_status = '已改',
                         source_note = excluded.source_note
                       returning id""",
                    (did, vr_id, m["meaning_serial"], m["mclass"] or None,
                     m["text"], _T2S.convert(m["text"]) if _T2S else m["text"],
                     m["note"] or None, uid),
                )
                mid = cur.fetchone()[0]
                meaning_ids[(e["t"], e["homo"], m["serial"], m["meaning_serial"])] = mid
                stat["mean"] += 1
                # 其他写法（挂释义，单字多字一视同仁）：有填就整组替换该义项下的写法
                variants = split_variants(m["variants"])
                if variants:
                    cur.execute("delete from dict_variant_character where meaning_id = %s", (mid,))
                    for vi, v in enumerate(variants, start=1):
                        cur.execute("select dict_char_key(%s)", (v,))
                        vt = cur.fetchone()[0]
                        vs_s = _T2S.convert(vt) if _T2S else vt
                        cur.execute(
                            """insert into dict_variant_character
                                 (dictionary_id, meaning_id, variant_character_serial,
                                  variant_character_t, variant_character_s, created_by)
                               values (%s,%s,%s,%s,%s,%s)""",
                            (did, mid, vi, vt, vs_s, uid),
                        )
                        stat["var"] += 1

        # 4b) 条目级「其他写法」：整条通用的写法铺到该条目所有释义，与本义项特有写法合并去重
        entry_variants = split_variants(e["variants"])
        if entry_variants:
            for mk, mid in meaning_ids.items():
                if mk[0] != e["t"] or mk[1] != e["homo"]:
                    continue
                cur.execute(
                    "select variant_character_t from dict_variant_character where meaning_id = %s order by variant_character_serial",
                    (mid,),
                )
                all_v = [x[0] for x in cur.fetchall()]
                for v in entry_variants:
                    if v not in all_v:
                        all_v.append(v)
                cur.execute("delete from dict_variant_character where meaning_id = %s", (mid,))
                for vi, v in enumerate(all_v, start=1):
                    cur.execute("select dict_char_key(%s)", (v,))
                    vt = cur.fetchone()[0]
                    vs_s = _T2S.convert(vt) if _T2S else vt
                    cur.execute(
                        """insert into dict_variant_character
                             (dictionary_id, meaning_id, variant_character_serial,
                              variant_character_t, variant_character_s, created_by)
                           values (%s,%s,%s,%s,%s,%s)""",
                        (did, mid, vi, vt, vs_s, uid),
                    )
                    stat["var"] += 1

        # 5) 首版修订（只在没有版本时写）
        cur.execute("select count(*) from dict_revision where character_id = %s", (char_id,))
        if cur.fetchone()[0] == 0:
            cur.execute(
                """select vr.id, vr.variant_reading_serial, vr.variant_reading_type, p.roman_complete,
                          p.ipa, r.region_name_s
                     from dict_variant_reading vr
                     join dict_pron p on p.variant_reading_id = vr.id
                     join dict_region r on r.id = p.region_id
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
                   values (%s,%s,1,'已通过',%s,'繁',%s,%s)""",
                (did, char_id, "条目导入：首次录入（import_entries.py）", Json(snapshot), uid),
            )
            stat["rev"] += 1

    # 4d) 26-例句：挂释义，按 (meaning_id, sentence_serial) upsert
    for s in b.sentences:
        mid = meaning_ids.get((s["t"], s["homo"], s["serial"], s["meaning_serial"]))
        if not mid:
            continue
        t = _T2S.convert(s["main"]) if _T2S else s["main"]
        e = _T2S.convert(s["explanation"]) if (_T2S and s["explanation"]) else s["explanation"]
        cur.execute(
            """insert into dict_sentence
                 (dictionary_id, meaning_id, sentence_serial, sentence_type,
                  sentence_main_t, sentence_main_s, sentence_main_t_status, sentence_main_s_status,
                  explanation_t, explanation_s, source_type, created_by)
               values (%s,%s,%s,%s,%s,%s,'已改','已改',%s,%s,'本站首发',%s)
               on conflict (meaning_id, sentence_serial) do update set
                 sentence_type = excluded.sentence_type,
                 sentence_main_t = excluded.sentence_main_t,
                 sentence_main_s = excluded.sentence_main_s,
                 sentence_main_t_status = '已改',
                 sentence_main_s_status = '已改',
                 explanation_t = excluded.explanation_t,
                 explanation_s = excluded.explanation_s
               returning id""",
            (did, mid, s["sentence_serial"], s["stype"],
             s["main"], t, s["explanation"], e, uid),
        )
        sent_ids.add(cur.fetchone()[0])
        stat["sent"] += 1

    # 6) 25-引用：按目标整组替换（表里出现的对象才动）
    grouped = {}
    for c in b.citations:
        if c["target"] == "条目":
            tid = entry_ids.get((c["t"], c["homo"]))
        elif c["target"] == "读音":
            tid = pron_ids.get((c["t"], c["homo"], c["point"], c["vs_n"]))
        else:
            tid = meaning_ids.get((c["t"], c["homo"], c["vs_n"], c["ms_n"]))
        if not tid:
            continue
        grouped.setdefault((c["target"], tid), []).append(c)

    for (ttype, tid), rows in grouped.items():
        cur.execute(
            "delete from dict_citation where dictionary_id = %s and target_type = %s and target_id = %s",
            (did, ttype, tid),
        )
        for i, c in enumerate(rows):
            cur.execute(
                """insert into dict_citation
                     (dictionary_id, document_id, target_type, target_id, page_from, page_to,
                      quote_type, excerpt, note, sort_order, created_by)
                   values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (did, doc_ids[c["doc"]], ttype, tid, c["page_from_n"], c["page_to_n"],
                 c["quote"], c["excerpt"] or None, c["note"] or None, i, uid),
            )
            stat["cite"] += 1

    # 7) 来源类型按凭据推导：有引用＝文献；读音有语料＝田野；都没有＝本站首发
    for pron_id in set(pron_ids.values()):
        cur.execute(
            """select (select count(*) from dict_citation where target_type='读音' and target_id=%s),
                      (select count(*) from dict_pron_corpus where pron_id=%s)""",
            (pron_id, pron_id),
        )
        nc, np = cur.fetchone()
        cur.execute("update dict_pron set source_type=%s where id=%s",
                    ("文献" if nc else ("田野" if np else "本站首发"), pron_id))
    for mid in set(meaning_ids.values()):
        cur.execute("select count(*) from dict_citation where target_type='释义' and target_id=%s", (mid,))
        cur.execute("update dict_meaning set source_type=%s where id=%s",
                    ("文献" if cur.fetchone()[0] else "本站首发", mid))
    for sid in sent_ids:
        cur.execute("select count(*) from dict_citation where target_type='释义' and target_id="
                    "(select meaning_id from dict_sentence where id=%s)", (sid,))
        cur.execute("update dict_sentence set source_type=%s where id=%s",
                    ("文献" if cur.fetchone()[0] else "本站首发", sid))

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
    print("  21 条目 %d · 22 读音 %d · 23 释义 %d · 24 文献 %d · 25 引用 %d · 26 例句 %d%s"
          % (len(b.entries), len(b.prons), len(b.meanings), len(b.documents), len(b.citations),
             len(b.sentences),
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
    print("  文献     写入 %(doc)d" % stat)
    print("  引用     写入 %(cite)d" % stat)
    print("  底层字位 新增 %(base)d" % stat)
    print("  条目     新增 %(char)d" % stat)
    print("  异读     写入 %(vr)d" % stat)
    print("  读音     写入 %(pron)d" % stat)
    print("  音节     写入 %(syl)d" % stat)
    print("  释义     写入 %(mean)d" % stat)
    print("  其他写法 写入 %(var)d" % stat)
    print("  例句     写入 %(sent)d" % stat)
    print("  首版修订 新增 %(rev)d" % stat)
    return 0


if __name__ == "__main__":
    sys.exit(main())
