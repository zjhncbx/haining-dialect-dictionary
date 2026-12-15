# -*- coding: utf-8 -*-
"""从 db/schema.sql 的真实表结构生成填报表。

    python tools/make_template_from_schema.py [输出路径.xlsx]

结构上只认一个来源：schema.sql。字段名、类型、枚举、必填、外键、中文说明
全部从 CREATE TABLE 与 COMMENT ON COLUMN 里解析，脚本里不写死任何术语。
这样 schema 改了，重跑本脚本即可，不再出现「导入器一套词、定稿另一套词」。

每张核心内容表一个 sheet：
  第 1 行 = 真实字段名（英文，与库完全一致）
  第 2 行 = schema 里该列的 COMMENT 原文（官方中文说明）
  第 3 行 = 约束提示（必填 / 枚举 / 外键 / 默认值），方便填的人判断
  第 4 行起 = 空行待填；有枚举的列挂下拉，值就是库里的真实枚举值

不填的列由 schema 自己说明（触发器算码位、应用层算归一键等），不在此另编。
"""
import re
import sys

from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

HERE = "E:/Documents/潮人语/方言辞典协作平台"
SCHEMA = HERE + "/db/schema.sql"
OUT = HERE + "/docs/templates/潮人语辞典-条目填报表-按库结构.xlsx"
_args = [a for a in sys.argv[1:] if not a.startswith("--")]
if _args:
    OUT = _args[0]
WITH_EXAMPLE = "--example" in sys.argv   # 库里有验证数据时，把真实链路填成示例行
DSN = "host=127.0.0.1 port=5432 user=dict password=dict_dev_only dbname=dict"

# 编纂者会直接填的内容表；系统表（租户/用户/修订/审计/导出等）不进填报表
TABLES = [
    "dict_base_character",
    "dict_character",
    "dict_variant_reading",
    "dict_pron",
    "dict_pron_syllable",
    "dict_meaning",
    "dict_sentence",
]

# 基础数据表：不填，但字段出现在上面七张表的外键里，需要给一份可查的对照
REF_TABLES = [
    "dict_rhyme_book",
    "dict_mc_group",
    "dict_mc_phonology",
    "dict_phonology",
    "dict_region",
]

SRC = open(SCHEMA, encoding="utf-8").read()

HEAD_FILL = PatternFill("solid", fgColor="1E4E79")
HEAD_FONT = Font(color="FFFFFF", bold=True, size=10)
HELP_FONT = Font(size=9, color="5A6B7B")
CON_FONT = Font(size=9, color="334155")
THIN = Side(style="thin", color="C8D2DC")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
WRAP = Alignment(wrap_text=True, vertical="top")
EX_FILL = PatternFill("solid", fgColor="FFF7E0")


def parse_table(name):
    """解析 CREATE TABLE 块，返回 [(字段名, 定义文本)]。定义含跨行的 CHECK/REFERENCES。"""
    m = re.search(r"CREATE TABLE (?:IF NOT EXISTS )?" + name + r"\s*\((.*?)\n\);", SRC, re.S)
    if not m:
        raise RuntimeError("schema 里找不到表 " + name)
    fields, cur = [], None
    for line in m.group(1).split("\n"):
        t = line.strip()
        if not t or t.startswith("--"):
            continue
        fm = re.match(r"^([a-z_][a-z0-9_]*)\s+(.+)$", t)
        if fm and not re.match(r"^(CONSTRAINT|UNIQUE|PRIMARY|CHECK|foreign)\b", t):
            if cur:
                fields.append(cur)
            cur = (fm.group(1), fm.group(2))
        elif cur:
            cur = (cur[0], cur[1] + " " + t)
    if cur:
        fields.append(cur)
    return fields


def col_comment(table, col):
    m = re.search(r"COMMENT ON COLUMN " + table + r"\." + col + r" IS '(.*?)';", SRC, re.S)
    return m.group(1).strip() if m else ""


def table_comment(table):
    m = re.search(r"COMMENT ON TABLE " + table + r" IS '(.*?)';", SRC, re.S)
    return m.group(1).strip() if m else ""


def enum_values(defn):
    """取 CHECK (col IN ('a','b',...)) 里的真实枚举值。"""
    m = re.search(r"IN \(((?:'[^']*'\s*,\s*)*'[^']*')\)", defn)
    if not m:
        return []
    return re.findall(r"'([^']*)'", m.group(1))


def constraint_hint(defn):
    parts = []
    if "GENERATED ALWAYS AS" in defn:
        return "系统自动算，不填（生成列）"
    if "NOT NULL" in defn:
        parts.append("必填")
    if re.search(r"\btext\[\]", defn):
        parts.append("多个值用「、」分隔；成对数组必须同序、数量相同")
    vals = enum_values(defn)
    if vals:
        parts.append("枚举: " + " / ".join(vals))
    fk = re.search(r"REFERENCES (\w+)\((\w+)\)", defn)
    if fk:
        parts.append("外键 → " + fk.group(1) + "." + fk.group(2))
    dm = re.search(r"DEFAULT ([^,]+?)(?:\s+CHECK|\s+REFERENCES|$)", defn)
    if dm:
        parts.append("默认 " + dm.group(1).strip())
    if "PRIMARY KEY" in defn:
        parts.insert(0, "主键")
    return "；".join(parts)


def example_rows(cols):
    """从运行库取一条真实链路当示例；库没开或没数据就返回 {}。"""
    try:
        import psycopg2
        cn = psycopg2.connect(DSN)
    except Exception as e:
        print("  （跳过示例行：连不上库 %s）" % e)
        return {}
    out = {}
    try:
        cu = cn.cursor()
        for name in TABLES:
            sel = ", ".join(cols[name])
            extra = ""
            if name == "dict_character":
                extra = " where standard_character_t = '喂' order by id limit 1"
            elif name == "dict_base_character":
                extra = " order by id desc limit 1"
            elif name == "dict_variant_reading":
                extra = " order by id limit 3"
            elif name == "dict_pron":
                extra = " order by id limit 3"
            elif name == "dict_pron_syllable":
                extra = " order by id limit 3"
            elif name == "dict_meaning":
                extra = " order by id limit 5"
            elif name == "dict_sentence":
                extra = " order by id limit 3"
            cu.execute("select %s from %s%s" % (sel, name, extra))
            rows = cu.fetchall()
            out[name] = [dict(zip(cols[name], r)) for r in rows]
        cn.close()
    except Exception as e:
        print("  （示例行取到一半失败：%s）" % e)
    return out


def rhyme_books():
    """韵书清单：优先读库（含后期补进的书），库没开就退回 seed 里的 4 本。"""
    try:
        import psycopg2
        cn = psycopg2.connect(DSN)
        cu = cn.cursor()
        cu.execute("select id, code, name_t, name_s, coalesce(era,''), coalesce(note,'') "
                   "from dict_rhyme_book where is_active order by sort_order, id")
        rows = cu.fetchall()
        cn.close()
        if rows:
            return rows, "库"
    except Exception:
        pass
    text = open(HERE + "/db/seed/40-mc-phonology.sql", encoding="utf-8").read()
    block = re.search(r"INSERT INTO dict_rhyme_book[^;]*;", text, re.S).group(0)
    rows = []
    for m in re.finditer(r"\(\s*'([^']*)'\s*,\s*'([^']*)'\s*,\s*'([^']*)'\s*,"
                         r"\s*'([^']*)'\s*,\s*(\d+)\s*,\s*'([^']*)'\s*\)", block):
        rows.append(("", m.group(1), m.group(2), m.group(3), m.group(4), m.group(6)))
    return rows, "seed（库没开，请以库里 id 为准）"


def fetch_sql(sql):
    """按给定 SQL 取数据。库没开返回空，不让生成器失败。"""
    try:
        import psycopg2
        cn = psycopg2.connect(DSN)
        cu = cn.cursor()
        cu.execute(sql)
        cols = [d[0] for d in cu.description]
        rows = cu.fetchall()
        cn.close()
        return cols, rows
    except Exception as e:
        print("  （取不到数据：%s）" % e)
        return [], []


def main():
    wb = Workbook()
    wb.remove(wb.active)

    cols = dict((n, [c for c, _d in parse_table(n)]) for n in TABLES)
    ex = example_rows(cols) if WITH_EXAMPLE else {}

    # 说明页：横向表里的注释格子窄，长句读不全，这里给一份竖排全量清单
    ws0 = wb.create_sheet("00-字段说明")
    ws0.sheet_properties.tabColor = "5A6B7B"
    heads = ["表", "字段", "中文注释（schema 原文）", "约束"]
    for i, h in enumerate(heads, start=1):
        c = ws0.cell(1, i, h)
        c.fill, c.font, c.border = HEAD_FILL, HEAD_FONT, BORDER
        c.alignment = Alignment(horizontal="center", vertical="center")
    for w, i in zip((24, 26, 96, 34), range(1, 5)):
        ws0.column_dimensions[get_column_letter(i)].width = w
    r = 2
    for name in TABLES + REF_TABLES:
        for col, defn in parse_table(name):
            vals = [name, col, col_comment(name, col), constraint_hint(defn)]
            for i, v in enumerate(vals, start=1):
                c = ws0.cell(r, i, v)
                c.font = HELP_FONT if i == 3 else CON_FONT
                c.alignment, c.border = WRAP, BORDER
            r += 1
    ws0.freeze_panes = "A2"

    # 参考页：rhyme_book_id 是外键，填表的人得能查到「哪本韵书是哪个 id」
    books, src_note = rhyme_books()
    ws1 = wb.create_sheet("01-参考-韵书")
    ws1.sheet_properties.tabColor = "9AA7B4"
    tip = ("填 dict_base_character.rhyme_book_id 时，到本页查第一列的 id（共 %d 本，来源：%s）。"
           "id 是自增列，库重导后可能变——跨库对照、写文档一律认 code 不认 id。"
           "韵书是基础数据，不在这份表里新增；要加一本，改 db/seed/40-mc-phonology.sql 后重导"
           % (len(books), src_note))
    ws1.merge_cells("A1:F1")
    c = ws1.cell(1, 1, tip)
    c.font, c.alignment = HELP_FONT, WRAP
    ws1.row_dimensions[1].height = 34
    heads1 = ["id（填这里）", "code", "名称（繁）", "名称（简）", "朝代", "备注"]
    for i, h in enumerate(heads1, start=1):
        c = ws1.cell(2, i, h)
        c.fill, c.font, c.border = HEAD_FILL, HEAD_FONT, BORDER
        c.alignment = Alignment(horizontal="center", vertical="center")
    for w, i in zip((14, 24, 18, 18, 10, 60), range(1, 7)):
        ws1.column_dimensions[get_column_letter(i)].width = w
    for r, row in enumerate(books, start=3):
        for i, v in enumerate(row, start=1):
            c = ws1.cell(r, i, v)
            c.font, c.alignment, c.border = CON_FONT, WRAP, BORDER
    ws1.freeze_panes = "A3"

    ref_specs = [
        ("02-参考-中古音系",
         "select * from dict_mc_phonology "
         "order by case type when '声母' then 1 when '韵母' then 2 else 3 end, sort_order, id",
         "填 dict_base_character 的 mc_initial_id / mc_final_id / mc_tone_id 时，到这里查 id。"
         "全平台共用一套、不分辞典；type 说明它是声母、韵母还是调类，parent_code 指向 dict_mc_group 的組 / 攝"),
        ("03-参考-方言音系",
         "select coalesce(r.region_name_s, '（基准集·各点并集）') as 方言点, e.region_id, e.type, e.code, "
         "e.name_t, e.name_s, e.ipa, e.tone_value, e.is_overridden, e.phonology_id, e.is_active "
         "from v_phonology_effective e left join dict_region r on r.id = e.region_id "
         "order by e.region_id nulls last, "
         "case e.type when '声母' then 1 when '韵母' then 2 else 3 end, e.sort_order, e.code",
         "本页按方言点展开（视图 v_phonology_effective），一行＝某点实际生效的一项，"
         "最右的 phonology_id 就是音节表 initial_id / final_id / tone_id 要填的 id。"
         "「（基准集·各点并集）」那一段不对应任何一个点，别拿它当某点的音系；"
         "某点缺某项时本页没有那行，缺的是什么看 05 页"),
        ("04-参考-地域",
         "select * from dict_region order by depth, id",
         "填各表的 region_id 时查 id。读音、音系只能挂 region_kind=point 的方言点；"
         "county 与 group 不挂读音。异读 dict_variant_reading 是辞典层面的读法分类，不挂方言点，"
         "没有 region_id 这一列"),
        ("05-参考-缺项",
         "select coalesce(r.region_name_s, a.region_name_t) as 方言点, a.region_id, a.type, a.code, "
         "a.name_s, a.ipa, a.tone_value, a.note "
         "from v_phonology_absent a left join dict_region r on r.id = a.region_id "
         "order by a.region_id, "
         "case a.type when '声母' then 1 when '韵母' then 2 else 3 end, a.sort_order",
         "各方言点「本点没有、基准集里却有」的音系项（视图 v_phonology_absent）。"
         "在 03 页查不到某个音，先看这里：在这里就是这一点确实没有这个音，"
         "不是漏录，也不是让你去别点借一个 id"),
    ]
    for title, sql, tip in ref_specs:
        cols, rows = fetch_sql(sql)
        ws = wb.create_sheet(title)
        ws.sheet_properties.tabColor = "9AA7B4"
        span = max(1, len(cols))
        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=span)
        c = ws.cell(1, 1, tip if rows else "（库没开，这台机器取不到数据；开库后重跑）")
        c.font, c.alignment = HELP_FONT, WRAP
        ws.row_dimensions[1].height = 60
        for i, h in enumerate(cols, start=1):
            c = ws.cell(2, i, h)
            c.fill, c.font, c.border = HEAD_FILL, HEAD_FONT, BORDER
            c.alignment = Alignment(horizontal="center", vertical="center")
            ws.column_dimensions[get_column_letter(i)].width = min(max(12, len(str(h)) + 6), 30)
        for ri, row in enumerate(rows, start=3):
            for i, v in enumerate(row, start=1):
                if isinstance(v, list):
                    v = "、".join(str(x) for x in v)
                elif hasattr(v, "isoformat"):
                    v = v.isoformat(sep=" ", timespec="seconds")
                c = ws.cell(ri, i, v)
                c.font, c.alignment, c.border = CON_FONT, WRAP, BORDER
        ws.freeze_panes = "A3"

    for name in TABLES:
        fields = parse_table(name)
        ws = wb.create_sheet(name)
        ws.sheet_properties.tabColor = "1E4E79"

        for i, (col, defn) in enumerate(fields, start=1):
            c = ws.cell(1, i, col)
            c.fill, c.font, c.border = HEAD_FILL, HEAD_FONT, BORDER
            c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

            help_cell = ws.cell(2, i, col_comment(name, col))
            help_cell.font, help_cell.alignment, help_cell.border = HELP_FONT, WRAP, BORDER

            con = ws.cell(3, i, constraint_hint(defn))
            con.font, con.alignment, con.border = CON_FONT, WRAP, BORDER

            width = min(max(20, len(col) + 6), 40)
            ws.column_dimensions[get_column_letter(i)].width = width

            vals = enum_values(defn)
            if vals:
                dv = DataValidation(
                    type="list", formula1='"' + ",".join(vals) + '"',
                    allow_blank=True, showDropDown=False,
                )
                ws.add_data_validation(dv)
                letter = get_column_letter(i)
                dv.add(letter + "4:" + letter + "2000")

        ws.row_dimensions[1].height = 26
        ws.row_dimensions[2].height = 210
        ws.row_dimensions[3].height = 42
        ws.freeze_panes = "A4"

        rows = ex.get(name) or []
        for ri, row in enumerate(rows, start=4):
            for i, (col, _d) in enumerate(fields, start=1):
                v = row.get(col)
                if isinstance(v, list):
                    v = "、".join(str(x) for x in v)
                elif hasattr(v, "isoformat"):
                    v = v.isoformat(sep=" ", timespec="seconds")
                c = ws.cell(ri, i, v)
                c.font = Font(size=9, color="334155")
                c.fill = EX_FILL
                c.alignment, c.border = WRAP, BORDER
        if rows:
            ws.cell(4, 1).comment = Comment(
                "示例行：取自库中验证条目「喂」的真实数据，只为看清格式，正式填报请整行删除", "模板")
            ws.row_dimensions[4].height = 60

    wb.save(OUT)
    print("已生成 %s" % OUT)
    for name in TABLES:
        print("  %-24s %d 字段" % (name, len(parse_table(name))))


if __name__ == "__main__":
    main()
