-- ============================================================
-- 种子 3/3：音系（基准集 + 方言点差异）
-- 执行顺序：10 → 20 → 30（差异行要能挂到基准项上，所以基准集必须先写）
-- 依赖：20-region.sql 已建好至少一个 level=1 的方言点
--
-- 【基准集】region_id IS NULL，取各点的**并集**，不保证每点都有其中每一项。
-- 【差异行】region_id 非空，只有两种：
--      is_absent = false  → 该点这一项有自己的音值（改写）
--      is_absent = true   → 该点没有这一项（缺席）
--   没有第三种「本点新增一项」：某点独有的音要补进基准集，然后别的点
--   逐项标缺席。库里触发器会拦「差异行挂了基准集没有的 code」。
--
-- 【缺席行的硬规则】
--   is_absent = true 时 name / ipa / tone_value 必须全空（ck_phonology_absent_empty）。
--   缺席只说「没有」，不复制名称——复制了就会出现「基准改名、缺席行还是旧名」。
--
-- 【code 与调值】
--   code 是编纂者定的编号，跨方言点对齐靠它（各点的 '1' 都是阴平），
--   定下之后不能改语义；调值 tone_value 是各点实际读法，可以不同。
--   tone 的 code 用短文本：'1' '9' '10' 'T1' 都合法，不设上限。
--
-- 【当前状态】
--   本文件只有结构示例，**没有真实音系数据**。声母、韵母、调类需要从
--   《海宁方言志》或已有整理表录入；调值必须逐点核，不能从别的点抄。
--   录入方式二选一：手工按下面模板写 SQL，或等导入脚本（0.2 阶段）。
-- ============================================================

BEGIN;

-- ---------- 基准集：调类（示例结构，未启用） ----------
-- INSERT INTO dict_phonology (dictionary_id, region_id, type, code, name_t, name_s, tone_value, sort_order)
-- SELECT d.id, NULL, 'tone', v.code, v.name_t, v.name_s, v.tone_value, v.ord
-- FROM dict_dictionary d,
--      (VALUES
--          ('1', '阴平', '阴平', '53', 1),
--          ('2', '阳平', '阳平', '24', 2),
--          ('3', '阴上', '阴上', '44', 3),
--          ('4', '阳上', '阳上', '22', 4),
--          ('5', '阴去', '阴去', '35', 5),
--          ('6', '阳去', '阳去', '13', 6),
--          ('7', '阴入', '阴入', '5',  7),
--          ('8', '阳入', '阳入', '2',  8)
--      ) AS v(code, name_t, name_s, tone_value, ord)
-- WHERE d.slug = 'haining'
--   AND NOT EXISTS (
--       SELECT 1 FROM dict_phonology p
--       WHERE p.dictionary_id = d.id AND p.region_id IS NULL
--         AND p.type = 'tone' AND p.code = v.code
--   );

-- ---------- 基准集：声母（示例结构，未启用） ----------
-- INSERT INTO dict_phonology (dictionary_id, region_id, type, code, name_t, name_s, ipa, sort_order)
-- SELECT d.id, NULL, 'initial', v.code, v.name_t, v.name_s, v.ipa, v.ord
-- FROM dict_dictionary d,
--      (VALUES
--          ('p',  '帮', '帮', 'p',  1),
--          ('ph', '滂', '滂', 'pʰ', 2),
--          ('b',  '並', '並', 'b',  3),
--          ('ts', '精', '精', 'ts', 4)
--      ) AS v(code, name_t, name_s, ipa, ord)
-- WHERE d.slug = 'haining'
--   AND NOT EXISTS (
--       SELECT 1 FROM dict_phonology p
--       WHERE p.dictionary_id = d.id AND p.region_id IS NULL
--         AND p.type = 'initial' AND p.code = v.code
--   );

-- ---------- 基准集：韵母（示例结构，未启用） ----------
-- 同上，type 改 'final'，音值写进 ipa。

-- ---------- 方言点差异：改写 ----------
-- INSERT INTO dict_phonology (dictionary_id, region_id, type, code, name_t, name_s, ipa, tone_value, sort_order)
-- SELECT d.id, r.id, 'tone', '3', '阴上', '阴上', NULL, '33', 3
-- FROM dict_dictionary d
-- JOIN dict_region r ON r.dictionary_id = d.id AND r.region_name_t = '许村'
-- WHERE d.slug = 'haining'
--   AND NOT EXISTS (
--       SELECT 1 FROM dict_phonology p
--       WHERE p.dictionary_id = d.id AND p.region_id = r.id
--         AND p.type = 'tone' AND p.code = '3'
--   );

-- ---------- 方言点差异：缺席 ----------
-- 名称与音值必须留空（库里 CHECK 会拦）。
-- INSERT INTO dict_phonology (dictionary_id, region_id, type, code, is_absent, note)
-- SELECT d.id, r.id, 'tone', '8', true, '本点无阳入'
-- FROM dict_dictionary d
-- JOIN dict_region r ON r.dictionary_id = d.id AND r.region_name_t = '许村'
-- WHERE d.slug = 'haining'
--   AND NOT EXISTS (
--       SELECT 1 FROM dict_phonology p
--       WHERE p.dictionary_id = d.id AND p.region_id = r.id
--         AND p.type = 'tone' AND p.code = '8'
--   );

-- ---------- 拼音拼写规则（可选，与音系同结构） ----------
-- 见 dict_syllable_rule：一条规则描述「声母 + 韵母 + 调号 → roman_complete / roman_no_tone」。
-- 1.0 只存海宁基准集这一套；某点有儿化等特殊拼写时，只覆盖该点，不改全辞典。

COMMIT;
