"""T11 / T12 / T16 写侧与审核闭环测试。直接连配置库（CI 建库后运行），不依赖 Django 测试库迁移。"""
import copy
import json
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django  # noqa: E402

django.setup()

import psycopg2  # noqa: E402
from django.conf import settings  # noqa: E402
from django.contrib.sessions.backends.signed_cookies import SessionStore  # noqa: E402
from django.middleware.csrf import get_token  # noqa: E402
from django.test import RequestFactory  # noqa: E402

from api import views, write_views  # noqa: E402
from api.auth import hash_password  # noqa: E402


class WriteApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rf = RequestFactory()
        p = settings.DATABASES["default"]
        cls.conn = psycopg2.connect(
            host=p["HOST"], port=p["PORT"], user=p["USER"],
            password=p["PASSWORD"], dbname=p["NAME"],
        )
        cls.conn.autocommit = True
        cls.cur = cls.conn.cursor()
        cls.cur.execute("SELECT id FROM dict_dictionary WHERE slug='haining'")
        cls.did = cls.cur.fetchone()[0]
        cls.cur.execute(
            "SELECT id FROM dict_region WHERE dictionary_id=%s AND region_kind='方言点' ORDER BY id LIMIT 1",
            (cls.did,),
        )
        cls.region_id = cls.cur.fetchone()[0]
        cls.cur.execute("SELECT id FROM dict_base_character WHERE status='已通过' ORDER BY id LIMIT 1")
        cls.base_id = cls.cur.fetchone()[0]
        cls.user_ids = {}
        for name, role in (("t_editor", "编辑"), ("t_reviewer", "审核员"),
                           ("t_viewer", "只读"), ("t_outsider", None)):
            cls.cur.execute("SELECT id FROM dict_user WHERE username=%s", (name,))
            row = cls.cur.fetchone()
            if row:
                uid = row[0]
                cls.cur.execute("UPDATE dict_user SET password_hash=%s, is_active=true WHERE id=%s",
                                (hash_password("test-pass-only"), uid))
            else:
                cls.cur.execute(
                    """INSERT INTO dict_user (username, display_name, password_hash, is_active)
                       VALUES (%s, %s, %s, true) RETURNING id""",
                    (name, name, hash_password("test-pass-only")),
                )
                uid = cls.cur.fetchone()[0]
            cls.cur.execute("DELETE FROM dict_dictionary_member WHERE user_id=%s AND dictionary_id=%s",
                            (uid, cls.did))
            if role:
                cls.cur.execute(
                    "INSERT INTO dict_dictionary_member (dictionary_id, user_id, role) VALUES (%s,%s,%s)",
                    (cls.did, uid, role),
                )
            cls.user_ids[name] = uid

    @classmethod
    def tearDownClass(cls):
        try:
            cls.cur.execute("""UPDATE dict_pron_syllable SET char_id = NULL
                                WHERE char_id IN (SELECT id FROM dict_character
                                                   WHERE dictionary_id = %s AND char_key LIKE %s)""",
                            (cls.did, "zztest%"))
            cls.cur.execute("DELETE FROM dict_character WHERE dictionary_id=%s AND char_key LIKE %s",
                            (cls.did, "zztest%"))
            # 测试账号留库（dict_audit_log 只追加、禁止删除），停用即可
            for name in ("t_editor", "t_reviewer", "t_viewer", "t_outsider"):
                cls.cur.execute("UPDATE dict_user SET is_active=false WHERE id=%s", (cls.user_ids[name],))
        finally:
            cls.cur.close()
            cls.conn.close()

    def req(self, method, path, data=None, user=None, csrf=True):
        if method == "GET":
            request = self.rf.get(path, data=data or {})
        else:
            request = getattr(self.rf, method.lower())(
                path, data=json.dumps(data or {}, ensure_ascii=False), content_type="application/json"
            )
        session = SessionStore()
        if user:
            session["user_id"] = self.user_ids[user]
        request.session = session
        token = get_token(request)
        if csrf:
            request.META["HTTP_X_CSRFTOKEN"] = token
        return request

    @staticmethod
    def body(resp):
        if hasattr(resp, "render") and not getattr(resp, "is_rendered", True):
            resp.render()
        return resp.content

    def assert_error(self, resp, code, status=None):
        raw = self.body(resp)
        self.assertGreaterEqual(resp.status_code, 400,
                                f"expected error {code}, got {resp.status_code}: {raw[:300]}")
        body = json.loads(raw)
        self.assertEqual(body["error"]["code"], code)
        if status:
            self.assertEqual(resp.status_code, status)
        return body["error"].get("fields") or {}

    def payload(self, key, **over):
        data = {
            "dictionary": "haining",
            "character_type": "单字",
            "char_key": key,
            "section_name": "一级字表",
            "homoform_order": 1,
            "base_character_id": self.base_id,
            "char_origin_type": "本字",
            "variants": [{
                "variant_reading_type": "无",
                "variant_reading_serial": 1,
                "readings": [{
                    "region_id": self.region_id,
                    "pron_serial": 1,
                    "roman_complete": "ke1",
                    "source_type": "本站首发",
                }],
                "meanings": [{
                    "meaning_serial": 1,
                    "meaning_class": "名词",
                    "meaning_main_t": "測試釋義",
                    "sentences": [{
                        "sentence_serial": 1,
                        "sentence_main_t": "測試例句",
                        "explanation_t": "测试译文",
                    }],
                }],
            }],
            "summary": "新建测试条目，录硖石读音一条",
        }
        data.update(over)
        return data

    def submit(self, key, user="t_editor", **over):
        resp = write_views.characters(
            self.req("POST", "/api/characters", self.payload(key, **over), user=user)
        )
        self.assertEqual(resp.status_code, 201, self.body(resp)[:300])
        return json.loads(self.body(resp))

    def test_01_auth_flow(self):
        self.assert_error(write_views.auth_me(self.req("GET", "/api/auth/me")),
                          "unauthenticated", 401)

        r = self.req("POST", "/api/auth/login", {"username": "t_editor", "password": "wrong"})
        self.assert_error(write_views.auth_login(r), "unauthenticated", 401)

        r = self.req("POST", "/api/auth/login", {"username": "t_editor", "password": "test-pass-only"})
        resp = write_views.auth_login(r)
        self.assertEqual(resp.status_code, 200)
        body = json.loads(self.body(resp))
        self.assertEqual(body["display_name"], "t_editor")
        self.assertEqual(body["roles"]["haining"], ["editor"])
        self.assertTrue(body["csrf_token"])

        resp = write_views.auth_logout(self.req("POST", "/api/auth/logout", user="t_editor"))
        self.assertEqual(resp.status_code, 204)
        self.assert_error(write_views.auth_me(self.req("GET", "/api/auth/me")),
                          "unauthenticated", 401)

    def test_02_csrf_and_role_gates(self):
        r = self.req("POST", "/api/characters", self.payload("zztestcsrf"), user="t_editor", csrf=False)
        self.assert_error(write_views.characters(r), "bad_request", 400)

        r = self.req("POST", "/api/characters", self.payload("zztestviewer"), user="t_viewer")
        self.assert_error(write_views.characters(r), "forbidden", 403)

        r = self.req("POST", "/api/characters", self.payload("zztestout"), user="t_outsider")
        self.assert_error(write_views.characters(r), "forbidden_dictionary", 403)

        r = self.req("POST", "/api/characters",
                     self.payload("zztestslug", dictionary="no-such-dict"), user="t_editor")
        self.assert_error(write_views.characters(r), "dictionary_not_found", 404)

    def test_03_validation(self):
        r = self.req("POST", "/api/characters", self.payload("zztestsum", summary="太短"), user="t_editor")
        fields = self.assert_error(write_views.characters(r), "validation_failed", 400)
        self.assertIn("summary", fields)

        r = self.req("POST", "/api/characters", self.payload("zztestbase", base_character_id=99999999), user="t_editor")
        fields = self.assert_error(write_views.characters(r), "validation_failed", 400)
        self.assertIn("base_character_id", fields)

        bad = self.payload("zztestroman")
        bad["variants"][0]["readings"][0]["roman_complete"] = "ke9"
        r = self.req("POST", "/api/characters", bad, user="t_editor")
        resp = write_views.characters(r)
        self.assertEqual(resp.status_code, 400)
        err = json.loads(self.body(resp))["error"]
        self.assertIn("调类", err["message"])

        bad = self.payload("zztestroman2")
        bad["variants"][0]["readings"][0]["roman_complete"] = "zzz1"
        r = self.req("POST", "/api/characters", bad, user="t_editor")
        resp = write_views.characters(r)
        self.assertEqual(resp.status_code, 400)
        err = json.loads(self.body(resp))["error"]
        self.assertIn("声母+韵母", err["message"])

    def test_04_submit_review_approve(self):
        out = self.submit("zztesta1")
        cid, rid = out["character_id"], out["revision_id"]
        self.assertEqual(out["status"], "待审")
        # 公开页看不到待审条目
        self.assert_error(views.character_detail(self.req("GET", f"/api/characters/{cid}"), character_id=cid), "not_found", 404)
        # 队列（审核员可见，编辑只看自己）
        q = self.req("GET", "/api/revisions", {"status": "待审", "region_id": self.region_id}, "t_reviewer")
        resp = write_views.revision_list(q)
        self.assertEqual(resp.status_code, 200)
        self.assertIn(rid, [x["id"] for x in json.loads(self.body(resp))["results"]])
        q = self.req("GET", "/api/revisions", {"status": "待审"}, "t_editor")
        resp = write_views.revision_list(q)
        self.assertIn(rid, [x["id"] for x in json.loads(self.body(resp))["results"]])
        # 单条含 snapshot 与 auto_fields_count
        resp = write_views.revision_detail(self.req("GET", f"/api/revisions/{rid}", user="t_reviewer"), revision_id=rid)
        self.assertEqual(resp.status_code, 200)
        detail = json.loads(self.body(resp))
        self.assertGreater(detail["auto_fields_count"], 0)
        self.assertIn("snapshot", detail)
        self.assertIsNone(detail["base_snapshot"])
        # approve 缺 confirm_auto → 400
        r = self.req("POST", f"/api/revisions/{rid}/review", {"action": "approve"}, "t_reviewer")
        fields = self.assert_error(write_views.revision_review(r, revision_id=rid), "validation_failed", 400)
        self.assertIn("confirm_auto", fields)
        # 带 confirm_auto → 上线
        r = self.req("POST", f"/api/revisions/{rid}/review",
                     {"action": "approve", "confirm_auto": True}, "t_reviewer")
        resp = write_views.revision_review(r, revision_id=rid)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(json.loads(self.body(resp))["status"], "已通过")
        resp = views.character_detail(self.req("GET", f"/api/characters/{cid}"), character_id=cid)
        self.assertEqual(json.loads(self.body(resp))["id"], cid)

    def test_05_reject_and_doubt(self):
        out = self.submit("zztestb1")
        cid, rid = out["character_id"], out["revision_id"]
        r = self.req("POST", f"/api/revisions/{rid}/review", {"action": "reject", "comment": "不行"}, "t_reviewer")
        fields = self.assert_error(write_views.revision_review(r, revision_id=rid), "validation_failed", 400)
        self.assertIn("comment", fields)

        reason = "硖石读音与《海宁方言志》不符，请复核"
        r = self.req("POST", f"/api/revisions/{rid}/review", {"action": "reject", "comment": reason}, "t_reviewer")
        resp = write_views.revision_review(r, revision_id=rid)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(json.loads(self.body(resp))["status"], "已驳回")
        self.assert_error(views.character_detail(self.req("GET", f"/api/characters/{cid}"), character_id=cid), "not_found", 404)
        resp = write_views.revision_detail(self.req("GET", f"/api/revisions/{rid}", user="t_editor"), revision_id=rid)
        self.assertEqual(json.loads(self.body(resp))["review_comment"], reason)

        out2 = self.submit("zztestb2")
        cid2, rid2 = out2["character_id"], out2["revision_id"]
        r = self.req("POST", f"/api/revisions/{rid2}/review",
                     {"action": "doubt", "comment": "待查《海宁方言志》页码"}, "t_reviewer")
        resp = write_views.revision_review(r, revision_id=rid2)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(json.loads(self.body(resp))["character_status"], "存疑")
        resp = views.character_detail(self.req("GET", f"/api/characters/{cid2}"), character_id=cid2)
        self.assertEqual(json.loads(self.body(resp))["status"], "存疑")

    def test_06_transaction_rollback(self):
        bad = self.payload("zztestbad")
        # 两条异读用同一个 serial → 事务内 UNIQUE 冲突，整笔应回滚
        bad["variants"].append(copy.deepcopy(bad["variants"][0]))
        r = self.req("POST", "/api/characters", bad, user="t_editor")
        self.assert_error(write_views.characters(r), "internal", 500)
        self.cur.execute("SELECT count(*) FROM dict_character WHERE dictionary_id=%s AND char_key='zztestbad'", (self.did,))
        self.assertEqual(self.cur.fetchone()[0], 0)
        self.cur.execute(
            """SELECT count(*) FROM dict_revision r JOIN dict_character c ON c.id=r.character_id
                WHERE c.char_key='zztestbad'"""
        )
        self.assertEqual(self.cur.fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
