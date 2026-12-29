"""0.3 只读切片：健康、辞典、地域树、有效音系、词头检索、条目详情。

字段命名遵守契约 §1.6：叶子字段照抄 db/schema.sql 列名。
"""
from django.conf import settings
from django.db import connection
from django.middleware.csrf import get_token
from rest_framework.decorators import api_view
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response

from .common import ApiError, iso, normalize_key, resolve_dictionary

GAP_CODE = {
    "文献": "mismatch_document",
    "田野": "mismatch_fieldwork",
    "本站首发": "mismatch_original",
}
PUBLIC_REVISION = ("已通过", "存疑")
PUBLIC_CHARACTER = ("正常", "存疑")


def fetch(sql, params=None):
    with connection.cursor() as cur:
        cur.execute(sql, params or [])
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]


def paginate(rows, request, page_size=20):
    class P(PageNumberPagination):
        default_page_size = page_size
        max_page_size = 100

        def get_page_size(self, req):
            raw = req.query_params.get("page_size")
            if raw is None:
                return self.default_page_size
            try:
                n = int(raw)
            except ValueError:
                raise ApiError("bad_request", "page_size 必须是正整数")
            if n < 1 or n > self.max_page_size:
                raise ApiError("validation_failed", "page_size 范围为 1–100", {"page_size": "1–100"})
            return n

    p = P()
    page = p.paginate_queryset(rows, request, view=None)
    return p.get_paginated_response(page)


@api_view(["GET"])
def health(request):
    get_token(request)  # 首次访问下发 csrftoken cookie，供登录与后续写接口双提交校验（契约 §1.3）
    try:
        with connection.cursor() as cur:
            cur.execute("SELECT count(*) FROM dict_dictionary")
            n = cur.fetchone()[0]
        return Response({"db": "ok", "version": settings.API_VERSION, "dictionaries": n})
    except Exception as exc:  # 健康检查是唯一连库不通也要回话的接口（契约 §3.1）
        return Response({"db": "error", "detail": str(exc)}, status=503)


@api_view(["GET"])
def base_characters(request):
    """已通过的底层字位检索，供条目录入时选择 base_character_id（0.3）。"""
    q = (request.query_params.get("q") or "").strip()
    params = []
    where = ["status = '已通过'"]
    if q:
        where.append("(char_t = %s OR char_s = %s OR char_t LIKE %s OR char_s LIKE %s)")
        params.extend([q, q, q + "%", q + "%"])
    rows = fetch(
        f"""SELECT id, char_t, char_s, list_section, list_order, status
              FROM dict_base_character
             WHERE {' AND '.join(where)}
             ORDER BY list_section NULLS LAST, list_order NULLS LAST, id
             LIMIT 50""",
        params,
    )
    return Response({"count": len(rows), "results": rows})


@api_view(["GET"])
def dictionaries(request):
    d = resolve_dictionary(request)
    rows = fetch(
        """SELECT d.*,
                  (SELECT count(*) FROM dict_region r
                    WHERE r.dictionary_id = d.id AND r.region_kind = '方言点') AS point_count
             FROM dict_dictionary d WHERE d.id = %s""",
        [d.id],
    )
    results = [
        {
            "id": r["id"], "slug": r["slug"],
            "name_t": r["name_t"], "name_s": r["name_s"],
            "intro_t": r["intro_t"], "intro_s": r["intro_s"],
            "license_code": r["license_code"],
            "allow_submission": r["allow_submission"],
            "point_count": r["point_count"],
        }
        for r in rows
    ]
    return Response({"results": results})


@api_view(["GET"])
def regions(request):
    d = resolve_dictionary(request)
    rows = fetch(
        """SELECT id, parent_id, region_name_t, region_name_s, region_kind, depth,
                  longitude, latitude
             FROM dict_region WHERE dictionary_id = %s ORDER BY id""",
        [d.id],
    )
    nodes = {}
    for r in rows:
        nodes[r["id"]] = {
            "id": r["id"],
            "region_name_t": r["region_name_t"],
            "region_name_s": r["region_name_s"],
            "region_kind": r["region_kind"],
            "depth": r["depth"],
            "can_hold_pron": r["region_kind"] == "方言点",
            "longitude": float(r["longitude"]) if r["longitude"] is not None else None,
            "latitude": float(r["latitude"]) if r["latitude"] is not None else None,
            "children": [],
        }
    roots = []
    for r in rows:
        node = nodes[r["id"]]
        parent = nodes.get(r["parent_id"])
        if parent is not None:
            parent["children"].append(node)
        else:
            roots.append(node)
    return Response({"results": roots})


@api_view(["GET"])
def region_phonology(request, region_id):
    d = resolve_dictionary(request)
    reg = fetch(
        "SELECT id, region_name_t, region_name_s FROM dict_region WHERE id = %s AND dictionary_id = %s",
        [region_id, d.id],
    )
    if not reg:
        raise ApiError("not_found", f"地域 {region_id} 不存在")
    rows = fetch(
        """SELECT type, code, name_t, name_s, ipa, tone_value, sort_order, is_overridden
             FROM v_phonology_effective
            WHERE dictionary_id = %s AND region_id = %s AND is_active
            ORDER BY type, sort_order, code""",
        [d.id, region_id],
    )
    groups = {"声母": [], "韵母": [], "调类": []}
    for r in rows:
        if r["type"] not in groups:
            continue
        groups[r["type"]].append({
            "code": r["code"], "name_t": r["name_t"], "name_s": r["name_s"],
            "ipa": r["ipa"], "tone_value": r["tone_value"],
            "roman": r["code"], "sort_order": r["sort_order"],
            "is_overridden": r["is_overridden"],
        })
    return Response({
        "region": reg[0],
        "initials": groups["声母"],
        "finals": groups["韵母"],
        "tones": groups["调类"],
        "counts": {"initials": len(groups["声母"]), "finals": len(groups["韵母"]), "tones": len(groups["调类"])},
    })


def visible_character_ids(dictionary_id, ids):
    """契约 §1.10：有修订时按最新修订状态；历史导入条目无修订时按条目 status。"""
    if not ids:
        return set()
    placeholders = ",".join(["%s"] * len(ids))
    rows = fetch(
        f"""SELECT c.id, c.status,
                   (SELECT r.status FROM dict_revision r
                     WHERE r.character_id = c.id ORDER BY r.version_no DESC LIMIT 1) AS rev_status
              FROM dict_character c WHERE c.id IN ({placeholders}) AND c.dictionary_id = %s""",
        list(ids) + [dictionary_id],
    )
    return {
        r["id"] for r in rows
        if ((r["rev_status"] is None and r["status"] in PUBLIC_CHARACTER) or r["rev_status"] in PUBLIC_REVISION)
    }


@api_view(["GET"])
def character_list(request):
    return _character_list_body(request)


def _character_list_body(request):
    """只读列表主体；供 write_views.characters 在 DRF Request 上复用，避免二次包装。"""
    d = resolve_dictionary(request)
    q = request.query_params.get("q", "")
    if not q.strip():
        raise ApiError("bad_request", "q 不能为空")
    mode = request.query_params.get("mode", "headword")
    if mode != "headword":
        raise ApiError("not_implemented", f"检索模式 {mode} 尚未实现（0.3 只做 headword）")
    ctype = request.query_params.get("character_type")
    if ctype and ctype not in ("单字", "多字"):
        raise ApiError("validation_failed", "character_type 只接受 单字 / 多字", {"character_type": "单字 / 多字"})
    scope = request.query_params.get("scope", "entry")
    if scope not in ("entry", "meaning"):
        raise ApiError("validation_failed", "scope 只接受 entry / meaning", {"scope": "entry / meaning"})

    key = normalize_key(q)
    if not key:
        raise ApiError("bad_request", "q 归整后为空")
    like = key.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    contains = "%" + like[:-1] + "%"
    base_select = """SELECT c.id, c.char_key, c.char_key_s, c.replace_character_t, c.replace_character_s,
                  c.character_type, c.homoform_order,
                  c.char_origin_type, c.borrow_method,
                  (SELECT array_agg(DISTINCT p.roman_complete) FROM dict_variant_reading vr
                     JOIN dict_pron p ON p.variant_reading_id = vr.id
                    WHERE vr.character_id = c.id) AS prons,
                  (SELECT count(*) FROM dict_character hc
                    WHERE hc.dictionary_id = c.dictionary_id AND hc.char_key = c.char_key) AS homoform_count,
                  c.section_name,
                  (SELECT count(*) FROM dict_variant_reading vr
                     JOIN dict_pron p ON p.variant_reading_id = vr.id
                    WHERE vr.character_id = c.id) AS pron_count,
                  (SELECT p.roman_complete FROM dict_variant_reading vr
                     JOIN dict_pron p ON p.variant_reading_id = vr.id
                    WHERE vr.character_id = c.id
                    ORDER BY vr.variant_reading_serial, p.region_id, p.pron_serial LIMIT 1) AS first_pron,
                  (SELECT m.meaning_main_t FROM dict_variant_reading vr
                     JOIN dict_meaning m ON m.variant_reading_id = vr.id
                    WHERE vr.character_id = c.id
                    ORDER BY vr.variant_reading_serial, m.meaning_serial LIMIT 1) AS first_meaning_t,
                  (SELECT m.meaning_main_s FROM dict_variant_reading vr
                     JOIN dict_meaning m ON m.variant_reading_id = vr.id
                    WHERE vr.character_id = c.id
                    ORDER BY vr.variant_reading_serial, m.meaning_serial LIMIT 1) AS first_meaning_s,
                  (SELECT array_agg(DISTINCT v.variant_character_t || '|' || coalesce(v.variant_character_s, ''))
                     FROM dict_variant_character v
                     JOIN dict_meaning m ON m.id = v.meaning_id
                     JOIN dict_variant_reading vr ON vr.id = m.variant_reading_id
                    WHERE vr.character_id = c.id) AS variant_chars"""
    if scope == "meaning":
        sql = base_select + """,
                  (SELECT array_agg(DISTINCT m.meaning_main_t || '|' || coalesce(m.meaning_main_s, ''))
                     FROM dict_variant_reading vr
                     JOIN dict_meaning m ON m.variant_reading_id = vr.id
                    WHERE vr.character_id = c.id
                      AND (m.meaning_main_t = %s OR m.meaning_main_s = %s
                           OR lower(m.meaning_main_t) LIKE %s ESCAPE '\\'
                           OR lower(m.meaning_main_s) LIKE %s ESCAPE '\\')) AS matched_meanings
             FROM dict_character c
            WHERE c.dictionary_id = %s
              AND EXISTS (
                SELECT 1 FROM dict_variant_reading vr
                  JOIN dict_meaning m ON m.variant_reading_id = vr.id
                 WHERE vr.character_id = c.id
                   AND (m.meaning_main_t = %s OR m.meaning_main_s = %s
                        OR lower(m.meaning_main_t) LIKE %s ESCAPE '\\'
                        OR lower(m.meaning_main_s) LIKE %s ESCAPE '\\')
              )
            ORDER BY CASE WHEN EXISTS (
                SELECT 1 FROM dict_variant_reading vr
                  JOIN dict_meaning m ON m.variant_reading_id = vr.id
                 WHERE vr.character_id = c.id
                   AND (m.meaning_main_t = %s OR m.meaning_main_s = %s)
              ) THEN 0 ELSE 1 END,
                     c.character_type DESC, c.section_order NULLS LAST, c.homoform_order, c.id"""
        params = [key, key, contains, contains, d.id, key, key, contains, contains, key, key]
    else:
        sql = base_select + """, NULL::text[] AS matched_meanings
             FROM dict_character c
            WHERE c.dictionary_id = %s
              AND (c.char_key = %s OR c.char_key_s = %s
                   OR c.replace_character_t = %s OR c.replace_character_s = %s
                   OR c.char_key LIKE %s ESCAPE '\\' OR c.char_key_s LIKE %s ESCAPE '\\'
                   OR c.replace_character_t LIKE %s ESCAPE '\\' OR c.replace_character_s LIKE %s ESCAPE '\\'
                   OR EXISTS (
                     SELECT 1 FROM dict_variant_reading vr
                       JOIN dict_pron p ON p.variant_reading_id = vr.id
                      WHERE vr.character_id = c.id
                        AND (regexp_replace(lower(coalesce(p.roman_complete, '')), '\\s+', '', 'g') LIKE %s ESCAPE '\\'
                          OR regexp_replace(regexp_replace(lower(coalesce(p.roman_complete, '')), '\\s+', '', 'g'), '[0-9]', '', 'g') LIKE %s ESCAPE '\\')
                   )
                   OR EXISTS (
                     SELECT 1 FROM dict_variant_character v
                       JOIN dict_meaning m ON m.id = v.meaning_id
                       JOIN dict_variant_reading vr ON vr.id = m.variant_reading_id
                      WHERE vr.character_id = c.id
                        AND (v.variant_character_t = %s OR v.variant_character_s = %s
                             OR v.variant_character_t LIKE %s ESCAPE '\\'
                             OR v.variant_character_s LIKE %s ESCAPE '\\')
                   ))
            ORDER BY CASE WHEN c.char_key = %s OR c.char_key_s = %s
                            OR c.replace_character_t = %s OR c.replace_character_s = %s
                            OR EXISTS (
                              SELECT 1 FROM dict_variant_character v
                                JOIN dict_meaning m ON m.id = v.meaning_id
                                JOIN dict_variant_reading vr ON vr.id = m.variant_reading_id
                               WHERE vr.character_id = c.id
                                 AND (v.variant_character_t = %s OR v.variant_character_s = %s)
                            ) THEN 0 ELSE 1 END,
                     c.character_type DESC, c.section_order NULLS LAST, c.homoform_order, c.id"""
        params = [d.id, key, key, key, key, like, like, like, like, like, like,
                  key, key, like, like, key, key, key, key, key, key]
    rows = fetch(sql, params)
    if ctype:
        rows = [r for r in rows if r["character_type"] == ctype]
    visible = visible_character_ids(d.id, [r["id"] for r in rows])
    results = []
    for r in rows:
        if r["id"] not in visible:
            continue
        prons = [normalize_key(p or "") for p in (r["prons"] or [])]
        pinyin_exact = any(
            p == key or "".join(ch for ch in p if not ch.isdigit()) == key for p in prons
        )
        variants = sorted({
            part
            for pair in (r["variant_chars"] or [])
            for part in pair.split("|")
            if part
        })
        variant_exact = any(normalize_key(v) == key for v in variants)
        pairs = [
            {"t": t, "s": s}
            for pair in (r["matched_meanings"] or [])
            if pair
            for t, _, s in [pair.partition("|")]
        ]
        if scope == "meaning":
            meaning_hits = [
                m for m in pairs
                if any(key in normalize_key(m[f]) for f in ("t", "s"))
            ]
            if not meaning_hits:
                continue
            matched_meanings = meaning_hits
            exact = any(normalize_key(m[f]) == key for m in meaning_hits for f in ("t", "s"))
        else:
            matched_meanings = []
            exact = (
                r["char_key"] == key or r["char_key_s"] == key
                or normalize_key(r["replace_character_t"] or "") == key
                or normalize_key(r["replace_character_s"] or "") == key
                or variant_exact
                or pinyin_exact
            )
        results.append({
            "character_id": r["id"],
            "char_key": r["char_key"],
            "char_key_s": r["char_key_s"],
            "variant_characters": variants,
            "matched_meanings": matched_meanings,
            "character_type": r["character_type"],
            "homoform_order": r["homoform_order"],
            "homoform_count": r["homoform_count"],
            "char_origin_type": r["char_origin_type"],
            "borrow_method": r["borrow_method"],
            "section_name": r["section_name"],
            "pron_count": r["pron_count"],
            "first_pron": r["first_pron"],
            "first_meaning_t": r["first_meaning_t"],
            "first_meaning_s": r["first_meaning_s"],
            "matched_by": "exact" if exact else "prefix",
        })
    # 拼音精确命中与字头/替代字精确命中同级，稳定排在前
    results.sort(key=lambda x: 0 if x["matched_by"] == "exact" else 1)
    return paginate(results, request)


def license_level(doc):
    """§6.4.1 授权分级：仅参考/仅格式 → L1；全文可引 → L2，有外链 → L3。"""
    if doc["license_scope"] == "全文引用" and doc["license_type"] in ("已授权", "公有领域"):
        return "L3" if doc.get("source_url") else "L2"
    return "L1"


def citation_label(cit):
    if cit["page_from"] is None:
        return f"《{cit['title']}》"
    to = cit["page_to"]
    page = f"p.{cit['page_from']}" if to is None or to == cit["page_from"] else f"p.{cit['page_from']}–{to}"
    return f"《{cit['title']}》{page}"


def build_source(pron, citations, corpus):
    parts = []
    for c in citations:
        parts.append("引自" + citation_label(c))
    for cp in corpus:
        when = str(cp["recorded_at"].year) if cp.get("recorded_at") else "田野"
        region = cp.get("region_name_s") or ""
        span = ""
        if cp.get("time_start_ms") is not None:
            span = f" {cp['time_start_ms'] // 1000}:{cp['time_start_ms'] % 1000:02d}"
        parts.append(f"据 {when} {region}录音{span}")
    if parts:
        return {"label": "；".join(parts), "gap": None, "citations": citations, "corpus": corpus}
    st = pron["source_type"]
    if st == "待考":
        return {"label": "来源待考", "gap": "no_evidence", "citations": [], "corpus": []}
    # 声明了凭据类型却查不到，公开页留空、不显示占位（契约 §3.6）
    return {"label": "", "gap": GAP_CODE.get(st), "citations": [], "corpus": []}


def compose_ipa(pron, syllables, phon_map):
    if pron["ipa"]:
        return pron["ipa"]
    if not syllables:
        return None
    chunks = []
    for s in syllables:
        if s["ipa"]:
            chunks.append(s["ipa"])
            continue
        ini = phon_map.get(s["initial_id"], {}).get("ipa") or ""
        fin = phon_map.get(s["final_id"], {}).get("ipa") or ""
        tone = phon_map.get(s["tone_id"], {}).get("tone_value") or ""
        chunk = ini + fin
        if s["sandhi_value"]:
            chunk += "⁻" + s["sandhi_value"]
        elif tone:
            chunk += tone
        chunks.append(chunk)
    return " ".join(chunks) if any(chunks) else None


def iso_pair(row, prefix):
    """把成对文本字段与其核对状态一起返回（契约 §1.7）。"""
    out = {}
    for suffix in ("t", "s"):
        key = f"{prefix}_{suffix}"
        out[key] = row.get(key)
        if f"{key}_status" in row:
            out[f"{key}_status"] = row.get(f"{key}_status")
    return out


@api_view(["GET"])
def character_detail(request, character_id):
    d = resolve_dictionary(request)
    base = fetch(
        """SELECT c.*, rev.status AS rev_status,
                  (SELECT count(*) FROM dict_character hc
                    WHERE hc.dictionary_id = c.dictionary_id AND hc.char_key = c.char_key) AS homoform_count,
                  b.char_t AS b_char_t, b.char_s AS b_char_s,
                  b.unicode_codepoint, b.list_section, b.list_order,
                  b.mc_status, b.rhyme_book_id, b.rhyme_scheme,
                  b.mc_initial_id, b.mc_final_id, b.mc_tone_id,
                  b.from_char_t, b.from_base_id, b.searched_scope, b.mc_text,
                  b.variant_t, b.variant_s, b.ancient_t, b.ancient_s,
                  b.putonghua_pron, b.putonghua_meaning,
                  rb.name_t AS rhyme_book_t, rb.name_s AS rhyme_book_s
             FROM dict_character c
             LEFT JOIN LATERAL (
               SELECT status FROM dict_revision r
                WHERE r.character_id = c.id ORDER BY r.version_no DESC LIMIT 1
             ) rev ON true
             LEFT JOIN dict_base_character b ON b.id = c.base_character_id
             LEFT JOIN dict_rhyme_book rb ON rb.id = b.rhyme_book_id
            WHERE c.id = %s AND c.dictionary_id = %s""",
        [character_id, d.id],
    )
    if not base:
        raise ApiError("not_found", f"条目 {character_id} 不存在")
    c = base[0]
    if not ((c["rev_status"] is None and c["status"] in PUBLIC_CHARACTER) or c["rev_status"] in PUBLIC_REVISION):
        raise ApiError("not_found", f"条目 {character_id} 不存在")

    # 2) 分类
    categories = fetch(
        """SELECT cat.id, cat.name_t, cat.name_s FROM dict_category cat
             JOIN dict_character_category cc ON cc.category_id = cat.id
            WHERE cc.character_id = %s ORDER BY cat.sort_order, cat.id""",
        [character_id],
    )
    # 3) 异读
    vr_rows = fetch(
        """SELECT id, variant_reading_serial, variant_reading_type, note_t, note_s,
                  note_t_status, note_s_status, source_type, source_note
             FROM dict_variant_reading WHERE character_id = %s
            ORDER BY variant_reading_serial""",
        [character_id],
    )
    vr_ids = [r["id"] for r in vr_rows]
    # 4) 读音 + 地域 + 音节（一次拉平）
    pron_rows, syl_by_pron = [], {}
    if vr_ids:
        ph = ",".join(["%s"] * len(vr_ids))
        flat = fetch(
            f"""SELECT p.*, r.region_name_t, r.region_name_s,
                       s.id AS syl_id, s.seq AS syl_seq, s.surface_t AS syl_surface_t,
                       s.surface_s AS syl_surface_s, s.ipa AS syl_ipa,
                       s.initial_id, s.final_id, s.tone_id, s.sandhi_tone_id,
                       s.sandhi_value, s.roman AS syl_roman
                  FROM dict_pron p
                  JOIN dict_region r ON r.id = p.region_id
             LEFT JOIN dict_pron_syllable s ON s.pron_id = p.id
                 WHERE p.variant_reading_id IN ({ph})
                 ORDER BY p.variant_reading_id, p.region_id, p.pron_serial, s.seq""",
            vr_ids,
        )
        seen_pid = set()
        for r in flat:
            if r["id"] not in seen_pid:
                seen_pid.add(r["id"])
                pron_rows.append(r)
                syl_by_pron[r["id"]] = []
            if r["syl_id"] is not None:
                syl_by_pron[r["id"]].append({
                    "seq": r["syl_seq"],
                    "surface_t": r["syl_surface_t"], "surface_s": r["syl_surface_s"],
                    "ipa": r["syl_ipa"], "initial_id": r["initial_id"], "final_id": r["final_id"],
                    "tone_id": r["tone_id"], "sandhi_tone_id": r["sandhi_tone_id"],
                    "sandhi_value": r["sandhi_value"], "roman": r["syl_roman"],
                })
    # 5) 释义 + 例句 + 其他写法（一次拉平）
    meaning_rows, sent_by_mid, var_by_mid = [], {}, {}
    if vr_ids:
        ph = ",".join(["%s"] * len(vr_ids))
        flat = fetch(
            f"""SELECT m.*,
                       sn.id AS sn_id, sn.sentence_serial, sn.sentence_type,
                       sn.sentence_main_t, sn.sentence_main_s,
                       sn.sentence_main_t_status, sn.sentence_main_s_status,
                       sn.explanation_t, sn.explanation_s,
                       vc.id AS vc_id, vc.variant_character_t, vc.variant_character_s, vc.note AS vc_note
                  FROM dict_meaning m
             LEFT JOIN dict_sentence sn ON sn.meaning_id = m.id
             LEFT JOIN dict_variant_character vc ON vc.meaning_id = m.id
                 WHERE m.variant_reading_id IN ({ph})
                 ORDER BY m.variant_reading_id, m.meaning_serial, sn.sentence_serial, vc.variant_character_serial""",
            vr_ids,
        )
        seen_m, seen_s, seen_v = set(), set(), set()
        for r in flat:
            if r["id"] not in seen_m:
                seen_m.add(r["id"])
                meaning_rows.append(r)
                sent_by_mid[r["id"]] = []
                var_by_mid[r["id"]] = []
            if r["sn_id"] is not None and r["sn_id"] not in seen_s:
                seen_s.add(r["sn_id"])
                sent_by_mid[r["id"]].append(r)
            if r["vc_id"] is not None and r["vc_id"] not in seen_v:
                seen_v.add(r["vc_id"])
                var_by_mid[r["id"]].append(r)
    # 6) 书证引用 + 语料关联
    all_targets = vr_ids + [r["id"] for r in pron_rows] + [r["id"] for r in meaning_rows] + [character_id]
    citations_by_target = {}
    if all_targets:
        ph = ",".join(["%s"] * len(all_targets))
        cit_rows = fetch(
            f"""SELECT ci.target_type, ci.target_id, ci.page_from, ci.page_to,
                       ci.quote_type, ci.excerpt, ci.note, ci.sort_order,
                       d.code, d.title, d.license_type, d.license_scope, d.source_url
                  FROM dict_citation ci JOIN dict_document d ON d.id = ci.document_id
                 WHERE ci.target_type IN ('条目','读音','释义','例句') AND ci.target_id IN ({ph})
                 ORDER BY ci.sort_order, ci.id""",
            all_targets,
        )
        for r in cit_rows:
            level = license_level(r)
            item = {
                "code": r["code"], "title": r["title"],
                "page_from": r["page_from"], "page_to": r["page_to"],
                "quote_type": r["quote_type"], "license_level": level,
            }
            if level != "L1":
                item["excerpt"] = r["excerpt"]
            if level == "L3":
                item["source_url"] = r["source_url"]
            citations_by_target.setdefault((r["target_type"], r["target_id"]), []).append(item)
    corpus_by_pron = {}
    pron_ids = [r["id"] for r in pron_rows]
    if pron_ids:
        ph = ",".join(["%s"] * len(pron_ids))
        cp_rows = fetch(
            f"""SELECT pc.pron_id, pc.time_start_ms, pc.time_end_ms, pc.is_primary,
                       co.recorded_at, co.audio_url, r.region_name_s
                  FROM dict_pron_corpus pc
                  JOIN dict_corpus co ON co.id = pc.corpus_id
             LEFT JOIN dict_region r ON r.id = co.region_id
                 WHERE pc.pron_id IN ({ph})
                 ORDER BY pc.sort_order""",
            pron_ids,
        )
        for r in cp_rows:
            item = {
                "recorded_at": iso(r["recorded_at"]),
                "audio_url": r["audio_url"],
                "region_name_s": r["region_name_s"],
                "time_start_ms": r["time_start_ms"],
                "time_end_ms": r["time_end_ms"],
                "is_primary": r["is_primary"],
            }
            corpus_by_pron.setdefault(r["pron_id"], []).append(item)

    # 示范音频：主音频排最前（dict_pron_audio）；0.3 只标明有无与主音频，播放地址留给 0.4
    audio_by_pron = {}
    if pron_ids:
        ph = ",".join(["%s"] * len(pron_ids))
        a_rows = fetch(
            f"""SELECT pa.pron_id, a.id, a.duration_ms, a.mime_type, a.recorded_at,
                       pa.is_primary, pa.sort_order
                  FROM dict_pron_audio pa
                  JOIN dict_reference_audio a ON a.id = pa.audio_id
                 WHERE pa.pron_id IN ({ph})
                 ORDER BY pa.pron_id, pa.is_primary DESC, pa.sort_order, a.id""",
            pron_ids,
        )
        for r in a_rows:
            audio_by_pron.setdefault(r["pron_id"], []).append({
                "id": r["id"], "duration_ms": r["duration_ms"],
                "mime_type": r["mime_type"], "recorded_at": iso(r["recorded_at"]),
                "is_primary": r["is_primary"], "sort_order": r["sort_order"],
            })

    # 需要拼 IPA 时才查音系表
    phon_map = {}
    if any(not r["ipa"] and syl_by_pron.get(r["id"]) for r in pron_rows):
        ids = {x for syls in syl_by_pron.values() for s in syls for x in (s["initial_id"], s["final_id"], s["tone_id"]) if x}
        if ids:
            ph = ",".join(["%s"] * len(ids))
            for r in fetch(f"SELECT id, ipa, tone_value FROM dict_phonology WHERE id IN ({ph})", list(ids)):
                phon_map[r["id"]] = r

    prons_by_vr = {}
    for r in pron_rows:
        prons_by_vr.setdefault(r["variant_reading_id"], []).append({
            "id": r["id"], "pron_serial": r["pron_serial"],
            "roman_complete": r["roman_complete"], "roman_no_tone": r["roman_no_tone"],
            "ipa": compose_ipa(r, syl_by_pron.get(r["id"], []), phon_map),
            "region": {"id": r["region_id"], "region_name_t": r["region_name_t"], "region_name_s": r["region_name_s"]},
            "note_t": r["note_t"], "note_s": r["note_s"],
            "note_t_status": r["note_t_status"], "note_s_status": r["note_s_status"],
            "source_type": r["source_type"], "source_note": r["source_note"],
            "source": build_source(
                r,
                citations_by_target.get(("读音", r["id"]), []),
                corpus_by_pron.get(r["id"], []),
            ),
            "audios": audio_by_pron.get(r["id"], []),
        })
    meanings_by_vr = {}
    for m in meaning_rows:
        meanings_by_vr.setdefault(m["variant_reading_id"], []).append({
            "id": m["id"], "meaning_serial": m["meaning_serial"],
            "meaning_class": m["meaning_class"],
            **iso_pair(m, "meaning_main"),
            "source_type": m["source_type"], "source_note": m["source_note"],
            "citations": citations_by_target.get(("释义", m["id"]), []),
            "sentences": [
                {
                    "id": s["sn_id"], "sentence_serial": s["sentence_serial"],
                    "sentence_type": s["sentence_type"],
                    **{k: s[k] for k in ("sentence_main_t", "sentence_main_s",
                                         "sentence_main_t_status", "sentence_main_s_status",
                                         "explanation_t", "explanation_s")},
                }
                for s in sent_by_mid.get(m["id"], [])
            ],
            "variant_characters": [
                {"variant_character_t": v["variant_character_t"],
                 "variant_character_s": v["variant_character_s"], "note": v["vc_note"]}
                for v in var_by_mid.get(m["id"], [])
            ],
        })

    variants = [
        {
            "id": v["id"], "variant_reading_serial": v["variant_reading_serial"],
            "variant_reading_type": v["variant_reading_type"],
            **{k: v[k] for k in ("note_t", "note_s", "note_t_status", "note_s_status")},
            "readings": prons_by_vr.get(v["id"], []),
            "meanings": meanings_by_vr.get(v["id"], []),
        }
        for v in vr_rows
    ]
    is_borrow = c["char_origin_type"] == "借用字"
    mc = None if is_borrow or c["b_char_t"] is None else {
        "mc_status": c["mc_status"], "rhyme_book_t": c["rhyme_book_t"],
        "rhyme_book_s": c["rhyme_book_s"], "mc_text": c["mc_text"],
        "from_char_t": c["from_char_t"], "mc_initial_id": c["mc_initial_id"],
        "mc_final_id": c["mc_final_id"], "mc_tone_id": c["mc_tone_id"],
        "rhyme_scheme": c["rhyme_scheme"], "searched_scope": c["searched_scope"],
    }
    top_readings = variants[0]["readings"] if c["character_type"] == "多字" and variants else None
    top_meanings = variants[0]["meanings"] if c["character_type"] == "多字" and variants else None
    if top_readings is not None:
        variants = []

    data = {
        "id": c["id"], "dictionary_id": c["dictionary_id"],
        "character_type": c["character_type"], "section_name": c["section_name"],
        "section_order": c["section_order"], "homoform_order": c["homoform_order"],
        "homoform_count": c["homoform_count"],
        "char_key": c["char_key"], "char_key_s": c["char_key_s"],
        "char_origin_type": c["char_origin_type"],
        "borrow_method": c["borrow_method"], "borrow_note": c["borrow_note"],
        "replace_character_t": c["replace_character_t"],
        "replace_character_s": c["replace_character_s"],
        "status": c["status"], "doubt_note": c["doubt_note"],
        "mc": mc,
        "base_character": None if c["b_char_t"] is None else {
            "id": c["base_character_id"], "char_t": c["b_char_t"], "char_s": c["b_char_s"],
            "unicode_codepoint": c["unicode_codepoint"], "list_section": c["list_section"],
            "list_order": c["list_order"],
            "putonghua_pron": None if is_borrow else c["putonghua_pron"],
            "putonghua_meaning": None if is_borrow else c["putonghua_meaning"],
            # 借用字只取字形：被借字的异体、古字不随条目走（§7.1.2）
            "variant_t": [] if is_borrow else c["variant_t"],
            "variant_s": [] if is_borrow else c["variant_s"],
            "ancient_t": [] if is_borrow else c["ancient_t"],
            "ancient_s": [] if is_borrow else c["ancient_s"],
        },
        "categories": categories,
        "citations": citations_by_target.get(("条目", character_id), []),
        "variants": variants,
        **({"readings": top_readings, "meanings": top_meanings} if top_readings is not None else {}),
        "created_at": iso(c["created_at"]), "updated_at": iso(c["updated_at"]),
    }
    return Response(data)
