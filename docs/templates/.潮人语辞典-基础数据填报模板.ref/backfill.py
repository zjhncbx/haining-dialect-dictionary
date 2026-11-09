# -*- coding: utf-8 -*-
"""
给「已经填了一部分」的填报副本补预填、修下拉。

做三件事：
1. 07 中古音-韵母：把《广韵》206 韵的繁/简韵目名与所属摄填进去（只填空格，
   你已经填过的不动）。206 行纯抄写没有学术含量，不该占人的时间。
2. 05 方言点差异：去掉方言点列的下拉，换成「名字不在 01 里 → 淡黄」。
   三条老路都走不通（跨表引用被 WPS 读不到、公式列要赌重算、写死字面量会在
   01 删点之后继续显示旧名字），01 是活的表，唯一不撒谎的做法是手填 + 事后校验。
3. 06/07：组、摄两列挂上字面量下拉（九組、十六攝固定不变，写死最稳）。

用法：
    python backfill.py 输入.xlsx              # 输出 输入-v5.xlsx
    python backfill.py 输入.xlsx 输出.xlsx
"""
import sys
from openpyxl import load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.formatting.rule import FormulaRule
from openpyxl.worksheet.datavalidation import DataValidation

from mc_rhymes import MC_RHYMES_206

MAX_LEN = 250
FONT_NAME = "微软雅黑"
GRAY_FONT = Font(name=FONT_NAME, size=9, color="FF6B6B6B")
PRE_FILL = PatternFill("solid", fgColor="FFD9E2F3")     # 与模板一致的「已填好」底色


def drop_dv_covering(ws, sqref):
    ws.data_validations.dataValidation = [
        dv for dv in ws.data_validations.dataValidation if str(dv.sqref) != sqref
    ]


def apply_list(ws, sqref, names, label):
    joined = ",".join(names)
    if not names or len(joined) > MAX_LEN:
        print(f"{label}: 候选为空或过长，跳过")
        return
    drop_dv_covering(ws, sqref)
    dv = DataValidation(type="list", formula1=f'"{joined}"', allow_blank=True,
                        showInputMessage=True, promptTitle="可选项",
                        prompt="、".join(names))
    ws.add_data_validation(dv)
    dv.add(sqref)
    print(f"{label}: {sqref} <- {len(names)} 项")


def fill_rhymes(ws):
    """07 的 B/C/E 列：只填空格，已有值保留。"""
    filled = skipped = 0
    for i, (trad, simp, she) in enumerate(MC_RHYMES_206):
        r = 2 + i
        for col, val in ((2, trad), (3, simp), (5, she)):
            cell = ws.cell(row=r, column=col)
            if cell.value:
                skipped += 1
                continue
            cell.value = val
            cell.fill = PRE_FILL
            filled += 1
    print(f"07-韵目: 补 {filled} 格，保留已有 {skipped} 格")


def main(src, dst):
    wb = load_workbook(src)

    fill_rhymes(wb["07-中古音-韵母"])

    w05 = wb["05-方言点差异"]
    drop_dv_covering(w05, "B2:B61")
    w05.conditional_formatting.add(
        "B2:B61",
        FormulaRule(
            formula=["AND($B2<>\"\",COUNTIF('01-方言点清单'!$C$2:$C$41,$B2)=0)"],
            fill=PatternFill("solid", fgColor="FFFFEB9C"),
            font=Font(name=FONT_NAME, size=10.5, color="FF9C6500"),
            stopIfTrue=False),
    )
    print("05-方言点: 已去掉下拉，改为「名字不在 01 里 → 标黄」")

    w10 = wb["10-中古音分组"]
    groups = [(w10.cell(row=r, column=4).value or "").strip() for r in range(2, 11)]
    rhymes = [(w10.cell(row=r, column=4).value or "").strip() for r in range(11, 27)]
    apply_list(wb["06-中古音-声母"], "E2:E41", [g for g in groups if g], "06-组")
    apply_list(wb["07-中古音-韵母"], "E2:E207", [x for x in rhymes if x], "07-摄")

    wb.save(dst)
    print("saved:", dst)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    src = sys.argv[1]
    dst = sys.argv[2] if len(sys.argv) > 2 else src.replace(".xlsx", "-v5.xlsx")
    main(src, dst)
