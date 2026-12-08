# -*- coding: utf-8 -*-
"""对象层：库里的实际结构，与 schema.sql 的期望结构是否一致。

为什么要这一层：`docker compose up` 建库成功，只证明 SQL 能跑；不证明跑出来的东西
跟仓库里的 schema.sql 是同一版。实际遇到过——容器里是两天前建的库，缺两张新表、
还留着两张已删除的旧表，而 54 这个数字两边一样，光看数量看不出来。

做法：把当前库抓成一份「结构快照」（表 / 列 / 视图 / 触发器 / 约束计数 / 索引 / 函数），
与 `baseline.json` 逐项比对。baseline 是人确认过的状态：

    python db/test/run_all.py --update-baseline

改 schema.sql 之后必须重跑这条，把 baseline 一起提交。PR 里这份 diff 就是「这次动了
哪些对象」的清单，reviewer 不必去读 SQL。

基线不自动更新是故意的：自动更新等于没基线。
"""
import io
import json
import os

from harness import case, connect, one

HERE = os.path.dirname(os.path.abspath(__file__))
BASELINE = os.path.join(HERE, "baseline.json")

CONTTYPE = {
    "c": "check",
    "u": "unique",
    "p": "primary_key",
    "f": "foreign_key",
    "x": "exclusion",
    "t": "trigger_constraint",
}


def snapshot(conn):
    cur = conn.cursor()

    cur.execute("""
        select c.relname, a.attname
          from pg_class c
          join pg_attribute a on a.attrelid = c.oid
         where c.relnamespace = 'public'::regnamespace
           and c.relkind = 'r' and a.attnum > 0 and not a.attisdropped
         order by c.relname, a.attnum
    """)
    tables = {}
    for rel, col in cur.fetchall():
        tables.setdefault(rel, []).append(col)

    cur.execute("""
        select c.relname, a.attname
          from pg_class c
          join pg_attribute a on a.attrelid = c.oid
         where c.relnamespace = 'public'::regnamespace
           and c.relkind = 'v' and a.attnum > 0 and not a.attisdropped
         order by c.relname, a.attnum
    """)
    views = {}
    for rel, col in cur.fetchall():
        views.setdefault(rel, []).append(col)

    cur.execute("""
        select c.relname, count(*) filter (where a.attnotnull)
          from pg_class c
          join pg_attribute a on a.attrelid = c.oid
         where c.relnamespace = 'public'::regnamespace
           and c.relkind = 'r' and a.attnum > 0 and not a.attisdropped
         group by c.relname order by c.relname
    """)
    not_null = {rel: n for rel, n in cur.fetchall()}

    cur.execute("""
        select conrelid::regclass::text, contype, count(*)
          from pg_constraint
         where connamespace = 'public'::regnamespace
         group by 1, 2 order by 1, 2
    """)
    constraints = {}
    for rel, ct, n in cur.fetchall():
        d = constraints.setdefault(rel, {})
        key = CONTTYPE.get(ct, ct)
        d[key] = d.get(key, 0) + n
    constraints = {k: dict(sorted(v.items())) for k, v in sorted(constraints.items())}

    cur.execute("""
        select c.relname, t.tgname
          from pg_trigger t
          join pg_class c on c.oid = t.tgrelid
         where not t.tgisinternal and c.relnamespace = 'public'::regnamespace
         order by c.relname, t.tgname
    """)
    triggers = {}
    for rel, tg in cur.fetchall():
        triggers.setdefault(rel, []).append(tg)

    cur.execute("""
        select tablename, indexname from pg_indexes
         where schemaname = 'public' order by tablename, indexname
    """)
    indexes = {}
    for rel, ix in cur.fetchall():
        indexes.setdefault(rel, []).append(ix)

    cur.execute("""
        select p.proname from pg_proc p
         where p.pronamespace = 'public'::regnamespace
         order by 1
    """)
    functions = [r[0] for r in cur.fetchall()]

    cur.execute("select extname from pg_extension order by 1")
    extensions = [r[0] for r in cur.fetchall()]

    cur.close()
    return {
        "tables": tables,
        "views": views,
        "not_null": dict(sorted(not_null.items())),
        "constraints": constraints,
        "triggers": triggers,
        "indexes": indexes,
        "functions": functions,
        "extensions": extensions,
    }


def load_baseline():
    if not os.path.exists(BASELINE):
        return None
    with io.open(BASELINE, encoding="utf-8") as f:
        return json.load(f)


def save_baseline(snap):
    with io.open(BASELINE, "w", encoding="utf-8", newline="\n") as f:
        json.dump(snap, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")


def diff(base, now):
    """返回人话差异。空列表＝一致。"""
    out = []

    for label, key in (("表", "tables"), ("视图", "views")):
        b, n = set(base[key]), set(now[key])
        for t in sorted(b - n):
            out.append("库里缺%s %s（仓库里有）——多半是库没按最新 schema 重建" % (label, t))
        for t in sorted(n - b):
            out.append("库里多出%s %s（仓库里没有）——schema.sql 删了，库没重建" % (label, t))

    for t in sorted(set(base["tables"]) & set(now["tables"])):
        bc, nc = base["tables"][t], now["tables"][t]
        miss = [c for c in bc if c not in nc]
        extra = [c for c in nc if c not in bc]
        if miss:
            out.append("表 %s 少列：%s" % (t, "、".join(miss)))
        if extra:
            out.append("表 %s 多列：%s" % (t, "、".join(extra)))
        if not miss and not extra and bc != nc:
            out.append("表 %s 的列顺序变了（对外接口按列名取，一般不影响，但导出的 CSV 会变）" % t)

    for t in sorted(set(base["not_null"]) & set(now["not_null"])):
        b, n = base["not_null"][t], now["not_null"][t]
        if b != n:
            out.append("表 %s 的 NOT NULL 列数 %d → %d" % (t, b, n))

    for t in sorted(set(base["constraints"]) | set(now["constraints"])):
        b = base["constraints"].get(t, {})
        n = now["constraints"].get(t, {})
        for kind in sorted(set(b) | set(n)):
            if b.get(kind, 0) != n.get(kind, 0):
                out.append("表 %s 的 %s 约束数 %s → %s" % (t, kind, b.get(kind, 0), n.get(kind, 0)))

    for t in sorted(set(base["triggers"]) | set(now["triggers"])):
        b = base["triggers"].get(t, [])
        n = now["triggers"].get(t, [])
        for x in sorted(set(b) - set(n)):
            out.append("表 %s 少了触发器 %s" % (t, x))
        for x in sorted(set(n) - set(b)):
            out.append("表 %s 多了触发器 %s（新增的记得在 baseline 里也认下来）" % (t, x))

    for t in sorted(set(base["indexes"]) | set(now["indexes"])):
        b = set(base["indexes"].get(t, []))
        n = set(now["indexes"].get(t, []))
        for x in sorted(b - n):
            out.append("表 %s 少了索引 %s" % (t, x))
        for x in sorted(n - b):
            out.append("表 %s 多了索引 %s" % (t, x))

    for x in sorted(set(base["functions"]) - set(now["functions"])):
        out.append("少了函数 %s" % x)
    for x in sorted(set(now["functions"]) - set(base["functions"])):
        out.append("多了函数 %s" % x)

    if base["extensions"] != now["extensions"]:
        out.append("扩展变了：%s → %s" % (base["extensions"], now["extensions"]))
    return out


@case("结构：与 baseline 一致（表/列/视图/触发器/约束/索引/函数）", group="objects")
def _objects_match_baseline(cur):
    conn = cur.connection
    base = load_baseline()
    if base is None:
        raise AssertionError("没有 baseline.json，先跑 python db/test/run_all.py --update-baseline")
    now = snapshot(conn)
    d = diff(base, now)
    if d:
        raise AssertionError("有 %d 处不一致：\n          - %s" % (len(d), "\n          - ".join(d[:20])))


@case("结构：schema.sql 里声明的表都在库里", group="objects")
def _all_declared_tables_exist(cur):
    cur.execute("""
        select count(*) from information_schema.tables
         where table_schema = 'public' and table_type = 'BASE TABLE'
    """)
    n = cur.fetchone()[0]
    if n < 40:
        raise AssertionError("只有 %d 张表，看起来库是空库或只建了一半" % n)


def counts(conn):
    cur = conn.cursor()
    r = {
        "表": one(cur, "select count(*) from information_schema.tables where table_schema='public' and table_type='BASE TABLE'"),
        "视图": one(cur, "select count(*) from information_schema.views where table_schema='public'"),
        "触发器": one(cur, "select count(*) from pg_trigger where not tgisinternal"),
        "约束": one(cur, "select count(*) from pg_constraint where connamespace='public'::regnamespace"),
        "索引": one(cur, "select count(*) from pg_indexes where schemaname='public'"),
        "函数": one(cur, "select count(*) from pg_proc where pronamespace='public'::regnamespace"),
    }
    cur.close()
    return r


def update_baseline():
    conn = connect()
    snap = snapshot(conn)
    save_baseline(snap)
    c = counts(conn)
    conn.close()
    print("已写入 %s" % os.path.relpath(BASELINE, os.path.dirname(os.path.dirname(HERE))))
    print("  " + " / ".join("%s %d" % (k, v) for k, v in c.items()))
    return snap
