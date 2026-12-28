# -*- coding: utf-8 -*-
"""把只读接口的数据导出成静态 JSON，供 GitHub Pages 预览。

    python tools/export_static.py

直接调用 server/api/views.py 的读接口，不另写一套 SQL，保证预览与正式 API
字段、公开口径（契约 §1.10）、授权分级完全一致。输出到 web/public/static-data/。
"""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django  # noqa: E402

django.setup()

from django.db import connection  # noqa: E402
from rest_framework.request import Request  # noqa: E402
from rest_framework.test import APIRequestFactory  # noqa: E402

from api import views  # noqa: E402
from api.common import resolve_dictionary  # noqa: E402

OUT = ROOT / "web" / "public" / "static-data"
factory = APIRequestFactory()


def request(path="/"):
    return Request(factory.get(path))


def call(fn, *args, path="/"):
    # @api_view 内部会把 WSGIRequest 包成 DRF Request
    return fn(factory.get(path), *args).data


def summary_from_detail(d):
    variants = d.get("variants") or []
    readings = [r for v in variants for r in v["readings"]]
    meanings = [m for v in variants for m in v["meanings"]]
    if not readings and d.get("readings"):
        readings = d["readings"]
    if not meanings and d.get("meanings"):
        meanings = d["meanings"]
    meaning_pairs = [
        {"t": t, "s": s}
        for t, s in sorted({
            (m.get("meaning_main_t") or "", m.get("meaning_main_s") or "")
            for m in meanings
            if m.get("meaning_main_t") or m.get("meaning_main_s")
        })
    ]
    variant_chars = sorted({
        form
        for m in meanings
        for v in (m.get("variant_characters") or [])
        for form in (v.get("variant_character_t"), v.get("variant_character_s"))
        if form
    })
    return {
        "character_id": d["id"],
        "char_key": d["char_key"],
        "char_key_s": d["char_key_s"],
        "variant_characters": variant_chars,
        "meanings": meaning_pairs,
        "replace_character_t": d.get("replace_character_t"),
        "replace_character_s": d.get("replace_character_s"),
        "prons": sorted({r["roman_complete"] for r in readings if r.get("roman_complete")}),
        "character_type": d["character_type"],
        "homoform_order": d["homoform_order"],
        "homoform_count": d["homoform_count"],
        "char_origin_type": d["char_origin_type"],
        "borrow_method": d["borrow_method"],
        "section_name": d["section_name"],
        "pron_count": len(readings),
        "first_pron": readings[0]["roman_complete"] if readings else None,
        "first_meaning_t": meanings[0]["meaning_main_t"] if meanings else None,
        "first_meaning_s": meanings[0]["meaning_main_s"] if meanings else None,
        "matched_by": "exact",
    }


def dump(name, obj):
    (OUT / name).write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def main():
    d = resolve_dictionary(request("/"))
    with connection.cursor() as cur:
        cur.execute("SELECT id FROM dict_character WHERE dictionary_id = %s ORDER BY id", [d.id])
        all_ids = [r[0] for r in cur.fetchall()]
    visible = sorted(views.visible_character_ids(d.id, all_ids))

    (OUT / "entries").mkdir(parents=True, exist_ok=True)

    dump("dictionaries.json", call(views.dictionaries, path="/api/dictionaries"))
    dump("regions.json", call(views.regions, path="/api/regions"))

    summaries = []
    for cid in visible:
        detail = call(views.character_detail, cid, path=f"/api/characters/{cid}")
        dump(f"entries/{cid}.json", detail)
        summaries.append(summary_from_detail(detail))
    summaries.sort(key=lambda x: (x["char_key"], x["homoform_order"], x["character_id"]))
    dump("index.json", summaries)
    # 清掉已不再公开的旧条目文件（不删目录，避免误伤其它文件）
    keep = {str(cid) for cid in visible}
    for f in (OUT / "entries").glob("*.json"):
        if f.stem not in keep:
            f.unlink()
    print("静态预览数据已导出：%d 条条目 → %s" % (len(summaries), OUT))


if __name__ == "__main__":
    main()
