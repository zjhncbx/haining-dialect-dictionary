# -*- coding: utf-8 -*-
"""生成《潮人语辞典 · 基础数据填报模板》工作簿。"""
import math
import os
import sys

try:
    import openpyxl
except ImportError:
    import subprocess, sys
    subprocess.check_call([sys.executable, "-m", "pip", "install", "--quiet", "openpyxl>=3.1.0"])
    import openpyxl

from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from mc_initials import MC_INITIALS_41
from mc_rhymes import MC_RHYMES_206


def xl_color(css_hex: str) -> str:
    value = css_hex.removeprefix("#").upper()
    if len(value) != 6:
        raise ValueError(f"Expected #RRGGBB, got: {css_hex}")
    return "FF" + value


XL_PRIMARY = xl_color("#4472C4")
XL_PRIMARY_DARK = xl_color("#2F5597")
XL_LIGHT = xl_color("#D9E2F3")
XL_BORDER = xl_color("#BFBFBF")
XL_TEXT = xl_color("#1A1A1A")
XL_GRAY = xl_color("#6B6B6B")
XL_RED_BG = xl_color("#FFC7CE")
XL_RED_FG = xl_color("#9C0006")
XL_WHITE = xl_color("#FFFFFF")

THIN = Side(style="thin", color=XL_BORDER)
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
FONT_NAME = "微软雅黑"

# 06 / 07 的下拉候选（九組、十六攝），写成字面量而不是引用 10 表的区域：
# 数据验证引用别的 sheet 会被 Excel 改写成 x14 扩展、WPS 读不到；引用本表公式列
# 又要赌「打开时会不会重算」。字面量不碰这两件事，任何软件都有东西可选。
# 改 10 表的组名/摄名时，这两个字符串要一起改（顺序无所谓，不能有英文逗号）。
MC_GROUPS_LITERAL = '"帮组,非组,端组,知组,精组,庄组,章组,见组,影组"'
MC_RHYMES_LITERAL = ('"通摄,江摄,止摄,遇摄,蟹摄,臻摄,山摄,效摄,果摄,假摄,'
                     '宕摄,梗摄,流摄,深摄,曾摄,咸摄"')

OUT = r"E:/Documents/潮人语/方言辞典协作平台/docs/templates/潮人语辞典-基础数据填报模板.xlsx"


def style_header(ws, row, ncols, height=26):
    for c in range(1, ncols + 1):
        cell = ws.cell(row=row, column=c)
        cell.font = Font(name=FONT_NAME, size=10.5, bold=True, color=XL_WHITE)
        cell.fill = PatternFill("solid", fgColor=XL_PRIMARY)
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = BORDER
    ws.row_dimensions[row].height = height


def style_body(ws, first_row, last_row, ncols, input_cols, wrap_cols=(), center_cols=()):
    for r in range(first_row, last_row + 1):
        for c in range(1, ncols + 1):
            cell = ws.cell(row=r, column=c)
            cell.font = Font(name=FONT_NAME, size=10.5, color=XL_TEXT)
            cell.border = BORDER
            wrap = c in wrap_cols
            if c in center_cols:
                horiz = "center"
            elif c in input_cols and c not in wrap_cols:
                horiz = "left"
            else:
                horiz = "left"
            cell.alignment = Alignment(horizontal=horiz, vertical="center", wrap_text=wrap)
            if c in input_cols:
                cell.fill = PatternFill("solid", fgColor=XL_LIGHT)


def set_widths(ws, widths):
    for idx, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = w


def add_comments(ws, row, notes):
    for col, text in notes.items():
        cm = Comment(text, "潮人语")
        cm.width, cm.height = 320, 120
        ws.cell(row=row, column=col).comment = cm


wb = Workbook()

# ============================================================
# 00 填写须知
# ============================================================
ws = wb.active
ws.title = "00-填写须知"
ws.sheet_properties.tabColor = xl_color("#A6A6A6")
set_widths(ws, [26, 32, 22, 34, 16, 12])
ws.sheet_view.showGridLines = False

ws.merge_cells("A1:F1")
c = ws["A1"]
c.value = "潮人语辞典 · 基础数据填报模板"
c.font = Font(name=FONT_NAME, size=18, bold=True, color=XL_PRIMARY_DARK)
c.alignment = Alignment(horizontal="left", vertical="center")
ws.row_dimensions[1].height = 38

ws.merge_cells("A2:F2")
c = ws["A2"]
c.value = "三份底表：方言点清单 · 现代音系（声母 / 韵母 / 调类）· 中古音音系。填完发回即可，不用管 SQL。"
c.font = Font(name=FONT_NAME, size=10.5, color=XL_GRAY)
c.alignment = Alignment(horizontal="left", vertical="center")
ws.row_dimensions[2].height = 22

# --- 一、分工 ---
ws["A4"] = "一、十张工作表分别写进哪里"
ws["A4"].font = Font(name=FONT_NAME, size=12, bold=True, color=XL_PRIMARY_DARK)
ws.row_dimensions[4].height = 24

ws.cell(row=5, column=1, value="工作表")
ws.cell(row=5, column=2, value="内容")
ws.cell(row=5, column=3, value="写进数据库")
ws.cell(row=5, column=5, value="用途")
ws.merge_cells("C5:D5")
ws.merge_cells("E5:F5")
for cidx in range(1, 7):
    cell = ws.cell(row=5, column=cidx)
    cell.font = Font(name=FONT_NAME, size=10.5, bold=True, color=XL_WHITE)
    cell.fill = PatternFill("solid", fgColor=XL_PRIMARY)
    cell.alignment = Alignment(horizontal="center", vertical="center")
    cell.border = BORDER
ws.row_dimensions[5].height = 24

rows_def = [
    ("01-方言点清单", "海宁的方言点划分：哪些村/街道算一个点，点上头归哪一级", "dict_region", "所有读音、发音人、示范音频都只能挂在方言点上"),
    ("02-声母", "全书声母表：拼音字母 + IPA", "dict_phonology（type=initial，基准行）", "录读音时的下拉来源，也是拼音的第一段"),
    ("03-韵母", "全书韵母表：拼音字母 + IPA", "dict_phonology（type=final，基准行）", "拼音的第二段"),
    ("04-调类", "调号、调名、调值", "dict_phonology（type=tone，基准行）", "拼音的第三段；调值另行进声调表"),
    ("05-方言点差异", "某个点跟基准不一样的地方：音值不同，或者这个点根本没有这一项", "dict_phonology（差异行）", "只记改写与缺席；改写填本点 IPA（或调值），留空＝完全继承"),
    ("06-中古音-声母", "《廣韻》四十一声类：名称 + 所属组（已全部填好）", "dict_mc_phonology", "单字条目按「清母」「幫母」检索靠它"),
    ("07-中古音-韵母", "《廣韻》二〇六韵：名称 + 所属摄（已全部填好）", "dict_mc_phonology", "按「唐韵」「平声」检索靠它"),
    ("08-中古音-调类", "平、上、去、入四声（已填好，只需核对）", "dict_mc_phonology", "与声母、韵母合起来定位一个中古音"),
    ("09-韵书清单", "条目引哪几本韵书/字书（已填四本，确认或增补）", "dict_rhyme_book", "决定中古音条目里能选哪些书名"),
    ("10-中古音分组", "声母九組、韵十六攝的繁简名（已填好，核对即可）", "dict_mc_group", "06/07 两表的「组」「摄」从这张表里选，名字只在这里维护一次"),
]
r = 6
for name, content, table, use in rows_def:
    ws.cell(row=r, column=1, value=name)
    ws.cell(row=r, column=2, value=content)
    ws.cell(row=r, column=3, value=table)
    ws.merge_cells(start_row=r, start_column=3, end_row=r, end_column=4)
    ws.cell(row=r, column=3, value=table)
    ws.cell(row=r, column=5, value=use)
    ws.merge_cells(start_row=r, start_column=5, end_row=r, end_column=6)
    ws.cell(row=r, column=5, value=use)
    for cidx in range(1, 7):
        cell = ws.cell(row=r, column=cidx)
        cell.font = Font(name=FONT_NAME, size=10, color=XL_TEXT)
        cell.border = BORDER
        cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
    ws.row_dimensions[r].height = 56
    r += 1

# --- 二、顺序 ---
r += 1
ws.cell(row=r, column=1, value="二、填写的先后顺序")
ws.cell(row=r, column=1).font = Font(name=FONT_NAME, size=12, bold=True, color=XL_PRIMARY_DARK)
ws.row_dimensions[r].height = 24
r += 1

order_rows = [
    ("第 1 步", "填 01 方言点清单。这是地基——现代音系要按点分套，发音人、语料、示范音频也都要挂到点上。"),
    ("第 2 步", "填 02/03/04 声母、韵母、调类。这一套是全书基准，取各点的并集：别的点有、主点没有的音也要收进来。"),
    ("第 3 步", "填 05 方言点差异。拿基准表逐项对本点：一样的留空（完全继承），音值不同的填「改写」+ 本点值，没有的标「缺席」。"),
    ("第 4 步", "核对 06/07/08 中古音表。三张表都已预填（四十一声类、206 韵、四声），连同 10 表的分组，一道跟底本对一遍，不一样就改——这一步是「核对」，不是「填」。"),
]
for tag, text in order_rows:
    ws.cell(row=r, column=1, value=tag)
    ws.cell(row=r, column=1).font = Font(name=FONT_NAME, size=10.5, bold=True, color=XL_PRIMARY_DARK)
    ws.cell(row=r, column=1).alignment = Alignment(horizontal="left", vertical="center")
    ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=6)
    cell = ws.cell(row=r, column=2, value=text)
    cell.font = Font(name=FONT_NAME, size=10.5, color=XL_TEXT)
    cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
    for cidx in range(1, 7):
        ws.cell(row=r, column=cidx).border = BORDER
    ws.row_dimensions[r].height = 34
    r += 1

# --- 三、规矩 ---
r += 1
ws.cell(row=r, column=1, value="三、填表规矩（这几条最容易出错）")
ws.cell(row=r, column=1).font = Font(name=FONT_NAME, size=12, bold=True, color=XL_PRIMARY_DARK)
ws.row_dimensions[r].height = 24
r += 1

rules = [
    "① 浅蓝底色的格子是要你填的，白底的是说明或已填好的，别改。中古音与韵书的编号（P07、M102、T1）已经给好，改名字可以，改编号不行——库里所有引用都认编号。",
    "② 不知道就留空，不要写「无」「?」「待定」。留空在库里是「还没查」，写了字就变成「查过、结论是没有」，两件事完全不同。",
    "③ 方言点名称繁体、简体各填一遍。类型三选一：方言点（读音、发音人、音频只能挂这一级）、县级（用字释义的变体层）、归类（只作分组）。层数不限——吴语→太湖片→海宁→硖石就是 4 层。",
    "④ 「上级」填上一级的简体名，要和 01 表 C 列一字不差，否则挂不上。顶层（如「吴语」）留空。「层级」自己数着填：方言点＝1，往上一级＝2、3、4…（硖石 1 → 海宁 2 → 太湖片 3 → 吴语 4）。这列只是帮你看清树的形状，不校验、不入库，填错不报错。",
    "⑤ 现代音系不设「名称」：声母、韵母只填两样——拼音字母与 IPA（如 ts / tsʰ、aon / ɑ̃），这两样就足以认出是哪一项。调类填三样：调号（1、2、3…）、调名（陰平 / 阳平）、调值（44、24…）。调值只出现在调类上。",
    "⑥ 差异表只写两种「处理」：改写（拼音字母/调号不变，IPA 或调值不同）、缺席（这个点没有这一项）。跟基准完全一样的，这一行不用填——留空就是完全继承。本点音值只有一列「本点 IPA/调值」：声母、韵母填 IPA，调类填调值，拼音字母与调号跟基准一致、不重写。缺席行除了方言点、类别、音系项、处理，其余一律留空。",
    "⑦ 想给某个点加一项基准里没有的音——不行。先把它补进 02/03/04 基准表，再让别的点逐项标「缺席」。这是库里触发器的硬规则，绕不过去。",
    "⑧ 中古音三张表已按学术通例预填，编号（P07、M102、T1）是库里引用的锚点，改名称可以，删行、调顺序、改编号都不行。这一版不采集中古拼音——中古音靠反切与原文串著录就够了，不必先拼出一套转写方案；哪天要用，再整列补，别一半甲方案一半乙方案。",
    "⑨ 组、摄不要手打，从下拉里选。「幫組」和「帮组」在库里是两个组，按组统计立刻散成两半，页面上还看不出来——所以名字只在 10 表里写一次，06/07 只选不写。",
    "⑩ 行不够就往下插，插在最后一行之后，别插在中间（会打断数据验证的下拉）。插完把第一列编号接着往下编即可。",
]
for text in rules:
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=6)
    cell = ws.cell(row=r, column=1, value=text)
    cell.font = Font(name=FONT_NAME, size=10, color=XL_TEXT)
    cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
    for cidx in range(1, 7):
        ws.cell(row=r, column=cidx).border = BORDER
    ws.row_dimensions[r].height = max(20, math.ceil(len(text) / 52) * 17 + 6)
    r += 1

# --- 四、编码规则 ---
r += 1
ws.cell(row=r, column=1, value="四、编号（code）怎么编")
ws.cell(row=r, column=1).font = Font(name=FONT_NAME, size=12, bold=True, color=XL_PRIMARY_DARK)
ws.row_dimensions[r].height = 24
r += 1

code_hdr = ["表", "编号样式", "规则"]
spans = [(1, 1), (2, 3), (4, 6)]
for (c1, c2), text in zip(spans, code_hdr):
    if c1 != c2:
        ws.merge_cells(start_row=r, start_column=c1, end_row=r, end_column=c2)
    cell = ws.cell(row=r, column=c1, value=text)
    cell.font = Font(name=FONT_NAME, size=10.5, bold=True, color=XL_WHITE)
    cell.fill = PatternFill("solid", fgColor=XL_PRIMARY)
    cell.alignment = Alignment(horizontal="center", vertical="center")
for cidx in range(1, 7):
    ws.cell(row=r, column=cidx).border = BORDER
ws.row_dimensions[r].height = 22
r += 1

code_rows = [
    ("现代音系", "ts / aon / 1", "声母、韵母的编号就是它的拼音字母本身（如 tsh、ioq），调类的编号是调号（1、2…）。短、稳定、能一眼看出是什么。定了别改——各点靠它对齐，一改就对不上了。表里的「序号」就是显示顺序，所以不再单设「排序」列。中古音与韵书表同理：行序即顺序，想调顺序就在表里挪行。"),
    ("中古音声母", "P01 … P40", "按底本顺序连续编。底本只有三十六字母就填到 P36 止，剩余空行删掉即可。"),
    ("中古音韵母", "M001 … M206", "按底本 206 韵顺序编，已预填好，照行填韵目名就行。"),
    ("中古音调类", "T1 … T4", "平上去入，已填好，核对即可。"),
    ("方言点", "不需要编号", "靠「名称 + 上级」定位，所以名称别重、别写错字。"),
]
for a, b, ctext in code_rows:
    ws.cell(row=r, column=1, value=a)
    ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=3)
    ws.cell(row=r, column=2, value=b)
    ws.merge_cells(start_row=r, start_column=4, end_row=r, end_column=6)
    ws.cell(row=r, column=4, value=ctext)
    for cidx in range(1, 7):
        cell = ws.cell(row=r, column=cidx)
        cell.font = Font(name=FONT_NAME, size=10, color=XL_TEXT)
        cell.border = BORDER
        cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
    ws.row_dimensions[r].height = 40
    r += 1

# --- 五、回来之后 ---
r += 1
ws.cell(row=r, column=1, value="五、填完之后")
ws.cell(row=r, column=1).font = Font(name=FONT_NAME, size=12, bold=True, color=XL_PRIMARY_DARK)
ws.row_dimensions[r].height = 24
r += 1
for text in [
    "把 xlsx 发回来，我按 sheet 逐张写进 db/seed/ 下的种子 SQL，并在本地 PostgreSQL 里跑一遍：方言点树能不能挂上、音系基准与差异行有没有冲突、中古音编号有没有重复，都会在灌库时暴露出来。",
    "半成品也可以给。先有方言点和调类，就能开始录第一条读音；声母韵母补齐之前，中古音条目可以先只存原文串和反切，不影响著录。",
]:
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=6)
    cell = ws.cell(row=r, column=1, value=text)
    cell.font = Font(name=FONT_NAME, size=10, color=XL_TEXT)
    cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
    ws.row_dimensions[r].height = max(20, math.ceil(len(text) / 52) * 17 + 6)
    r += 1

ws.freeze_panes = "A3"

# ============================================================
# 01 方言点清单
# ============================================================
ws = wb.create_sheet("01-方言点清单")
ws.sheet_properties.tabColor = XL_PRIMARY
#   两件事分开：**层级**是这一级离最小单位有多远（方言点＝1，往上 2、3、4…），
#   **类型**是这一级能挂什么（只有「方言点」能挂读音）。原来合成一列「层级」，
#   于是「3 级以上只作归类」被读成「最多三层」——其实归类可以有任意多层。
#   层级是手填的，不做任何公式：填表人自己数一遍，比看公式结果直观。
head = ["序号", "名称（繁）", "名称（简）", "上级", "类型", "层级", "所属行政区", "经度", "纬度", "备注"]
widths = [6, 18, 18, 16, 11, 11, 18, 11, 11, 40]
set_widths(ws, widths)
for i, h in enumerate(head, start=1):
    ws.cell(row=1, column=i, value=h)
style_header(ws, 1, len(head))

ROWS_01 = 40
LAST_01 = 1 + ROWS_01
for r in range(2, 2 + ROWS_01):
    ws.cell(row=r, column=1, value=r - 1)
    ws.cell(row=r, column=1).alignment = Alignment(horizontal="center", vertical="center")
style_body(ws, 2, LAST_01, len(head), input_cols={2, 3, 4, 5, 6, 7, 8, 9, 10},
           wrap_cols={10}, center_cols={1, 5, 6})
for r in range(2, 2 + ROWS_01):
    ws.cell(row=r, column=8).number_format = "0.000000"
    ws.cell(row=r, column=9).number_format = "0.000000"
    ws.cell(row=r, column=1).number_format = "0"
    ws.cell(row=r, column=6).number_format = "0"

add_comments(ws, 1, {
    2: "繁体名，如「硤石」。库里两条名称都存，显示时优先繁体。",
    3: "简体名，如「硖石」。可跟繁体一样。「上级」列要填这一列的名字，一模一样。",
    4: ("上一级的名称（填简体名，与 C 列一字不差），顶层留空。\n"
        "例：吴语 ← 空；太湖片 ← 吴语；海宁 ← 太湖片；硖石 ← 海宁。\n"
        "层数不限，四层五层都行。"),
    5: ("三选一，说的是「这一级能挂什么」，不是「第几层」：\n"
        "方言点＝读音、发音人、语料、示范音频只能挂这一级；\n"
        "县级＝用字释义相对全县有变体的那一层（如海宁），不挂读音；\n"
        "归类＝只作分组（吴语、太湖片…），什么都不挂。"),
    6: ("自己数着填，从最小的单位往上报数：方言点是 1，它的上级是 2，再往上是 3、4…\n"
        "例：硖石 1 → 海宁 2 → 太湖片 3 → 吴语 4。\n"
        "这列只是把树读清楚，不参与校验，也不影响入库（库里按「上级」关系自己排）。"),
    7: "行政区划归属，如「海宁市硖石街道」。仅作参考，不参与逻辑。",
    8: "WGS84 十进制度，可空。填了以后地图上能定位。",
    9: "WGS84 十进制度，可空。",
    10: "口音特点、与邻点关系、资料来源等。宽列，随便写。",
})

dv_kind = DataValidation(type="list", formula1='"方言点,县级,归类"', allow_blank=True,
                         showErrorMessage=True, errorTitle="类型只能三选一",
                         error="方言点 = 能挂读音；县级 = 用字释义的变体层；归类 = 只作分组。不填按方言点处理。")
ws.add_data_validation(dv_kind)
dv_kind.add(f"E2:E{LAST_01}")

dv_lon = DataValidation(type="decimal", operator="between", formula1="-180", formula2="180", allow_blank=True)
dv_lat = DataValidation(type="decimal", operator="between", formula1="-90", formula2="90", allow_blank=True)
ws.add_data_validation(dv_lon)
ws.add_data_validation(dv_lat)
dv_lon.add(f"H2:H{LAST_01}")
dv_lat.add(f"I2:I{LAST_01}")

# 归类层填了经纬度 → 淡黄（归类不定位；填了也无害，多半是填错行）
ws.conditional_formatting.add(
    f"H2:I{LAST_01}",
    FormulaRule(formula=['AND($E2="归类",COUNTA($H2:$I2)>0)'],
                fill=PatternFill("solid", fgColor=xl_color("#FFEB9C")),
                font=Font(name=FONT_NAME, size=10.5, color=xl_color("#9C6500")), stopIfTrue=False),
)
# 没有上级却填了层级、或层级与上级对不上 → 淡黄提示（不拦）
ws.conditional_formatting.add(
    f"F2:F{LAST_01}",
    FormulaRule(formula=['AND($F2="",$D2<>"")'],
                fill=PatternFill("solid", fgColor=xl_color("#FFEB9C")),
                font=Font(name=FONT_NAME, size=10.5, color=xl_color("#9C6500")), stopIfTrue=False),
)

ws.freeze_panes = "B2"
ws.auto_filter.ref = f"A1:J{LAST_01}"

# ============================================================
# 02 声母 / 03 韵母
#   现代音系不设名称：声母、韵母认的是拼音字母与 IPA 两样东西。
#   名称是给「中古音」用的（幫、東），现代音系没有这套惯用名。
#   也不设「排序」列：序号本身就决定显示顺序，两个字段说的是同一件事。
# ============================================================
def build_phoneme_sheet(title, rows, note_col):
    ws = wb.create_sheet(title)
    ws.sheet_properties.tabColor = XL_PRIMARY
    head = ["序号", "拼音字母", "IPA", "备注"]
    widths = [6, 16, 26, 48]
    set_widths(ws, widths)
    for i, h in enumerate(head, start=1):
        ws.cell(row=1, column=i, value=h)
    style_header(ws, 1, len(head))

    for r in range(2, 2 + rows):
        ws.cell(row=r, column=1, value=r - 1)
    style_body(ws, 2, 1 + rows, len(head), input_cols=set(range(2, 5)),
               wrap_cols={4}, center_cols={1})
    for r in range(2, 2 + rows):
        ws.cell(row=r, column=1).number_format = "0"

    add_comments(ws, 1, {
        1: "这一列就是显示顺序（排列按传统音序：唇、舌、牙、齿、喉）。入库后即为排序值，不用另填「排序」。插了行就把编号续上。",
        2: note_col["roman"],
        3: note_col["ipa"],
        4: note_col["note"],
    })

    # 有拼音字母却没有 IPA（或反过来）→ 淡黄，提醒这一行没填完
    ws.conditional_formatting.add(
        f"B2:C{1 + rows}",
        FormulaRule(formula=[f'AND($B2<>"",$C2="")'],
                    fill=PatternFill("solid", fgColor=xl_color("#FFEB9C")),
                    font=Font(name=FONT_NAME, size=10.5, color=xl_color("#9C6500")), stopIfTrue=False),
    )

    ws.freeze_panes = "B2"
    ws.auto_filter.ref = f"A1:D{1 + rows}"
    return ws


build_phoneme_sheet(
    "02-声母", 45,
    {
        "roman": "这一项的拼音写法，同时也是它的编号——各点的「同一个声母」靠它对齐，所以定了别改（要改拼法就是全书改，不是改一处）。例：ts / tsh / dz。零声母也单列一项。",
        "ipa": "实际音值，用国际音标写。例：p、pʰ、b、m、tsʰ、ȵ、ʔ、ɦ。没有可靠记音就留空，别从别的点推。",
        "note": "备注：音值来源、与中古音的对应（如「来自中古精母」）、与普通话的异同等。",
    },
)

build_phoneme_sheet(
    "03-韵母", 70,
    {
        "roman": "这一项的拼音写法，同时是编号，各点靠它对齐，定了别改。例：aon / iq / ioe。带塞尾的入声韵照拼，如 aq、ioq。",
        "ipa": "实际音值，用国际音标写，鼻化、塞尾都标出来。例：ɑ̃、ɒ̃、ioʔ、m̩（声化韵）。没有可靠记音就留空。",
        "note": "备注：来自中古哪一韵、开合洪细、是否只在某些声母后出现等。",
    },
)

# ============================================================
# 04 调类
#   三样东西分开填：调号（也是拼音末尾那个数字）、调名、调值。
#   调值和调名不是一回事——同一个调类在两点调值不同，同调值也可能是两个调类。
#   同样不设「排序」：序号即调序。
# ============================================================
ws = wb.create_sheet("04-调类")
ws.sheet_properties.tabColor = XL_PRIMARY
head = ["序号", "调号", "调名（繁）", "调名（简）", "调值", "备注"]
widths = [6, 9, 13, 13, 14, 44]
set_widths(ws, widths)
for i, h in enumerate(head, start=1):
    ws.cell(row=1, column=i, value=h)
style_header(ws, 1, len(head))

ROWS_04 = 12
for r in range(2, 2 + ROWS_04):
    ws.cell(row=r, column=1, value=r - 1)
style_body(ws, 2, 1 + ROWS_04, len(head), input_cols=set(range(2, 7)),
           wrap_cols={6}, center_cols={1, 2, 5})
for r in range(2, 2 + ROWS_04):
    ws.cell(row=r, column=1).number_format = "0"
    ws.cell(row=r, column=2).number_format = "@"

add_comments(ws, 1, {
    1: "这一列就是声调表里的排列顺序（入库后即为排序值）。行数按实际调类数留，多的空行删掉；不够就往下插，编号续上即可。",
    2: "调号，1、2、3……（也可写 T1 这种）。它同时是拼音末尾那个数字：调号 1 就拼成 aon1。各点靠调号对齐，定了别改。",
    3: "调名，繁体，如「陰平」「陽入」。",
    4: "调名，简体，如「阴平」「阳入」。可跟繁体一样。",
    5: "调值，用数字写，如 44、24、13、445、12。这是音值，不是拼音，不要写进拼音里。",
    6: "备注：调类的来历（如「阴入分甲乙」）、与邻点调值的比较等。",
})

# 有调号却缺调值 / 缺调名 → 淡黄
ws.conditional_formatting.add(
    f"C2:E{1 + ROWS_04}",
    FormulaRule(formula=[f'AND($B2<>"",OR($C2="",$E2=""))'],
                fill=PatternFill("solid", fgColor=xl_color("#FFEB9C")),
                font=Font(name=FONT_NAME, size=10.5, color=xl_color("#9C6500")), stopIfTrue=False),
)

ws.freeze_panes = "C2"
ws.auto_filter.ref = f"A1:F{1 + ROWS_04}"

# ============================================================
# 05 现代音系-方言点差异
#   默认就是完全继承：不填即继承，所以「处理」只写两种——改写 / 缺席。
#   改写＝拼音字母或调号不变，IPA 或调值不同。
# ============================================================
ws = wb.create_sheet("05-方言点差异")
ws.sheet_properties.tabColor = XL_PRIMARY
head = ["序号", "方言点", "类别", "音系项（拼音字母/调号）", "处理", "本点 IPA/调值", "备注"]
widths = [6, 16, 9, 20, 11, 20, 40]
set_widths(ws, widths)
for i, h in enumerate(head, start=1):
    ws.cell(row=1, column=i, value=h)
style_header(ws, 1, len(head))

ROWS_05 = 60
for r in range(2, 2 + ROWS_05):
    ws.cell(row=r, column=1, value=r - 1)
style_body(ws, 2, 1 + ROWS_05, len(head), input_cols=set(range(2, 8)),
           wrap_cols={7}, center_cols={1, 3, 5})
for r in range(2, 2 + ROWS_05):
    ws.cell(row=r, column=1).number_format = "0"

add_comments(ws, 1, {
    2: ("只填类型＝方言点的那些（硖石、盐官、长安…），县级与归类不填。\n"
        "没有下拉：01 表随时会增删点，做死的列表只会骗人（删掉的点还留在里面）。\n"
        "做法是从 01 表把名称（简）直接复制过来，再往下拉。填的名字在 01 里找不到会标黄。"),
    3: "声母 / 韵母 / 调类。",
    4: "要处理的那一项：声母韵母填拼音字母（如 tsh、ioq），调类填调号（如 8）。必须与 02/03/04 表里已有的写法一字不差。",
    5: "只写两种：\n改写＝拼音字母/调号一样，IPA 或调值不同；\n缺席＝这个点根本没有这一项。\n留空就是完全继承，不用写。",
    6: "改写时填本点的实际音值，一列到底：\n声母、韵母填 IPA（如 dz、ɒ̃、ioʔ）；\n调类填调值（如 24、445、12）。\n拼音字母与调号跟基准一致，不用重写。缺席留空。",
    7: "为什么不同、资料来源。",
})

# 这一列不做下拉。试过三种：跨表引用（Excel 存成 x14 扩展，WPS 读不到）、
# 本表隐藏列 + 公式（要软件肯重算，不算就是空的）、字面量写死（01 增删点之后
# 不会跟着变，删掉的点还留在下拉里）。前两种不可靠，第三种会骗人。
# 01 表是活的，唯一不会说谎的做法就是手填 + 事后校验，所以改成标黄提示：
# 填的名字在 01 的名称（简）里找不到 → 淡黄，不拦。
ws.conditional_formatting.add(
    f"B2:B{1 + ROWS_05}",
    FormulaRule(
        formula=['AND($B2<>"",COUNTIF(\'01-方言点清单\'!$C$2:$C$41,$B2)=0)'],
        fill=PatternFill("solid", fgColor=xl_color("#FFEB9C")),
        font=Font(name=FONT_NAME, size=10.5, color=xl_color("#9C6500")),
        stopIfTrue=False),
)

dv_type2 = DataValidation(type="list", formula1='"声母,韵母,调类"', allow_blank=True)
dv_act = DataValidation(type="list", formula1='"改写,缺席"', allow_blank=True,
                        showErrorMessage=True, errorTitle="处理只写这两种",
                        error="改写 = 拼音/调号不变、IPA 或调值不同；缺席 = 本点没有这一项。完全不改就留空，不用写。")
ws.add_data_validation(dv_type2)
ws.add_data_validation(dv_act)
dv_type2.add(f"C2:C{1 + ROWS_05}")
dv_act.add(f"E2:E{1 + ROWS_05}")

# 标了缺席却填了本点值 → 标红
ws.conditional_formatting.add(
    f"F2:F{1 + ROWS_05}",
    FormulaRule(formula=['AND($E2="缺席",$F2<>"")'],
                fill=PatternFill("solid", fgColor=XL_RED_BG),
                font=Font(name=FONT_NAME, size=10.5, color=XL_RED_FG), stopIfTrue=False),
)
# 改写却一个值都没填 → 淡黄
ws.conditional_formatting.add(
    f"E2:E{1 + ROWS_05}",
    FormulaRule(formula=[f'AND($E2="改写",$F2="")'],
                fill=PatternFill("solid", fgColor=xl_color("#FFEB9C")),
                font=Font(name=FONT_NAME, size=10.5, color=xl_color("#9C6500")), stopIfTrue=False),
)
# 调类写了非数字（可能误填 IPA）→ 淡黄提醒
ws.conditional_formatting.add(
    f"F2:F{1 + ROWS_05}",
    FormulaRule(formula=['AND($C2="调类",$F2<>"",ISERROR(--$F2))'],
                fill=PatternFill("solid", fgColor=xl_color("#FFEB9C")),
                font=Font(name=FONT_NAME, size=10.5, color=xl_color("#9C6500")), stopIfTrue=False),
)
# 声母、韵母写成纯数字（可能误填调值）→ 标红
ws.conditional_formatting.add(
    f"F2:F{1 + ROWS_05}",
    FormulaRule(formula=['AND($C2<>"调类",$C2<>"",$F2<>"",NOT(ISERROR(--$F2)))'],
                fill=PatternFill("solid", fgColor=XL_RED_BG),
                font=Font(name=FONT_NAME, size=10.5, color=XL_RED_FG), stopIfTrue=False),
)

ws.freeze_panes = "C2"
ws.auto_filter.ref = f"A1:G{1 + ROWS_05}"

# ============================================================
# 06 中古音-声母
# ============================================================
ws = wb.create_sheet("06-中古音-声母")
ws.sheet_properties.tabColor = xl_color("#7C9BC9")
head = ["编号", "名称（繁）", "名称（简）", "组", "备注"]
widths = [10, 14, 14, 14, 44]
set_widths(ws, widths)
for i, h in enumerate(head, start=1):
    ws.cell(row=1, column=i, value=h)
style_header(ws, 1, len(head))

# 四十一音类全部预填（繁简名 + 所属組）。这不是「替你做学术判断」——声母表是全
# 书最早定型、最少变数的一张，各家底本差别只在是否分「俟」「娘」；照抄一遍四十行
# 只有抄错的风险，没有判断的余地。要改就改，核对一遍比默写一遍快。
ROWS_04 = len(MC_INITIALS_41)
for i, (trad, simp, grp) in enumerate(MC_INITIALS_41):
    r = 2 + i
    ws.cell(row=r, column=1, value=f"P{i + 1:02d}")
    ws.cell(row=r, column=2, value=trad)
    ws.cell(row=r, column=3, value=simp)
    ws.cell(row=r, column=4, value=grp)
style_body(ws, 2, 1 + ROWS_04, len(head), input_cols={2, 3, 4, 5}, wrap_cols={5}, center_cols={1, 4})
for r in range(2, 2 + ROWS_04):
    ws.cell(row=r, column=1).fill = PatternFill("solid", fgColor=XL_LIGHT)
    ws.cell(row=r, column=1).number_format = "@"

add_comments(ws, 1, {
    1: "已按《廣韻》四十一声类预填 P01–P41，不要改。底本若合用「非敷奉微」或不分「俟」，删掉对应那几行即可。",
    2: "繁体名，已填好（幫、滂、並、明…）。",
    3: "简体名，已填好（帮、滂、并、明…）。",
    4: "所属声母組，已填好，要改从下拉里选。組名只在「10-中古音分组」里维护，这里只选不写，免得 41 行里抄出「幫組/帮组」两种写法人。",
    5: "备注：某一項在底本里的特殊说明（如「俟」只此一見、某家併入崇母）写这里。",
})

# 候选固定为九組 / 十六攝，直接写字面量列表，不引用任何单元格，也不依赖重算。
dv_grp4 = DataValidation(type="list", formula1=MC_GROUPS_LITERAL, allow_blank=True,
                         showInputMessage=True, promptTitle="声母组（九組）",
                         prompt="帮组、非组、端组、知组、精组、庄组、章组、见组、影组")
ws.add_data_validation(dv_grp4)
dv_grp4.add(f"D2:D{1 + ROWS_04}")

ws.freeze_panes = "B2"
ws.auto_filter.ref = f"A1:E{1 + ROWS_04}"

# ============================================================
# 07 中古音-韵母
#   206 韵的韵目名与所属摄都已预填：这是《广韵》的固定框架，全世界的表都一样，
#   让人从零写 206 行纯属白费力气。要改就改，核对一遍比抄一遍快得多。
# ============================================================
# (繁体韵目, 简体韵目, 十六摄之一) —— 顺序即《广韵》206 韵次序，编号 M001–M206
# 206 韵数据在 mc_rhymes.py（与 migrate.py 共用）
assert len(MC_RHYMES_206) == 206, f"206 韵表长度不对：{len(MC_RHYMES_206)}"

ws = wb.create_sheet("07-中古音-韵母")
ws.sheet_properties.tabColor = xl_color("#7C9BC9")
head = ["编号", "名称（繁）", "名称（简）", "摄", "备注"]
widths = [10, 14, 14, 12, 44]
set_widths(ws, widths)
for i, h in enumerate(head, start=1):
    ws.cell(row=1, column=i, value=h)
style_header(ws, 1, len(head))

ROWS_05 = 206
for i, (trad, simp, she) in enumerate(MC_RHYMES_206):
    r = 2 + i
    ws.cell(row=r, column=1, value=f"M{i + 1:03d}")
    ws.cell(row=r, column=2, value=trad)
    ws.cell(row=r, column=3, value=simp)
    ws.cell(row=r, column=4, value=she)
style_body(ws, 2, 1 + ROWS_05, len(head), input_cols={2, 3, 4, 5}, wrap_cols={5}, center_cols={1, 4})
for r in range(2, 2 + ROWS_05):
    ws.cell(row=r, column=1).fill = PatternFill("solid", fgColor=XL_LIGHT)
    ws.cell(row=r, column=1).number_format = "@"

add_comments(ws, 1, {
    1: "已按《广韵》206 韵预填 M001–M206，不要改。",
    2: "繁体韵目，已按 206 韵顺序填好（東、冬、鍾、江…）。跟你的底本对一遍，不一样就改。",
    3: "简体韵目，同上，已填好。",
    4: "所属摄，已填好（通摄、江摄…），要改就从下拉里选。",
    5: ("开合、等、同用独用的说明写这里（自由文本）。\n"
        "注意：「开合」「等」「重纽」不是韵目的属性，是每个字的属性——\n"
        "东韵有一等也有三等、麻韵有二等也有三等、支脂祭真仙宵侵盐八韵还分重纽 A/B。\n"
        "给一个韵目填一个「等」，等于替它撒谎。这三项在录入时按字标，不在这张表。"),
})

# 候选固定为九組 / 十六攝，直接写字面量列表，不引用任何单元格，也不依赖重算。
dv_grp5 = DataValidation(type="list", formula1=MC_RHYMES_LITERAL, allow_blank=True,
                         showInputMessage=True, promptTitle="韵摄（十六攝）",
                         prompt="通、江、止、遇、蟹、臻、山、效、果、假、宕、梗、流、深、曾、咸（各加「摄」）")
ws.add_data_validation(dv_grp5)
dv_grp5.add(f"D2:D{1 + ROWS_05}")

ws.freeze_panes = "B2"
ws.auto_filter.ref = f"A1:E{1 + ROWS_05}"

# ============================================================
# 08 中古音-调类
# ============================================================
ws = wb.create_sheet("08-中古音-调类")
ws.sheet_properties.tabColor = xl_color("#7C9BC9")
head = ["编号", "名称（繁）", "名称（简）", "备注"]
widths = [10, 14, 14, 60]
set_widths(ws, widths)
for i, h in enumerate(head, start=1):
    ws.cell(row=1, column=i, value=h)
style_header(ws, 1, len(head))

tones = [("T1", "平"), ("T2", "上"), ("T3", "去"), ("T4", "入")]
for i, (code, t) in enumerate(tones):
    r = 2 + i
    ws.cell(row=r, column=1, value=code)
    ws.cell(row=r, column=2, value=t)
    ws.cell(row=r, column=3, value=t)
style_body(ws, 2, 5, len(head), input_cols={2, 3, 4}, wrap_cols={4}, center_cols={1})
for r in range(2, 6):
    ws.cell(row=r, column=1).number_format = "@"

ws.cell(row=2, column=4, value="名称已按学术通例填好。若你的底本分阴阳八声，那是现代音系的事（填 04-调类），中古音只有四声。底本对这四声另有叫法（如「平声」「上声」）的，直接改名称列即可。")
ws.merge_cells("D2:D5")
ws.cell(row=2, column=4).alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
ws.row_dimensions[2].height = 46

add_comments(ws, 1, {
    1: "T1–T4，已填好，不要改。",
    2: "平、上、去、入。",
    3: "与繁体相同。",
    4: "备注：底本对四声的别称、说明写这里。",
})

ws.freeze_panes = "B2"

# ============================================================
# 09 韵书清单
# ============================================================
ws = wb.create_sheet("09-韵书清单")
ws.sheet_properties.tabColor = xl_color("#7C9BC9")
head = ["代号", "名称（繁）", "名称（简）", "时代", "备注"]
widths = [18, 14, 14, 8, 50]
set_widths(ws, widths)
for i, h in enumerate(head, start=1):
    ws.cell(row=1, column=i, value=h)
style_header(ws, 1, len(head))

books = [
    ("guangyun", "廣韻", "广韵", "宋", "206 韵。编纂首选：有廣韻就只写廣韻。"),
    ("jiyun", "集韻", "集韵", "宋", "廣韻未收时查。"),
    ("hongwuzhengyun", "洪武正韻", "洪武正韵", "明", "明代官韵，收字较广。"),
    ("zhengzitong", "正字通", "正字通", "明", "字书，反切体系与韵书不同，作旁证。"),
]
for i, row in enumerate(books):
    r = 2 + i
    for cidx, val in enumerate(row, start=1):
        ws.cell(row=r, column=cidx, value=val)
style_body(ws, 2, 1 + len(books), len(head), input_cols={2, 3, 4, 5}, wrap_cols={5}, center_cols={1, 4})

extra_start = 2 + len(books)
for r in range(extra_start, extra_start + 6):
    for cidx in range(1, 6):
        cell = ws.cell(row=r, column=cidx)
        cell.font = Font(name=FONT_NAME, size=10.5, color=XL_TEXT)
        cell.border = BORDER
        cell.fill = PatternFill("solid", fgColor=XL_LIGHT)
        cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=(cidx == 5))

add_comments(ws, 1, {
    1: "英文小写代号，库里唯一标识。四本已填好。",
    2: "书名繁体，带不带书名号都可以。",
    3: "书名简体。",
    4: "成书朝代。",
    5: "收录范围、使用场合。",
})

ws.freeze_panes = "B2"

# ============================================================
# 10 中古音分组：声母九組、韵十六攝
#   组名摄名要繁简两份，而一个组在声母表里要出现七八次——名字写在声母行上
#   必然重复、必然抄岔。所以单列一张表，06/07 的组、摄列从这张表里选。
# ============================================================
ws = wb.create_sheet("10-中古音分组")
ws.sheet_properties.tabColor = xl_color("#7C9BC9")
head = ["代号", "类型", "名称（繁）", "名称（简）", "所含声母／韵目"]
widths = [16, 12, 14, 14, 44]
set_widths(ws, widths)
for i, h in enumerate(head, start=1):
    ws.cell(row=1, column=i, value=h)
style_header(ws, 1, len(head))

groups = [
    ("ini_bang",   "声母组", "幫組", "帮组", "幫 滂 並 明（重唇）"),
    ("ini_fei",    "声母组", "非組", "非组", "非 敷 奉 微（轻唇）"),
    ("ini_duan",   "声母组", "端組", "端组", "端 透 定 泥 來（半舌归此）"),
    ("ini_zhi",    "声母组", "知組", "知组", "知 徹 澄 娘"),
    ("ini_jing",   "声母组", "精組", "精组", "精 清 從 心 邪"),
    ("ini_zhuang", "声母组", "莊組", "庄组", "莊 初 崇 生 俟"),
    ("ini_zhang",  "声母组", "章組", "章组", "章 昌 船 書 禪 日（半齒归此）"),
    ("ini_jian",   "声母组", "見組", "见组", "見 溪 羣 疑"),
    ("ini_ying",   "声母组", "影組", "影组", "影 曉 匣 喻"),
    ("fin_tong",   "韵摄",   "通攝", "通摄", "東 冬 鍾"),
    ("fin_jiang",  "韵摄",   "江攝", "江摄", "江"),
    ("fin_zhi",    "韵摄",   "止攝", "止摄", "支 脂 之 微"),
    ("fin_yu",     "韵摄",   "遇攝", "遇摄", "魚 虞 模"),
    ("fin_xie",    "韵摄",   "蟹攝", "蟹摄", "齊 佳 皆 灰 咍 祭 泰 夬 廢"),
    ("fin_zhen",   "韵摄",   "臻攝", "臻摄", "真 諄 臻 文 欣 魂 痕"),
    ("fin_shan",   "韵摄",   "山攝", "山摄", "元 寒 桓 刪 山 先 仙"),
    ("fin_xiao",   "韵摄",   "效攝", "效摄", "蕭 宵 肴 豪"),
    ("fin_guo",    "韵摄",   "果攝", "果摄", "歌 戈"),
    ("fin_jia",    "韵摄",   "假攝", "假摄", "麻"),
    ("fin_dang",   "韵摄",   "宕攝", "宕摄", "陽 唐"),
    ("fin_geng",   "韵摄",   "梗攝", "梗摄", "庚 耕 清 青"),
    ("fin_liu",    "韵摄",   "流攝", "流摄", "尤 侯 幽"),
    ("fin_shen",   "韵摄",   "深攝", "深摄", "侵"),
    ("fin_zeng",   "韵摄",   "曾攝", "曾摄", "蒸 登"),
    ("fin_xian",   "韵摄",   "咸攝", "咸摄", "覃 談 鹽 添 咸 銜 嚴 凡"),
]
for i, row in enumerate(groups):
    r = 2 + i
    for cidx, val in enumerate(row, start=1):
        ws.cell(row=r, column=cidx, value=val)
last = 1 + len(groups)
style_body(ws, 2, last, len(head), input_cols={2, 3, 4, 5}, wrap_cols={5}, center_cols={1, 2})

add_comments(ws, 1, {
    1: "代号，库里 parent_code 存这个。被声母/韵母行引用之后不能改，要改得连带改引用它的行。",
    2: "声母组 或 韵摄。两类分开，所以代号前缀 ini_ / fin_。",
    3: "繁体，如「幫組」「通攝」。06/07 表的下拉里就是这一列。",
    4: "简体，如「帮组」「通摄」。",
    5: "这一组/这一摄下面有哪些声母或韵目。已按学术通例填好，核对即可；底本分组若不同，改这里。",
})

ws.freeze_panes = "B2"
ws.auto_filter.ref = f"A1:E{last}"

# ============================================================
wb.properties.title = "潮人语辞典 · 基础数据填报模板"
wb.properties.creator = "潮人语"
os.makedirs(os.path.dirname(OUT), exist_ok=True)
target = OUT
try:
    wb.save(target)
except PermissionError:
    # 文件正在 Excel 里打开时写不进去，退到带版本号的文件名，不覆盖原文件
    target = OUT.replace(".xlsx", "-v2.xlsx")
    wb.save(target)
    print("locked, saved to:", target)
print("saved:", target)
