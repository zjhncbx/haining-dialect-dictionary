# -*- coding: utf-8 -*-
"""把已填的数据搬到最新模板上（不修补旧文件）。

为什么不是「给旧文件打补丁」：模板每改一次（删列、预填、换下拉），旧文件就多一处
对不上的地方——列错位、旧下拉赖在原地、说明文字还讲着已经不存在的字段。补丁脚本
越写越长，而且每加一条规则就多一个「下次忘记改」的坑。

做法反过来：**以新模板为骨架**，只把旧文件里的数据搬过来。模板负责结构、预填、
下拉、条件格式与须知文字；旧文件只提供人填过的值。

搬哪些列是显式写死的（COPY_COLS），因为「谁说了算」按列不同：
  · 01–07 的人填列      → 旧文件说了算（非空即覆盖，空的沿用模板预填）
  · 08 的备注            → 模板说了算（旧文件那段讲中古拼音，已作废）
  · 09 韵书清单          → 整表由旧文件说了算（他往上加了龍龕手鑒、玉篇等）
  · 10 的「所含」列      → 模板说了算（來归端組、日归章組是本轮修的）

代价：旧文件里手工加的行、改过的样式不会带过来（数据验证与条件格式一律用模板的）——
这正是想要的，那些恰恰是不该由人改的东西。

用法：
    python migrate.py 旧填报.xlsx                     # 输出 旧填报-迁移.xlsx
    python migrate.py 旧填报.xlsx 输出.xlsx
    python migrate.py 旧填报.xlsx 输出.xlsx 模板.xlsx   # 指定另一个模板
"""
import os
import sys
from copy import copy

from openpyxl import load_workbook

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_TEMPLATE = os.path.join(HERE, "..", "潮人语辞典-基础数据填报模板.xlsx")

# (表名, 起始列, 结束列) —— 只搬这些列，其余一律以模板为准
COPY_COLS = (
    ("01-方言点清单", 1, 10),
    ("02-声母", 1, 6),
    ("03-韵母", 1, 6),
    ("04-调类", 1, 6),
    ("05-方言点差异", 1, 7),
    ("06-中古音-声母", 1, 5),
    ("07-中古音-韵母", 1, 5),
    ("08-中古音-调类", 1, 3),      # 备注列不搬：旧文件那段讲的是已撤掉的中古拼音
    ("09-韵书清单", 1, 5),
    ("10-中古音分组", 1, 4),       # 「所含」列不搬：本轮改过（來、日）
)


def ensure_row_styled(ws, row, template_row, ncols):
    """模板没有这么多行时，把模板最后一行的样式克隆下来，免得搬到一行裸数据。"""
    for c in range(1, ncols + 1):
        src = ws.cell(row=template_row, column=c)
        dst = ws.cell(row=row, column=c)
        dst.font = copy(src.font)
        dst.fill = copy(src.fill)
        dst.border = copy(src.border)
        dst.alignment = copy(src.alignment)
        dst.number_format = src.number_format


def migrate(src, dst, tpl):
    wb = load_workbook(tpl)
    old = load_workbook(src)
    report = []

    for name, c0, c1 in COPY_COLS:
        if name not in wb.sheetnames:
            report.append(f"{name}: 模板里没有这张表，跳过")
            continue
        if name not in old.sheetnames:
            report.append(f"{name}: 旧文件里没有这张表，保持模板原样")
            continue
        ws, ws_old = wb[name], old[name]
        styled_rows = ws.max_row
        changed = 0
        rows = range(2, ws_old.max_row + 1)
        for r in rows:
            if r > styled_rows:
                ensure_row_styled(ws, r, styled_rows, c1)
            for c in range(c0, min(c1, ws_old.max_column) + 1):
                v = ws_old.cell(row=r, column=c).value
                if v in (None, ""):
                    continue
                if ws.cell(row=r, column=c).value != v:
                    changed += 1
                ws.cell(row=r, column=c).value = v
        # 旧文件行数多于模板时，同步行高，否则搬到的新行会挤成一团
        for r in rows:
            if r > styled_rows and ws_old.row_dimensions[r].height:
                ws.row_dimensions[r].height = ws_old.row_dimensions[r].height
            if r > styled_rows and ws_old.row_dimensions[r].hidden:
                ws.row_dimensions[r].hidden = True
        report.append(f"{name}: 覆盖 {changed} 格（列 {c0}–{c1}，行 2–{ws_old.max_row}）")

    wb.save(dst)
    for line in report:
        print(line)
    print("saved:", dst)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    src = sys.argv[1]
    dst = sys.argv[2] if len(sys.argv) > 2 else src.replace(".xlsx", "-迁移.xlsx")
    tpl = sys.argv[3] if len(sys.argv) > 3 else DEFAULT_TEMPLATE
    migrate(src, dst, tpl)
