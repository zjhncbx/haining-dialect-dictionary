-- ============================================================
-- 种子 2/3：地域树
-- 执行顺序：10 → 20 → 30
-- 依赖：10-dictionary.sql 已建好 slug='haining' 的辞典
--
-- 【region_level 的含义，别填错】
--   1 = 读音变体层（村镇 / 街道的方言点）——示范音频、语料、读音组都只能挂这一级
--   2 = 用字释义变体层（县级）——同一县内用字一致的归并单位，不是读音点
--   3 起 = 只作分片归类，不参与读音
--
--   填成 2 级去挂读音，库里不会报错，但「人 × 点」比对永远不相等
--   （发音人归属点也必须是 1 级），而报错只会说「两个点不一致」，查起来绕远路。
--   所以 schema 里有 trg_region_must_be_point 统一校验四张表。
--
-- 【当前状态】
--   本文件只有模板，没有真实数据。海宁的方言点划分需要编纂者定：
--   同一行政区里可能分几个点，不同行政区也可能并成一个点，只能人来定。
--   下方列出的镇/街道是行政区划，不是方言点清单——未经确认不要直接启用。
--
--   待确认后，把注释里的 INSERT 取消注释、按真实清单改写再执行。
-- ============================================================

BEGIN;

-- ---------- 第一步：县级（level 2） ----------
-- 只有一个县级单位时也必须建，因为它是方言点的父节点。
INSERT INTO dict_region (dictionary_id, region_name_t, region_name_s, parent_id, region_level, note)
SELECT d.id, '海宁市', '海宁市', NULL, 2, '县级：用字释义变体层，不作读音点'
FROM dict_dictionary d
WHERE d.slug = 'haining'
  AND NOT EXISTS (
      SELECT 1 FROM dict_region r
      WHERE r.dictionary_id = d.id AND r.region_name_t = '海宁市'
  );

-- ---------- 第二步：方言点（level 1） ----------
-- 模板：parent_id 取上面那个县级行；经纬度可空，填了就按 WGS84 十进制度。
-- 复制一段、改名字再执行，或用导入脚本批量写。
--
-- INSERT INTO dict_region
--     (dictionary_id, region_name_t, region_name_s, parent_id, region_level, longitude, latitude, note)
-- SELECT d.id, '硖石', '硖石', p.id, 1, 120.681000, 30.510000, '市区'
-- FROM dict_dictionary d
-- JOIN dict_region p ON p.dictionary_id = d.id AND p.region_name_t = '海宁市'
-- WHERE d.slug = 'haining'
--   AND NOT EXISTS (
--       SELECT 1 FROM dict_region r
--       WHERE r.dictionary_id = d.id AND r.region_name_t = '硖石'
--   );

-- ---------- 候选清单（仅供编纂者核对，未启用） ----------
-- 海宁现行行政区划：硖石街道、海洲街道、海昌街道、马桥街道；
-- 许村镇、长安镇、周王庙镇、盐官镇、斜桥镇、袁花镇、丁桥镇、黄湾镇。
-- 方言点不一定与之一一对应：有的镇内部差异大要拆，有的相邻镇口音接近可并。
-- 定完之后请在 docs/1.0需求说明书.md 的凡例里写清划分依据。

COMMIT;
