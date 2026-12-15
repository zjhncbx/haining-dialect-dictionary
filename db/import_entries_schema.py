# -*- coding: utf-8 -*-
"""把「按库结构的条目填报表」灌进数据库。

    python db/import_entries_schema.py 填报表.xlsx            # 体检，不写库
    python db/import_entries_schema.py 填报表.xlsx --apply    # 真写库

表和 sheet 一一对应，sheet 名就是表名：
    dict_base_character → dict_character → dict_variant_reading → dict_pron
    → dict_pron_syllable → dict_meaning → dict_sentence

表头占 1–3 行（字段名 / 中文注释 / 约束提示），第 4 行起是数据。只读前两行的字段名取列，
其余两行是给人看的。空单元格 = 不填，不写库（走库里的默认值）。

两条 id 规矩：

1. **各表自己的 id 列只是表内的行号**（引用别的行用：base_character_id 指向 base 表的 id、
   variant_reading_id 指向异读表的 id……）。它不进库，库里的主键由序列重新发；
   换一批 id 重导也能对上，因为幂等靠的是自然键（下面第 2 条）。
2. **参考列的 id 必须就是当前库里的 id**：rhyme_book_id、mc_*_id、region_id、
   音节的 initial_id / final_id / tone_id / sandhi_tone_id。这些是所有辞典/所有点共用的
   基础表，不要按名称猜；填之前看填报表里的参考页（01–05）。

幂等（重导只更新不新建）的自然键：
    字位  uq_base_identity（char_t + char_s + mc_text + rhyme_book_id + from_char_t）
    条目  uq_character_key（dictionary_id + char_key + homoform_order）
    异读  (character_id, variant_reading_serial)
    读音  (variant_reading_id, region_id, pron_serial)
    音节  (pron_id, seq)
    释义  (variant_reading_id, meaning_serial)
    例句  (meaning_id, sentence_serial)

只由库算的列不写：id、created_at、updated_at、created_by、roman_no_tone（生成列）、
unicode_codepoint（触发器从 char_t 算）。
"""
import argparse
import os
import re
import sys

import psycopg2

DSN = os.environ.get(
    "DICT_DSN", "host=127.0.0.1 port=5432 user=dict password=dict_dev_only dbname=dict"
)

FIRST_DATA_ROW = 4

# 每张表允许写入的列（顺序即 INSERT 列序；不含生成列/主键/审计列）
COLS = {
    "dict_base_character": [
        "char_t", "char_s", "list_section", "list_order", "mc_status",
        "rhyme_book_id", "rhyme_scheme", "mc_initial_id", "mc_final_id", "mc_tone_id",
        "she", "kaihe", "deng", "chongniu", "from_char_t", "from_base_id",
        "searched_scope", "mc_text", "variant_t", "variant_s", "ancient_t", "ancient_s",
        "putonghua_pron", "putonghua_meaning", "status", "note",
    ],
    "dict_character": [
        "dictionary_id", "base_character_id", "character_type", "section_name",
        "section_order", "homoform_order",
        "replace_character_t", "replace_character_s", "char_key", "char_key_s",
        "char_origin_type", "borrow_method", "borrow_note", "status", "doubt_note",
    ],
    "dict_variant_reading": [
        "dictionary_id", "character_id", "variant_reading_serial", "variant_reading_type",
        "example_pron", "note_t", "note_s", "note_t_status", "note_s_status",
        "reference", "source_type", "source_note",
    ],
    "dict_pron": [
        "dictionary_id", "variant_reading_id", "region_id", "pron_serial",
        "roman_complete", "ipa", "note_t", "note_s", "note_t_status", "note_s_status",
        "source_type", "source_note",
    ],
    "dict_pron_syllable": [
        "dictionary_id", "pron_id", "seq", "char_id", "surface_t", "surface_s",
        "initial_id", "final_id", "tone_id", "sandhi_tone_id", "sandhi_value",
        "ipa", "roman", "note",
    ],
    "dict_meaning": [
        "dictionary_id", "variant_reading_id", "meaning_serial", "meaning_class",
        "meaning_main_t", "meaning_main_s", "meaning_main_t_status",
        "meaning_main_s_status", "source_type", "source_note",
    ],
    "dict_sentence": [
        "dictionary_id", "meaning_id", "sentence_serial", "sentence_type",
        "sentence_main_t", "sentence_main_s", "sentence_main_t_status",
        "sentence_main_s_status", "explanation_t", "explanation_s",
        "source_type", "source_note",
    ],
}

SHEETS = list(COLS)

# 文本数组列：单元格里多个值用「、」分隔
ARRAY_COLS = {
    ("dict_base_character", "variant_t"), ("dict_base_character", "variant_s"),
    ("dict_base_character", "ancient_t"), ("dict_base_character", "ancient_s"),
}

# 以整数读的列（xlsx 里可能是 1.0 这种 float）
INT_COLS = {c for cols in COLS.values() for c in cols if c.endswith("_id")} | {
    "list_order", "deng", "section_order", "homoform_order",
    "variant_reading_serial", "pron_serial", "seq", "meaning_serial", "sentence_serial",
}

# 库里 CHECK 拦得住、但先在这里报，省得撞库后不知道哪一行
ENUMS = {
    ("dict_base_character", "list_section"): {"一级", "二级", "三级", "补充"},
    ("dict_base_character", "mc_status"): {"有音", "取古字之音", "查证确无", "尚未查证"},
    ("dict_base_character", "rhyme_scheme"): {"广韵", "平水韵"},
    ("dict_base_character", "kaihe"): {"开口", "合口"},
    ("dict_base_character", "chongniu"): {"A", "B"},
    ("dict_base_character", "status"): {"待审", "已通过", "已驳回"},
    ("dict_character", "character_type"): {"单字", "多字"},
    ("dict_character", "char_origin_type"): {"本字", "借用字"},
    ("dict_character", "borrow_method"): {"假借", "形声", "训读"},
    ("dict_character", "status"): {"正常", "存疑", "待考证", "保护"},
    ("dict_variant_reading", "variant_reading_type"): {"无", "文读", "白读", "旁读", "惯读"},
    ("dict_variant_reading", "note_t_status"): {"自动", "已核", "已改"},
    ("dict_variant_reading", "note_s_status"): {"自动", "已核", "已改"},
    ("dict_variant_reading", "source_type"): {"文献", "田野", "本站首发", "待考"},
    ("dict_pron", "note_t_status"): {"自动", "已核", "已改"},
    ("dict_pron", "note_s_status"): {"自动", "已核", "已改"},
    ("dict_pron", "source_type"): {"文献", "田野", "本站首发", "待考"},
    ("dict_meaning", "meaning_main_t_status"): {"自动", "已核", "已改"},
    ("dict_meaning", "meaning_main_s_status"): {"自动", "已核", "已改"},
    ("dict_meaning", "source_type"): {"文献", "田野", "本站首发", "待考"},
    ("dict_sentence", "sentence_type"): {"现代", "文言"},
    ("dict_sentence", "sentence_main_t_status"): {"自动", "已核", "已改"},
    ("dict_sentence", "sentence_main_s_status"): {"自动", "已核", "已改"},
    ("dict_sentence", "source_type"): {"文献", "田野", "本站首发", "待考"},
}

# 空单元格时写库前补上的默认值（与 schema 的 DEFAULT 一致；NOT NULL 列不能传 NULL）
DEFAULTS = {
    ("dict_base_character", "char_s"): "",
    ("dict_base_character", "mc_status"): "尚未查证",
    ("dict_base_character", "mc_text"): "",
    ("dict_base_character", "variant_t"): [], ("dict_base_character", "variant_s"): [],
    ("dict_base_character", "ancient_t"): [], ("dict_base_character", "ancient_s"): [],
    ("dict_base_character", "status"): "待审",
    ("dict_character", "character_type"): "单字",
    ("dict_character", "homoform_order"): 1,
    ("dict_character", "char_key_s"): "",
    ("dict_character", "char_origin_type"): "本字",
    ("dict_character", "status"): "正常",
    ("dict_variant_reading", "variant_reading_type"): "无",
    ("dict_variant_reading", "note_t"): "", ("dict_variant_reading", "note_s"): "",
    ("dict_variant_reading", "note_t_status"): "自动",
    ("dict_variant_reading", "note_s_status"): "自动",
    ("dict_variant_reading", "source_type"): "待考",
    ("dict_pron", "note_t"): "", ("dict_pron", "note_s"): "",
    ("dict_pron", "note_t_status"): "自动", ("dict_pron", "note_s_status"): "自动",
    ("dict_pron", "source_type"): "待考",
    ("dict_pron_syllable", "surface_t"): "", ("dict_pron_syllable", "surface_s"): "",
    ("dict_meaning", "meaning_main_s"): "",
    ("dict_meaning", "meaning_main_t_status"): "自动",
    ("dict_meaning", "meaning_main_s_status"): "自动",
    ("dict_meaning", "source_type"): "待考",
    ("dict_sentence", "sentence_type"): "现代",
    ("dict_sentence", "sentence_main_s"): "",
    ("dict_sentence", "sentence_main_t_status"): "自动",
    ("dict_sentence", "sentence_main_s_status"): "自动",
    ("dict_sentence", "explanation_t"): "", ("dict_sentence", "explanation_s"): "",
    ("dict_sentence", "source_type"): "待考",
}

# 非空且无默认值的必填列
REQUIRED = {
    "dict_base_character": ["char_t"],
    "dict_character": ["dictionary_id", "char_key"],
    "dict_variant_reading": ["dictionary_id", "character_id", "variant_reading_serial"],
    "dict_pron": ["dictionary_id", "variant_reading_id", "region_id", "pron_serial",
                  "roman_complete"],
    "dict_pron_syllable": ["dictionary_id", "pron_id", "seq"],
    "dict_meaning": ["dictionary_id", "variant_reading_id", "meaning_serial",
                     "meaning_main_t"],
    "dict_sentence": ["dictionary_id", "meaning_id", "sentence_serial", "sentence_main_t"],
}

# 表内行号列 → 它引用的表
REF_LOCAL = {
    "dict_character": {"base_character_id": "dict_base_character"},
    "dict_variant_reading": {"character_id": "dict_character"},
    "dict_pron": {"variant_reading_id": "dict_variant_reading"},
    "dict_pron_syllable": {"pron_id": "dict_pron", "char_id": "dict_character"},
    "dict_meaning": {"variant_reading_id": "dict_variant_reading"},
    "dict_sentence": {"meaning_id": "dict_meaning"},
    "dict_base_character": {"from_base_id": "dict_base_character"},
}


def norm_int(v):
    if v is None:
        return None
    if isinstance(v, bool):
        return v
    if isinstance(v, int):
        return v
    if isinstance(v, float):
        return int(v) if v.is_integer() else v
    s = str(v).strip()
    if s == "":
        return None
    if re.fullmatch(r"-?\d+", s):
        return int(s)
    return s


def split_list(v):
    if v is None:
        return []
    if isinstance(v, (list, tuple)):
        return [str(x).strip() for x in v if str(x).strip()]
    s = str(v).strip()
    if not s:
        return []
    return [p.strip() for p in re.split(r"[、,，]", s) if p.strip()]


def read_book(path):
    from openpyxl import load_workbook

    wb = load_workbook(path, read_only=True, data_only=True)
    missing = [s for s in SHEETS if s not in wb.sheetnames]
    if missing:
        raise SystemExit("填报表缺 sheet: %s" % ", ".join(missing))
    data = {}
    for name in SHEETS:
        ws = wb[name]
        header = [c.value for c in ws[1]]
        hcol = {str(h).strip(): i for i, h in enumerate(header) if h not in (None, "")}
        rows = []
        for r_idx, r in enumerate(ws.iter_rows(min_row=FIRST_DATA_ROW, values_only=True),
                                   start=FIRST_DATA_ROW):
            d = {}
            empty = True
            for col, i in hcol.items():
                v = r[i] if i < len(r) else None
                if isinstance(v, str):
                    v = v.strip()
                    if v == "":
                        v = None
                if v is not None:
                    empty = False
                d[col] = v
            if empty:
                continue
            row = {"_row": r_idx}
            for col in COLS[name]:
                v = d.get(col)
                if col in INT_COLS:
                    v = norm_int(v)
                if (name, col) in ARRAY_COLS:
                    v = split_list(v)
                if v is None and (name, col) in DEFAULTS:
                    v = list(DEFAULTS[(name, col)]) if isinstance(DEFAULTS[(name, col)], list) else DEFAULTS[(name, col)]
                row[col] = v
            row["_id"] = d.get("id")
            rows.append(row)
        data[name] = rows
    return data


class Checker:
    """把能提前看出来的问题逐条报出来，不去撞库。"""

    def __init__(self, cur):
        self.cur = cur
        self.issues = []      # 阻断
        self.warns = []
        self.maps = {}        # 表 → {表内 id: 自然键说明}
        self._load_ref()

    def _q(self, sql, args=()):
        self.cur.execute(sql, args)
        return self.cur.fetchall()

    def _load_ref(self):
        self.dicts = {r[0] for r in self._q("select id from dict_dictionary")}
        self.regions = {r[0]: (r[1], r[2]) for r in
                        self._q("select id, region_name_s, region_kind from dict_region")}
        self.books = {r[0]: r[1] for r in self._q("select id, code from dict_rhyme_book")}
        self.mc = {r[0]: (r[1], r[2]) for r in
                   self._q("select id, type, code from dict_mc_phonology")}
        self.ph = {r[0]: (r[1], r[2], r[3], r[4], bool(r[5])) for r in self._q(
            "select id, dictionary_id, type, code, region_id, is_absent from dict_phonology")}
        self.ph_override = {}
        for pid, did, typ, code, rid, absent in self._q(
                "select id, dictionary_id, type, code, region_id, is_absent "
                "from dict_phonology where region_id is not null"):
            self.ph_override[(did, rid, typ, code)] = (pid, bool(absent))

    def issue(self, sheet, row, msg):
        self.issues.append("%s 第 %s 行%s: %s" % (
            sheet, row.get("_row"), self.tag(row), msg))

    def tag(self, row):
        for k in ("char_key", "char_t", "variant_reading_serial", "seq"):
            if row.get(k) not in (None, ""):
                return "(%s)" % row.get(k)
        return ""

    def check(self, data):
        # 1) 表内 id 唯一
        for name in SHEETS:
            seen = {}
            for row in data[name]:
                hid = row.get("_id")
                if hid in (None, ""):
                    continue
                key = str(norm_int(hid))
                if key in seen:
                    self.issue(name, row, "表内 id %r 重复（第 %s 行与第 %s 行）" % (
                        hid, seen[key], row["_row"]))
                seen[key] = row["_row"]
            self.maps[name] = seen

        # 2) 必填 / 枚举
        for name in SHEETS:
            for row in data[name]:
                for col in REQUIRED[name]:
                    if row.get(col) in (None, "", []):
                        self.issue(name, row, "必填列 %s 空着" % col)
                for (tb, col), allowed in ENUMS.items():
                    if tb != name:
                        continue
                    v = row.get(col)
                    if v not in (None, "") and v not in allowed:
                        self.issue(name, row, "%s=%r 不在值域 %s" % (
                            col, v, "、".join(sorted(allowed))))

        # 2b) char_key / char_key_s 必须是 dict_char_key 归一形
        #     （库里 ck_character_char_key_form 也会拦；这里先报并给出应填写法）
        for row in data["dict_character"]:
            for col in ("char_key", "char_key_s"):
                v = row.get(col)
                if v in (None, ""):
                    continue
                want = self._q("select dict_char_key(%s)", (v,))[0][0]
                if want != v:
                    self.issue("dict_character", row,
                               "%s=%r 不是归一形，应为 %r" % (col, v, want))

        # 3) 表内引用（行号）
        for name, refs in REF_LOCAL.items():
            for row in data[name]:
                for col, tgt in refs.items():
                    hid = row.get(col)
                    if hid in (None, ""):
                        continue
                    k = str(norm_int(hid))
                    if k not in self.maps[tgt]:
                        self.issue(name, row, "%s=%r 在 %s 表里找不到这一行" % (col, hid, tgt))

        # 4) 字典 / 地域 / 韵书 / 中古音 / 方言音系
        for name in SHEETS:
            for row in data[name]:
                did = row.get("dictionary_id")
                if did not in (None, "") and norm_int(did) not in self.dicts:
                    self.issue(name, row, "dictionary_id=%r 不存在" % did)
        for row in data["dict_base_character"]:
            rb = row.get("rhyme_book_id")
            if rb not in (None, "") and norm_int(rb) not in self.books:
                self.issue("dict_base_character", row, "rhyme_book_id=%r 不在韵书表" % rb)
            for col, need in (("mc_initial_id", "声母"), ("mc_final_id", "韵母"),
                              ("mc_tone_id", "调类")):
                v = row.get(col)
                if v in (None, ""):
                    continue
                t = self.mc.get(norm_int(v))
                if not t:
                    self.issue("dict_base_character", row, "%s=%r 不在中古音系表" % (col, v))
                elif t[0] != need:
                    self.issue("dict_base_character", row,
                               "%s=%r 是中古音系里的「%s」，这里要「%s」" % (col, v, t[0], need))
            if row.get("mc_status") == "查证确无" and row.get("searched_scope") in (None, ""):
                self.issue("dict_base_character", row,
                           "mc_status=查证确无，但 searched_scope（查证范围）空着")
            if row.get("mc_status") == "取古字之音" and row.get("from_char_t") in (None, ""):
                self.warns.append("dict_base_character 第 %s 行: 取古字之音 但 from_char_t 空着"
                                  % row["_row"])

        pron_region = {}
        for row in data["dict_pron"]:
            rid = row.get("region_id")
            if rid in (None, ""):
                continue
            r = self.regions.get(norm_int(rid))
            if not r:
                self.issue("dict_pron", row, "region_id=%r 不在地域表" % rid)
            elif r[1] != "方言点":
                self.issue("dict_pron", row, "region_id=%r 是 %s（%s），读音只能挂方言点" % (
                    rid, r[1], r[0]))
            if row.get("_id") not in (None, ""):
                pron_region[str(norm_int(row["_id"]))] = norm_int(rid)

        for row in data["dict_pron_syllable"]:
            rid = pron_region.get(str(norm_int(row.get("pron_id"))))
            did = norm_int(row.get("dictionary_id"))
            for col, need in (("initial_id", "声母"), ("final_id", "韵母"),
                              ("tone_id", "调类"), ("sandhi_tone_id", "调类")):
                v = row.get(col)
                if v in (None, ""):
                    continue
                p = self.ph.get(norm_int(v))
                if not p:
                    self.issue("dict_pron_syllable", row, "%s=%r 不在方言音系表" % (col, v))
                    continue
                p_did, p_type, p_code, p_region, p_absent = p
                if p_type != need:
                    self.issue("dict_pron_syllable", row,
                               "%s=%r 是「%s」，这里要「%s」" % (col, v, p_type, need))
                if p_did != did:
                    self.issue("dict_pron_syllable", row,
                               "%s=%r 属辞典 %s，与读音的辞典 %s 不一致" % (col, v, p_did, did))
                if p_absent:
                    self.issue("dict_pron_syllable", row, "%s=%r 是缺席标记，不能引用" % (col, v))
                if p_region is not None and p_region != rid:
                    self.issue("dict_pron_syllable", row,
                               "%s=%r 属方言点 %s，不能用于 %s 的读音" % (col, v, p_region, rid))
                if p_region is None and rid is not None:
                    ov = self.ph_override.get((did, rid, p_type, p_code))
                    if ov:
                        if ov[1]:
                            self.issue("dict_pron_syllable", row,
                                       "方言点 %s 没有 %s「%s」，不能引用" % (rid, p_type, p_code))
                        elif ov[0] != norm_int(v):
                            self.issue("dict_pron_syllable", row,
                                       "方言点 %s 的 %s「%s」已改写为 id=%s，应引用改写后的那行" % (
                                           rid, p_type, p_code, ov[0]))

        # 5) 片内自然键重复（库里唯一约束会拦）
        def uniq(name, keyfn, label):
            seen = {}
            for row in data[name]:
                try:
                    k = keyfn(row)
                except KeyError:
                    continue
                if any(x in (None, "") for x in k):
                    continue
                if k in seen:
                    self.issue(name, row, "%s 重复：%r（第 %s 行也用了）" % (label, k, seen[k]))
                seen[k] = row["_row"]

        uniq("dict_base_character", lambda r: (
            r["char_t"], r["char_s"], r["mc_text"] or "",
            str(r["rhyme_book_id"] or ""), r["from_char_t"] or ""), "字位身份")
        uniq("dict_character", lambda r: (
            norm_int(r["dictionary_id"]), r["char_key"], norm_int(r["homoform_order"])),
            "辞典内归一键+同形序号")
        uniq("dict_variant_reading", lambda r: (
            norm_int(r["character_id"]), norm_int(r["variant_reading_serial"])), "条目内异读序号")
        uniq("dict_pron", lambda r: (
            norm_int(r["variant_reading_id"]), norm_int(r["region_id"]),
            norm_int(r["pron_serial"])), "异读+方言点+同音序号")
        uniq("dict_pron_syllable", lambda r: (
            norm_int(r["pron_id"]), norm_int(r["seq"])), "读音内音节序号")
        uniq("dict_meaning", lambda r: (
            norm_int(r["variant_reading_id"]), norm_int(r["meaning_serial"])), "异读内义项序号")
        uniq("dict_sentence", lambda r: (
            norm_int(r["meaning_id"]), norm_int(r["sentence_serial"])), "义项内例句序号")

        # 6) 多字条目的异读只能是「无」，且一条目一组
        char_type = {str(norm_int(r["_id"])): r["character_type"]
                     for r in data["dict_character"] if r.get("_id") not in (None, "")}
        vr_per_char = {}
        for row in data["dict_variant_reading"]:
            cid = str(norm_int(row.get("character_id")))
            vr_per_char[cid] = vr_per_char.get(cid, 0) + 1
            if char_type.get(cid) == "多字" and row.get("variant_reading_type") != "无":
                self.issue("dict_variant_reading", row,
                           "多字条目的异读只能是「无」，现在填的是「%s」" % row.get(
                               "variant_reading_type"))
        for cid, n in vr_per_char.items():
            if char_type.get(cid) == "多字" and n > 1:
                self.issue("dict_variant_reading", {},
                           "多字条目（行 id=%s）只能有一组异读，现在有 %s 组" % (cid, n))
        return self


def upsert(cur, table, row, values, key_sql, key_args):
    cur.execute("select id from %s where %s" % (table, key_sql), key_args)
    hit = cur.fetchone()
    cols = [c for c in COLS[table]]
    if hit:
        sets = ", ".join("%s = %%s" % c for c in cols)
        cur.execute("update %s set %s where id = %%s" % (table, sets),
                    [values[c] for c in cols] + [hit[0]])
        return hit[0], "upd"
    cur.execute("insert into %s (%s) values (%s) returning id" % (
        table, ", ".join(cols), ", ".join(["%s"] * len(cols))),
        [values[c] for c in cols])
    return cur.fetchone()[0], "ins"


def apply_all(conn, data):
    cur = conn.cursor()
    stats = {t: {"ins": 0, "upd": 0} for t in SHEETS}
    idmap = {}   # 表 → {表内 id: 库 id}

    def vals(name, row, **override):
        v = {c: row.get(c) for c in COLS[name]}
        v.update(override)
        return v

    # ---- 字位（先不写 from_base_id） ----
    idmap["dict_base_character"] = {}
    for row in data["dict_base_character"]:
        v = vals("dict_base_character", row, from_base_id=None)
        if row.get("from_base_id") not in (None, ""):
            v["from_base_id"] = None
        # 两遍：先按不含 from_base_id 的身份找，再补
        key_args = (v["char_t"], v["char_s"], v["mc_text"], str(v["rhyme_book_id"] or ""),
                    v["from_char_t"] or "")
        # 若之前导过、带 from_base_id 的行，身份键里 from_char_t 已经区分，不受影响
        key_sql = ("char_t=%s and char_s=%s and coalesce(mc_text,'')=%s and "
                   "coalesce(rhyme_book_id::text,'')=%s and coalesce(from_char_t,'')=%s")
        nid, act = upsert(cur, "dict_base_character", row, v, key_sql, key_args)
        stats["dict_base_character"][act] += 1
        if row.get("_id") not in (None, ""):
            idmap["dict_base_character"][str(norm_int(row["_id"]))] = nid

    # ---- 条目 ----
    idmap["dict_character"] = {}
    for row in data["dict_character"]:
        bid = row.get("base_character_id")
        nb = None if bid in (None, "") else idmap["dict_base_character"][str(norm_int(bid))]
        v = vals("dict_character", row, base_character_id=nb)
        key_sql = "dictionary_id=%s and char_key=%s and homoform_order=%s"
        nid, act = upsert(cur, "dict_character", row, v, key_sql,
                          (norm_int(row["dictionary_id"]), row["char_key"],
                           norm_int(row["homoform_order"])))
        stats["dict_character"][act] += 1
        if row.get("_id") not in (None, ""):
            idmap["dict_character"][str(norm_int(row["_id"]))] = nid

    # ---- 异读 ----
    idmap["dict_variant_reading"] = {}
    for row in data["dict_variant_reading"]:
        nc = idmap["dict_character"][str(norm_int(row["character_id"]))]
        v = vals("dict_variant_reading", row, character_id=nc)
        key_sql = "character_id=%s and variant_reading_serial=%s"
        nid, act = upsert(cur, "dict_variant_reading", row, v, key_sql,
                          (nc, norm_int(row["variant_reading_serial"])))
        stats["dict_variant_reading"][act] += 1
        if row.get("_id") not in (None, ""):
            idmap["dict_variant_reading"][str(norm_int(row["_id"]))] = nid

    # ---- 读音 ----
    idmap["dict_pron"] = {}
    for row in data["dict_pron"]:
        nv = idmap["dict_variant_reading"][str(norm_int(row["variant_reading_id"]))]
        v = vals("dict_pron", row, variant_reading_id=nv)
        key_sql = "variant_reading_id=%s and region_id=%s and pron_serial=%s"
        nid, act = upsert(cur, "dict_pron", row, v, key_sql,
                          (nv, norm_int(row["region_id"]), norm_int(row["pron_serial"])))
        stats["dict_pron"][act] += 1
        if row.get("_id") not in (None, ""):
            idmap["dict_pron"][str(norm_int(row["_id"]))] = nid

    # ---- 音节 ----
    idmap["dict_pron_syllable"] = {}
    for row in data["dict_pron_syllable"]:
        np = idmap["dict_pron"][str(norm_int(row["pron_id"]))]
        ch = row.get("char_id")
        nch = None if ch in (None, "") else idmap["dict_character"][str(norm_int(ch))]
        v = vals("dict_pron_syllable", row, pron_id=np, char_id=nch)
        key_sql = "pron_id=%s and seq=%s"
        nid, act = upsert(cur, "dict_pron_syllable", row, v, key_sql,
                          (np, norm_int(row["seq"])))
        stats["dict_pron_syllable"][act] += 1
        if row.get("_id") not in (None, ""):
            idmap["dict_pron_syllable"][str(norm_int(row["_id"]))] = nid

    # ---- 释义 ----
    idmap["dict_meaning"] = {}
    for row in data["dict_meaning"]:
        nv = idmap["dict_variant_reading"][str(norm_int(row["variant_reading_id"]))]
        v = vals("dict_meaning", row, variant_reading_id=nv)
        key_sql = "variant_reading_id=%s and meaning_serial=%s"
        nid, act = upsert(cur, "dict_meaning", row, v, key_sql,
                          (nv, norm_int(row["meaning_serial"])))
        stats["dict_meaning"][act] += 1
        if row.get("_id") not in (None, ""):
            idmap["dict_meaning"][str(norm_int(row["_id"]))] = nid

    # ---- 例句 ----
    idmap["dict_sentence"] = {}
    for row in data["dict_sentence"]:
        nm = idmap["dict_meaning"][str(norm_int(row["meaning_id"]))]
        v = vals("dict_sentence", row, meaning_id=nm)
        key_sql = "meaning_id=%s and sentence_serial=%s"
        nid, act = upsert(cur, "dict_sentence", row, v, key_sql,
                          (nm, norm_int(row["sentence_serial"])))
        stats["dict_sentence"][act] += 1
        if row.get("_id") not in (None, ""):
            idmap["dict_sentence"][str(norm_int(row["_id"]))] = nid

    # ---- 补字位的 from_base_id（第二遍） ----
    for row in data["dict_base_character"]:
        fb = row.get("from_base_id")
        if fb in (None, ""):
            continue
        nid = idmap["dict_base_character"][str(norm_int(row["_id"]))]
        nfb = idmap["dict_base_character"][str(norm_int(fb))]
        cur.execute("update dict_base_character set from_base_id=%s where id=%s", (nfb, nid))

    return stats, idmap


def main():
    ap = argparse.ArgumentParser(description="按库结构条目填报表导入")
    ap.add_argument("xlsx")
    ap.add_argument("--apply", action="store_true", help="真写库（默认只体检）")
    args = ap.parse_args()

    data = read_book(args.xlsx)
    total = sum(len(v) for v in data.values())
    print("读入 %s：%d 张表 %d 行（%s）" % (
        args.xlsx, len(SHEETS), total,
        " / ".join("%s %d" % (s, len(data[s])) for s in SHEETS)))

    conn = psycopg2.connect(DSN)
    conn.autocommit = False
    try:
        cur = conn.cursor()
        chk = Checker(cur).check(data)
        for w in chk.warns:
            print("  注意:", w)
        if chk.issues:
            print("\n发现 %d 个阻断问题：" % len(chk.issues))
            for s in chk.issues:
                print("  -", s)
            print("\n未写库。")
            return 1

        # 体检通过后，对"库里已有"的行做统计（不写）
        print("\n体检通过：0 阻断问题，%d 条注意。" % len(chk.warns))
        if not args.apply:
            print("（未 --apply，仅体检）")
            return 0

        stats, idmap = apply_all(conn, data)
        conn.commit()
        print("\n已写入（同一事务提交）：")
        for s in SHEETS:
            print("  %-24s 新增 %3d  更新 %3d" % (s, stats[s]["ins"], stats[s]["upd"]))
        conn.close()
        return 0
    except Exception as e:
        conn.rollback()
        conn.close()
        print("\n写库失败，已回滚：%s: %s" % (type(e).__name__, e))
        return 2


if __name__ == "__main__":
    sys.exit(main())
