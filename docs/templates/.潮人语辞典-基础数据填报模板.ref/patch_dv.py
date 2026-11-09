# -*- coding: utf-8 -*-
"""
给填报副本补上「下拉选不了」的那几列。

为什么不用「引用区域」的下拉：
    数据验证如果引用别的 sheet（'01-方言点清单'!$B$2:$B$41），Excel 打开再保存会
    把它改写成 x14 扩展格式，WPS / 预览器读不到，表现就是下拉空空如也；引用本表
    公式列也依赖「重算」，某些软件打开时不算，看起来同样是空的。

所以这里用 Excel 最原始、最不挑软件的形式：**字面量列表**
    formula1 = "硖石,盐官,长安,袁花"
任何版本（Excel 97 至今、WPS、LibreOffice）都认。代价是超过 255 字符放不下，
以及 01 表改了名字之后要重跑一次本脚本——比"选不了"划算。

顺带一个好处：字面量是 Python 里拼的，可以先把 01 表里 type≠方言点 的行筛掉，
只把真正的方言点放进下拉（Excel 的区域引用做不到这件事）。

用法：
    python patch_dv.py 输入.xlsx              # 输出 输入-v3.xlsx
    python patch_dv.py 输入.xlsx 输出.xlsx
"""
import sys
from openpyxl import load_workbook
from openpyxl.worksheet.datavalidation import DataValidation

MAX_LEN = 250           # Excel 对字面量列表的上限是 255 字符，留点余量


def names_from_01(ws):
    """取 01 表里类型为「方言点」（或没填类型）的名称，简体优先、空则用繁体。"""
    out = []
    for r in range(2, 42):
        traditional = (ws.cell(row=r, column=2).value or "").strip()
        simplified = (ws.cell(row=r, column=3).value or "").strip()
        kind = (ws.cell(row=r, column=5).value or "").strip()
        name = simplified or traditional
        if not name:
            continue
        if kind and kind != "方言点":        # 县级、归类不进 05 的下拉
            continue
        if name not in out:
            out.append(name)
    return out


def names_from_10(ws, first, last):
    """取 10 表 D 列（名称简）的某一段：声母組 2–10、韵攝 11–26。"""
    out = []
    for r in range(first, last + 1):
        v = (ws.cell(row=r, column=4).value or "").strip()
        if v:
            out.append(v)
    return out


def drop_dv_covering(ws, sqref):
    ws.data_validations.dataValidation = [
        dv for dv in ws.data_validations.dataValidation if str(dv.sqref) != sqref
    ]


def apply_list(ws, sqref, names, label):
    if not names:
        print(f"{label}: 没找到可选项，跳过（{sqref} 保持原样）")
        return
    joined = ",".join(names)
    if len(joined) > MAX_LEN:
        print(f"{label}: 名字太长（{len(joined)} 字符 > {MAX_LEN}），跳过，请手输")
        return
    drop_dv_covering(ws, sqref)
    # 除了下拉，再挂一条选中即弹出的提示：万一对方的软件不显示下拉箭头，
    # 至少能看到「这里可以填哪几个」。
    dv = DataValidation(
        type="list", formula1=f'"{joined}"', allow_blank=True,
        showInputMessage=True,
        promptTitle="可选项",
        prompt="、".join(names),
    )
    ws.add_data_validation(dv)
    dv.add(sqref)
    print(f"{label}: {sqref} <- {len(names)} 项：{joined}")


def main(src, dst):
    wb = load_workbook(src)
    w01 = wb["01-方言点清单"]
    w10 = wb["10-中古音分组"]

    apply_list(wb["05-方言点差异"], "B2:B61", names_from_01(w01), "05-方言点")
    apply_list(wb["06-中古音-声母"], "E2:E41", names_from_10(w10, 2, 10), "06-组")
    apply_list(wb["07-中古音-韵母"], "E2:E207", names_from_10(w10, 11, 26), "07-摄")

    wb.save(dst)
    print("saved:", dst)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    src = sys.argv[1]
    dst = sys.argv[2] if len(sys.argv) > 2 else src.replace(".xlsx", "-v3.xlsx")
    main(src, dst)
