# -*- coding: utf-8 -*-
"""数据层测试入口。

    python db/test/run_all.py                      # 全部跑
    python db/test/run_all.py --only constraints   # 只跑约束层
    python db/test/run_all.py -k 读音              # 按关键字筛
    python db/test/run_all.py --update-baseline    # 改完 schema.sql 后重存结构基线

连接串取环境变量 DICT_DSN，缺省与 docker-compose 一致：
    host=127.0.0.1 port=5432 user=dict password=dict_dev_only dbname=dict

前置：库要按最新 schema.sql 建好（`docker compose down -v && docker compose up -d`）。
若对象层报「库里缺表」，先重建库——先别改基线，那正是这层要拦的东西。

退出码：0 全过；1 有失败；2 夹具或连接失败（CI 用它区分「测出错」与「测试失败」）。
"""
import argparse
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import harness
import objects
import constraints  # noqa: F401  导入即注册用例


def load_fixture(conn):
    path = os.path.join(HERE, "fixture.sql")
    with io.open(path, encoding="utf-8") as f:
        sql = f.read()
    cur = conn.cursor()
    try:
        cur.execute(sql)
    finally:
        cur.close()


def main():
    ap = argparse.ArgumentParser(description="方言辞典数据层测试")
    ap.add_argument("--update-baseline", action="store_true", help="把当前库结构存为新基线")
    ap.add_argument("--only", choices=["objects", "constraints"], help="只跑某一层")
    ap.add_argument("-k", "--keyword", help="只跑名字里含该关键字的用例")
    ap.add_argument("--no-fixture", action="store_true", help="不装夹具（只测空库结构）")
    args = ap.parse_args()

    harness.main_guard()

    if args.update_baseline:
        objects.update_baseline()
        return 0

    try:
        conn = harness.connect()
    except Exception as e:
        print("连不上库：%s" % e)
        print("  先 docker compose up -d，或设置 DICT_DSN。")
        return 2

    total_ok = total_fail = 0
    try:
        if args.only in (None, "objects"):
            print("\n[对象层] 库的结构与仓库是否一致")
            ok, fail = harness.run(conn, "objects", args.keyword)
            total_ok += ok
            total_fail += fail

        if args.only in (None, "constraints"):
            if not args.no_fixture:
                try:
                    load_fixture(conn)
                except Exception as e:
                    conn.rollback()
                    print("夹具加载失败：%s" % e)
                    print("  夹具没进去，后面所有约束用例都不可信，直接停。")
                    return 2
            print("\n[约束层] schema.sql 里的规则是否真的拦得住")
            ok, fail = harness.run(conn, "constraints", args.keyword)
            total_ok += ok
            total_fail += fail

        conn.rollback()
    finally:
        conn.close()

    print("\n%s  %d 通过 / %d 失败" % ("全部通过" if total_fail == 0 else "有失败", total_ok, total_fail))
    return 0 if total_fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
