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

-- ---------- 分组：声母九組、韵十六攝（学术通例，繁简各一份） ----------
-- 声母按发音部位分九组：唇（幫非）、舌（端知）、齿（精莊章）、牙（見）、喉（影）。
-- 每组有多少声母因底本而异（三十六字母与四十声母分组相同，只是非組、知組
-- 里的字多少不同），所以这里只给组名，不在组上记成员数。
INSERT INTO dict_mc_group (code, type, name_t, name_s, sort_order) VALUES
    ('ini_bang',   'initial', '幫組', '帮组', 10),
    ('ini_fei',    'initial', '非組', '非组', 20),
    ('ini_duan',   'initial', '端組', '端组', 30),
    ('ini_zhi',    'initial', '知組', '知组', 40),
    ('ini_jing',   'initial', '精組', '精组', 50),
    ('ini_zhuang', 'initial', '莊組', '庄组', 60),
    ('ini_zhang',  'initial', '章組', '章组', 70),
    ('ini_jian',   'initial', '見組', '见组', 80),
    ('ini_ying',   'initial', '影組', '影组', 90),
    ('fin_tong',   'final',   '通攝', '通摄', 10),
    ('fin_jiang',  'final',   '江攝', '江摄', 20),
    ('fin_zhi',    'final',   '止攝', '止摄', 30),
    ('fin_yu',     'final',   '遇攝', '遇摄', 40),
    ('fin_xie',    'final',   '蟹攝', '蟹摄', 50),
    ('fin_zhen',   'final',   '臻攝', '臻摄', 60),
    ('fin_shan',   'final',   '山攝', '山摄', 70),
    ('fin_xiao',   'final',   '效攝', '效摄', 80),
    ('fin_guo',    'final',   '果攝', '果摄', 90),
    ('fin_jia',    'final',   '假攝', '假摄', 100),
    ('fin_dang',   'final',   '宕攝', '宕摄', 110),
    ('fin_geng',   'final',   '梗攝', '梗摄', 120),
    ('fin_liu',    'final',   '流攝', '流摄', 130),
    ('fin_shen',   'final',   '深攝', '深摄', 140),
    ('fin_zeng',   'final',   '曾攝', '曾摄', 150),
    ('fin_xian',   'final',   '咸攝', '咸摄', 160)
ON CONFLICT (code) DO NOTHING;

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
-- 名称改动不影响引用；parent_code 填组代号（见文件开头的 dict_mc_group），如 ini_bang；
-- roman 填中古拼音（**不是拟音**，方案跟底本一致，没有就留空））：
--
-- INSERT INTO dict_mc_phonology (type, code, name_t, name_s, roman, parent_code, sort_order) VALUES
--     ('initial', 'P01', '幫', '帮', 'p',   'ini_bang', 10),
--     ('initial', 'P02', '滂', '滂', 'ph',  'ini_bang', 20),
--     ('initial', 'P03', '並', '并', 'b',   'ini_bang', 30),
--     ('initial', 'P04', '明', '明', 'm',   'ini_bang', 40)
--     ...
-- ON CONFLICT (type, code) DO NOTHING;

-- ---------- 韵母（待录入） ----------
-- 录入模板（206 韵，code 建议 M001…M206，parent_code 填摄代号，如 fin_tong）：
--
-- INSERT INTO dict_mc_phonology (type, code, name_t, name_s, roman, parent_code, sort_order) VALUES
--     ('final', 'M001', '東', '东', 'ung',  'fin_tong', 10),
--     ('final', 'M002', '冬', '冬', 'uong', 'fin_tong', 20)
--     ...
-- ON CONFLICT (type, code) DO NOTHING;

COMMIT;
