# -*- coding: utf-8 -*-
"""约束层：schema.sql 里的规则，是否真的拦得住。

每条用例做一件事：构造一份**应当被拒绝**的数据，断言数据库报错；或构造一份
**应当合法**的数据，断言它进得去。前者证明约束不是摆设，后者防止约束写得太死
把正常数据也挡了（这种错更难发现——没人会去插违规数据，所以也发现不了）。

分工：**这一层只写需求里点过名的规则**，通用语法类（NOT NULL、枚举值拼错）不必每条都测。
命名格式：`表/规则：做什么 → 期望什么`。
"""
from harness import case, expect_error, expect_ok, one


def fid(cur, k):
    return one(cur, "select id from fixture_ids where k = %s", (k,))


@case("dict_region：四层地域建好后 depth 自动算成 1/2/3/4，不靠手填", group="constraints")
def _depth_auto(cur):
    got = [one(cur, "select depth from dict_region where id = %s", (fid(cur, k),))
           for k in ("region_wu", "region_taihu", "region_county", "region_point")]
    if got != [1, 2, 3, 4]:
        raise AssertionError("depth 应为 1/2/3/4，实际 %s（trg_region_depth 没生效？）" % got)


@case("dict_region：region_kind 写 'village' → 被枚举约束拦下", group="constraints")
def _kind_enum(cur):
    expect_error(cur, """
        insert into dict_region (dictionary_id, region_name_t, region_kind)
        select id, '某村', 'village' from dict_dictionary where slug = 'haining'
    """, code="23514", hint="region_kind")


@case("dict_phonology：is_absent=true 却不挂方言点 → 被 ck_phonology_absent_scope 拦下", group="constraints")
def _absent_needs_region(cur):
    expect_error(cur, """
        insert into dict_phonology (dictionary_id, type, code, is_absent)
        select id, '声母', 'zz', true from dict_dictionary where slug = 'haining'
    """, code="23514", hint="absent")


@case("dict_phonology：声母上给 tone_value → 被 ck_phonology_tone_value 拦下", group="constraints")
def _tone_value_only_on_tone(cur):
    expect_error(cur, """
        insert into dict_phonology (dictionary_id, type, code, tone_value)
        select id, '声母', 'q', '5' from dict_dictionary where slug = 'haining'
    """, code="23514", hint="tone_value")


@case("dict_base_character：mc_status='not_found' 但没写 searched_scope → 被 ck_base_mc_searched 拦下", group="constraints")
def _not_found_needs_scope(cur):
    expect_error(cur, """
        insert into dict_base_character (char_t, char_s, mc_status)
        values ('測', '测', '查证确无')
    """, code="23514", hint="ck_base_mc_searched")


@case("dict_base_character：variant_t 两项、variant_s 一项 → 被 ck_base_variant_pair 拦下", group="constraints")
def _variant_pair(cur):
    expect_error(cur, """
        insert into dict_base_character (char_t, char_s, variant_t, variant_s)
        values ('測', '测', '{測,測}', '{测}')
    """, code="23514", hint="variant")


@case("dict_variant_reading：同一条目再插一条 serial=1（换方言点也不行）→ 被唯一约束拦下", group="constraints")
def _vr_unique(cur):
    # 异读是辞典层面的，一条就一条；方言点在下一层 dict_pron。
    # 这里不带 region_id（列已删），同一条目重复序号应被 UNIQUE(character_id, serial) 拦下。
    expect_error(cur, """
        insert into dict_variant_reading (dictionary_id, character_id,
                                          variant_reading_serial, variant_reading_type)
        select d.id, c.id, 1, '白读'
          from dict_dictionary d, fixture_ids c
         where d.slug = 'haining' and c.k = 'char_wu'
    """, code="23505")


@case("dict_pron：同一条异读、同一个方言点再插一条 serial=1 → 被唯一约束拦下", group="constraints")
def _pron_unique(cur):
    expect_error(cur, """
        insert into dict_pron (dictionary_id, variant_reading_id, region_id,
                               pron_serial, roman_complete)
        select d.id, v.id, r.id, 1, 'ue5'
          from dict_dictionary d, fixture_ids v, fixture_ids r
         where d.slug = 'haining' and v.k = 'vr_wen' and r.k = 'region_point'
    """, code="23505")


@case("dict_revision：编辑摘要写两个字 → 被 summary >= 5 字拦下", group="constraints")
def _revision_summary_min(cur):
    expect_error(cur, """
        insert into dict_revision (dictionary_id, character_id, version_no, summary, snapshot)
        select d.id, c.id, 1, '改读音', '{}'::jsonb
          from dict_dictionary d, fixture_ids c
         where d.slug = 'haining' and c.k = 'char_wu'
    """, code="23514", hint="summary")


@case("dict_base_character：status 写 'ok' → 被枚举约束拦下", group="constraints")
def _base_status_enum(cur):
    expect_error(cur, """
        insert into dict_base_character (char_t, char_s, status)
        values ('試', '试', 'ok')
    """, code="23514", hint="status")


@case("dict_base_character：unicode_codepoint 由触发器自动写成 U+9F98（不手填）", group="constraints")
def _unicode_auto(cur):
    got = one(cur, "select unicode_codepoint from dict_base_character where id = %s", (fid(cur, "base_wu"),))
    if got != "U+9F98":
        raise AssertionError("「龘」的码位应为 U+9F98，实际 %r（trg_character_unicode 没生效？）" % got)


@case("dict_character：char_key 带半角标点（未归一）→ 被 ck_character_char_key_form 拦下", group="constraints")
def _char_key_must_be_normalized(cur):
    expect_error(cur, """
        insert into dict_character (dictionary_id, char_key)
        select id, '一不做,二不休' from dict_dictionary where slug = 'haining'
    """, code="23514", hint="ck_character_char_key_form")


@case("dict_character：char_key 为空串 → 被 ck_character_char_key_form 拦下", group="constraints")
def _char_key_not_empty(cur):
    expect_error(cur, """
        insert into dict_character (dictionary_id, char_key)
        select id, '' from dict_dictionary where slug = 'haining'
    """, code="23514", hint="ck_character_char_key_form")


@case("正向：半角逗号归一为全角；char_key 写成「一不做，二不休」可以插入", group="constraints")
def _char_key_fullwidth_ok(cur):
    got = one(cur, "select dict_char_key('一不做,二不休')")
    if got != "一不做，二不休":
        raise AssertionError("半角逗号应归一为全角，实际 %r" % got)
    expect_ok(cur, """
        insert into dict_character (dictionary_id, char_key, character_type)
        select id, '一不做，二不休', '多字' from dict_dictionary where slug = 'haining'
    """)


@case("正向：夹具整条链路合法（字位→条目→异读→读音→释义）能一路建起来", group="constraints")
def _fixture_chain_ok(cur):
    n = one(cur, """
        select count(*) from dict_pron p
          join dict_variant_reading v on v.id = p.variant_reading_id
          join dict_character c on c.id = v.character_id
          join dict_base_character b on b.id = c.base_character_id
         where p.id = %s
    """, (fid(cur, "pron_wen"),))
    if n != 1:
        raise AssertionError("读音没能挂到字位与条目上，夹具链条断了")


@case("正向：合法的方言点可以插入（约束没有把正常数据一起挡掉）", group="constraints")
def _legal_point_ok(cur):
    expect_ok(cur, """
        insert into dict_region (dictionary_id, region_name_t, region_name_s, region_kind, parent_id)
        select d.id, '黃灣', '黄湾', '方言点', p.id
          from dict_dictionary d, fixture_ids p
         where d.slug = 'haining' and p.k = 'region_county'
    """)
