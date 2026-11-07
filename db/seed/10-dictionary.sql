-- ============================================================
-- 种子 1/3：租户、品牌、辞典主体
-- 执行顺序：10 → 20 → 30（本文件必须最先）
-- 依赖：db/schema.sql
-- 幂等：重复执行不会产生重复行（全部带 WHERE NOT EXISTS）
--
-- 只放「一部辞典必须有的那一行」。条目、音系、地域都在后面两个文件。
-- slug 一旦定下不要改：代码与导入脚本按 slug 定位辞典，不靠自增 id。
-- ============================================================

BEGIN;

-- 运营主体（租户）。机构或个人都允许，type=individual 用于个人自办辞典。
INSERT INTO dict_tenant (name, type, note)
SELECT '海宁市潮百相公益发展协会', 'org', '「潮人语」语保品牌的运营主体'
WHERE NOT EXISTS (
    SELECT 1 FROM dict_tenant WHERE name = '海宁市潮百相公益发展协会'
);

-- 品牌＝署名，不是站点。个人自办辞典可以不挂品牌（dict_dictionary.brand_id 可空）。
INSERT INTO dict_brand (tenant_id, name_t, name_s, ownership, owner_note)
SELECT t.id, '潮人语', '潮人语', 'own', '协会自有品牌'
FROM dict_tenant t
WHERE t.name = '海宁市潮百相公益发展协会'
  AND NOT EXISTS (SELECT 1 FROM dict_brand b WHERE b.name_t = '潮人语');

-- 辞典主体。
INSERT INTO dict_dictionary (
    tenant_id, brand_id, name_t, name_s, slug,
    intro_t, intro_s, description_t, description_s,
    license_code, is_public, allow_submission
)
SELECT t.id, b.id,
       '海宁方言辞典', '海宁方言辞典', 'haining',
       '海宁市吴语词汇与读音的协作辞典。', '海宁市吴语词汇与读音的协作辞典。',
       '', '', 'CC-BY-NC-SA-4.0', true, true
FROM dict_tenant t
JOIN dict_brand b ON b.tenant_id = t.id AND b.name_t = '潮人语'
WHERE t.name = '海宁市潮百相公益发展协会'
  AND NOT EXISTS (SELECT 1 FROM dict_dictionary d WHERE d.slug = 'haining');

COMMIT;
