"""T11 / T12 / T16：认证、新建条目提交修订、审核队列与三动作。

写侧全部走事务，正文表与「待审」修订在同一事务内落库；公开读沿用 views.py
按最新修订状态过滤（契约 §1.10），因此待审条目对读者不可见，审核通过后立即可见。
"""
import json
import re

from django.conf import settings
from django.db import DatabaseError, IntegrityError, connection, transaction
from rest_framework.decorators import api_view
from rest_framework.response import Response

from . import views
from .auth import (
    LEVEL_EDIT,
    LEVEL_REVIEW,
    authenticate,
    can_review,
    hash_password,
    profile,
    require_csrf,
    require_dictionary_role,
    require_user,
    resolve_dictionary_by_slug,
)
from .common import ApiError, iso, normalize_key
from .views import fetch, paginate

try:
    from opencc import OpenCC
    _T2S = OpenCC("t2s")
except Exception:
    _T2S = None

SUP = dict(zip("0123456789", "\u2070\u00b9\u00b2\u00b3\u2074\u2075\u2076\u2077\u2078\u2079"))
SOURCE_TYPES = ("文献", "田野", "本站首发", "待考")
READING_TYPES = ("无", "文读", "白读", "旁读", "惯读")
ORIGIN_TYPES = ("本字", "借用字")
BORROW_METHODS = ("假借", "形声", "训读")
SENTENCE_TYPES = ("现代", "文言")


def to_s(text):
    return _T2S.convert(text) if (_T2S and text) else ""


def zh_pair(t, s=None):
    """T12b 之前的过渡：繁体由录入给出，简体未给时用 t2s 自动转并标「自动」。"""
    t = (t or "").strip()
    s_in = (s or "").strip() if s is not None else ""
    s = s_in or to_s(t)
    return {
        "t": t,
        "s": s,
        "t_status": "已改" if t else "自动",
        "s_status": "已改" if s_in else ("自动" if s else "已核"),
    }


def count_auto_fields(obj):
    """从 snapshot 递归数 _status == '自动' 的字段（契约 §3.13）。"""
    n = 0
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k.endswith("_status") and v == "自动":
                n += 1
            else:
                n += count_auto_fields(v)
    elif isinstance(obj, list):
        for item in obj:
            n += count_auto_fields(item)
    return n


def int_field(data, key, default=1, minimum=1):
    raw = data.get(key, default)
    try:
        n = int(raw)
    except (TypeError, ValueError):
        raise ApiError("validation_failed", f"{key} 必须是整数", {key: "必须是整数"})
    if n < minimum:
        raise ApiError("validation_failed", f"{key} 不能小于 {minimum}", {key: f"≥ {minimum}"})
    return n


def parse_roman(d, region_id, roman):
    """按本点生效音系最长匹配拆声韵调；报错明确卡在哪一段（契约 §3.10 / §6.2.14）。"""
    reg = fetch(
        """SELECT id, region_name_t, region_name_s FROM dict_region
            WHERE id = %s AND dictionary_id = %s AND region_kind = '方言点'""",
        [region_id, d.id],
    )
    if not reg:
        raise ApiError("validation_failed", f"方言点 {region_id} 不在本辞典内",
                       {"region_id": "不是本辞典的方言点"})
    point = reg[0]["region_name_s"] or reg[0]["region_name_t"]
    rows = fetch(
        """SELECT type, code, ipa, tone_value, phonology_id
             FROM v_phonology_effective
            WHERE dictionary_id = %s AND region_id = %s""",
        [d.id, region_id],
    )
    codes = {"声母": {}, "韵母": {}, "调类": {}}
    for r in rows:
        if r["type"] in codes:
            codes[r["type"]][r["code"]] = r
    ini_sorted = sorted(codes["声母"], key=len, reverse=True)

    def fail(msg):
        raise ApiError("validation_failed", msg, {"roman_complete": msg})

    parts = [x for x in re.split(r"[\s\-·]+", (roman or "").strip()) if x]
    if len(parts) != 1:
        fail("0.3 单字条目只填一个音节，不能留空或带连字符")
    part = parts[0]
    m = re.match(r"^(.*?)([1-8])$", part)
    if not m:
        fail(f"「{point}」音节「{part}」末尾缺调类号（1–8）")
    body, tone = m.group(1), m.group(2)
    if tone not in codes["调类"]:
        fail(f"「{point}」调类「{tone}」在本点有效音系里没有")
    match = None
    for ini in ini_sorted:
        if body.startswith(ini) and body[len(ini):] in codes["韵母"]:
            match = (ini, body[len(ini):])
            break
    if not match and body in codes["韵母"]:
        match = ("", body)
    if not match:
        fail(f"「{point}」音节「{part}」拆不出声母+韵母：卡在本点有效音系，请按本点拼法改写")
    ini, fin = match
    ini_rec, fin_rec, tone_rec = codes["声母"].get(ini), codes["韵母"][fin], codes["调类"][tone]
    ipa = ((ini_rec["ipa"] if ini_rec else None) or ini) + (fin_rec["ipa"] or fin) + sup(tone_rec["tone_value"])
    return {
        "initial": ini, "final": fin, "tone": tone, "roman": part, "ipa": ipa,
        "ini_id": ini_rec["phonology_id"] if ini_rec else None,
        "fin_id": fin_rec["phonology_id"], "tone_id": tone_rec["phonology_id"],
    }


def sup(s):
    return "".join(SUP.get(ch, ch) for ch in str(s or ""))


# ---------------------------------------------------------------------------
# T11 认证
# ---------------------------------------------------------------------------
@api_view(["POST"])
def auth_login(request):
    require_csrf(request)
    body = request.data if isinstance(request.data, dict) else {}
    user = authenticate(body.get("username"), body.get("password"))
    if not user:
        raise ApiError("unauthenticated", "用户名或密码错误")
    request.session.cycle_key()
    request.session["user_id"] = user.id
    return Response(profile(user, request))


@api_view(["GET"])
def auth_me(request):
    return Response(profile(require_user(request), request))


@api_view(["POST"])
def auth_logout(request):
    require_csrf(request)
    require_user(request)
    request.session.flush()
    return Response(status=204)


# ---------------------------------------------------------------------------
# T12 新建条目 → 提交待审修订
# ---------------------------------------------------------------------------
@api_view(["GET", "POST"])
def characters(request):
    """同路径 GET 走只读列表，POST 走新建提交（Django URL 只命中第一条，不能再重复注册）。"""
    if request.method == "POST":
        return _create_character(request)
    return views._character_list_body(request)


def _create_character(request):
    require_csrf(request)
    user = require_user(request)
    body = request.data if isinstance(request.data, dict) else {}
    d = resolve_dictionary_by_slug(body.get("dictionary") or settings.DEFAULT_DICTIONARY_SLUG)
    require_dictionary_role(user, d, LEVEL_EDIT)
    if not d.allow_submission:
        raise ApiError("forbidden", "本辞典已关闭投稿")

    summary = (body.get("summary") or "").strip()
    if len(summary) < 5:
        raise ApiError("validation_failed", "编辑摘要少于 5 个字，不允许提交",
                       {"summary": "至少 5 个字"})

    character_type = body.get("character_type", "单字")
    if character_type != "单字":
        raise ApiError("validation_failed", "0.3 只开放单字条目", {"character_type": "只支持单字"})

    raw_key = body.get("char_key") or ""
    char_key = normalize_key(raw_key)
    if not char_key or raw_key != char_key:
        raise ApiError("validation_failed", "字头必须是归一形（全角标点、无空白）",
                       {"char_key": char_key or "不能为空"})
    char_key_s = normalize_key(to_s(char_key))
    homoform_order = int_field(body, "homoform_order", 1)

    # 单字必填底层字位，且必须已通过平台审核（§7.1.2）
    base_id = body.get("base_character_id")
    try:
        base_id = int(base_id)
    except (TypeError, ValueError):
        raise ApiError("validation_failed", "单字条目必须指定已通过的底层字位",
                       {"base_character_id": "必须先认领底层字位"})
    base = fetch("SELECT id, status FROM dict_base_character WHERE id = %s", [base_id])
    if not base or base[0]["status"] != "已通过":
        raise ApiError("validation_failed", "底层字位不存在或未通过，请先申请添加字位",
                       {"base_character_id": "请申请添加并由平台超管审核"})

    origin_type = body.get("char_origin_type", "本字")
    if origin_type not in ORIGIN_TYPES:
        raise ApiError("validation_failed", "用字性质不认识", {"char_origin_type": "本字 / 借用字"})
    borrow_method = body.get("borrow_method")
    if origin_type == "借用字" and borrow_method not in BORROW_METHODS:
        raise ApiError("validation_failed", "借用字必须填借用方式",
                       {"borrow_method": "假借 / 形声 / 训读"})

    variants = body.get("variants")
    if not isinstance(variants, list) or not variants:
        raise ApiError("validation_failed", "至少填一个异读与一条读音", {"variants": "不能为空"})

    # 先算好所有读音的解析与快照，校验全通过再开事务
    prepared = []
    for v in variants:
        if not isinstance(v, dict):
            raise ApiError("validation_failed", "异读格式不对")
        vtype = v.get("variant_reading_type", "无")
        if vtype not in READING_TYPES:
            raise ApiError("validation_failed", "异读类型不认识", {"variant_reading_type": "无 / 文读 / 白读 / 旁读 / 惯读"})
        vserial = int_field(v, "variant_reading_serial", 1)
        vnote = zh_pair(v.get("note_t"), v.get("note_s"))
        readings = v.get("readings") or []
        meanings = v.get("meanings") or []
        if not readings:
            raise ApiError("validation_failed", "每个异读至少要有一条读音", {"readings": "不能为空"})
        prep_readings = []
        for r in readings:
            if not isinstance(r, dict):
                raise ApiError("validation_failed", "读音格式不对")
            rid = int_field(r, "region_id", 0)
            rserial = int_field(r, "pron_serial", 1)
            roman = (r.get("roman_complete") or "").strip()
            syl = parse_roman(d, rid, roman)
            stype = r.get("source_type", "待考")
            if stype not in SOURCE_TYPES:
                raise ApiError("validation_failed", "来源类型不认识", {"source_type": "文献 / 田野 / 本站首发 / 待考"})
            rnote = zh_pair(r.get("note_t"), r.get("note_s"))
            citations = r.get("citation_ids") or []
            if not isinstance(citations, list):
                raise ApiError("validation_failed", "citation_ids 必须是数组", {"citation_ids": "数组"})
            for cid in citations:
                doc = fetch("SELECT id FROM dict_document WHERE id = %s AND dictionary_id = %s", [cid, d.id])
                if not doc:
                    raise ApiError("validation_failed", f"文献 {cid} 不在本辞典文献库里", {"citation_ids": str(cid)})
            prep_readings.append({
                "region_id": rid, "pron_serial": rserial, "roman_complete": roman,
                "ipa": syl["ipa"], "source_type": stype, "source_note": r.get("source_note"),
                "note": rnote, "syl": syl, "citation_ids": citations,
            })
        prep_meanings = []
        for m in meanings:
            if not isinstance(m, dict):
                raise ApiError("validation_failed", "释义格式不对")
            main = zh_pair(m.get("meaning_main_t"), m.get("meaning_main_s"))
            if not main["t"]:
                raise ApiError("validation_failed", "释义正文不能为空", {"meaning_main_t": "不能为空"})
            sentences = []
            for s in (m.get("sentences") or []):
                stext = zh_pair(s.get("sentence_main_t"), s.get("sentence_main_s"))
                expl = s.get("explanation_t") or ""
                stype = s.get("sentence_type", "现代")
                if stype not in SENTENCE_TYPES:
                    raise ApiError("validation_failed", "例句类型不认识", {"sentence_type": "现代 / 文言"})
                if not stext["t"]:
                    raise ApiError("validation_failed", "例句正文不能为空", {"sentence_main_t": "不能为空"})
                sentences.append({
                    "sentence_serial": int_field(s, "sentence_serial", len(sentences) + 1),
                    "sentence_type": stype, "text": stext,
                    "explanation_t": expl, "explanation_s": s.get("explanation_s") or to_s(expl),
                })
            prep_meanings.append({
                "meaning_serial": int_field(m, "meaning_serial", len(prep_meanings) + 1),
                "meaning_class": m.get("meaning_class"),
                "main": main, "sentences": sentences,
            })
        prepared.append({
            "variant_reading_serial": vserial, "variant_reading_type": vtype,
            "note": vnote, "readings": prep_readings, "meanings": prep_meanings,
        })

    snapshot = {
        "dictionary_id": d.id,
        "character_type": character_type,
        "char_key": char_key,
        "char_key_s": char_key_s,
        "section_name": body.get("section_name"),
        "homoform_order": homoform_order,
        "base_character_id": base_id,
        "char_origin_type": origin_type,
        "borrow_method": borrow_method,
        "borrow_note": body.get("borrow_note"),
        "variants": [
            {
                "variant_reading_serial": v["variant_reading_serial"],
                "variant_reading_type": v["variant_reading_type"],
                "note_t": v["note"]["t"], "note_s": v["note"]["s"],
                "note_t_status": v["note"]["t_status"], "note_s_status": v["note"]["s_status"],
                "readings": [
                    {
                        "region_id": r["region_id"], "pron_serial": r["pron_serial"],
                        "roman_complete": r["roman_complete"], "ipa": r["ipa"],
                        "source_type": r["source_type"], "source_note": r["source_note"],
                        "note_t": r["note"]["t"], "note_s": r["note"]["s"],
                        "note_t_status": r["note"]["t_status"], "note_s_status": r["note"]["s_status"],
                    }
                    for r in v["readings"]
                ],
                "meanings": [
                    {
                        "meaning_serial": m["meaning_serial"], "meaning_class": m["meaning_class"],
                        "meaning_main_t": m["main"]["t"], "meaning_main_s": m["main"]["s"],
                        "meaning_main_t_status": m["main"]["t_status"],
                        "meaning_main_s_status": m["main"]["s_status"],
                        "sentences": [
                            {
                                "sentence_serial": s["sentence_serial"], "sentence_type": s["sentence_type"],
                                "sentence_main_t": s["text"]["t"], "sentence_main_s": s["text"]["s"],
                                "sentence_main_t_status": s["text"]["t_status"],
                                "sentence_main_s_status": s["text"]["s_status"],
                                "explanation_t": s["explanation_t"], "explanation_s": s["explanation_s"],
                            }
                            for s in m["sentences"]
                        ],
                    }
                    for m in v["meanings"]
                ],
            }
            for v in prepared
        ],
    }

    dup = fetch(
        """SELECT id FROM dict_character
            WHERE dictionary_id = %s AND char_key = %s AND homoform_order = %s""",
        [d.id, char_key, homoform_order],
    )
    if dup:
        raise ApiError("conflict", f"「{char_key}{homoform_order}」已存在")

    try:
        with transaction.atomic(using="default"):
            with connection.cursor() as cur:
                cur.execute(
                    """INSERT INTO dict_character
                         (dictionary_id, base_character_id, character_type, section_name,
                          homoform_order, char_key, char_key_s, char_origin_type,
                          borrow_method, borrow_note, status, created_by)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'正常',%s)
                       RETURNING id""",
                    [d.id, base_id, character_type, body.get("section_name"), homoform_order,
                     char_key, char_key_s, origin_type, borrow_method, body.get("borrow_note"), user.id],
                )
                char_id = cur.fetchone()[0]
                for v in prepared:
                    cur.execute(
                        """INSERT INTO dict_variant_reading
                             (dictionary_id, character_id, variant_reading_serial, variant_reading_type,
                              note_t, note_s, note_t_status, note_s_status, created_by)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                        [d.id, char_id, v["variant_reading_serial"], v["variant_reading_type"],
                         v["note"]["t"], v["note"]["s"], v["note"]["t_status"], v["note"]["s_status"], user.id],
                    )
                    vr_id = cur.fetchone()[0]
                    for r in v["readings"]:
                        cur.execute(
                            """INSERT INTO dict_pron
                                 (dictionary_id, variant_reading_id, region_id, pron_serial,
                                  roman_complete, ipa, note_t, note_s, note_t_status, note_s_status,
                                  source_type, source_note, created_by)
                               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                            [d.id, vr_id, r["region_id"], r["pron_serial"], r["roman_complete"], r["ipa"],
                             r["note"]["t"], r["note"]["s"], r["note"]["t_status"], r["note"]["s_status"],
                             r["source_type"], r["source_note"], user.id],
                        )
                        pron_id = cur.fetchone()[0]
                        s = r["syl"]
                        cur.execute(
                            """INSERT INTO dict_pron_syllable
                                 (dictionary_id, pron_id, seq, char_id, surface_t, surface_s,
                                  initial_id, final_id, tone_id, roman, ipa)
                               VALUES (%s,%s,1,%s,%s,%s,%s,%s,%s,%s,%s)""",
                            [d.id, pron_id, char_id, char_key, char_key_s,
                             s["ini_id"], s["fin_id"], s["tone_id"], s["roman"], s["ipa"]],
                        )
                        for cid in r["citation_ids"]:
                            cur.execute(
                                """INSERT INTO dict_citation
                                     (dictionary_id, document_id, target_type, target_id, created_by)
                                   VALUES (%s,%s,'读音',%s,%s)""",
                                [d.id, cid, pron_id, user.id],
                            )
                    for m in v["meanings"]:
                        cur.execute(
                            """INSERT INTO dict_meaning
                                 (dictionary_id, variant_reading_id, meaning_serial, meaning_class,
                                  meaning_main_t, meaning_main_s, meaning_main_t_status, meaning_main_s_status,
                                  created_by)
                               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                            [d.id, vr_id, m["meaning_serial"], m["meaning_class"],
                             m["main"]["t"], m["main"]["s"], m["main"]["t_status"], m["main"]["s_status"], user.id],
                        )
                        meaning_id = cur.fetchone()[0]
                        for s in m["sentences"]:
                            cur.execute(
                                """INSERT INTO dict_sentence
                                     (dictionary_id, meaning_id, sentence_serial, sentence_type,
                                      sentence_main_t, sentence_main_s, sentence_main_t_status,
                                      sentence_main_s_status, explanation_t, explanation_s, created_by)
                                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                                [d.id, meaning_id, s["sentence_serial"], s["sentence_type"],
                                 s["text"]["t"], s["text"]["s"], s["text"]["t_status"], s["text"]["s_status"],
                                 s["explanation_t"], s["explanation_s"], user.id],
                            )
                cur.execute(
                    """INSERT INTO dict_revision
                         (dictionary_id, character_id, version_no, status, summary,
                          source_variant, snapshot, created_by)
                       VALUES (%s,%s,1,'待审',%s,'繁',%s::jsonb,%s) RETURNING id""",
                    [d.id, char_id, summary,
                     json.dumps(snapshot, ensure_ascii=False), user.id],
                )
                rev_id = cur.fetchone()[0]
                cur.execute(
                    """INSERT INTO dict_audit_log (dictionary_id, actor_id, action, target_type, target_id, detail)
                       VALUES (%s,%s,'create','character',%s,%s::jsonb)""",
                    [d.id, user.id, char_id, json.dumps({"revision_id": rev_id, "summary": summary}, ensure_ascii=False)],
                )
    except ApiError:
        raise
    except IntegrityError as exc:
        if "uq_character_key" in str(exc):
            raise ApiError("conflict", f"「{char_key}{homoform_order}」已存在")
        raise ApiError("internal", "提交失败，已回滚")
    except DatabaseError:
        raise ApiError("internal", "提交失败，已回滚")

    return Response({"character_id": char_id, "revision_id": rev_id, "version_no": 1, "status": "待审"},
                    status=201)


# ---------------------------------------------------------------------------
# T16 审核队列 + 单条 + 三动作
# ---------------------------------------------------------------------------
def _revision_row(r):
    snap = r.get("snapshot") or {}
    if isinstance(snap, str):
        snap = json.loads(snap)
    return {
        "id": r["id"], "character_id": r["character_id"],
        "char_key": snap.get("char_key"), "char_key_s": snap.get("char_key_s"),
        "version_no": r["version_no"], "summary": r["summary"], "status": r["status"],
        "created_by": r["created_by"], "created_by_name": r.get("created_by_name") or "",
        "created_at": iso(r["created_at"]), "reviewed_by": r["reviewed_by"],
        "reviewed_at": iso(r["reviewed_at"]), "review_comment": r["review_comment"],
        "auto_fields_count": count_auto_fields(snap), "is_rollback": r["is_rollback"],
    }


@api_view(["GET"])
def revision_list(request):
    user = require_user(request)
    d = resolve_dictionary_by_slug(request.query_params.get("dictionary") or settings.DEFAULT_DICTIONARY_SLUG)
    reviewer = can_review(user, d)
    if not reviewer:
        require_dictionary_role(user, d, LEVEL_EDIT)  # 编辑者可看自己提交的那一份

    status = request.query_params.get("status", "待审")
    params = [d.id]
    where = ["r.dictionary_id = %s"]
    if status and status != "全部":
        where.append("r.status = %s")
        params.append(status)
    if not reviewer:
        where.append("r.created_by = %s")
        params.append(user.id)
    region_id = request.query_params.get("region_id")
    if region_id:
        try:
            region_id = int(region_id)
        except ValueError:
            raise ApiError("bad_request", "region_id 必须是整数")
        where.append(
            """EXISTS (SELECT 1 FROM dict_variant_reading vr
                        JOIN dict_pron p ON p.variant_reading_id = vr.id
                       WHERE vr.character_id = r.character_id AND p.region_id = %s)"""
        )
        params.append(region_id)
    submitted_by = request.query_params.get("submitted_by")
    if submitted_by:
        try:
            submitted_by = int(submitted_by)
        except ValueError:
            raise ApiError("bad_request", "submitted_by 必须是整数")
        where.append("r.created_by = %s")
        params.append(submitted_by)

    rows = fetch(
        f"""SELECT r.*, u.display_name AS created_by_name
              FROM dict_revision r
              LEFT JOIN dict_user u ON u.id = r.created_by
             WHERE {' AND '.join(where)}
             ORDER BY r.created_at DESC, r.id DESC""",
        params,
    )
    return paginate([_revision_row(r) for r in rows], request)


@api_view(["GET"])
def revision_detail(request, revision_id):
    user = require_user(request)
    d = resolve_dictionary_by_slug(request.query_params.get("dictionary") or settings.DEFAULT_DICTIONARY_SLUG)
    if not can_review(user, d):
        require_dictionary_role(user, d, LEVEL_EDIT)
    rows = fetch(
        """SELECT r.*, u.display_name AS created_by_name
             FROM dict_revision r
             LEFT JOIN dict_user u ON u.id = r.created_by
            WHERE r.id = %s AND r.dictionary_id = %s""",
        [revision_id, d.id],
    )
    if not rows:
        raise ApiError("not_found", f"修订 {revision_id} 不存在")
    r = rows[0]
    if not can_review(user, d) and r["created_by"] != user.id:
        raise ApiError("forbidden", "只能查看自己提交的修订")
    snap = r["snapshot"] if isinstance(r["snapshot"], dict) else json.loads(r["snapshot"])
    out = _revision_row(r)
    out["snapshot"] = snap
    out["base_snapshot"] = None  # 0.3 只做新建条目；编辑基线对比在 0.9
    return Response(out)


@api_view(["POST"])
def revision_review(request, revision_id):
    require_csrf(request)
    user = require_user(request)
    body = request.data if isinstance(request.data, dict) else {}
    d = resolve_dictionary_by_slug(body.get("dictionary") or settings.DEFAULT_DICTIONARY_SLUG)
    require_dictionary_role(user, d, LEVEL_REVIEW)

    action = body.get("action")
    if action not in ("approve", "reject", "doubt"):
        raise ApiError("validation_failed", "动作只能是 approve / reject / doubt", {"action": "approve / reject / doubt"})
    comment = (body.get("comment") or "").strip()
    if action == "reject" and len(comment) < 5:
        raise ApiError("validation_failed", "驳回理由至少 5 个字", {"comment": "至少 5 个字"})

    rows = fetch("SELECT * FROM dict_revision WHERE id = %s AND dictionary_id = %s", [revision_id, d.id])
    if not rows:
        raise ApiError("not_found", f"修订 {revision_id} 不存在")
    r = rows[0]
    if r["status"] != "待审":
        raise ApiError("conflict", f"修订当前状态是「{r['status']}」，不能重复审核")
    snap = r["snapshot"] if isinstance(r["snapshot"], dict) else json.loads(r["snapshot"])
    auto_count = count_auto_fields(snap)
    if action == "approve" and auto_count > 0 and body.get("confirm_auto") is not True:
        raise ApiError("validation_failed", f"有 {auto_count} 处自动转换字段待确认，请带 confirm_auto=true",
                       {"confirm_auto": "必须显式确认自动字段"})

    new_status = {"approve": "已通过", "reject": "已驳回", "doubt": "存疑"}[action]
    char_status = "存疑" if action == "doubt" else "正常"
    try:
        with transaction.atomic(using="default"):
            with connection.cursor() as cur:
                cur.execute(
                    """UPDATE dict_revision
                          SET status = %s, reviewed_by = %s, reviewed_at = now(), review_comment = %s
                        WHERE id = %s""",
                    [new_status, user.id, comment or None, revision_id],
                )
                if action in ("approve", "doubt"):
                    cur.execute(
                        """UPDATE dict_character
                              SET status = %s, doubt_note = %s
                            WHERE id = %s""",
                        [char_status, (comment or None) if action == "doubt" else None, r["character_id"]],
                    )
                cur.execute(
                    """INSERT INTO dict_audit_log
                         (dictionary_id, actor_id, action, target_type, target_id, detail)
                       VALUES (%s,%s,'review','revision',%s,%s::jsonb)""",
                    [d.id, user.id, revision_id,
                     json.dumps({"action": action, "status": new_status, "comment": comment}, ensure_ascii=False)],
                )
    except DatabaseError:
        raise ApiError("internal", "审核失败，已回滚")

    return Response({"revision_id": int(revision_id), "status": new_status, "character_status": char_status})
