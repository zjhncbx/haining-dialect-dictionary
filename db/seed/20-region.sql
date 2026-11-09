-- ============================================================
-- 种子 2/3：地域树
-- 执行顺序：10 → 20 → 30
-- 依赖：10-dictionary.sql 已建好 slug='haining' 的辞典
--
-- 【两件事，别混】
--   region_kind = 这一级「能挂什么」：
--     point  = 方言点。读音、发音人、语料、示范音频只能挂这一档
--     county = 用字释义相对上级有变体的那一层（如海宁市），不挂读音
--     group  = 只作分片归类（吴语、太湖片），什么都不挂
--
--   depth = 树有多深（1、2、3…，不限）。**不要手填**：
--     trg_region_depth 按 parent_id 自动算，改挂上级会级联重算整棵子树。
--
--   所以「吴语 → 太湖片 → 海宁 → 硖石」是 depth 1/2/3/4，
--   kind 分别是 group / group / county / point。
--   一个点在第 4 层照样是 point —— 深度与「能不能挂读音」无关。
--
--   以前这两件事合成一列 region_level（1=点、2=县级、3+=归类），
--   读起来像「最多三层」，而且一个点必须记成 1，与它在树里第几层矛盾。
--
--   把点填成 county 去挂读音，库里会报错（trg_region_must_be_point），
--   报错文案直接说「不是方言点」——比事后查「两个点不一致」省事。
--
-- 【当前状态】
--   本文件只有模板，没有真实数据。海宁的方言点划分需要编纂者定：
--   同一行政区里可能分几个点，不同行政区也可能并成一个点，只能人来定。
--   下方列出的镇/街道是行政区划，不是方言点清单——未经确认不要直接启用。
--
--   待确认后，把注释里的 INSERT 取消注释、按真实清单改写再执行。
-- ============================================================

BEGIN;

-- ---------- 第一步：用字释义层（county） ----------
-- 只有一个县级单位时也必须建，因为它是方言点的父节点。
INSERT INTO dict_region (dictionary_id, region_name_t, region_name_s, parent_id, region_kind, note)
SELECT d.id, '海宁市', '海宁市', NULL, 'county', '县级：用字释义变体层，不作读音点'
FROM dict_dictionary d
WHERE d.slug = 'haining'
  AND NOT EXISTS (
      SELECT 1 FROM dict_region r
      WHERE r.dictionary_id = d.id AND r.region_name_t = '海宁市'
  );

-- ---------- 第二步：方言点（point） ----------
-- 模板：parent_id 取上面那个县级行；经纬度可空，填了就按 WGS84 十进制度。
-- 复制一段、改名字再执行，或用导入脚本批量写。
-- depth 不用写，触发器按 parent 算。
--
-- INSERT INTO dict_region
--     (dictionary_id, region_name_t, region_name_s, parent_id, region_kind, longitude, latitude, note)
-- SELECT d.id, '硤石', '硖石', p.id, 'point', 120.681000, 30.510000, '市区'
-- FROM dict_dictionary d
-- JOIN dict_region p ON p.dictionary_id = d.id AND p.region_name_t = '海宁市'
-- WHERE d.slug = 'haining'
--   AND NOT EXISTS (
--       SELECT 1 FROM dict_region r
--       WHERE r.dictionary_id = d.id AND r.region_name_t = '硤石'
--   );

-- ---------- 若往上还要挂「吴语 / 太湖片」 ----------
-- 先插父、再插子（触发器要读父的 depth，顺序反了会报「上级不存在」）：
--
-- INSERT INTO dict_region (dictionary_id, region_name_t, region_name_s, region_kind)
-- SELECT d.id, '吳語', '吴语', 'group' FROM dict_dictionary d WHERE d.slug = 'haining';
--
-- INSERT INTO dict_region (dictionary_id, region_name_t, region_name_s, parent_id, region_kind)
-- SELECT d.id, '太湖片', '太湖片', p.id, 'group'
-- FROM dict_dictionary d
-- JOIN dict_region p ON p.dictionary_id = d.id AND p.region_name_t = '吳語'
-- WHERE d.slug = 'haining';
--
-- 然后把海宁市的 parent_id 指到太湖片，它和它下面的点会级联重算 depth。

-- ---------- 候选清单（仅供编纂者核对，未启用） ----------
-- 海宁现行行政区划：硖石街道、海洲街道、海昌街道、马桥街道；
-- 许村镇、长安镇、周王庙镇、盐官镇、斜桥镇、袁花镇、丁桥镇、黄湾镇。
-- 方言点不一定与之一一对应：有的镇内部差异大要拆，有的相邻镇口音接近可并。
-- 定完之后请在 docs/1.0需求说明书.md 的凡例里写清划分依据。

COMMIT;
