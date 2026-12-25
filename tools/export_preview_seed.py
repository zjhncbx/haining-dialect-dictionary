# -*- coding: utf-8 -*-
"""把开发库里的真实条目导出成可在干净库复现的 SQL 快照，仅用于只读预览。

    python tools/export_preview_seed.py --target-dsn "..." --out db/demo/真实条目-预览.sql

源库来自 DICT_DSN（默认开发库）；目标库是执行完 schema.sql + seed/*.sql +
import.py 基础数据之后的干净库。所有指向基础表（辞典、地域、音系、中古音、
韵书）的外键 id 都按业务键重映射，因此两边自增序列起点不同也能导入。
正式编纂入口仍是填报表 + db/import_entries.py，本快照不进编纂流程。
"""
import argparse
import os
import sys

import psycopg2

DEFAULT_DSN = "host=127.0.0.1 port=5432 user=dict password=dict_dev_only dbname=dict"

# 按外键依赖顺序；内部主键（base_character / character / variant_reading / pron / meaning）
# 整批搬过去，保持原值不变
TABLES = [
    "dict_base_character",
    "dict_character",
    "dict_variant_reading",
    "dict_pron",
    "dict_pron_syllable",
    "dict_meaning",
    "dict_sentence",
]

# 表 → 列 → 目标基础表
FOREIGN_COLS = {
    "dict_base_character": {
        "rhyme_book_id": "rhyme_book",
        "mc_initial_id": "mc_phonology",
        "mc_final_id": "mc_phonology",
        "mc_tone_id": "mc_phonology",
    },
    "dict_character": {"dictionary_id": "dictionary"},
    "dict_variant_reading": {"dictionary_id": "dictionary"},
    "dict_pron": {"dictionary_id": "dictionary", "region_id": "region"},
    "dict_pron_syllable": {
        "dictionary_id": "dictionary",
        "initial_id": "phonology",
        "final_id": "phonology",
        "tone_id": "phonology",
        "sandhi_tone_id": "phonology",
    },
    "dict_meaning": {"dictionary_id": "dictionary"},
    "dict_sentence": {"dictionary_id": "dictionary"},
}


def rows(cur, sql, params=None):
    cur.execute(sql, params or [])
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def load_base(conn):
    cur = conn.cursor()
    out = {}
    out["dictionary"] = rows(cur, "SELECT id, slug FROM dict_dictionary")
    out["region"] = rows(cur, "SELECT id, dictionary_id, region_name_s, region_kind FROM dict_region")
    out["phonology"] = rows(
        cur,
        "SELECT id, dictionary_id, region_id, type, code FROM dict_phonology",
    )
    out["mc_phonology"] = rows(cur, "SELECT id, type, code FROM dict_mc_phonology")
    out["rhyme_book"] = rows(cur, "SELECT id, code FROM dict_rhyme_book")
    return out


def lit(v):
    """生成 UTF-8 安全的 SQL 字面量（本快照只含 text / text[] / 数值 / 布尔 / 时间）。"""
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, (list, tuple)):
        parts = []
        for x in v:
            if x is None:
                parts.append("NULL")
                continue
            s = str(x).replace("\\", "\\\\").replace('"', '\\"')
            if s == "" or s.upper() == "NULL" or any(ch in s for ch in ',{}" \\'):
                s = '"' + s + '"'
            parts.append(s)
        s = "{" + ",".join(parts) + "}"
        return "'" + s.replace("'", "''") + "'"
    return "'" + str(v).replace("'", "''") + "'"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source-dsn", default=os.environ.get("DICT_DSN", DEFAULT_DSN))
    ap.add_argument("--target-dsn", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    src = psycopg2.connect(args.source_dsn)
    dst = psycopg2.connect(args.target_dsn)
    sb, tb = load_base(src), load_base(dst)

    # 业务键 → 目标库 id；地域按 (辞典, 名称, 类别) 认，音系按「映射后的地域 + 类型 + 编号」认
    did = {r["slug"]: r["id"] for r in tb["dictionary"]}
    src_slug = {r["id"]: r["slug"] for r in sb["dictionary"]}
    region = {
        (did[src_slug[r["dictionary_id"]]], r["region_name_s"], r["region_kind"]): r["id"]
        for r in tb["region"]
    }
    src_region = {
        r["id"]: (src_slug[r["dictionary_id"]], r["region_name_s"], r["region_kind"])
        for r in sb["region"]
    }
    phon = {
        (r["dictionary_id"], r["region_id"], r["type"], r["code"]): r["id"]
        for r in tb["phonology"]
    }
    src_phon = {r["id"]: r for r in sb["phonology"]}
    mc = {(r["type"], r["code"]): r["id"] for r in tb["mc_phonology"]}
    rhyme = {r["code"]: r["id"] for r in tb["rhyme_book"]}

    def remap(kind, val):
        if val is None:
            return None
        if kind == "dictionary":
            return did[src_slug[val]]
        if kind == "region":
            s, name, rk = src_region[val]
            return region[(did[s], name, rk)]
        if kind == "phonology":
            r = src_phon[val]
            s = src_slug[r["dictionary_id"]]
            rid = region[(did[s], src_region[r["region_id"]][1], src_region[r["region_id"]][2])] if r["region_id"] else None
            return phon[(did[s], rid, r["type"], r["code"])]
        if kind == "mc_phonology":
            r = next(x for x in sb["mc_phonology"] if x["id"] == val)
            return mc[(r["type"], r["code"])]
        if kind == "rhyme_book":
            r = next(x for x in sb["rhyme_book"] if x["id"] == val)
            return rhyme[r["code"]]
        raise ValueError(kind)

    lines = [
        "-- 真实条目预览数据快照（从开发库导出，外键按业务键重映射，供 CI 复现只读预览）",
        "-- 正式编纂入口仍是填报表 + db/import_entries.py；本文件不进编纂流程",
        "-- 生成命令见 tools/export_preview_seed.py",
        "",
    ]
    cur = src.cursor()
    total = 0
    for table in TABLES:
        gen = {
            r["column_name"]
            for r in rows(
                cur,
                """SELECT column_name FROM information_schema.columns
                    WHERE table_schema = 'public' AND table_name = %s
                      AND is_generated = 'ALWAYS'""",
                [table],
            )
        }
        data = rows(cur, 'SELECT * FROM "%s" ORDER BY id' % table)
        if not data:
            continue
        cols = [c for c in data[0].keys() if c not in gen]
        fmap = FOREIGN_COLS.get(table, {})
        lines.append("-- %s (%d 行)" % (table, len(data)))
        for r in data:
            vals = [lit(remap(fmap[c], r[c]) if c in fmap else r[c]) for c in cols]
            lines.append(
                'INSERT INTO public.%s (%s) VALUES (%s);'
                % (table, ", ".join('"%s"' % c for c in cols), ", ".join(vals))
            )
            total += 1
        lines.append("")
    # 快照显式写入了 id：把 7 张表的自增序列推到当前最大值，
    # 后续测试夹具 / 正式录入再插入才不会撞主键
    lines.append("-- 显式写入 id 后推进自增序列")
    for table in TABLES:
        lines.append(
            "SELECT setval(pg_get_serial_sequence('%s', 'id'), (SELECT max(id) FROM %s));"
            % (table, table)
        )
    lines.append("")
    with open(args.out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("已导出 %d 行 → %s" % (total, args.out))
    src.close()
    dst.close()


if __name__ == "__main__":
    sys.exit(main())
