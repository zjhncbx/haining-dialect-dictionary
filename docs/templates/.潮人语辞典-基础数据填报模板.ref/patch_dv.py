# -*- coding: utf-8 -*-
"""
给已填写的填报副本补回「下拉选不了」的那几列。

起因：05 / 06 / 07 三张表的下拉原本直接引用别的 sheet
（'01-方言点清单'!$B$2:$B$41 这种）。Excel 打开再保存时会把它转成
x14 扩展格式（<extLst><x14:dataValidations>），WPS 与多数预览器读不到，
表现就是「点开下拉是空的」或「根本没有箭头」；openpyxl 读这种文件时
也会报警并丢弃它（Data Validation extension is not supported）。

所以这里改成**同表引用**：在本表最后一列放一列隐藏的辅助单元格，
用公式把源名字拉过来，下拉只认 $本表$ 的区域。跨表只出现在普通公式里，
普通公式谁都能算。

用法：
    python patch_dv.py 输入.xlsx             # 输出 输入-v2.xlsx
    python patch_dv.py 输入.xlsx 输出.xlsx
"""
import sys
from openpyxl import load_workbook
from openpyxl.styles import Font
from openpyxl.worksheet.datavalidation import DataValidation

FONT_NAME = "微软雅黑"      # 与 build.py 保持一致；缺字体也不影响公式
GRAY = "FF6B6B6B"

# (表名, 辅助列, 首行, 末行, 公式模板, 下拉区域, 辅助列表头)
JOBS = [
    ("05-方言点差异", "H", 2, 41,
     "=IF('01-方言点清单'!$C{r}<>\"\",'01-方言点清单'!$C{r},"
     "IF('01-方言点清单'!$B{r}<>\"\",'01-方言点清单'!$B{r},\"\"))",
     "B2:B61"),
    ("06-中古音-声母", "G", 2, 10, "='10-中古音分组'!$D{r}", "E2:E41"),
    ("07-中古音-韵母", "G", 2, 17, "='10-中古音分组'!$D{off}", "E2:E207"),
]


def drop_dv_covering(ws, sqref):
    """删掉已经作用在同一区域的老下拉，避免两条规则叠在一起。"""
    keep = []
    for dv in ws.data_validations.dataValidation:
        if str(dv.sqref) == sqref:
            continue
        keep.append(dv)
    ws.data_validations.dataValidation = keep


def main(src, dst):
    wb = load_workbook(src)
    for sheet, col, first, last, formula, target in JOBS:
        if sheet not in wb.sheetnames:
            print("跳过（没有这张表）：", sheet)
            continue
        ws = wb[sheet]
        for r in range(first, last + 1):
            if "{off}" in formula:
                f = formula.format(off=11 + (r - first))
            else:
                f = formula.format(r=r)
            c = ws.cell(row=r, column=ws[col + "1"].column, value=f)
            c.font = Font(name=FONT_NAME, size=9, color=GRAY)
        ws.cell(row=1, column=ws[col + "1"].column, value="（下拉源，勿改勿删）").font = \
            Font(name=FONT_NAME, size=9, color=GRAY)
        ws.column_dimensions[col].hidden = True
        drop_dv_covering(ws, target)
        dv = DataValidation(type="list",
                            formula1=f"${col}${first}:${col}${last}",
                            allow_blank=True)
        ws.add_data_validation(dv)
        dv.add(target)
        print(f"{sheet}: 已挂同表下拉 -> {target}  (源 ${col}${first}:${col}${last})")

    wb.save(dst)
    print("saved:", dst)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    src = sys.argv[1]
    dst = sys.argv[2] if len(sys.argv) > 2 else src.replace(".xlsx", "-v2.xlsx")
    main(src, dst)
