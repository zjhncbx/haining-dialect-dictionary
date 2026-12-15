# -*- coding: utf-8 -*-
"""生成「条目填报表」模板（xlsx）。

    python tools/make_entry_template.py                       # 默认写到 docs/templates/
    python tools/make_entry_template.py 输出路径.xlsx

为什么不和《基础数据填报模板》合成一个文件：
基础数据的音系、地域会整批重导（import.py --replace），条目则是逐条增补、长期累积。
放一个文件里，改一个调值就要把几千条条目一起重算，是自找麻烦。

三张表用「字头（繁）+ 同形序号」互相关联，不用另编条目号：
同一部辞典里 char_key 唯一（uq_character_key），字头本身就是最稳的键，
编纂者不必维护一套编号，也不会出现「编号抄错、读音挂到别的字上」。
"""
import sys
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.utils import get_column_letter

OUT = sys.argv[1] if len(sys.argv) > 1 else "docs/templates/潮人语辞典-条目填报表.xlsx"

HEAD_FILL = PatternFill("solid", fgColor="1E4E79")
HEAD_FONT = Font(color="FFFFFF", bold=True, size=10)
EX_FONT = Font(color="9AA6B2", italic=True, size=9)
BODY_FONT = Font(size=10)
THIN = Side(style="thin", color="C8D2DC")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
WRAP = Alignment(wrap_text=True, vertical="top")

NOTES = [
    ("怎么用这一份", None),
    ("1. 只在 21/22/23 三张表里填。灰斜体的两行是示例（「喂」），正式录入前整行删掉。", None),
    ("2. 三张表靠「字头（繁）+ 同形序号」对齐：同一个字在 21 里写一次，22 里每点每读法一行，23 里每个义项一行。", None),
    ("3. 一个字在几个方言点有读音，22 就至少有几行。没有读音的点不要写行——空着比写「无」正确（视图中会自动列出缺读的点）。", None),
    ("4. 声母 / 韵母 / 调类只填拼音字母或调号（tsh、aon、1），不要填 IPA、不要填调值：拼音与 IPA 由这三项自动拼。", None),
    ("5. 零声母就空着声母格；调类必填。变调只在确有连读变调时填，没有就空。", None),
    ("6. 填完先跑体检，不写库；确认无误再加 --apply：", None),
    ("       python db/import_entries.py 填报.xlsx", None),
    ("       python db/import_entries.py 填报.xlsx --apply", None),
    ("", None),
    ("三张表在库里落到哪", None),
    ("21-条目 → dict_character（同时补一条 dict_base_character 底层字位，繁简、Unicode 自动算；字头本身归一成 char_key/char_key_s 落库，不另存字头列）", None),
    ("22-读音 → dict_variant_reading（异读，按点）+ dict_pron（读音）+ dict_pron_syllable（音节，声韵调外键在这里）", None),
    ("23-释义 → dict_meaning（挂在异读下，所以切读法时释义会跟着变）", None),
    ("", None),
    ("几条容易填错的", None),
    ("· 同形序号 ≠ 异读序号，两件事别混（§7.5.1 六步判断）：", None),
    ("  字形／中古音／简化字异体字不同 → 来源不同，拆成两条目，用同形序号 1、2（如「行」庚韵行走／唐韵行列）；", None),
    ("  各项都相同、只是读法成层 → 同一个字，一条目下分异读，用异读序号 1、2（文读／白读，条目页上切换看到）；", None),
    ("  大部分字只有一个来源，同形序号天然就是 1——这是常态，不是字段没用。异读放在条目页上，正好能看见同一个字有几种读法。", None),
    ("· 异读 ≠ 又音：意思不同、读法成层才分异读；意思相同、两种念法都行，那是又音，仍算一个异读（本版导入器先按一条处理）。", None),
    ("· 多字与熟语暂时不要用这份表：它们跳过异读层，导入器的这一版只处理单字。", None),
    ("· 字头标点用全角（「一不做，二不休」的逗号是全角），不要用半角逗号；空格不写。", None),
    ("· 释义不必等读音齐全才填；但一个字如果一条读音都没有，它的释义在页面上无处可挂，导入器会拦下。", None),
    ("· 选「借用字」必须再选一种借用方式：假借＝只借这个字的音；形声＝借字形、意思也有联系；训读＝借义不借音。", None),
    ("  三个词沿用《海宁吴语用字手册》与需求说明书 §7.6，不要自造第四种；「这个写法现在多见」是挑字的理由，写进备注即可。", None),
    ("· 来源类型必填：文献（document）/ 田野（fieldwork）/ 本站首发（original）/ 待考（unknown）。选「待考」不是偷懒，是明确告诉读者这条还没坐实。", None),
]

SHEETS = {
    "21-条目": [
        ("字头（繁）", 12, "必填。按修订版大陆标准繁体写（说→説、录→録）"),
        ("字头（简）", 12, "必填。没有简化字的，照抄繁体"),
        ("同形序号", 9, "默认 1。同字头不同来源才拆 2、3（如「行」庚韵/唐韵；「發」「髮」繁体字头不同，各自从 1 起）"),
        ("用字性质", 10, "本字 或 借用字"),
        ("借用方式", 10, "借用字才填：假借（只借音）/ 形声（音义都有联系）/ 训读（只借义）"),
        ("字表栏目", 12, "该字在字表里的栏目名，可空"),
        ("栏目序号", 9, "栏目内排序，可空"),
        ("来源类型", 10, "文献 / 田野 / 本站首发 / 待考"),
        ("来源说明", 26, "哪本书、哪次调查、谁说的"),
        ("备注", 20, "可空"),
    ],
    "22-读音": [
        ("字头（繁）", 12, "必须与 21 表一致"),
        ("同形序号", 9, "必须与 21 表一致，默认 1"),
        ("方言点", 10, "硖石 / 盐官 / 长安 / 袁花（须已在基础数据里）"),
        ("异读序号", 9, "默认 1。文读白读等成层读法按 1、2、3 编"),
        ("异读类型", 11, "无 / 文读 / 白读 / 旁读 / 惯读"),
        ("声母", 8, "拼音字母，如 tsh。零声母留空"),
        ("韵母", 8, "拼音字母，如 aon。必填"),
        ("调类", 7, "调号 1–8。必填"),
        ("变调调类", 9, "有连读变调才填（单字一般空）"),
        ("IPA（可空）", 12, "留空自动拼；只有与拼出来的不同才手填"),
        ("来源类型", 10, "文献 / 田野 / 本站首发 / 待考"),
        ("备注", 18, "如「又读」「老派」"),
    ],
    "23-释义": [
        ("字头（繁）", 12, "必须与 21 表一致"),
        ("同形序号", 9, "默认 1"),
        ("异读序号", 9, "挂到哪一层读法下，默认 1"),
        ("义项序号", 9, "默认 1，多义递增"),
        ("释义", 34, "必填。用普通话写，不写「暂无」"),
        ("释义分类", 10, "可空。如 名 / 动 / 量 / 副"),
        ("来源类型", 10, "文献 / 田野 / 本站首发 / 待考"),
        ("来源说明", 22, "可空"),
    ],
}

EXAMPLES = {
    "21-条目": [
        ["喂", "喂", 1, "本字", "", "", "", "文献", "《海宁方言志》（示例行，正式录入前删除）", "示例"],
    ],
    "22-读音": [
        ["喂", 1, "硖石", 1, "文读", "", "ue", 5, "", "", "文献", "示例"],
        ["喂", 1, "硖石", 2, "白读", "", "i", 5, "", "", "文献", "示例"],
        ["喂", 1, "盐官", 2, "白读", "", "iu", 5, "", "", "文献", "示例"],
    ],
    "23-释义": [
        ["喂", 1, 1, 1, "把食物送到别人嘴里（文读）", "动", "文献", "示例"],
        ["喂", 1, 2, 1, "打招呼的叹词", "叹", "文献", "示例"],
        ["喂", 1, 2, 2, "把食物送到别人嘴里（白读）", "动", "文献", "示例"],
    ],
}


def style_header(ws, cols):
    for i, (name, width, _) in enumerate(cols, start=1):
        c = ws.cell(row=1, column=i, value=name)
        c.fill = HEAD_FILL
        c.font = HEAD_FONT
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = BORDER
        ws.column_dimensions[get_column_letter(i)].width = width
    ws.row_dimensions[1].height = 26
    ws.freeze_panes = "A2"


def main():
    wb = Workbook()

    ws0 = wb.active
    ws0.title = "00-填写须知"
    ws0.column_dimensions["A"].width = 108
    r = 1
    for text, _ in NOTES:
        c = ws0.cell(row=r, column=1, value=text)
        if text in ("怎么用这一份", "三张表在库里落到哪", "几条容易填错的"):
            c.font = Font(bold=True, size=12, color="1E4E79")
            ws0.row_dimensions[r].height = 24
        else:
            c.font = BODY_FONT
            c.alignment = Alignment(wrap_text=True, vertical="top")
        r += 1

    for name, cols in SHEETS.items():
        ws = wb.create_sheet(name)
        style_header(ws, cols)
        # 表头第二行写「怎么填」，灰底，方便对照；导入时按 sheet 名 + 列号读，不受影响
        for i, (_, _, tip) in enumerate(cols, start=1):
            c = ws.cell(row=2, column=i, value=tip)
            c.font = Font(size=8, color="5A6B7B")
            c.fill = PatternFill("solid", fgColor="EAF1F8")
            c.alignment = Alignment(wrap_text=True, vertical="top")
            c.border = BORDER
        ws.row_dimensions[2].height = 46

        row = 3
        for ex in EXAMPLES[name]:
            for i, v in enumerate(ex, start=1):
                c = ws.cell(row=row, column=i, value=v)
                c.font = EX_FONT
                c.alignment = Alignment(wrap_text=True, vertical="top")
                c.border = BORDER
            row += 1

        # 下拉：只加在数据起始行之后，示例行不覆盖
        def add_dv(col_letter, formula, first=row, last=2000):
            dv = DataValidation(type="list", formula1=formula, allow_blank=True, showDropDown=False)
            ws.add_data_validation(dv)
            dv.add("%s%d:%s%d" % (col_letter, first, col_letter, last))

        if name == "21-条目":
            add_dv("D", '"本字,借用字"')
            add_dv("E", '"假借,形声,训读"')
            add_dv("H", '"文献,田野,本站首发,待考"')
        elif name == "22-读音":
            add_dv("C", '"硖石,盐官,长安,袁花"')
            add_dv("E", '"无,文读,白读,旁读,惯读"')
            add_dv("K", '"文献,田野,本站首发,待考"')
        else:
            add_dv("G", '"文献,田野,本站首发,待考"')

    # 说明页放最前
    wb.move_sheet("00-填写须知", offset=0)
    wb.save(OUT)
    print("已生成 %s" % OUT)
    for name, cols in SHEETS.items():
        print("  %-9s %d 列，示例 %d 行" % (name, len(cols), len(EXAMPLES[name])))


if __name__ == "__main__":
    main()
