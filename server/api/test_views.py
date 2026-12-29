"""0.3 只读接口测试。直接连配置库（CI 建库后运行），不依赖 Django 测试库迁移。"""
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
from django.db import connection  # noqa: E402
from django.test import RequestFactory  # noqa: E402
from django.test.utils import CaptureQueriesContext  # noqa: E402

from api import views  # noqa: E402


class ReadOnlyApiTests(unittest.TestCase):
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
        cls.ids = {}
        cls._fixture()

    @classmethod
    def tearDownClass(cls):
        try:
            # 按顺序删；dict_character 级联清掉异读/读音/释义
            for key in ("char_hidden", "char_fixture_borrow", "char_fixture", "base_hidden", "base_fixture", "region_fixture"):
                if cls.ids.get(key):
                    table = "dict_region" if key.startswith("region") else (
                        "dict_base_character" if key.startswith("base") else "dict_character"
                    )
                    cls.cur.execute(f"DELETE FROM {table} WHERE id = %s", (cls.ids[key],))
        finally:
            cls.cur.close()
            cls.conn.close()

    @classmethod
    def _fixture(cls):
        cur = cls.cur
        cur.execute("SELECT id FROM dict_dictionary WHERE slug='haining'")
        did = cur.fetchone()[0]
        cls.ids["did"] = did
        cur.execute(
            "SELECT id FROM dict_region WHERE dictionary_id=%s AND region_kind='方言点' ORDER BY id LIMIT 1",
            (did,),
        )
        row = cur.fetchone()
        if row:
            rid = row[0]
        else:
            cur.execute(
                """INSERT INTO dict_region (dictionary_id, region_name_t, region_name_s, region_kind)
                   VALUES (%s, '測試點', '测试点', '方言点') RETURNING id""", (did,),
            )
            rid = cur.fetchone()[0]
            cls.ids["region_fixture"] = rid
        cls.ids["rid"] = rid

        for suffix, status in (("fixture", "正常"), ("hidden", "保护")):
            ch = "龘" if suffix == "fixture" else "𠀀"
            cur.execute(
                "INSERT INTO dict_base_character (char_t, char_s, variant_t, variant_s, status, mc_status) "
                "VALUES (%s, %s, ARRAY['龖'::text], ARRAY['龖'::text], '已通过', '尚未查证') RETURNING id", (ch, ch),
            )
            cls.ids["base_" + suffix] = cur.fetchone()[0]
            rep = "龖" if suffix == "fixture" else None
            cur.execute(
                """INSERT INTO dict_character (dictionary_id, char_key, char_key_s,
                                               base_character_id, status,
                                               replace_character_t, replace_character_s)
                   VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                (did, ch, ch, cls.ids["base_" + suffix], status, rep, rep),
            )
            cls.ids["char_" + suffix] = cur.fetchone()[0]

        cur.execute(
            """INSERT INTO dict_character (dictionary_id, char_key, char_key_s,
                                           base_character_id, homoform_order, status,
                                           char_origin_type, borrow_method, borrow_note)
               VALUES (%s, %s, %s, %s, 2, '正常', '借用字', '假借', '测试借用说明') RETURNING id""",
            (did, "龘", "龘", cls.ids["base_fixture"]),
        )
        cls.ids["char_fixture_borrow"] = cur.fetchone()[0]

        cid = cls.ids["char_fixture"]
        cur.execute(
            """INSERT INTO dict_variant_reading (dictionary_id, character_id,
                                                 variant_reading_serial, variant_reading_type)
               VALUES (%s, %s, 1, '文读') RETURNING id""", (did, cid),
        )
        vid = cur.fetchone()[0]
        cur.execute(
            """INSERT INTO dict_pron (dictionary_id, variant_reading_id, region_id,
                                      pron_serial, roman_complete,
                                      note_t, note_s, note_t_status, note_s_status, source_type)
               VALUES (%s, %s, %s, 1, 'pa1', '新派。', '新派。', '已核', '已核', '待考')""", (did, vid, rid),
        )
        cur.execute(
            """INSERT INTO dict_meaning (dictionary_id, variant_reading_id, meaning_serial,
                                         meaning_main_t, meaning_main_s)
               VALUES (%s, %s, 1, '测试释义', '测试释义') RETURNING id""", (did, vid),
        )
        cls.ids["meaning_fixture"] = cur.fetchone()[0]
        cur.execute(
            """INSERT INTO dict_variant_character
                 (dictionary_id, meaning_id, variant_character_serial,
                  variant_character_t, variant_character_s)
               VALUES (%s, %s, 1, '龘變', '龘变')""", (did, cls.ids["meaning_fixture"]),
        )

    def call(self, fn, path="/api/", params=None, **kwargs):
        return fn(self.rf.get(path, params or {}), **kwargs)

    def test_health(self):
        r = self.call(views.health, "/api/health")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["db"], "ok")
        self.assertGreaterEqual(r.data["dictionaries"], 1)

    def test_dictionaries(self):
        r = self.call(views.dictionaries, "/api/dictionaries")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["results"][0]["slug"], "haining")
        self.assertGreaterEqual(r.data["results"][0]["point_count"], 1)

    def test_regions_tree(self):
        r = self.call(views.regions, "/api/regions")
        self.assertEqual(r.status_code, 200)
        flat = []

        def walk(nodes):
            for n in nodes:
                flat.append(n)
                walk(n["children"])
        walk(r.data["results"])
        self.assertTrue(any(n["can_hold_pron"] for n in flat))
        for n in flat:
            self.assertEqual(n["can_hold_pron"], n["region_kind"] == "方言点")

    def test_region_phonology_effective(self):
        tree = self.call(views.regions, "/api/regions").data["results"]
        flat = []

        def walk(nodes):
            for n in nodes:
                flat.append(n)
                walk(n["children"])
        walk(tree)
        xs = next(n for n in flat if n["region_name_s"] == "硖石")
        r = self.call(views.region_phonology, f"/api/regions/{xs['id']}/phonology", region_id=xs["id"])
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["counts"]["finals"], 42)
        self.assertEqual(r.data["counts"]["tones"], 8)
        # 缺席项不出现：硖石 42 个韵母而非基准集 46 个
        self.assertEqual(len(r.data["finals"]), 42)

    def test_character_list(self):
        r = self.call(views.character_list, "/api/characters", {"q": "龘"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["count"], 2)
        first, borrowed = r.data["results"]
        self.assertEqual(first["char_key"], "龘")
        self.assertEqual(first["homoform_order"], 1)
        self.assertEqual(first["homoform_count"], 2)
        self.assertEqual(first["char_origin_type"], "本字")
        self.assertEqual(first["matched_by"], "exact")
        self.assertEqual(first["pron_count"], 1)
        self.assertEqual(borrowed["homoform_order"], 2)
        self.assertEqual(borrowed["homoform_count"], 2)
        self.assertEqual(borrowed["char_origin_type"], "借用字")
        self.assertEqual(borrowed["borrow_method"], "假借")

        # 拼音（含声调 / 无声调）、替代字与其他写法均按 headword 模式命中
        for q in ("pa1", "pa", "龖", "龘變", "龘变"):
            r = self.call(views.character_list, "/api/characters", {"q": q})
            self.assertEqual(r.status_code, 200, q)
            self.assertEqual(r.data["count"], 1, q)
            self.assertEqual(r.data["results"][0]["character_id"], self.ids["char_fixture"], q)
            self.assertEqual(r.data["results"][0]["matched_by"], "exact", q)
            self.assertEqual(r.data["results"][0]["variant_characters"], ["龘变", "龘變"], q)

        r = self.call(views.character_list, "/api/characters", {"q": "龘测试"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["count"], 0)

        # 搜释义：命中释义正文并回带 matched_meanings；默认 scope=entry 不按释义命中
        r = self.call(views.character_list, "/api/characters", {"q": "测试释义", "scope": "meaning"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["count"], 1)
        self.assertEqual(r.data["results"][0]["character_id"], self.ids["char_fixture"])
        self.assertEqual(r.data["results"][0]["matched_by"], "exact")
        self.assertEqual(
            r.data["results"][0]["matched_meanings"],
            [{"t": "测试释义", "s": "测试释义"}],
        )
        r = self.call(views.character_list, "/api/characters", {"q": "测试", "scope": "meaning"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["count"], 1)
        self.assertEqual(r.data["results"][0]["matched_by"], "prefix")
        # 释义按包含匹配：中间的词也能命中
        r = self.call(views.character_list, "/api/characters", {"q": "试释", "scope": "meaning"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["count"], 1)
        self.assertEqual(r.data["results"][0]["character_id"], self.ids["char_fixture"])
        r = self.call(views.character_list, "/api/characters", {"q": "测试释义", "scope": "entry"})
        self.assertEqual(r.data["count"], 0)
        r = self.call(views.character_list, "/api/characters", {"q": "龘", "scope": "meaning"})
        self.assertEqual(r.data["count"], 0)
        r = self.call(views.character_list, "/api/characters", {"q": "龘", "scope": "foo"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.data["error"]["code"], "validation_failed")

        r = self.call(views.character_list, "/api/characters", {"q": ""})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.data["error"]["code"], "bad_request")

        r = self.call(views.character_list, "/api/characters", {"q": "龘", "mode": "pinyin"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.data["error"]["code"], "not_implemented")

        r = self.call(views.character_list, "/api/characters", {"q": "龘", "dictionary": "no-such"})
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.data["error"]["code"], "dictionary_not_found")

    def test_character_detail_and_sql_budget(self):
        cid = self.ids["char_fixture"]
        with CaptureQueriesContext(connection) as cap:
            r = self.call(views.character_detail, f"/api/characters/{cid}", character_id=cid)
        self.assertEqual(r.status_code, 200)
        self.assertLess(len(cap), 10, f"详情接口 SQL 数应 < 10，实际 {len(cap)}")
        d = r.data
        self.assertEqual(d["char_key"], "龘")
        self.assertEqual(d["homoform_order"], 1)
        self.assertEqual(d["homoform_count"], 2)
        self.assertEqual(d["char_origin_type"], "本字")
        self.assertEqual(d["replace_character_t"], "龖")
        self.assertEqual(d["base_character"]["unicode_codepoint"], "U+9F98")
        self.assertEqual(d["base_character"]["variant_t"], ["龖"])
        self.assertEqual(len(d["variants"]), 1)
        self.assertEqual(len(d["variants"][0]["readings"]), 1)
        self.assertEqual(d["citations"], [])
        self.assertEqual(d["variants"][0]["meanings"][0]["citations"], [])
        self.assertEqual(len(d["variants"][0]["meanings"]), 1)
        pron = d["variants"][0]["readings"][0]
        self.assertEqual(pron["roman_complete"], "pa1")
        self.assertEqual(pron["note_t"], "新派。")
        self.assertEqual(pron["note_s"], "新派。")
        self.assertEqual(pron["note_t_status"], "已核")
        self.assertEqual(pron["audios"], [])
        self.assertEqual(pron["source"]["label"], "来源待考")
        self.assertEqual(pron["source"]["gap"], "no_evidence")
        # 异读维度的说明在 variants[].note_*，与读音行 note_* 不是同一层
        self.assertIn("note_t", d["variants"][0])
        self.assertNotIn("region_gap", d)  # 匿名请求不返回编纂进度

        borrowed = self.call(
            views.character_detail,
            f"/api/characters/{self.ids['char_fixture_borrow']}",
            character_id=self.ids["char_fixture_borrow"],
        ).data
        self.assertEqual(borrowed["homoform_order"], 2)
        self.assertEqual(borrowed["homoform_count"], 2)
        self.assertEqual(borrowed["char_origin_type"], "借用字")
        self.assertEqual(borrowed["borrow_method"], "假借")
        self.assertEqual(borrowed["borrow_note"], "测试借用说明")
        self.assertIsNone(borrowed["mc"])
        self.assertIsNone(borrowed["base_character"]["putonghua_pron"])
        self.assertIsNone(borrowed["base_character"]["putonghua_meaning"])
        # 借用字只取字形：被借字的异体、古字不随借用条目返回
        self.assertEqual(borrowed["base_character"]["variant_t"], [])
        self.assertEqual(borrowed["base_character"]["variant_s"], [])
        self.assertEqual(borrowed["base_character"]["ancient_t"], [])
        self.assertEqual(borrowed["base_character"]["ancient_s"], [])

    def test_public_visibility(self):
        r = self.call(views.character_detail, f"/api/characters/{self.ids['char_hidden']}",
                      character_id=self.ids["char_hidden"])
        self.assertEqual(r.status_code, 404)
        r = self.call(views.character_list, "/api/characters", {"q": "𠀀"})
        self.assertEqual(r.data["count"], 0)

    def test_base_characters(self):
        r = self.call(views.base_characters, "/api/base-characters", {"q": "干"})
        self.assertEqual(r.status_code, 200)
        self.assertGreaterEqual(r.data["count"], 1)
        self.assertTrue(all(x["status"] == "已通过" for x in r.data["results"]))
        r = self.call(views.base_characters, "/api/base-characters", {"q": "不存在的字位xyz"})
        self.assertEqual(r.data["count"], 0)


if __name__ == "__main__":
    unittest.main()
