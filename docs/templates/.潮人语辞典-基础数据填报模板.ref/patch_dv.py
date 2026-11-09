# -*- coding: utf-8 -*-
"""
给填报副本补上 06「组」/ 07「摄」两列的下拉。

为什么不给 05「方言点」做下拉：
    试过三种都不行——
    ① 跨表引用（'01-方言点清单'!$B$2:$B$41）：Excel 存盘时改写成 x14 扩展，
       WPS 与预览器读不到，下拉是空的；
    ② 本表隐藏列 + 公式：要软件肯重算，不算就还是空；
    ③ 字面量写死：01 增删点之后不跟着变，删掉的点还留在下拉里，会骗人。
    01 表是活的，所以 05 改成手填 + 条件格式标黄（填的名字不在 01 里就变黄）。
    06/07 不同：九組、十六攝是固定的，永远不会变，字面量最稳。

用法：
    python patch_dv.py 输入.xlsx              # 输出 输入-v4.xlsx
    python patch_dv.py 输入.xlsx 输出.xlsx
"""
import sys
from openpyxl import load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.formatting.rule import FormulaRule
from openpyxl.worksheet.datavalidation import DataValidation

MAX_LEN = 250           # Excel 对字面量列表的上限是 255 字符，留点余量
FONT_NAME = "微软雅黑"


def names_from_10(ws, first, last):
    """取 10 表 D 列（名称简）的一段：声母組 2–10、韵攝 11–26。"""
    return [(ws.cell(row=r, column=4).value or "").strip()
            for r in range(first, last + 1)
            if (ws.cell(row=r, column=4).value or "").strip()]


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


def main(src, dst):
    wb = load_workbook(src)
    w10 = wb["10-中古音分组"]

    # 05：先清掉任何残留的下拉，再挂标黄校验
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

    apply_list(wb["06-中古音-声母"], "E2:E41", names_from_10(w10, 2, 10), "06-组")
    apply_list(wb["07-中古音-韵母"], "E2:E207", names_from_10(w10, 11, 26), "07-摄")

    wb.save(dst)
    print("saved:", dst)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    src = sys.argv[1]
    dst = sys.argv[2] if len(sys.argv) > 2 else src.replace(".xlsx", "-v4.xlsx")
    main(src, dst)
