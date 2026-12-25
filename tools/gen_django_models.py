"""从 db/schema.sql 生成 server/api/models.py（unmanaged 模型）。

用法：python tools/gen_django_models.py
字段类型、可空性、外键与表名全部以 schema.sql 为准，避免手抄漂移。
所有模型 managed=False：建表与约束仍由 schema.sql 唯一负责。
"""

import io
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "db" / "schema.sql"
OUT = ROOT / "server" / "api" / "models.py"

TYPE_MAP = {
    "bigserial": "BigAutoField",
    "bigint": "BigIntegerField",
    "int": "IntegerField",
    "smallint": "SmallIntegerField",
    "text": "TextField",
    "boolean": "BooleanField",
    "timestamptz": "DateTimeField",
    "timestamp": "DateTimeField",
    "date": "DateField",
    "jsonb": "JSONField",
    "numeric": "DecimalField",
}


def camel(name):
    return "".join(p.capitalize() for p in name.split("_"))


def parse_column(line):
    s = line.strip().rstrip(",")
    if not s or s.startswith("--") or s.startswith("CONSTRAINT") or s.startswith("UNIQUE") or s.startswith("PRIMARY"):
        return None
    m = re.match(r"([a-z_][a-z0-9_]*)\s+(bigserial|bigint|int|smallint|text\[\]|text|boolean|timestamptz|timestamp|date|jsonb|numeric)(\([^)]*\))?", s)
    if not m:
        return None
    name, typ, args = m.group(1), m.group(2), m.group(3) or ""
    return {
        "name": name,
        "type": typ,
        "args": args,
        "pk": typ == "bigserial",
        "not_null": "NOT NULL" in s,
        "generated": "GENERATED ALWAYS" in s,
        "fk": re.search(r"REFERENCES\s+([a-z_][a-z0-9_]*)\s*\(id\)", s),
        "raw": s,
    }


def field_expr(col):
    name = col["name"]
    kw = []
    if col["pk"]:
        return f"    {name} = models.BigAutoField(primary_key=True)"
    if col["type"] == "text[]":
        base = "models.ArrayField(models.TextField())"
    elif col["type"] == "numeric":
        parts = [x.strip() for x in col["args"].strip("()").split(",")]
        base = f"models.DecimalField(max_digits={parts[0]}, decimal_places={parts[1]})"
    else:
        base = f"models.{TYPE_MAP[col['type']]}()"
    if col["fk"] and not col["generated"]:
        target = camel(col["fk"].group(1))
        return (f"    {name} = models.ForeignKey('{target}', db_column='{name}', "
                f"on_delete=models.DO_NOTHING, related_name='+', "
                f"null={not col['not_null']}, blank={not col['not_null']})")
    if not col["not_null"]:
        kw.append("null=True")
        kw.append("blank=True")
    if kw:
        assert base.endswith(")")
        inner = base[:-1]
        sep = "" if inner.endswith("(") else ", "
        base = inner + sep + ", ".join(kw) + ")"
    return f"    {name} = {base}"


def main():
    text = io.open(SCHEMA, encoding="utf-8").read()
    tables = re.findall(r"CREATE TABLE ([a-z_][a-z0-9_]*) \((.*?)\n\);", text, re.S)
    out = [
        '"""自动生成，勿手改：python tools/gen_django_models.py"""',
        "from django.contrib.postgres.fields import ArrayField",
        "from django.db import models",
        "",
        "",
    ]
    # ArrayField 需要在使用前导入；这里统一用 django.contrib.postgres.fields.ArrayField
    for tname, body in tables:
        cols = [c for c in (parse_column(l) for l in body.splitlines()) if c]
        if not cols:
            continue
        out.append(f"class {camel(tname)}(models.Model):")
        for col in cols:
            line = field_expr(col)
            line = line.replace("models.ArrayField(", "ArrayField(")
            out.append(line)
        out.append("")
        out.append("    class Meta:")
        out.append(f"        db_table = '{tname}'")
        out.append("        managed = False")
        out.append("")
        out.append("")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    io.open(OUT, "w", encoding="utf-8", newline="\n").write("\n".join(out))
    print(f"generated {OUT}: {len(tables)} models")


if __name__ == "__main__":
    main()
