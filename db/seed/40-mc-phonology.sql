-- ============================================================
-- 种子 4/4：中古音系（全平台通用，不挂辞典）
-- 执行顺序：10 → 20 → 30 → 40（与前面的辞典/地域无关，可独立执行）
--
-- 【这跟 30-phonology.sql 不是一回事】
--   30 号文件是**现代方言音系**：每部辞典、每个方言点各一套，存
--   dict_phonology（有 dictionary_id）。
--   本文件是**中古音坐标**：全平台共用一套，存 dict_mc_phonology
--   （没有 dictionary_id）。单字条目的中古音通过 dict_char_mc 的四个外键
--   指过来，检索「清母字」「唐韵平声」走的就是这个坐标。
--
-- 【当前状态】
--   韵书与调类已填（学术通例，无争议）；**声母与韵母留空待录入**——
--   《廣韻》40 声母、206 韵，抄错一个就会让整批字的中古音挂错，所以
--   必须对着底本逐条录，不能由程序猜。下面的注释给了写法模板。
--   在声母韵母录入之前，dict_char_mc 的 mc_initial_id / mc_final_id 可以为空，
--   中古音仍可正常著录（原文串 raw_text 与反切不受影响），只是按声母检索不到。
-- ============================================================

BEGIN;

-- ---------- 韵书 ----------
INSERT INTO dict_rhyme_book (code, name_t, name_s, era, sort_order, note) VALUES
    ('guangyun',        '廣韻',     '广韵',     '宋', 10, '206 韵。编纂首选：有廣韻就只写廣韻'),
    ('jiyun',           '集韻',     '集韵',     '宋', 20, '廣韻未收时查'),
    ('hongwuzhengyun',  '洪武正韻', '洪武正韵', '明', 30, '明代官韵，收字较广'),
    ('zhengzitong',     '正字通',   '正字通',   '明', 40, '字书，反切与韵书体系不同，作旁证')
ON CONFLICT (code) DO NOTHING;

-- ---------- 中古调类：平上去入 ----------
-- 中古拼音（roman）留空：四声在这套方案里怎么写由底本定，抄到再补
INSERT INTO dict_mc_phonology (type, code, name_t, name_s, sort_order) VALUES
    ('tone', 'T1', '平', '平', 10),
    ('tone', 'T2', '上', '上', 20),
    ('tone', 'T3', '去', '去', 30),
    ('tone', 'T4', '入', '入', 40)
ON CONFLICT (type, code) DO NOTHING;

-- ---------- 声母（待录入） ----------
-- 录入模板（对照底本逐条填，code 建议用 P01…P40 这样稳定的编号，
-- 名称改动不影响引用；parent_code 填组名，如「幫組」「端組」；
-- roman 填中古拼音（**不是拟音**，方案跟底本一致，没有就留空））：
--
-- INSERT INTO dict_mc_phonology (type, code, name_t, name_s, roman, parent_code, sort_order) VALUES
--     ('initial', 'P01', '幫', '帮', 'p',   '幫組', 10),
--     ('initial', 'P02', '滂', '滂', 'ph',  '幫組', 20),
--     ('initial', 'P03', '並', '并', 'b',   '幫組', 30),
--     ('initial', 'P04', '明', '明', 'm',   '幫組', 40)
--     ...
-- ON CONFLICT (type, code) DO NOTHING;

-- ---------- 韵母（待录入） ----------
-- 录入模板（206 韵，code 建议 M001…M206，parent_code 填摄，如「通摄」）：
--
-- INSERT INTO dict_mc_phonology (type, code, name_t, name_s, roman, parent_code, sort_order) VALUES
--     ('final', 'M001', '東', '东', 'ung',  '通摄', 10),
--     ('final', 'M002', '冬', '冬', 'uong', '通摄', 20)
--     ...
-- ON CONFLICT (type, code) DO NOTHING;

COMMIT;
