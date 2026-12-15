-- ============================================================
-- 测试夹具：一份最小的、能挂住一条读音的数据集
--
-- 为什么要它：仓库里 seed 只有辞典 1 条与中古音 25 行，地域树与音系是空的
-- （20-region.sql / 30-phonology.sql 目前只有注释，等真实数据）。而一条读音要挂
-- 在「方言点」上，方言点要挂在「郡县」上，郡县要挂在「片」上——链条不断，才插得进去。
-- 没有这套夹具，约束测试连一条合法读音都造不出来，只能测空表。
--
-- 用法：由 db/test/run_all.py 在一个事务里执行，跑完整体 ROLLBACK，**不落库**。
-- 所以这里不写 BEGIN / COMMIT，也不做幂等清理。
--
-- 取 id 用临时表 fixture_ids（事务结束自动消失）：
--     select id from fixture_ids where k = 'region_point';
--
-- 三个注意：
--   1. dict_region.depth 不要手填，trg_region_depth 自己算。
--   2. Unicode 码位只存在底座（dict_base_character.unicode_codepoint），触发器自己算。
--   3. 音系用 zq/uqe/9 这类真实数据里不会出现的 code：seed 与填报表导进来的
--      基准集已经很满（28 声母 / 46 韵母 / 8 调类），用 p、ue、5 会撞唯一索引。
--   3. 「龘」用真实读法：文读 ue5、白读 i5（硖石）。造数据也照真实来，
--      否则测试与导入脚本对不上，等于两套世界。
-- ============================================================

create temp table fixture_ids (k text primary key, id bigint);

with t as (
    insert into dict_user (username, display_name, password_hash)
    values ('fixture_editor', '测试编辑', '!')
    returning id
)
insert into fixture_ids (k, id) select 'user', id from t;

with t as (
    insert into dict_region (dictionary_id, region_name_t, region_name_s, region_kind)
    select id, '吴语', '吴语', '片区' from dict_dictionary where slug = 'haining'
    returning id
)
insert into fixture_ids (k, id) select 'region_wu', id from t;

with t as (
    insert into dict_region (dictionary_id, region_name_t, region_name_s, region_kind, parent_id)
    select d.id, '太湖片', '太湖片', '片区', p.id
      from dict_dictionary d, fixture_ids p
     where d.slug = 'haining' and p.k = 'region_wu'
    returning id
)
insert into fixture_ids (k, id) select 'region_taihu', id from t;

with t as (
    insert into dict_region (dictionary_id, region_name_t, region_name_s, region_kind, parent_id)
    select d.id, '海寧', '海宁', '县市', p.id
      from dict_dictionary d, fixture_ids p
     where d.slug = 'haining' and p.k = 'region_taihu'
    returning id
)
insert into fixture_ids (k, id) select 'region_county', id from t;

with t as (
    insert into dict_region (dictionary_id, region_name_t, region_name_s, region_kind, parent_id)
    select d.id, '硤石', '硖石', '方言点', p.id
      from dict_dictionary d, fixture_ids p
     where d.slug = 'haining' and p.k = 'region_county'
    returning id
)
insert into fixture_ids (k, id) select 'region_point', id from t;

with t as (
    insert into dict_region (dictionary_id, region_name_t, region_name_s, region_kind, parent_id)
    select d.id, '鹽官', '盐官', '方言点', p.id
      from dict_dictionary d, fixture_ids p
     where d.slug = 'haining' and p.k = 'region_county'
    returning id
)
insert into fixture_ids (k, id) select 'region_point2', id from t;

with t as (
    insert into dict_phonology (dictionary_id, type, code, ipa)
    select id, '声母', 'zq', 'zq' from dict_dictionary where slug = 'haining'
    returning id
)
insert into fixture_ids (k, id) select 'ph_initial', id from t;

with t as (
    insert into dict_phonology (dictionary_id, type, code, ipa)
    select id, '韵母', 'uqe', 'uqe' from dict_dictionary where slug = 'haining'
    returning id
)
insert into fixture_ids (k, id) select 'ph_final', id from t;

with t as (
    insert into dict_phonology (dictionary_id, type, code, name_t, name_s, tone_value)
    select id, '调类', '9', '陰去', '阴去', '9' from dict_dictionary where slug = 'haining'
    returning id
)
insert into fixture_ids (k, id) select 'ph_tone', id from t;

with t as (
    insert into dict_base_character (char_t, char_s, status, mc_status)
    values ('龘', '龘', '已通过', '尚未查证')
    returning id
)
insert into fixture_ids (k, id) select 'base_wu', id from t;

with t as (
    insert into dict_character (dictionary_id, standard_character_t, standard_character_s,
                                char_key, char_key_s, base_character_id)
    select d.id, '龘', '龘', '龘', '龘', b.id
      from dict_dictionary d, fixture_ids b
     where d.slug = 'haining' and b.k = 'base_wu'
    returning id
)
insert into fixture_ids (k, id) select 'char_wu', id from t;

-- 异读是辞典层面的读法分类，不分方言点；方言点挂在下面的读音上
with t as (
    insert into dict_variant_reading (dictionary_id, character_id,
                                      variant_reading_serial, variant_reading_type)
    select d.id, c.id, 1, '文读'
      from dict_dictionary d, fixture_ids c
     where d.slug = 'haining' and c.k = 'char_wu'
    returning id
)
insert into fixture_ids (k, id) select 'vr_wen', id from t;

with t as (
    insert into dict_pron (dictionary_id, variant_reading_id, region_id, pron_serial,
                           roman_complete)
    select d.id, v.id, r.id, 1, 'ue5'
      from dict_dictionary d, fixture_ids v, fixture_ids r
     where d.slug = 'haining' and v.k = 'vr_wen' and r.k = 'region_point'
    returning id
)
insert into fixture_ids (k, id) select 'pron_wen', id from t;

with t as (
    insert into dict_meaning (dictionary_id, variant_reading_id, meaning_serial,
                              meaning_main_t, meaning_main_s)
    select d.id, v.id, 1, '喂食的动作', '喂食的动作'
      from dict_dictionary d, fixture_ids v
     where d.slug = 'haining' and v.k = 'vr_wen'
    returning id
)
insert into fixture_ids (k, id) select 'meaning_1', id from t;
