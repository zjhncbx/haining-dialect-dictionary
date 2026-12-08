# -*- coding: utf-8 -*-
"""测试小框架。

不用 pytest：志愿者 clone 下来只要装了 psycopg2 就能跑，不必先学一套测试工具。
三个职责：

1. 连库（DICT_DSN，缺省与 docker-compose 一致）。
2. 收集用例（@case 装饰器注册，按名字筛选）。
3. 提供 expect_error：**断言这条 SQL 必须被数据库拦下**。

第 3 条是这套测试的立身之本。schema.sql 里写了 329 个约束，光看代码看不出它们
是否真的在拦——`NOT NULL` 漏写、CHECK 写成恒真、触发器条件反了，建库一样成功。
只有真插一次违规数据、看它被拦，才算验过。

约定：
- 每个用例拿到一个 cursor，自己用 SAVEPOINT 包住写操作（用 `stage()`）。
  用例失败只回滚自己那一层，不影响后面的用例。
- 用例函数里不要 commit。框架在每条之后统一 ROLLBACK。
"""
import os
import sys

import psycopg2
from psycopg2.extensions import TRANSACTION_STATUS_INERROR

DEFAULT_DSN = "host=127.0.0.1 port=5432 user=dict password=dict_dev_only dbname=dict"

CASES = []


def case(name, group="default"):
    """注册一条用例。name 会出现在输出里，写成「做什么 → 期望什么」。"""
    def deco(fn):
        CASES.append((group, name, fn))
        return fn
    return deco


def dsn():
    return os.environ.get("DICT_DSN") or DEFAULT_DSN


def connect():
    conn = psycopg2.connect(dsn())
    conn.autocommit = False
    return conn


class Tx:
    """一条用例的沙箱：进入时开 SAVEPOINT，退出时回滚到它。

    数据库报错会让整个事务进入 aborted 状态，之后任何语句都报
    "current transaction is aborted"。所以每次「故意违规」都要能被单独撤销。

    名字用递增的 sp_N，不用固定名：SAVEPOINT 的名字是标识符，
    `case`、`check` 这类词会直接被解析器当成关键字报语法错。
    """

    _seq = [0]

    def __init__(self, cur):
        Tx._seq[0] += 1
        self.cur = cur
        self.name = "sp_%d" % Tx._seq[0]

    def __enter__(self):
        self.cur.execute("SAVEPOINT %s" % self.name)
        return self.cur

    def __exit__(self, exc_type, exc, tb):
        # 事务若已被判死（aborted），这条也会失败，交给上层处理
        try:
            self.cur.execute("ROLLBACK TO SAVEPOINT %s" % self.name)
        except psycopg2.Error:
            pass
        return False


def expect_error(cur, sql, params=None, code=None, hint=""):
    """执行一条 SQL，断言它必须报错。

    code 传 pgcode（如 '23514' 表示 CHECK 违反、'23505' 唯一、'23503' 外键），
    不传则任何错误都算通过。返回错误信息第一行，便于在失败信息里带上。
    """
    with Tx(cur):
        try:
            cur.execute(sql, params)
        except psycopg2.Error as e:
            got = e.pgcode
            if code and got != code:
                raise AssertionError(
                    "报错了但类型不对：期望 %s，实际 %s。%s" % (code, got, str(e).strip().splitlines()[0]))
            if hint and hint not in str(e):
                raise AssertionError(
                    "报错了但不是预期的约束：期望信息里含「%s」，实际「%s」"
                    % (hint, str(e).strip().splitlines()[0]))
            return str(e).strip().splitlines()[0]
    raise AssertionError("这条应当被拦下，实际执行成功了：%s" % sql.strip()[:80])


def expect_ok(cur, sql, params=None):
    """执行一条 SQL，断言它必须成功（用来验证「合法的也要能进去」）。"""
    with Tx(cur):
        cur.execute(sql, params)


def one(cur, sql, params=None):
    cur.execute(sql, params)
    row = cur.fetchone()
    return row[0] if row else None


def run(conn, only_group=None, keyword=None):
    """跑用例。**不提交、不整体回滚**——夹具挂在当前事务里，整体回滚会把它一起撤掉。

    单条用例的写入由 harness.Tx 的 SAVEPOINT 撤销，所以这里不需要 conn.rollback()。
    只有当某条用例把事务打到 aborted（说明它没用 Tx 包住写操作）时，才不得不整体回滚：
    那一刻夹具就没了，后面的用例没有意义，直接停。
    """
    ok = fail = 0
    for group, name, fn in CASES:
        if only_group and group != only_group:
            continue
        if keyword and keyword not in name:
            continue
        cur = conn.cursor()
        try:
            fn(cur)
            ok += 1
            print("  OK    %s" % name)
        except AssertionError as e:
            fail += 1
            print("  FAIL  %s\n          %s" % (name, e))
        except Exception as e:
            fail += 1
            print("  ERROR %s\n          %s: %s" % (name, type(e).__name__, e))
            if conn.get_transaction_status() == TRANSACTION_STATUS_INERROR:
                conn.rollback()
                print("          （事务已被打断，夹具丢失，后面的用例不再跑；修好这条再重跑）")
                break
        finally:
            cur.close()
    return ok, fail


def main_guard():
    """控制台若是 GBK，打印中文会抛 UnicodeEncodeError，这里降级成 ?。"""
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:
        pass
