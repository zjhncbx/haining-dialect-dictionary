-- =====================================================================
-- 潮人语 · 方言辞典协作平台  schema.sql
-- 目标库：PostgreSQL 16（需 pg_trgm；UNIQUE NULLS NOT DISTINCT 需 PG15+）
-- 对应文档：1.0需求说明书.md v1.36-draft
-- 用法：psql -v ON_ERROR_STOP=1 -d dict -f schema.sql
--
-- 【实测】
--   2026-11-09 在 PostgreSQL 16.2（Windows x64，initdb --locale=C）上
--   整份脚本在干净库一次执行通过：54 表、13 视图、42 个触发器（2026-12-15 v1.62 复验；
--   v1.49 首验时 43 个，v1.61 删 trg_character_unicode 后为 42）
--   （11 个显式 + updated_at 批量挂的 29 个）、10 个函数、pg_trgm 已装。
--   语句总数不在文档里标——按分号数会受函数体影响，口径对不上；以表/视图/触发器数为准。
--   v1.28 的结构性改动：音频改多对多（dict_pron_audio）、新增中古音系
--   两张表（dict_mc_phonology / dict_rhyme_book）、新增音频批次暂存两张表、
--   删除 dict_syllable_rule。
--   另跑了 81 项冒烟测试（建条目、传音频、录中古音、配音系、语料归属点、
--   归一键、删条目、查 12 个视图、释义必填性、同形嫌疑、读音缺口），全过。测试暴露并已修掉三处只靠静态检查
--   发现不了的问题：
--     · 音系差异行的层级错误被「基准集没有这一项」挡在前面，报错指向错因
--     · dict_char_key 曾按 [:punct:] 清标点，在 C locale 下清不到全角标点，
--       于是同一条目多打个逗号就成两条；修的时候又差点矫枉过正——**标点
--       不能删**（熟语「一不做，二不休」里的逗号是内容），改为 NFKC 折平
--       全半角、只去空白（见该函数注释）
--     · 发音人/语料的「属于哪个点」填成县级不会报错，但会让 4.2 的
--       「人 × 点」比对永远不等，报错只说「两个点不一致」——现由
--       trg_region_must_be_point 统一校验四张表的点层级
--   冒烟脚本不在本文件内（它含测试数据，不适合随建库脚本发布）。
-- =====================================================================
--
-- 【这份文件是什么】
--   把《1.0 需求说明书》里「保留 9 张表 + 新建约 30 张表」落成可执行的建表语句。
--   它不含任何程序逻辑、界面或权限实现，只有结构、约束与索引。
--   约束写在库里，比写在文档里可靠：文档说「原文串必存」，靠编辑自觉；
--   库里写 NOT NULL，漏了就存不进去。
--
-- 【全局约定】
--   1) 主键一律 bigserial 代理键。原 Excel 用的是复合字符串 ID
--      （如 `艙[1]`、`释义标识-例句序号`），改成代理键后：
--        · 外键只占 8 字节，改字头不必连锁改 ID；
--        · 业务唯一性改用 UNIQUE 约束表达，语义比字符串拼接清楚。
--      原复合 ID 规则仍在（见各表 *_serial 列），只是不再当主键。
--   2) 所有内容表带 dictionary_id：多辞典共库、按辞典隔离（R1）。
--      漏这列 = 多辞典隔离做不到，事后补列要回填全部历史数据。
--   3) 所有内容表带 created_at / updated_at / created_by。
--      updated_at 由触发器 set_updated_at() 维护，业务代码不用管。
--   4) 繁简双份（Q1）：成对列 `_t` / `_s`，两列均 NOT NULL DEFAULT ''
--      ——由机器先填、人再改，避免「只有一半」的数据。
--      每对配 `_t_status` / `_s_status`：auto（机器转，未核对）/
--      checked（人工看过）/ edited（人工改过）。auto 在审核台显示黄标。
--      **字头例外（v1.62）**：dict_character 的字头就是 char_key / char_key_s
--      （归一键，全角标点、无空白），不另存 standard_character_t/_s 与核对状态。
--   5) 枚举一律用 text + CHECK，不用 PG 的 enum 类型。
--      理由：enum 加值要 ALTER TYPE，回滚麻烦；且字书、调类、字表这些
--      取值集合会扩充，写死会逼着改表。CHECK 改起来只是一条 ALTER。
--   6) 时间一律 timestamptz，不用 timestamp（跨时区导出会错）。
--
-- 【写这份 schema 时发现的 7 处文档漏洞（已按注释中的方案定住）】
--   A. dict_variant_reading.variant_reading_type 的「借用」值应删除。
--      「借用」是用字性质（dict_character.char_origin_type），不是异读类型。
--      留着会让同一事实两处存，且可能互相矛盾。
--   B. 调类外键的落点从 dict_pron 改到 dict_pron_syllable。
--      多字条目一个读音有多个调，dict_pron 单列存不下；单字是 seq=1 特例。
--      若仍在 dict_pron 存 tone_id，多字要么留空要么只存首字调，都是错的。
--   C. 中古音收进底层字位 dict_base_character，不再有辞典级 dict_char_mc。
--      中古音是字的客观属性，与繁简体、异体、古字一样全平台一份；
--      每部辞典各自重录就是 v1.48 要消灭的「每个字典重新搞一遍」。
--      一个字位只记一条中古音：
--        · 韵书里的「一字多切」（《廣韵》「長」直良切 又 知丈切）不是「一字多音」：
--          中古音不同即分条（§7.5.1 判据②）——底层字位里另起一行。
--          方言里同一切语下的另一种念法是又音，不另立条目，记 dict_pron.pron_serial。
--        · 异书互见（《廣韵》七岡切 /《集韵》千岡切）是同一个音的不同著录，
--          编纂实际是「有《廣韵》就只写《廣韵》，没有再看别的书」，只采信一部。
--      辞典条目通过 base_character_id 引用底层字位行，本字全引用、借用只取字形。
--   D. 中古音栏写「无」的，是一条查证结论，不是「字晚起」。
--      编纂实际写法只有一个字：无。它表示「韵书里查不到、也没有古字或
--      异体字可以取音」——哪怕只在《洪武正韵》里找到依据，就不会写「无」。
--      所以它落成 mc_status=not_found（要建记录、存原文串、记查证范围）。
--      「无」是事实，「晚起」是对事实的解释；事实可复核，解释会变。
--      char_era（字源年代）在 v1.48 删除：中古音栏已含「查过但韵书没有」，
--      年代断言既不填也无处可填。
--      连带补 mc_status=unknown（已建档尚未查证），与 not_found 分开：
--      前者是没查的缺口，后者是查过的结论，统计口径完全不同。
--   E. dict_region 经纬度加了范围 CHECK。原 Excel 把经纬度填反了
--      （经度 30、纬度 120），有 CHECK 后反填会被库直接拒掉。
--   F. 音系的维度是「辞典 × 方言点」，而方言点之间是**差异**关系，不是各一套。
--      海宁各点音系只差几项，原设计「region 非空＝整套覆写」会让每加一个点
--      就要复制 90 多行，改基准一项还要去改 N 个点里照抄的行，人一定会漏。
--      改为差异存储：行不存在＝继承，行存在＝改写或标缺席（**没有「新增」**，
--      某点独有的一律补进基准集，见下）。
--
--      ⚠ 这里的「缺项」是**真实现象，不是边角情况**：同一部辞典下，
--      某点的某些声母、某些韵母在另一点根本不存在（各点调类数目也不同）。
--      所以 region_id 为空的那一套只能叫「基准集」，含义是**各点并集**，
--      不能叫「通用」——「通用」会让人以为「各点都有的那些」，
--      于是一发现本点缺某项，就去把基准项删掉，别的点跟着一起丢。
--      另有一条操作纪律：**基准集取并集**——只要某个方言点真的有这个音，
--      就该并进基准集，哪怕别的点都没有。于是同一条法则正反两用：
--        · 发现某点有、基准没有 → 改基准集，不要在该点记「新增」；
--        · 某点没有 → 在该点标缺席，不要指望基准集里也不收。
--      反过来做（基准只放某一个代表点、别点记「新增」）会让每一次新增
--      都变成「回头给先前所有点补缺席行」，工作量方向是反的。
--
--      连带三件事：① 引用侧原来没闭环（硖石的读音可以引用许村的韵母、
--      声母列可以指向调类，库里全放行、页面还像对的），补触发器；
--      ② 合并结果写成视图 v_phonology_effective，只写一次，别在应用层到处拼；
--      ③ 拼写不设规则表：声母/韵母/调类各自带 roman，按顺序直接拼接即可
--      （见第三节末）。原先那张 dict_syllable_rule 是把「同一个符号存两遍」，
--      已删。
--   G. 示範音頻原来只有一列文本 key，没有发音人、录音人、录制时间、授权。
--      音频是人的声音，这一列等于「上线即无授权证据」；而且一段录音切三十段
--      就要把同样的元数据填三十遍，必然填不一致。
--      改为「读音行 ↔ 音频」多对多（dict_pron_audio）：一行可挂 0..N 条、
--      至多一条为主；反过来一段录音也能被多行共用（单字按音节上传时，
--      同音节的几个字条共用一个文件）。**dict_pron 上不放 audio_id**——
--      一列只能挂一条，等于替编者先做了「哪条更好」的判断。
--      发音人库独立成 dict_speaker
--      （4.1，**发音人不是平台用户**，老人不上网，账号和声音是两件事）。
--      dict_speaker 由**语料与示範音頻共用**，dict_corpus 原来那 6 个
--      speaker_* 扁平字段（编号/姓名/年龄/性别/职业/迁居）收成 speaker_id：
--      两处存同一个人，迟早对不上，而且每录一条都要重填一遍。
--      同时把「谁可以录」落成触发器：没有归属方言点、归属点与音频点不一致、
--      未签授权、已停用的人，录音传不上去——资格写在文档里只是口号，写在
--      库里才是约束（文档 §3.3）。**校验到「人 × 点」**：一个点的口音不能
--      替另一点作示范，这正是「是否母语者」这种布尔做不到的地方。
--      资格只挂在示範音頻上，不挂在发音人库上：语料可采任何人，
--      否则只说过几句话的发音合作人根本进不了库。
--      发音人库另可挂账号（`user_id` + `claim_status`，可空）：认领后个人页
--      看得到自己的贡献（视图 v_speaker_contribution 按 speaker_id 汇总，
--      不按上传人）。老人多半一辈子不认领，所以这一列必须可空（§3.4）。
-- =====================================================================

BEGIN;

CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- ---------------------------------------------------------------------
-- 通用函数
-- ---------------------------------------------------------------------

-- updated_at 自动维护
CREATE OR REPLACE FUNCTION set_updated_at() RETURNS trigger AS $$
BEGIN
    NEW.updated_at := now();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- 审计日志只追加：拦掉 UPDATE / DELETE（6.8.2「只追加不修改」）
CREATE OR REPLACE FUNCTION forbid_mutation() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION '审计日志只允许追加，不允许 % 操作', TG_OP;
    RETURN NULL;   -- 不可达，仅为让 plpgsql 的返回路径完整
END;
$$ LANGUAGE plpgsql;


-- =====================================================================
-- 一、组织层：租户 / 品牌 / 集合
--   租户必有（谁签协议、谁担责）
--   品牌可空（个人自办辞典没有品牌，不必编一个假名号）
--   集合多对多（一部辞典可以同时出现在潮人语站点与吴语学堂）
-- =====================================================================

-- 租户：机构或个人。1.0 只有「潮人语」一条，但允许 individual
CREATE TABLE dict_tenant (
    id          bigserial PRIMARY KEY,
    name        text        NOT NULL,
    type        text        NOT NULL DEFAULT '机构'
                CHECK (type IN ('机构', '个人')),
    contact     text,
    note        text,
    created_at  timestamptz NOT NULL DEFAULT now(),
    updated_at  timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE  dict_tenant IS '租户：签协议、担责、付托管费的主体。1.0 只建表不建界面';
COMMENT ON COLUMN dict_tenant.type IS 'org 机构 / individual 个人（如一个人自办诸暨辞典）';

-- 品牌：署谁的名。可空，一部辞典至多一个品牌
CREATE TABLE dict_brand (
    id              bigserial PRIMARY KEY,
    tenant_id       bigint      NOT NULL REFERENCES dict_tenant(id),
    name_t          text        NOT NULL,
    name_s          text        NOT NULL DEFAULT '',
    ownership       text        NOT NULL DEFAULT '合作'
                    CHECK (ownership IN ('自有', '合作', '代管')),
    owner_note      text,
    can_offline_by  text,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE  dict_brand IS '品牌＝署名单位，不是站点。吴语学堂不是品牌，是集合（见 dict_collection）';
COMMENT ON COLUMN dict_brand.ownership IS 'own 自有 / partner 合作 / managed 代管。合作品牌的下线权在对方，协会不能单方面决定';
COMMENT ON COLUMN dict_brand.can_offline_by IS '谁有权决定下线：写清主体名称，避免出事时找不到人';

-- 集合：一组辞典的陈列单位，可有独立域名与主题。一部辞典可属多个集合
CREATE TABLE dict_collection (
    id              bigserial PRIMARY KEY,
    tenant_id       bigint      REFERENCES dict_tenant(id),
    name_t          text        NOT NULL,
    name_s          text        NOT NULL DEFAULT '',
    slug            text        NOT NULL,
    domain          text,
    theme           jsonb       NOT NULL DEFAULT '{}'::jsonb,
    operator_note   text,
    can_offline_by  text,
    is_public       boolean     NOT NULL DEFAULT true,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (slug)
);
COMMENT ON TABLE  dict_collection IS '集合＝在哪能一次查到。吴语学堂登记为此表：名称在社群、工商主体是个体户、网站归第三人，operator_note 写明三权分离';
COMMENT ON COLUMN dict_collection.theme IS '首页配置、主色、栏位顺序等，键值自由，1.0 不做编辑界面';
COMMENT ON COLUMN dict_collection.can_offline_by IS '下线权归属。合作集合须由对方决定，平台不能单方面下线';

-- 集合 × 辞典（多对多）
CREATE TABLE dict_collection_dictionary (
    id             bigserial PRIMARY KEY,
    collection_id  bigint  NOT NULL REFERENCES dict_collection(id) ON DELETE CASCADE,
    dictionary_id  bigint  NOT NULL,   -- 外键在 dict_dictionary 建好后补
    sort_order     int     NOT NULL DEFAULT 0,
    is_listed      boolean NOT NULL DEFAULT true,
    created_at     timestamptz NOT NULL DEFAULT now(),
    UNIQUE (collection_id, dictionary_id)
);
COMMENT ON TABLE dict_collection_dictionary IS '同一部辞典可同时出现在潮人语站点与吴语学堂；is_listed=false 表示已加入但不陈列';
COMMENT ON COLUMN dict_collection_dictionary.sort_order IS '集合内排序，越小越前';


-- =====================================================================
-- 二、平台层：用户 / 辞典 / 成员 / 页面
-- =====================================================================

CREATE TABLE dict_user (
    id             bigserial PRIMARY KEY,
    username       text        NOT NULL,
    email          text,                      -- 保留字段，1.0 不发邮件（6.7.6）
    display_name   text        NOT NULL DEFAULT '',
    password_hash  text        NOT NULL,
    bio            text,
    is_superadmin  boolean     NOT NULL DEFAULT false,
    is_active      boolean     NOT NULL DEFAULT true,
    created_at     timestamptz NOT NULL DEFAULT now(),
    updated_at     timestamptz NOT NULL DEFAULT now(),
    UNIQUE (username)
);
COMMENT ON COLUMN dict_user.email IS '仅作账号标识与找回，1.0 不接 SMTP、不发任何邮件';

CREATE TABLE dict_dictionary (
    id               bigserial PRIMARY KEY,
    tenant_id        bigint      NOT NULL REFERENCES dict_tenant(id),
    brand_id         bigint      REFERENCES dict_brand(id),   -- 可空：个人自办无品牌
    name_t           text        NOT NULL,
    name_s           text        NOT NULL DEFAULT '',
    slug             text        NOT NULL,
    intro_t          text        NOT NULL DEFAULT '',
    intro_s          text        NOT NULL DEFAULT '',
    description_t    text        NOT NULL DEFAULT '',
    description_s    text        NOT NULL DEFAULT '',
    license_code     text        NOT NULL DEFAULT 'CC-BY-NC-SA-4.0',
    is_public        boolean     NOT NULL DEFAULT false,
    allow_submission boolean     NOT NULL DEFAULT true,
    status           text        NOT NULL DEFAULT '启用'
                     CHECK (status IN ('启用', '归档')),
    quota_soft_limit bigint,                  -- 条目数软上限，仅提示不阻断（6.1.7）
    created_at       timestamptz NOT NULL DEFAULT now(),
    updated_at       timestamptz NOT NULL DEFAULT now(),
    UNIQUE (slug)
);
COMMENT ON TABLE  dict_dictionary IS '一部独立辞书，数据隔离与权限的最小单位';
COMMENT ON COLUMN dict_dictionary.brand_id IS '可为空。个人自办的辞典没有品牌，不必造一个；目录页按「无品牌」单独归类';
COMMENT ON COLUMN dict_dictionary.status IS 'active 正常开放投稿 / archived 只读归档：不可提交新修订，但可读可导出';
COMMENT ON COLUMN dict_dictionary.license_code IS '对外协议不随品牌变，一律 CC BY-NC-SA 4.0；不同意则 is_public=false 只做内部使用';

ALTER TABLE dict_collection_dictionary
    ADD CONSTRAINT dict_collection_dictionary_dictionary_fk
    FOREIGN KEY (dictionary_id) REFERENCES dict_dictionary(id) ON DELETE CASCADE;

-- 成员：用户 × 辞典 × 角色（落实 R1「按辞典隔离」）
CREATE TABLE dict_dictionary_member (
    id             bigserial PRIMARY KEY,
    dictionary_id  bigint      NOT NULL REFERENCES dict_dictionary(id) ON DELETE CASCADE,
    user_id        bigint      NOT NULL REFERENCES dict_user(id) ON DELETE CASCADE,
    role           text        NOT NULL DEFAULT '编辑'
                   CHECK (role IN ('管理员', '审核员', '编辑', '只读')),
    granted_by     bigint      REFERENCES dict_user(id),
    created_at     timestamptz NOT NULL DEFAULT now(),
    UNIQUE (dictionary_id, user_id)
);
COMMENT ON COLUMN dict_dictionary_member.role IS 'admin 辞典管理员 / reviewer 审核员 / editor 编辑者 / viewer 只读';

-- 公告与凡例（带版本）
CREATE TABLE dict_page (
    id             bigserial PRIMARY KEY,
    dictionary_id  bigint      NOT NULL REFERENCES dict_dictionary(id) ON DELETE CASCADE,
    page_type      text        NOT NULL CHECK (page_type IN ('公告', '凡例')),
    title_t        text        NOT NULL,
    title_s        text        NOT NULL DEFAULT '',
    content_t      text        NOT NULL DEFAULT '',
    content_s      text        NOT NULL DEFAULT '',
    content_t_status text      NOT NULL DEFAULT '自动' CHECK (content_t_status IN ('自动', '已核', '已改')),
    content_s_status text      NOT NULL DEFAULT '自动' CHECK (content_s_status IN ('自动', '已核', '已改')),
    version_no     int         NOT NULL DEFAULT 1,
    is_current     boolean     NOT NULL DEFAULT true,
    created_by     bigint      REFERENCES dict_user(id),
    created_at     timestamptz NOT NULL DEFAULT now(),
    updated_at     timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE dict_page IS '公告与编纂凡例。改一次插一行新版本，旧版 is_current=false 保留以便回看';
COMMENT ON COLUMN dict_page.page_type IS 'notice 公告 / guide 凡例（固定页面，独立于条目）';

CREATE INDEX idx_page_current ON dict_page (dictionary_id, page_type) WHERE is_current;

-- 托管用量日快照（只记账，不定价不定价不收款）
CREATE TABLE dict_quota_snapshot (
    id                     bigserial PRIMARY KEY,
    dictionary_id          bigint  NOT NULL REFERENCES dict_dictionary(id) ON DELETE CASCADE,
    snapshot_date          date    NOT NULL,
    entry_count            int     NOT NULL DEFAULT 0,
    storage_bytes          bigint  NOT NULL DEFAULT 0,
    member_count           int     NOT NULL DEFAULT 0,
    monthly_active_editors int     NOT NULL DEFAULT 0,
    created_at             timestamptz NOT NULL DEFAULT now(),
    UNIQUE (dictionary_id, snapshot_date)
);
COMMENT ON TABLE dict_quota_snapshot IS '每日算一次：条目数、音频与配图占用、成员数、月活编辑数。超过软上限只提示管理员，不阻断编辑';


-- =====================================================================
-- 三、配置层：音系（声母 / 韵母 / 调类）
--   这张表是「接第二部方言不用改代码」的关键：
--   调类条数不设上限，不排成 tone1…tone8 八列，不用 enum，
--   也不加 CHECK(code BETWEEN 1 AND 8)。
--   填几个调是数据的事，不是结构的事。
-- =====================================================================

--   维度：dictionary_id × region_id × type × code
--   基准集（region 为空）取**各方言点的并集**，不是「各点共同拥有的那些」。
--   所以基准集里的某一项，某些点可能根本没有——这正常，用缺席行记。
--
--   region 非空的行是「相对基准集的调整」，按编纂的说法是**三态**：
--
--     完全继承  → 没有这一行，一切取基准（默认态，不落行）
--     改写      → 有行、非缺席：拼音字母/调号不变，IPA 或调值不同
--     缺席      → 有行、is_absent：基准有、该点没有这一项
--
--   完全继承不落行：记一行与基准逐字段相同的差异行不增加任何信息，反而
--   让「改基准一处、各点跟着变」这条性质在自己身上失效——基准改了，那行
--   还停在旧音值上。代价是「这个点核过没有」无从记录；1.0 用界面上的
--   「另有 N 项待确认」提示代替，不为此建表。
--
--   因此录入侧只写两种：改写、缺席；**不写的项就是完全继承，不设
--   「完全继承」这个可选项**——可选就会有人选，选了就落行，回到上面那段。
--
--   code 是什么，按类型定（编纂侧只有这一列要对齐，所以必须一眼看懂）：
--     声母 / 韵母 → code 就是它的拼音字母（tsh / aon）
--     调类        → code 就是调号（1 / 2 / T1），roman 同值，即拼音末尾那个数字
--   声母、韵母**不设名称**：现代音系的声韵没有「幫」「東」那类惯用名，
--   认它靠拼音字母 + IPA 两样就够；name_t / name_s 只有调类（调名「陰平」）才填。
--
--   ⚠ 没有第三种「某点新增一项」。若发现某点有、基准集没有，正确动作是
--   **把它补进基准集**，而不是在该点记一条别人的基准里不存在的行。
--   理由：基准集是并集，任何真实存在的音都该在基准里；记成「新增」等于
--   把「基准集还没并全」这个临时状态固化进数据，以后每加一个点都可能重犯。
--   所以差异行只能**调整**基准项，不能**扩充**音系（库里有触发器拦）。
--
--   ⚠ 早先写成「非空＝整套覆写」，那等于每加一个方言点就复制 90 多行
--   （30 声母 + 55 韵母 + 8 调），改基准的一项还要记得去改 N 个点里照抄的行，
--   人一定会漏。差异存储把「改一次」收敛成一次。
--
--   必须能表达「缺席」：某点少一个声母、少一个韵母、少一个调，都属常态。
--   只存差异时「没有这一行」等于「继承」，两者无法区分，
--   于是本点并不存在的那一项会悄悄冒出来。
--
--   并集基准的代价要说清：新建一个方言点时，它默认继承**全部**基准项，
--   包括别的点独有的那些，所以必须逐项确认有无。这不是缺陷——
--   既然各点确实不同，「音值只存一份」和「有无逐点确认」本来就只能二选一。
-- ---------------------------------------------------------------------
CREATE TABLE dict_phonology (
    id             bigserial PRIMARY KEY,
    dictionary_id  bigint  NOT NULL REFERENCES dict_dictionary(id) ON DELETE CASCADE,
    region_id      bigint,                    -- 空＝辞典基准；非空＝该点相对基准的差异行
    type           text    NOT NULL CHECK (type IN ('声母', '韵母', '调类')),
    code           text    NOT NULL,          -- 短文本：'1' / '9' / '10' / 'T1' 都合法
    name_t         text    NOT NULL DEFAULT '',  -- 调名「陰平」；声母韵母留空，不设名称
    name_s         text    NOT NULL DEFAULT '',
    ipa            text,                      -- 声母/韵母的音值，如 tsʰ / ɑ̃
    roman          text,                      -- 这一项自己的拼写符号：声母 ts、韵母 aon、调类 1（无拼写规则表，直接组合）。声母韵母同 code
    tone_value     text,                      -- 调值，如 53 / 445 / 12 / 23。只对 tone 有效
    sort_order     int     NOT NULL DEFAULT 0,
    is_absent      boolean NOT NULL DEFAULT false,   -- 该点没有这一项（显式缺席）
    is_active      boolean NOT NULL DEFAULT true,    -- 停用而非删除：历史读音仍引用它
    merged_into_id bigint  REFERENCES dict_phonology(id),  -- 合并去向
    note           text,
    created_at     timestamptz NOT NULL DEFAULT now(),
    updated_at     timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ck_phonology_tone_value
        CHECK (type = '调类' OR tone_value IS NULL),
    CONSTRAINT ck_phonology_absent_scope
        CHECK (NOT is_absent OR region_id IS NOT NULL),
    CONSTRAINT ck_phonology_absent_empty
        CHECK (NOT is_absent OR (name_t = '' AND name_s = ''
                                 AND ipa IS NULL AND tone_value IS NULL
                                 AND merged_into_id IS NULL)),
    CONSTRAINT ck_phonology_active_not_merged
        CHECK (is_active OR merged_into_id IS NULL),
    CONSTRAINT ck_phonology_not_self_merge
        CHECK (merged_into_id IS NULL OR merged_into_id <> id)
);
COMMENT ON TABLE  dict_phonology IS '音系：声母 / 韵母 / 调类清单。维度＝辞典 × 方言点 × 类型 × 编号。region_id 为空的是**基准集**——取各方言点的并集，不保证每点都有其中的每一项；region_id 非空的是**相对基准集的调整**，三态：完全继承（不落行）、改写音值（有行非缺席）、缺席（is_absent），**没有「某点新增一项」**（某点独有的一律补进基准集）。实际生效的合并结果见视图 v_phonology_effective';
COMMENT ON COLUMN dict_phonology.code IS '短文本而非整数：方言里出现过编号不连续、带前缀（T1）的情况，整数会逼着改表。**语义按类型定：声母/韵母的 code 就是它的拼音字母（tsh、aon），调类的 code 就是调号（1、2）**。**调类 code 可跨方言点对齐**（各点的 1 都是阴平），所以它才是调类，tone_value 才是调值；改写＝拼音字母或调号不变、IPA 或调值不同，靠的就是 code 这条对齐';
COMMENT ON COLUMN dict_phonology.region_id IS '可空。空＝本辞典的**基准集**（各方言点的并集，不是「共同拥有」）；非空＝该点相对基准集的**差异行**。**必须与 dict_pron.region_id 同层级**（都是 level 1 方言点）；1.0 不做沿地域树逐级向上继承，只在「基准集 / 某点」两层之间合并';
COMMENT ON COLUMN dict_phonology.is_absent IS '显式缺席：该点没有这个音系项。**声母、韵母、调类都会有缺项**（某点无某声母、无某韵母、少一个调），所以这不是调类的特例。只对 region 非空的行有意义，此时名称与音值必须留空——缺席行只说「没有」，不描述音值。**没有这个标记时「该点没有这一行」会被读成「继承基准集」，于是本点并不存在的那一项又冒出来**';
COMMENT ON COLUMN dict_phonology.name_t IS '调名，如「陰平」「陽入」——**只对调类有意义**，声母/韵母留空字符串（现代音系的声韵不设名称，认的是拼音字母 + IPA；名称是中古音那套幫/東的事）。显示名一律取此列，不在业务表里存冗余文本';
COMMENT ON COLUMN dict_phonology.tone_value IS '调值，如 53 / 445 / 12。**调类与调值必须分开存**：同一调类在不同方言点调值不同，同一调值也可能是不同调类。不要塞进 ipa 列（53 不是 IPA）';
COMMENT ON COLUMN dict_phonology.is_active IS '停用而非删除。音系项一旦被读音引用就不能删，但会被「发现记错了」「与另一项合并」淘汰；停用后录入时按它拼不出来（报「已停用」），历史条目显示照旧';
COMMENT ON COLUMN dict_phonology.merged_into_id IS '合并去向。两个韵母其实是同一个时，旧项 is_active=false + 指向新项，可追溯；不写映射就只剩一条对不上的历史数据';
COMMENT ON COLUMN dict_phonology.id IS '自增主键。dict_pron_syllable 的 initial_id / final_id / tone_id / sandhi_tone_id 引用的就是它';
COMMENT ON COLUMN dict_phonology.dictionary_id IS '所属辞典。方言音系是「每部辞典每个方言点各一套」，与全平台共用的 dict_mc_phonology 不是一回事，两张表不能合并';
COMMENT ON COLUMN dict_phonology.type IS 'initial 声母 / final 韵母 / tone 调类。同一个 code 在三个类型下互不干扰';
COMMENT ON COLUMN dict_phonology.name_s IS 'name_t 的简体：陰平 → 阴平。调类必填，声母韵母留空';
COMMENT ON COLUMN dict_phonology.ipa IS '声母或韵母的音值，如 tsʰ / ɑ̃。调类不填这一列——53 是调值不是 IPA，调值在 tone_value';
COMMENT ON COLUMN dict_phonology.roman IS '这一项自己的拼写符号：声母 ts、韵母 aon、调类 1。拼音由「声母 + 韵母 + 调类」直接拼，不另设拼写规则表';
COMMENT ON COLUMN dict_phonology.sort_order IS '显示顺序：声母表、韵母表、调类表各自怎么排，页面与导出都按它';
COMMENT ON COLUMN dict_phonology.note IS '备注：音值偏离、与他点合并、调查时的说明';
COMMENT ON COLUMN dict_phonology.created_at IS '创建时间，插入时自动写入';
COMMENT ON COLUMN dict_phonology.updated_at IS '最后更新时间，由 set_updated_at() 触发器自动维护';

-- 同一辞典、同一套系统里，同类编号不得重复。
-- 用 NULLS NOT DISTINCT：region_id 为空（辞典基准）时也要参与唯一性判断，
-- 否则基准那一套可以插入无数个重复 code。（需 PG15+）
CREATE UNIQUE INDEX uq_phonology_code
    ON dict_phonology (dictionary_id, region_id, type, code) NULLS NOT DISTINCT;

-- 供复合外键用：保证 merged_into_id 指向的项同类、同辞典
ALTER TABLE dict_phonology
    ADD CONSTRAINT uq_phonology_id_dict_type UNIQUE (id, dictionary_id, type);

-- 拼音怎么拼：不做规则表，直接按顺序组合。
--   一个音节的拼写 = 声母.roman + 韵母.roman + 调类.roman（零声母就跳过第一段）。
--   早先设过 dict_syllable_rule（jsonb 参数，按点覆写），是过度设计：
--   吴语各点拼写差异落在「某个声母用 ts 还是 c」这种**逐个符号**的层面，
--   本来就已经写在各点的 dict_phonology.roman 里了，再套一层字符串变换规则，
--   等于同一件事存两遍，且规则一改就与历史读音对不上。
--   所以拼写不设引擎，写死在音系项上；要改拼法就改那一个音系项。
--   （调号取调类 roman，如 1/2/3；调值 53 是音值，不是拼写。）

-- ---------------------------------------------------------------------
-- 中古音系：全平台通用，不挂辞典
--   中古音是学术通例（《廣韵》声母 40 类、韵 206、调 4），各辞典用的是
--   同一套坐标，所以这张表**没有 dictionary_id**——与 dict_phonology（每部
--   辞典、每个方言点各一套）不是一回事。
--   用途有二：① 单字条目的中古音按它落库，才能按声母/韵母/调类检索；
--   ② 跨辞典对照时可以按同一套中古音坐标对齐（§6.3.6）。
-- ---------------------------------------------------------------------
-- ---------------------------------------------------------------------
-- 中古音分组：声母的「組」、韵母的「攝」
--   为什么要单独立表，而不是在声母/韵母行上写一个组名：
--   ① 组名、摄名都要繁简双份（幫組 / 帮组、通攝 / 通摄），写成一行两列
--      等于 40 个声母里同一个「幫組」抄八遍，改一次要改一片；
--   ② 抄就会抄错——「幫組」「帮组」「幫组」混进来，按组统计立刻散成三组，
--      而页面上看不出来；
--   ③ parent_code 这一列名本来就是「代号」的意思，指向代号才自洽。
--   分组是学术通例（声母按发音部位分九组、韵按十六摄），一次填好、长期不动。
-- ---------------------------------------------------------------------
CREATE TABLE dict_mc_group (
    code       text PRIMARY KEY,             -- 稳定代号：ini_bang / fin_tong …
    type       text NOT NULL CHECK (type IN ('声母', '韵母')),
    name_t     text NOT NULL,                -- 繁体：幫組 / 通攝
    name_s     text NOT NULL DEFAULT '',     -- 简体：帮组 / 通摄
    sort_order int  NOT NULL DEFAULT 0,
    note       text,
    UNIQUE (type, name_t),
    -- 供复合外键用：声母行只能挂声母组，不能挂到「攝」上
    UNIQUE (type, code)
);

CREATE TABLE dict_mc_phonology (
    id          bigserial PRIMARY KEY,
    type        text NOT NULL CHECK (type IN ('声母', '韵母', '调类')),
    code        text NOT NULL,               -- 稳定编号：声母 P01、韵 M206、调 T1
    name_t      text NOT NULL,               -- 繁体名：幫 / 東 / 平
    name_s      text NOT NULL DEFAULT '',    -- 简体名：帮 / 东 / 平
    parent_code text,                        -- 分组代号：声母→組、韵母→攝、调类为空
    sort_order  int  NOT NULL DEFAULT 0,     -- 显示顺序，灌库时按填报表的行序生成
    is_active   boolean NOT NULL DEFAULT true,
    note        text,
    UNIQUE (type, code),
    UNIQUE (type, name_t),
    -- 复合外键连着 type 一起校验：声母挂不了「攝」、韵母挂不了「組」。
    -- 用单列外键只保证组存在，指错了类型照样能存——按组浏览时
    -- 声母底下冒出个「通攝」，页面上看不出来，只能靠这一条拦。
    CONSTRAINT fk_mc_parent_group
        FOREIGN KEY (type, parent_code) REFERENCES dict_mc_group (type, code)
);

CREATE TABLE dict_rhyme_book (
    id         bigserial PRIMARY KEY,
    code       text NOT NULL UNIQUE,         -- guangyun / jiyun / hongwuzhengyun / zhengzitong
    name_t     text NOT NULL,                -- 《廣韵》
    name_s     text NOT NULL DEFAULT '',
    era        text,                         -- 宋 / 明 / 清，仅作参考
    sort_order int  NOT NULL DEFAULT 0,
    is_active  boolean NOT NULL DEFAULT true,
    note       text
);

COMMENT ON TABLE  dict_mc_phonology IS '中古音系基准：声母 / 韵母 / 调类三类，**全平台共用一套**，没有 dictionary_id。单字的中古音通过 dict_base_character 的三个外键引到这里，检索按这里的 code 走（§6.3.11）';
COMMENT ON COLUMN dict_mc_phonology.code IS '稳定编号，不随名称改动。检索与跨辞典对齐都认这一列；name_t 只用于显示';
COMMENT ON COLUMN dict_mc_phonology.parent_code IS '分组代号，指向 dict_mc_group：声母填組（ini_bang…），韵母填攝（fin_tong…），**调类留空**（四声之下不再分组）。存代号不存名字——名字要繁简双份，写在 40 行上会重复且必然抄岔';
COMMENT ON COLUMN dict_mc_phonology.id IS '自增主键。底层字位的 mc_initial_id / mc_final_id / mc_tone_id 引用的就是它';
COMMENT ON COLUMN dict_mc_phonology.type IS 'initial 声母 / final 韵母 / tone 调类。与 code 一起构成唯一键（UNIQUE(type, code)），同名也只在同类内唯一';
COMMENT ON COLUMN dict_mc_phonology.name_t IS '繁体名：幫 / 東 / 平。name_s 为简体。检索与引用认 code，名称只用于显示';
COMMENT ON COLUMN dict_mc_phonology.name_s IS '简体名：帮 / 东 / 平，与 name_t 一一对应';
COMMENT ON COLUMN dict_mc_phonology.sort_order IS '显示顺序，灌库时按填报表的行序生成；声韵调查询与下拉都按它排（三十六字母序 / 十六攝序）';
COMMENT ON COLUMN dict_mc_phonology.is_active IS '停用而非删除：历史字位的中古音仍引用它，删了反切与书名一起丢。停用后新录入的下拉里不再出现';
COMMENT ON COLUMN dict_mc_phonology.note IS '备注：这一项的异体写法、存疑之处、与相邻项的分合说明';
COMMENT ON TABLE  dict_mc_group IS '中古音分组：声母的「組」（幫組/端組/見組…）与韵母的「攝」（通攝/江攝…）。学术通例，全平台共用。组名摄名繁简双份只需在这张表里维护一次，声母/韵母行只存 code';
COMMENT ON COLUMN dict_mc_group.code IS '稳定代号：ini_ + 组名拼音、fin_ + 摄名拼音（ini_bang、fin_tong）。一旦被 dict_mc_phonology.parent_code 引用就不能改，要改得连带改引用行';
COMMENT ON COLUMN dict_mc_group.type IS 'initial 声母的分组（組）/ final 韵母的分组（攝）。与 code 组成复合唯一键，供 dict_mc_phonology 的复合外键使用';
COMMENT ON COLUMN dict_mc_group.name_t IS '繁体组名 / 摄名：幫組 / 通攝';
COMMENT ON COLUMN dict_mc_group.name_s IS '简体组名 / 摄名：帮组 / 通摄';
COMMENT ON COLUMN dict_mc_group.sort_order IS '显示顺序：三十六字母的组序、十六攝的摄序';
COMMENT ON COLUMN dict_mc_group.note IS '备注：这一组的成员范围、学术上的分合争议';
COMMENT ON TABLE  dict_rhyme_book IS '韵书表：廣韵 / 集韵 / 洪武正韵 / 正字通 …。中古音著录必挂一本，检索时按它筛（§6.3.11）。原 source_book 自由文本改挂此表，书名扩充只是加行';
COMMENT ON COLUMN dict_rhyme_book.id IS '自增主键。dict_base_character.rhyme_book_id 引用的就是它';
COMMENT ON COLUMN dict_rhyme_book.code IS '稳定标识：guangyun / jiyun / hongwuzhengyun / zhengzitong。不改名、不复用';
COMMENT ON COLUMN dict_rhyme_book.name_t IS '韵书书名（繁体），如《廣韵》《集韵》。显示用；检索与对齐一律认 code';
COMMENT ON COLUMN dict_rhyme_book.name_s IS '韵书书名（简体），由繁体转出或人工校对，与 name_t 一一对应';
COMMENT ON COLUMN dict_rhyme_book.era IS '成书朝代（宋 / 明 / 清…），只作参考与列表排序说明，不参与检索';
COMMENT ON COLUMN dict_rhyme_book.sort_order IS '列表排序号，按成书先后：廣韵 10、集韵 20…。新增韵书取相邻两本的中间值，不改已有行';
COMMENT ON COLUMN dict_rhyme_book.is_active IS 'false 表示停用：历史引用照旧可读，但新录入的下拉里不再出现。不物理删除，否则 dict_base_character 的历史外键会失去书名';
COMMENT ON COLUMN dict_rhyme_book.note IS '备注：收字范围、与其他韵书的关系（如「廣韵未收时查」）、编纂时的选用建议';


-- =====================================================================
-- 四、地域、发音人与音频
-- =====================================================================

CREATE TABLE dict_region (
    id             bigserial PRIMARY KEY,
    dictionary_id  bigint  NOT NULL REFERENCES dict_dictionary(id) ON DELETE CASCADE,
    region_name_t  text    NOT NULL,
    region_name_s  text    NOT NULL DEFAULT '',
    parent_id      bigint  REFERENCES dict_region(id),
    -- 这一级「能挂什么」：只有 point 能挂读音。与深度无关。
    region_kind    text    NOT NULL DEFAULT '方言点'
                   CHECK (region_kind IN ('方言点', '县市', '片区')),
    -- 树有多深。由父链自动算，**不接受手填**（见 trg_region_depth）。
    depth          int     NOT NULL DEFAULT 1 CHECK (depth >= 1),
    longitude      numeric(9, 6) CHECK (longitude BETWEEN -180 AND 180),
    latitude       numeric(9, 6) CHECK (latitude BETWEEN -90 AND 90),
    note           text,
    created_at     timestamptz NOT NULL DEFAULT now(),
    updated_at     timestamptz NOT NULL DEFAULT now(),
    created_by     bigint  REFERENCES dict_user(id)
);
COMMENT ON TABLE  dict_region IS '地域树。两件事分开：region_kind 说这一级能挂什么（point＝方言点、county＝用字释义变体层、group＝纯分组），depth 说树有多深（1、2、3…不限）。**原来合成一列 region_level，把「3 级以上只作归类」写成了看起来「最多三层」**，而吴语→太湖片→海宁→硖石本来就是 4 层';
COMMENT ON COLUMN dict_region.region_kind IS 'point＝读音变体层，读音/发音人/语料/示范音频只能挂这一档（trg_region_must_be_point 统一校验）；county＝用字释义相对上级有变体的那一层（如海宁），不挂读音；group＝只作分片归类（吴语、太湖片），什么都不挂。**与 depth 无关**：一个点挂在第 4 层照样是 point';
COMMENT ON COLUMN dict_region.depth IS '树深度，根为 1。由 trg_region_depth 按 parent_id 自动维护，改挂上级会级联重算整棵子树。**不是手填项**：手填必错（插子节点时还不知道父节点的深度），而且改挂上级时旧值不会自动跟着变';
COMMENT ON COLUMN dict_region.longitude IS '经度。原 Excel 经纬度填反了（经度 30、纬度 120）；有 CHECK 后反填会被库直接拒掉，不必靠人眼发现';
COMMENT ON COLUMN dict_region.latitude IS '纬度。中国境内大致 18–54，若填成 120 说明两列写反了';
COMMENT ON COLUMN dict_region.id IS '自增主键。dict_pron / dict_phonology / dict_corpus 的 region_id 引用的就是它；异读 dict_variant_reading 是辞典层面的读法分类，不挂方言点';
COMMENT ON COLUMN dict_region.dictionary_id IS '所属辞典。地域树是每部辞典各自的一套，不跨辞典共用';
COMMENT ON COLUMN dict_region.region_name_t IS '地名（繁体）：硤石 / 海寧 / 吳語。显示取这一列，繁简切换时换成 region_name_s';
COMMENT ON COLUMN dict_region.region_name_s IS '地名（简体）：硖石 / 海宁 / 吴语';
COMMENT ON COLUMN dict_region.parent_id IS '上级地域，根为 NULL。层级由 trg_region_depth 按本列维护，改挂上级会级联重算整棵子树';
COMMENT ON COLUMN dict_region.note IS '备注：地名变更、辖属调整、与旧地名的对应关系';
COMMENT ON COLUMN dict_region.created_at IS '创建时间，插入时自动写入';
COMMENT ON COLUMN dict_region.updated_at IS '最后更新时间，由 set_updated_at() 触发器自动维护';
COMMENT ON COLUMN dict_region.created_by IS '创建人，dict_user.id；系统导入留空';

CREATE INDEX idx_region_parent ON dict_region (dictionary_id, parent_id);
CREATE INDEX idx_region_kind   ON dict_region (dictionary_id, region_kind);
CREATE INDEX idx_region_depth  ON dict_region (dictionary_id, depth);

CREATE TABLE dict_picture (
    id                 bigserial PRIMARY KEY,
    dictionary_id      bigint  NOT NULL REFERENCES dict_dictionary(id) ON DELETE CASCADE,
    picture_url        text    NOT NULL,          -- 对象存储 key，不是外链
    picture_describe_t text    NOT NULL DEFAULT '',
    picture_describe_s text    NOT NULL DEFAULT '',
    created_at         timestamptz NOT NULL DEFAULT now(),
    created_by         bigint  REFERENCES dict_user(id)
);
COMMENT ON COLUMN dict_picture.picture_url IS '存对象存储的 key（如 dict/haining/char/1234.jpg），不存 http 外链：外链会失效，且无法统计占用；';


-- ---------------------------------------------------------------------
-- 4.1 发音人库（语料与示範音頻共用，不是平台用户）
--   「在平台上有账号的人」和「提供语音材料的人」是两件事。
--   老人不上网，由采集员建档；把两者绑成一张表，结果是每录一条都要
--   重填年龄性别，而且同一个人会填出三个岁数。
--
--   语料（dict_corpus）与示範音頻（dict_reference_audio）都指向本表：
--   各记各的材料，人只登记一次。改一次年龄，两边都对。
--
--   ⚠ 共用不等于同资格，但**两件事共用同一个必填项**：
--     · 归属方言点 home_region_id —— NOT NULL，两个用途都要。语料采集也要
--       写明这个人的口音属于哪个点，光有年龄性别，判断不了这条语料该记在
--       哪个点；示范音频在此基础上再比对一次（4.2）。
--     · §3.3 的两条资格（点一致、签授权）—— 只挂在示範音頻上，不挂本表。
--       否则只说过几句话的发音合作人根本进不了库，语料也录不成。
--
--   不设 is_native 布尔：登记成发音人就是本地人，布尔既多余又无法核对，
--   而且粒度错了——它对两个点同时成立，拦不住「长安的人替硖石作示范」。
-- ---------------------------------------------------------------------
CREATE TABLE dict_speaker (
    id                 bigserial PRIMARY KEY,
    dictionary_id      bigint  NOT NULL REFERENCES dict_dictionary(id) ON DELETE CASCADE,
    code               text    NOT NULL,               -- 发音人编号，如 HN-XS-01
    name_t             text    NOT NULL DEFAULT '',    -- 经同意的姓名；不同意就只留编号
    name_s             text    NOT NULL DEFAULT '',
    birth_year         int     CHECK (birth_year BETWEEN 1880 AND 2050),
    gender             text    CHECK (gender IN ('女', '男', '其他', '未知')),
    birth_region_id    bigint  REFERENCES dict_region(id),   -- 出生地
    grow_up_region_id  bigint  REFERENCES dict_region(id),   -- 成长地（12 岁前主要在哪儿）
    home_region_id     bigint  NOT NULL REFERENCES dict_region(id),   -- 归属方言点：这个人的口音属于哪个点。语料与示范音频都要它
    region_detail      text    NOT NULL DEFAULT '',    -- 点内更细的位置：哪条街、哪个村、哪个居委会（§6.5.1）。自由文本，不可枚举
    years_in_town      int     CHECK (years_in_town >= 0),   -- 在本地居住年数
    occupation         text,
    education          text,
    migration_note     text    NOT NULL DEFAULT '',    -- 迁居经历：判断方言层次的关键
    dialect_note       text    NOT NULL DEFAULT '',    -- 口音说明，如「长安镇本地，未长期外出」
    consent_status     text    NOT NULL DEFAULT '未知'
                       CHECK (consent_status IN ('已签', '口头', '未知')),
    consent_note       text,
    is_active          boolean NOT NULL DEFAULT true,  -- 停用不删：历史录音还挂在这人身上

    -- 认领：档案可以挂到账号上，但不是必须（多半一辈子不认领，老人不上网）
    user_id            bigint  REFERENCES dict_user(id) ON DELETE SET NULL,
    claim_status       text    NOT NULL DEFAULT '未认领'
                       CHECK (claim_status IN ('未认领', '待认领', '已认领')),
    claimed_at         timestamptz,

    created_at         timestamptz NOT NULL DEFAULT now(),
    updated_at         timestamptz NOT NULL DEFAULT now(),
    created_by         bigint  REFERENCES dict_user(id),
    UNIQUE (dictionary_id, code),
    -- 处于 待认领 / 已认领 就必须挂着账号；未认领 则不挂。
    -- 不写成双向等价：user_id 是 ON DELETE SET NULL，删账号会把它清空，
    -- 双向 CHECK 会让「删一个用户」直接失败。删号后由应用层把状态重置为 unclaimed。
    CONSTRAINT ck_speaker_claim
        CHECK (claim_status = '未认领' OR user_id IS NOT NULL)
);
COMMENT ON TABLE  dict_speaker IS '发音人库，语料与示範音頻共用。与 dict_user 无强制关联：账号是账号，声音是声音（文档 §3.3）';
COMMENT ON COLUMN dict_speaker.home_region_id IS '归属方言点（region_kind=''方言点''），**必填**。语料采集同样要写：只知道年龄性别，没法判断这条语料该记在哪个点。示范音频在此基础上再比对一次——音频挂哪个点，就必须由归属该点的人念（4.2）';
COMMENT ON COLUMN dict_speaker.consent_status IS '已签 书面 / 口头 口头同意 / 未知 未取得。未知的人其录音不得作为示範音頻（4.2 触发器拦），但仍可作为语料保存（仅内部）';
COMMENT ON COLUMN dict_speaker.is_active IS '不再使用此人材料时置 false，不删行——历史语料与音频还指着他，删了就成了无主录音';

CREATE INDEX idx_speaker_dict ON dict_speaker (dictionary_id, is_active);

-- 一个账号在同一部辞典下只能认领一个发音人档案。
-- 用部分唯一索引而不是 UNIQUE(dictionary_id, user_id)：未认领的档案 user_id 全是 NULL，
-- 普通 UNIQUE 会把它们当成重复值互相冲突。
CREATE UNIQUE INDEX uq_speaker_user
    ON dict_speaker (dictionary_id, user_id)
    WHERE user_id IS NOT NULL;

COMMENT ON COLUMN dict_speaker.user_id IS '认领此档案的账号，可空。多数发音人（老人）一辈子不认领，档案由采集员建完就搁着（§3.4）';
COMMENT ON COLUMN dict_speaker.claim_status IS '未认领 / 待认领（待管理员核验）/ 已认领（已绑定）。凭自称不能绑定，必须对得上人（§3.4）';
COMMENT ON COLUMN dict_speaker.claimed_at IS '认领通过时间。只做留痕，不参与权限判定';
COMMENT ON COLUMN dict_speaker.region_detail IS '方言点详情：同一方言点内的具体位置，如「硖石街道南关厢」「许村镇科同村」。方言点是行政区划级的（level 1），口音差异常常细到村与村，这个字段补那一层；**必填与否由界面按需提示，库里留空不拦**——老人往往只能说到镇';


-- ---------------------------------------------------------------------
-- 4.2 示範音频（挂读音，不挂条目）
--   一条读音可以挂 0 到 N 条音频（同一句话可以请两位发音人各念一遍，
--   也可以在同一人身上留两个版本供挑选）。其中至多一条是 is_primary，
--   条目页那个播放键放的就是它；其余收在「还有 N 条」里（§7.5.3）。
--   没有音频就是这张表里没有对应行——不是空字符串，也不是占位记录。
--
--   为什么要独立成表而不是 dict_pron 上一列 text：
--     · 音频是人的声音，必须有发音人、录音人、录制时间、授权；
--       这些信息挂在 text 列上无处安放，上线即无授权证据。
--     · 一段长录音切成三十段时，元数据要填三十遍？现在是一条录音一行，
--       各自登记片段，记的是「这三十段同属一次采集」，不是复制三十份。
-- ---------------------------------------------------------------------
CREATE TABLE dict_reference_audio (
    id              bigserial PRIMARY KEY,
    dictionary_id   bigint  NOT NULL REFERENCES dict_dictionary(id) ON DELETE CASCADE,
    region_id       bigint  NOT NULL REFERENCES dict_region(id),
    speaker_id      bigint  NOT NULL REFERENCES dict_speaker(id),
    storage_key     text    NOT NULL UNIQUE,      -- 对象存储 key，不存外链
    mime_type       text    NOT NULL DEFAULT 'audio/mpeg',
    duration_ms     int     NOT NULL CHECK (duration_ms > 0),
    sample_rate     int     CHECK (sample_rate > 0),
    bitrate_kbps    int     CHECK (bitrate_kbps > 0),
    file_size       bigint  CHECK (file_size > 0),
    recorded_at     date,
    recorded_by     bigint  REFERENCES dict_user(id),   -- 录音人；历史录音可为空
    device          text,
    license_status  text    NOT NULL DEFAULT '未知'
                    CHECK (license_status IN ('已签', '口头', '未知')),
    consent_note    text,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    created_by      bigint  REFERENCES dict_user(id)
);
COMMENT ON TABLE  dict_reference_audio IS '示範音頻。挂读音行（dict_pron），不挂条目、也不挂逐字音节：同一词条各点、各异读有没有音频互不影响（§7.5.3）';
COMMENT ON COLUMN dict_reference_audio.storage_key IS '对象存储 key。不存 http 外链：外链会失效，且无法统计占用';
COMMENT ON COLUMN dict_reference_audio.license_status IS '已签 / 口头 才可公开播放；未知 仅内部可见（§3.3）';
COMMENT ON COLUMN dict_reference_audio.recorded_by IS '录音人（可能不是发音人）。采集员代录时两者不同，不能合并成一列';

CREATE INDEX idx_audio_speaker ON dict_reference_audio (speaker_id);
CREATE INDEX idx_audio_region  ON dict_reference_audio (dictionary_id, region_id);


-- 资格校验：跨表约束裸外键做不到（外键只保证 speaker_id 存在）。
-- 这里把「谁能录」从一句口号变成一条过不去的约束（§3.3）。
--
-- ⚠ 校验的单位是「人 × 点」，不是「人」。v1.23 及以前有一个 is_native 布尔，
--   勾上就代表「这人的声音能代表本点」——但它对两个点同时成立，于是硖石的
--   音频可以拿长安的发音人来传，拦不住。而且这个布尔既多余（登记成发音人
--   就是本地人）又不可校验（勾了没人能核对）。v1.24 换成 home_region_id：
--   档案写明这个人属于哪个点，音频挂在哪个点就必须由归属该点的人念。
--
-- ⚠ 这里**故意没有人数校验**（如「每点至少两名发音人」，v1.20 及以前有，
--   v1.21 撤掉）：人数不保证代表性——两个人都念错还是错，一个人念对就对；
--   判断「这个音能不能代表本点」的是审核，不是计数器。而且硬下限会让
--   一个人编一部辞典（诸暨那种）根本过不去，结果只能是登记一个不存在的
--   第二人，污染发音人库本身。某点声音是否过度集中在一人，用视图
--   v_region_speaker_concentration 摊开看，可见但不拦（§3.4）。
CREATE OR REPLACE FUNCTION check_reference_audio_speaker() RETURNS trigger AS $$
DECLARE
    s dict_speaker%ROWTYPE;
BEGIN
    SELECT * INTO s FROM dict_speaker WHERE id = NEW.speaker_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION '发音人 % 不存在', NEW.speaker_id;
    END IF;
    IF s.dictionary_id <> NEW.dictionary_id THEN
        RAISE EXCEPTION '发音人 % 属于另一部辞典，不能挂到本辞典的读音上', s.code;
    END IF;
    IF NOT s.is_active THEN
        RAISE EXCEPTION '发音人 % 已停用，不能再新增录音', s.code;
    END IF;
    -- 归属点已是 NOT NULL（4.1），这里判不到；留着是为了防止有人把列改回可空
    -- 之后，校验静默失效——那时漏掉的正是「这个人的口音属于哪个点」。
    IF s.home_region_id IS NULL THEN
        RAISE EXCEPTION '发音人 % 未登记归属方言点，不能为任何方言点作示范——先确定他的口音属于哪个点（§3.3 资格第 1 条）', s.code;
    END IF;
    IF s.home_region_id <> NEW.region_id THEN
        RAISE EXCEPTION '发音人 % 归属「%」，这条音频却挂在「%」：一个点的口音不能替另一点作示范（§3.3 资格第 1 条）',
            s.code,
            (SELECT region_name_t FROM dict_region WHERE id = s.home_region_id),
            (SELECT region_name_t FROM dict_region WHERE id = NEW.region_id);
    END IF;
    IF s.consent_status = '未知' THEN
        RAISE EXCEPTION '发音人 % 未取得授权，其录音不得作为示範音頻（§3.3 资格第 2 条）', s.code;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- UPDATE OF 里带上 region_id：否则「把音频改挂到别的方言点」这条路径绕过全部校验
CREATE TRIGGER trg_audio_speaker_qualified
    BEFORE INSERT OR UPDATE OF speaker_id, dictionary_id, region_id ON dict_reference_audio
    FOR EACH ROW EXECUTE FUNCTION check_reference_audio_speaker();


-- =====================================================================
-- 五、条目主干：dict_character 与它的子表
--   一张表装全部条目，靠 character_type 区分**结构**：single 单字 / multi 多字。
--   **只有两档，没有「熟语」这一档**：熟语（成语、惯用语、歇后语）在结构上
--   就是多字——一串音节 + 一组构词成分，与「船舱」没有差别。它是**编排**
--   问题，靠 section_name（字表 / 词表 / 熟语表）区分，不该占一个类型值。
--   把结构与编排混进同一个枚举，代价是每加一种栏目就要改代码。
--
--   类型是**建条目时定下的，之后不改**：录错了删掉重录，不要原地改类型
--   （改类型会让已有的异读、构词、中古音落在不该在的地方）。
--
--   字段适用性见需求文档 §7.5.2：
--     · 中古音、古字 → 只有单字有效
--     · 异读 → 只有单字有；异形、替代字 → 两类都适用
-- =====================================================================

-- char_key 的规范化（v1.62）：NFKC 折平全半角 → 半角标点归全角 → 去空白 → 英文小写。
--
-- ⚠ **不删标点，且标点统一用全角。** 条目本来就可能带标点，熟语尤其如此：
--   「一不做，二不休」里的逗号是节奏，是内容，不是排版噪声。上一版把标点
--   一起清掉，等于把「一不做二不休」和「一不做，二不休」判成同一条。
--
--   NFKC 会把全角标点折成半角（「，」→「,」、「（」→「(」、「？」→「?」），
--   而条目字头显示的是全角标点（「一不做，二不休」），所以折平之后再折回全角：
--   半角逗号、分号、冒号、问号、叹号、括号、波浪号一律归全角。字头、归一键、
--   显示形是同一个东西（见 dict_character.char_key），不再另存标准字头。
--
-- 注意：真正的「统一到繁体规范形」要用潮人语专用 OpenCC 方案 t2hn 在应用层算完再传入
-- （仓库 zjhncbx/opencc-haining-wu-traditional，不是上游 t2gov——那一版会把「个/個/箇」
-- 并成一个，也会把「吃/喫」并成一个，都不是我们要的用字约定）。
-- 这个函数只保证「同一份输入必得同一个键」。
CREATE OR REPLACE FUNCTION dict_char_key(p_text text) RETURNS text AS $$
    SELECT lower(regexp_replace(
        translate(normalize(coalesce(p_text, ''), NFKC), ',;:?!()~', '，；：？！（）～'),
        '[[:space:]]+', '', 'g'));
$$ LANGUAGE sql IMMUTABLE;
COMMENT ON FUNCTION dict_char_key(text) IS '归一键的规范化（v1.62）：NFKC 折平全半角 → 半角标点归全角（, ; : ? ! ( ) ~）→ 去空白 → 英文小写。**保留标点且统一全角**：熟语里的逗号是内容。宽度差异不算差异，内容差异交给 dict_character_alias。真正的字头归一（t2hn）与简体归一（hn2s）在应用层用潮人语专用 OpenCC 方案做（zjhncbx/opencc-haining-wu-traditional）';

-- ---------------------------------------------------------------------
-- 5.8 底层字位档案（v1.48：跨辞典共享，全平台一份，无 dictionary_id）
--   一个字位的客观信息只存这里，每部辞典引用而不重录：
--     繁体正字 / 简体规范字 / Unicode / 字表栏目与序号 / 中古音 /
--     异体字 / 古字 / 普通话参考读音与释义。
--   **一行 = 一个字位**：繁体正字、简体规范字、中古音、异体字、古字
--   任一不同即另起一行——这就是 §7.5.1 的分条判据本身。
--   借用字不进底层字位：它记的是所借之字的音，本质是辞典自创的同形字，
--   辞典条目 char_origin_type=borrowed 只取字形。
--   底层字位没有的字可申请添加：status=pending，平台级人员审核 approved/rejected。
--   不挂 dictionary_id、不挂 character_id：它是字的档案，不是某部辞典的条目。
-- ---------------------------------------------------------------------
CREATE TABLE dict_base_character (
    id                    bigserial PRIMARY KEY,

    -- 字形（客观，机器算繁简）
    char_t                text    NOT NULL,             -- 繁体正字（主键语义，繁体本位）
    char_s                text    NOT NULL DEFAULT '',  -- 简体规范字（hn2s）
    unicode_codepoint     text,                          -- 触发器从 char_t 算，U+5582

    -- 字表归属（客观：通用规范汉字表分级）
    list_section          text    CHECK (list_section IN ('一级', '二级', '三级', '补充')),
    list_order            int,                           -- 表内序号；补充字表按各表自定

    -- 中古音（客观，一个字位至多一条；「无」也是一条）
    mc_status             text    NOT NULL DEFAULT '尚未查证'
                          CHECK (mc_status IN ('有音', '取古字之音', '查证确无', '尚未查证')),
    rhyme_book_id         bigint  REFERENCES dict_rhyme_book(id),
    rhyme_scheme          text    CHECK (rhyme_scheme IN ('广韵', '平水韵')),
    mc_initial_id         bigint  REFERENCES dict_mc_phonology(id),
    mc_final_id           bigint  REFERENCES dict_mc_phonology(id),
    mc_tone_id            bigint  REFERENCES dict_mc_phonology(id),
    she                   text,
    kaihe                 text    CHECK (kaihe IN ('开口', '合口')),
    deng                  smallint CHECK (deng BETWEEN 1 AND 4),
    chongniu              text    CHECK (chongniu IN ('A', 'B')),
    from_char_t           text,                          -- 底字字形（正文括号里那个，異体/古字）
    from_base_id          bigint  REFERENCES dict_base_character(id),  -- 底字已建字位时点进来
    searched_scope        text,                          -- not_found 时必填
    mc_text               text    NOT NULL DEFAULT '',   -- 原文照录：七岡切，平唐，清（倉）／无

    -- 异体字 / 古字：客观字形清单，繁简成对（下标一一对应）
    variant_t             text[]  NOT NULL DEFAULT '{}',
    variant_s             text[]  NOT NULL DEFAULT '{}',
    ancient_t             text[]  NOT NULL DEFAULT '{}',
    ancient_s             text[]  NOT NULL DEFAULT '{}',

    -- 普通话参考（两个参照系之一，客观参考层）
    putonghua_pron        text,
    putonghua_meaning     text,

    -- 申请添加与平台级审核
    status                text    NOT NULL DEFAULT '待审'
                          CHECK (status IN ('待审', '已通过', '已驳回')),
    proposed_by           bigint  REFERENCES dict_user(id),
    reviewed_by           bigint  REFERENCES dict_user(id),
    note                  text,

    created_at            timestamptz NOT NULL DEFAULT now(),
    updated_at            timestamptz NOT NULL DEFAULT now(),
    created_by            bigint  REFERENCES dict_user(id),

    CONSTRAINT ck_base_mc_searched CHECK (mc_status <> '查证确无' OR searched_scope IS NOT NULL),
    CONSTRAINT ck_base_variant_pair CHECK (cardinality(variant_t) = cardinality(variant_s)),
    CONSTRAINT ck_base_ancient_pair CHECK (cardinality(ancient_t) = cardinality(ancient_s))
);
COMMENT ON TABLE dict_base_character IS '单字底层字位档案，v1.48：全平台一份、无 dictionary_id。一行一个字位，客观字段（繁简体、Unicode、字表归属、中古音、异体、古字、普通话参考）在此唯一维护；辞典条目 base_character_id 引用，本字全引用、借用只取字形。分条判据＝一行身份：繁体正字/简体规范字/中古音/异体字/古字任一不同即另起一行（§7.5.1）。借用字不进底层字位。status 管申请添加（待审/已通过/已驳回），平台级人员审核';
COMMENT ON COLUMN dict_base_character.id IS '自增主键。跨表引用只认它，不用字面或业务键';
COMMENT ON COLUMN dict_base_character.char_t IS '繁体正字，字位的身份主体：字典与韵书都按繁体著录，简体由 hn2s 算出。繁体本位，不随页面繁简切换';
COMMENT ON COLUMN dict_base_character.char_s IS '简体规范字，由 char_t 经 OpenCC hn2s 自动转换，不手填。与 char_t 一起构成字位身份';
COMMENT ON COLUMN dict_base_character.unicode_codepoint IS 'Unicode 码位（U+5582），触发器从 char_t 算出，不接受调用方传值。用途：确认字没打错、向字体与输入法反馈缺字';
COMMENT ON COLUMN dict_base_character.list_section IS '通用规范汉字表分级：level1 一级 / level2 二级 / level3 三级 / supplement 补充字表（不属前三级的都归此档，客观判定）。list_order 为表内序号';
COMMENT ON COLUMN dict_base_character.list_order IS '字表内序号：通用规范汉字表按原编号填，补充字表按各表自定序号';
COMMENT ON COLUMN dict_base_character.mc_status IS '有音 本字自有此音 / 取古字之音 本字无音、取所从出字之音 / 查证确无（页面写「无」）/ 尚未查证 已建档尚未查证。查证确无必填 searched_scope（ck 约束）';
COMMENT ON COLUMN dict_base_character.rhyme_book_id IS '中古音所据韵书（廣韵 / 集韵 / 洪武正韵…），与 mc_text 拼成「《玉篇》於韋切」';
COMMENT ON COLUMN dict_base_character.rhyme_scheme IS 'guangyun 廣韵 / pingshui 平水韵：同一套声韵调在两套韵书里韵目名称不同，此列说明按哪套称呼';
COMMENT ON COLUMN dict_base_character.mc_initial_id IS '中古声母，引用 dict_mc_phonology(type=initial)。全平台共用一套，不挂 dictionary_id';
COMMENT ON COLUMN dict_base_character.mc_final_id IS '中古韵母，引用 dict_mc_phonology(type=final)。摄、开合、等、重纽理论上都是它的派生属性';
COMMENT ON COLUMN dict_base_character.mc_tone_id IS '中古调类（平 / 上 / 去 / 入），引用 dict_mc_phonology(type=tone)';
COMMENT ON COLUMN dict_base_character.she IS '摄（通摄 / 江摄 / 止摄…）。检索维度，与 dict_mc_group 的分组对应，可与 mc_final_id 推出的值核对';
COMMENT ON COLUMN dict_base_character.kaihe IS '开合：open 开口 / closed 合口。四等俱全的韵才有开合对立';
COMMENT ON COLUMN dict_base_character.deng IS '等：1 / 2 / 3 / 4（只允许 1–4）。三等兼有重纽的另看 chongniu';
COMMENT ON COLUMN dict_base_character.chongniu IS '重纽：A / B（三等支脂祭真谆宵侵盐等韵的两种反切来源）。无重纽对立的韵留空';
COMMENT ON COLUMN dict_base_character.from_char_t IS '底字字形：正文括号里那个取音依据字（清（倉）的倉），一般是异体或古字。from_base_id 是它已建字位时的外键，未建时用本列存字面';
COMMENT ON COLUMN dict_base_character.from_base_id IS '取音依据字已建字位时指向那一行；未建字位时改用 from_char_t 存字面。两列留一即可，都填时以本列为准';
COMMENT ON COLUMN dict_base_character.searched_scope IS 'mc_status=not_found 时必填（ck_base_mc_searched）：查过哪些韵书、哪些库，作为「查证确无」的依据范围';
COMMENT ON COLUMN dict_base_character.mc_text IS '中古音正文，原文照录不解析：七岡切，平唐，清（倉）／安敢切／音媚／无。书名由 rhyme_book_id 回答，三者拼成页面上的「《玉篇》於韋切」';
COMMENT ON COLUMN dict_base_character.variant_t IS '异体字清单（繁体），variant_s 为对应简体，下标一一对应（ck 约束）。客观字形、等价可互换；辞典层「其他写法」（dict_variant_character，挂释义）是另一回事，是编纂判断';
COMMENT ON COLUMN dict_base_character.variant_s IS '异体字清单（简体），与 variant_t 下标一一对应（ck_base_variant_pair），由 hn2s 转换';
COMMENT ON COLUMN dict_base_character.ancient_t IS '古字清单（繁体）：已废不用、只见于古籍的写法。与异体字分开——异体是可互换的当代写法';
COMMENT ON COLUMN dict_base_character.ancient_s IS '古字清单（简体），与 ancient_t 下标一一对应（ck_base_ancient_pair）';
COMMENT ON COLUMN dict_base_character.putonghua_pron IS '普通话读音（带调号规范拼音，wèi；不用 wei4）。底层字位一份、多部辞典共用，条目层 putonghua_pron 同义';
COMMENT ON COLUMN dict_base_character.putonghua_meaning IS '普通话释义（简体），编辑校对参考，不上公开页。公开页释义一律取 dict_meaning。普通话是现代标准语、规范书写就是简体，不设繁体列；只此一列、无 _t/_s 之分';
COMMENT ON COLUMN dict_base_character.status IS '待审 新申请待审 / 已通过 辞典可引用 / 已驳回。只管这个字位能不能用，不管条目内容对不对';
COMMENT ON COLUMN dict_base_character.proposed_by IS '申请添加这个字位的人（dict_user.id）';
COMMENT ON COLUMN dict_base_character.reviewed_by IS '平台级审核人（dict_user.id）。辞典编辑无审核权，见需求说明书 §7.5.1';
COMMENT ON COLUMN dict_base_character.note IS '补充说明：为什么补这个字、查证过程、争议点。不对外展示';
COMMENT ON COLUMN dict_base_character.created_at IS '创建时间，插入时自动写入';
COMMENT ON COLUMN dict_base_character.updated_at IS '最后更新时间，由 set_updated_at() 触发器自动维护';
COMMENT ON COLUMN dict_base_character.created_by IS '创建人，dict_user.id；系统导入留空';

-- 一个字位一个客观身份：这五项任一不同即另起一行，库里只防「完全相同」的重复行。
CREATE UNIQUE INDEX uq_base_identity ON dict_base_character (
    char_t, char_s, coalesce(mc_text, ''),
    coalesce(rhyme_book_id::text, ''), coalesce(from_char_t, '')
);
-- 按中古音检索（§6.3.11）：声母 / 韵母 / 调类 / 韵书走外键，正文 gin 原文匹配
CREATE INDEX idx_base_initial ON dict_base_character (mc_initial_id);
CREATE INDEX idx_base_final   ON dict_base_character (mc_final_id, mc_tone_id);
CREATE INDEX idx_base_book    ON dict_base_character (rhyme_book_id);
CREATE INDEX idx_base_text_trgm ON dict_base_character USING gin (mc_text gin_trgm_ops);

-- Unicode 码位由 char_t 自动算（多字不进底层字位，故无 NULL 情形）
CREATE OR REPLACE FUNCTION trg_base_unicode() RETURNS trigger AS $$
BEGIN
    NEW.unicode_codepoint := 'U+' || upper(to_hex(ascii(NEW.char_t)));
    RETURN NEW;
END $$ LANGUAGE plpgsql;
COMMENT ON FUNCTION trg_base_unicode() IS '从 char_t 自动算底层字位 Unicode 码位（U+5582），不信任调用方传值';
CREATE TRIGGER trg_base_unicode
    BEFORE INSERT OR UPDATE ON dict_base_character
    FOR EACH ROW EXECUTE FUNCTION trg_base_unicode();



CREATE TABLE dict_character (
    id                    bigserial PRIMARY KEY,
    dictionary_id         bigint  NOT NULL REFERENCES dict_dictionary(id) ON DELETE CASCADE,

    -- 底层字位引用（v1.48）：单字条目指向 dict_base_character 的客观字位。
    -- 引用范围复用已有的 char_origin_type，不另设一列：
    --   本字 → 全引用（字形＋中古音＋普通话参考＋异体古字）；
    --   借用字 → 只取字形——借来的字记的是所借之字的音，底层字位其他内容用不上。
    -- 多字条目无字位，base_character_id 为空。
    base_character_id     bigint  REFERENCES dict_base_character(id),

    character_type        text    NOT NULL DEFAULT '单字'
                          CHECK (character_type IN ('单字', '多字')),   -- 只有两档：熟语归 multi，靠 section_name 区分
    section_name          text,                    -- 一级字表 / 二级字表 / 词表 / 熟语表…（编排用，与类型无关）
    section_order         int,                     -- 通用规范字表按原编号；自编表自定序号

    homoform_order        int     NOT NULL DEFAULT 1 CHECK (homoform_order >= 1),

    replace_character_t   text,
    replace_character_s   text,

    -- 字头本体（v1.62）：只此一列，不再另存 standard_character_t/_s。
    -- 是经 OpenCC t2hn 归整成修订版大陆标准繁体、再过 dict_char_key() 的规范形：
    -- NFKC 折平 → 半角标点归全角 → 去空白 → 小写。编辑录入时由应用层实时
    -- 引导/预览成这个键形（§7.4）；「為／爲」归一后同一个键，多字条目
    -- 不加空格、标点一律全角（「一不做，二不休」）。显示字头就是它。
    -- 由应用层算（OpenCC 不在 SQL 里）：char_key = dict_char_key(t2hn(输入字头))。
    char_key              text    NOT NULL,
    -- 简体形（显示括注 + 聚合键）：char_key 经 OpenCC hn2s 转简后再过 dict_char_key()；
    -- 同为全角标点、无空白。为什么需要两个键：简化字是一对多的（发＝發/髮、
    -- 干＝干/乾/幹），分条之后两条例目的 char_key 不同（繁体不同），但读者
    -- 看到的字头是同一个「发」。跨辞典对齐认 char_key（同一个字），同字头聚合
    -- （简体检索归组）认 char_key_s（同一个写法）；同形序号只按 char_key 编，
    -- 不管简体（见 homoform_order 注）。由应用层算；空串表示还没算
    -- （部分索引不参与唯一约束），不是「没有简体」。
    char_key_s            text    NOT NULL DEFAULT '',
    char_origin_type      text    NOT NULL DEFAULT '本字'
                          CHECK (char_origin_type IN ('本字', '借用字')),
    borrow_method         text
                          CHECK (borrow_method IN ('假借', '形声', '训读')),
    borrow_note           text,

    status                text    NOT NULL DEFAULT '正常'
                          CHECK (status IN ('正常', '存疑', '待考证', '保护')),
    doubt_note            text,

    created_at            timestamptz NOT NULL DEFAULT now(),
    updated_at            timestamptz NOT NULL DEFAULT now(),
    created_by            bigint  REFERENCES dict_user(id),

    -- 归一键必须是归一形（防绕过应用层直接写库；dict_char_key 是 IMMUTABLE）
    CONSTRAINT ck_character_char_key_form
        CHECK (char_key <> '' AND char_key = dict_char_key(char_key)),
    CONSTRAINT ck_character_char_key_s_form
        CHECK (char_key_s = dict_char_key(char_key_s))
);
COMMENT ON TABLE  dict_character IS '条目：全部条目共表，靠 character_type 分结构。中古音已移入底层字位 dict_base_character（v1.48），picture_id 移入 dict_character_picture；来源不挂条目，分别记在异读/读音/释义/例句等具体事实层';
COMMENT ON COLUMN dict_character.id IS '自增主键。跨表引用只认它，不用字面或业务键';
COMMENT ON COLUMN dict_character.dictionary_id IS '所属辞典。条目、读音、释义、例句都按辞典隔离，跨辞典对齐只走 char_key';
COMMENT ON COLUMN dict_character.base_character_id IS '指向底层字位（dict_base_character）。单字必填、多字留空（一个词没有字位）。借用字也指，但只取字形不取中古音';
COMMENT ON COLUMN dict_character.character_type IS '单字 / 多字（含成语、惯用语、歇后语）。**只有两档**：熟语在结构上就是多字，靠 section_name 分栏目；整句谚语进例句或语料，不是条目。**建条目时定下，之后不改**，录错请删除重录';
COMMENT ON COLUMN dict_character.section_name IS '栏目：一级字表 / 二级字表 / 词表 / 熟语表…。这是**编排**属性，与 character_type 的**结构**属性分开：熟语所以是熟语，是因为它在熟语表里，不是因为它有个 phrase 类型';
COMMENT ON COLUMN dict_character.section_order IS '条目在所属栏目内的排列序。通用规范汉字表按原编号，自编栏目自定；导出与页面排序都用它';
COMMENT ON COLUMN dict_character.homoform_order IS '同形字/同形词序号。只在本辞典内有效，不跨辞典对齐。**按 char_key（繁体字头组）编号，不管简体**——繁体正字相同的一组内连续（夥[1]、夥[2]）；繁体正字不同的（發/髮、臺/檯/颱）各自从 1 起，互不连续；简体视图不另行编号，字头照繁体本位显示「髮（发）」「發（发）」。**分合判据两类不同**：单字分条四种情况（① 字形即繁体正字不同；② 字形相同而中古音不同；③ 字形相同且中古音相同而简化字或异体字不同——这三条按顺序比；④ 借用字额外单立），多字看读音是否别义——见文档 §7.5.1 与视图 v_homoform_suspect';
COMMENT ON COLUMN dict_character.replace_character_t IS '替代字（繁体）：字头是 Unicode 扩展 B 及以上、一般字体显示不出来时，推荐读者改用的可显示字形。只解决显示问题，不改字头，也不等于「其他写法」；普通字留空';
COMMENT ON COLUMN dict_character.replace_character_s IS '替代字（简体），与 replace_character_t 对应；仅字头缺字时填';
COMMENT ON COLUMN dict_character.char_key IS '字头本体（v1.62：不再另存 standard_character_t/_s），也是跨辞典对齐键。保存时由应用层算：OpenCC t2hn 归整为修订版大陆标准繁体 → dict_char_key()（NFKC 折平 → 半角标点归全角 → 去空白 → 小写）。**标点保留且统一用全角**——熟语里的逗号是内容不是噪声；编辑录入时实时引导成这个键形再落库。对照查询只认这一列。注意 t2hn 会让「个/個/箇」三分（个＝助词、個＝量词名词、箇＝指示代词），这是用字约定不是 bug，跨辞典遇到时走 dict_character_alias';
COMMENT ON COLUMN dict_character.char_key_s IS '简体形（显示括注 + 聚合键），保存时由应用层算：char_key 经 OpenCC hn2s 转简后再走 dict_char_key()，同为全角标点、无空白。用途——同字头聚合、按简体输入检索时归组，页面显示「同字头另有 N 条」与简体括注。**本辞典繁体本位**：即便在简体视图，字头也显示「髮（发）」「發（发）」，繁体主字在前、简体括注在后。**同形序号不按这一列编**（见 homoform_order 注），跨辞典对齐**不用**这一列';
COMMENT ON COLUMN dict_character.char_origin_type IS '本字 / 借用字（两档，不设「当代惯用字」）。**兼作底层字位引用范围**：本字从 base_character_id 全引用（字形＋中古音＋普通话参考＋异体古字），借用字只取字形、底层字位其他内容不取';
COMMENT ON COLUMN dict_character.borrow_method IS '借用必填：假借 / 形声 / 训读。它决定中古音能否用于同源比较';
COMMENT ON COLUMN dict_character.borrow_note IS '选填：为什么挑这个字（意义有联系 / 当下多见 / 两者兼有）。为空时审核台标黄提示，不阻断';
COMMENT ON COLUMN dict_character.status IS '正常 / 存疑 / 待考证 / 保护（普通编辑者不可提交修订）';
COMMENT ON COLUMN dict_character.doubt_note IS 'status=存疑 或 待考证 时写清疑点：哪里拿不准、还差什么证据。公开页据此显示「存疑」';
COMMENT ON COLUMN dict_character.created_at IS '创建时间，插入时自动写入';
COMMENT ON COLUMN dict_character.updated_at IS '最后更新时间，由 set_updated_at() 触发器自动维护';
COMMENT ON COLUMN dict_character.created_by IS '创建人，dict_user.id；系统导入留空';


-- 同一辞典内：归一键 + 同形序号唯一。这是「艙[1]」「艙[2]」能共存的原因
CREATE UNIQUE INDEX uq_character_key ON dict_character (dictionary_id, char_key, homoform_order);
-- 序号只按 char_key（繁体字头）编，简体不另设唯一约束：臺/檯/颱 三条
-- char_key_s 都是「台」、序号都是 1，简体视角的唯一性在新编号方案下不成立，
-- 也不需要——简体视图也按繁体本位显示「髮（发）」「發（发）」，简体只是括注。

-- 检索：字头（char_key）与简体形（char_key_s）、拼音、释义走不同索引
CREATE INDEX idx_character_key_trgm ON dict_character USING gin (char_key gin_trgm_ops);
CREATE INDEX idx_character_key_s_trgm ON dict_character USING gin (char_key_s gin_trgm_ops);
CREATE INDEX idx_character_type   ON dict_character (dictionary_id, character_type);
CREATE INDEX idx_character_section ON dict_character (dictionary_id, section_name, section_order);



-- ---------------------------------------------------------------------
-- 5.2 异读（文读 / 白读 / 旁读 / 惯读）
--   ⚠ 这里删掉了原枚举里的「借用」值。
--   理由：「借用」不是异读类型，而是用字性质，已由
--   dict_character.char_origin_type + borrow_method 表达。
--   留着会让同一事实存两处，且可能一边写「借用」、一边写 benzi。
-- ---------------------------------------------------------------------
CREATE TABLE dict_variant_reading (
    id                     bigserial PRIMARY KEY,
    dictionary_id          bigint  NOT NULL REFERENCES dict_dictionary(id) ON DELETE CASCADE,
    character_id           bigint  NOT NULL REFERENCES dict_character(id) ON DELETE CASCADE,
    variant_reading_serial int     NOT NULL CHECK (variant_reading_serial >= 1),
    variant_reading_type   text    NOT NULL DEFAULT '无'
                           CHECK (variant_reading_type IN ('无', '文读', '白读', '旁读', '惯读')),
    example_pron           text,                 -- 编辑时参考，对外不展示
    note_t                 text    NOT NULL DEFAULT '',
    note_s                 text    NOT NULL DEFAULT '',
    note_t_status          text    NOT NULL DEFAULT '自动' CHECK (note_t_status IN ('自动', '已核', '已改')),
    note_s_status          text    NOT NULL DEFAULT '自动' CHECK (note_s_status IN ('自动', '已核', '已改')),
    reference              text,
    source_type            text    NOT NULL DEFAULT '待考'
                           CHECK (source_type IN ('文献', '田野', '本站首发', '待考')),
    source_note            text,
    created_at             timestamptz NOT NULL DEFAULT now(),
    updated_at             timestamptz NOT NULL DEFAULT now(),
    created_by             bigint  REFERENCES dict_user(id),
    UNIQUE (character_id, variant_reading_serial)
);
COMMENT ON TABLE  dict_variant_reading IS '异读：**只有单字使用**。异读＝**同一字形来源下的读法层**（文/白/旁/惯），是**辞典层面**的读法分类，不分方言点——同一个字的文读只有一条，硖石、盐官的文读是这条异读下的两条读音（dict_pron）。异读不是「意义不同」的标记：单字先按字形来源定同形（同形同源才是一条），同一条目内再分读法层。多字条目不分异读，整个条目只有一条 variant_reading_type=none 的默认行，由触发器 trg_variant_reading_scope 保证（文档 §7.5.1）。**方言点在下一层 dict_pron.region_id**';
COMMENT ON COLUMN dict_variant_reading.id IS '自增主键。跨表引用只认它，不用字面或业务键';
COMMENT ON COLUMN dict_variant_reading.dictionary_id IS '冗余自条目，便于按辞典直接过滤，省一次联表';
COMMENT ON COLUMN dict_variant_reading.character_id IS '所属条目（单字）。多字条目只有一条 type=none 的默认行，由 trg_variant_reading_scope 保证';
COMMENT ON COLUMN dict_variant_reading.variant_reading_serial IS '异读序号，同一条目内从 1 起，1 为主。对应条目页上异读 Tab 的顺序。方言点不参与这一层——同一个字的文读是一条，各点的文读是它下面的读音';
COMMENT ON COLUMN dict_variant_reading.variant_reading_type IS 'none 无 / literary 文读 / colloquial 白读 / peripheral 旁读（外地方言借入）/ habitual 惯读。**多字只能是 none**：同义异念记作又音（dict_pron.pron_serial），异义拆成同形条目';
COMMENT ON COLUMN dict_variant_reading.example_pron IS '示例读音，如「文 vaon2 / 白 maon2」。只为编辑一眼认出这层是哪一读，对外不展示';
COMMENT ON COLUMN dict_variant_reading.note_t IS '异读整体说明（辞典层面，不属任何方言点；如「文读＝读书音，多用于书面语」）。读音级的说明在 dict_pron.note_t，两层不要混';
COMMENT ON COLUMN dict_variant_reading.note_s IS 'note_t 的简体，导入时按 hn2s 生成或人工校对';
COMMENT ON COLUMN dict_variant_reading.note_t_status IS '自动 机器转换 / 已核 人工核过 / 已改 人工改过，管 note_t 这一格';
COMMENT ON COLUMN dict_variant_reading.note_s_status IS '自动 / 已核 / 已改，管 note_s 这一格';
COMMENT ON COLUMN dict_variant_reading.reference IS '参考出处：书名页码或链接，人工速记用。正式书证走 dict_citation';
COMMENT ON COLUMN dict_variant_reading.source_type IS '「这个字分文白等读法层」这个判断的来源：文献 / 田野 / 本站首发 / 待考。读音本身的出处另见 dict_pron.source_type';
COMMENT ON COLUMN dict_variant_reading.source_note IS '来源说明：据哪部方志、哪次调查得出这个读法分层';
COMMENT ON COLUMN dict_variant_reading.created_at IS '创建时间，插入时自动写入';
COMMENT ON COLUMN dict_variant_reading.updated_at IS '最后更新时间，由 set_updated_at() 触发器自动维护';
COMMENT ON COLUMN dict_variant_reading.created_by IS '创建人，dict_user.id；系统导入留空';

CREATE INDEX idx_variant_reading ON dict_variant_reading (character_id);


-- ---------------------------------------------------------------------
-- 异读的适用范围：**只有单字有异读，多字没有**（文档 §7.5.1 / Q17）。
--
--   判据分两套，单字与多字不能共用一条（文档 §7.5.1）：
--     单字：先看字形来源（定同形）→ 再看读法成不成层（定异读）→
--           最后看同一层内有没有自由变读（定又音）。
--           同形同源即同一个字：多义并列多条释义，文读/白读/旁读/惯读
--           成层记异读，层内的自由变读记 dict_pron.pron_serial。
--     多字：按「读音 × 意义」2×2。音异且义异 → 拆两个同形条目；
--           音异义同 → 同一个词的又音（pron_serial）；音同义异 → 多释义。
--   多字不需要异读层，因为中间没有第三种情况。
--
--   但表结构上不能不给：dict_pron 挂在 dict_variant_reading 上，多字也得
--   有一行容器。于是约定「整个条目恰好一条 type=none 的行」，
--   由本触发器守住——否则有人手工加了第二条异读，界面不显示，导出却会
--   多出一套读音，没人知道它从哪来。
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION check_variant_reading_scope() RETURNS trigger AS $$
DECLARE
    ct text;
    n  int;
BEGIN
    SELECT character_type INTO ct FROM dict_character WHERE id = NEW.character_id;
    IF ct IS NULL OR ct = '单字' THEN
        RETURN NEW;                       -- 单字：异读自由，不限条数
    END IF;

    IF NEW.variant_reading_type <> '无' THEN
        RAISE EXCEPTION '多字条目不区分异读，variant_reading_type 必须为 none（条目 % 是 %，当前填 %）',
            NEW.character_id, ct, NEW.variant_reading_type;
    END IF;

    SELECT COUNT(*) INTO n
      FROM dict_variant_reading
     WHERE character_id = NEW.character_id
       AND id IS DISTINCT FROM NEW.id;

    IF n > 0 THEN
        RAISE EXCEPTION '条目 % 已有读音组；多字不区分异读——同义的另一种念法记作又音（dict_pron.pron_serial），意义不同的请拆成两个同形条目', NEW.character_id;
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_variant_reading_scope
    BEFORE INSERT OR UPDATE OF character_id, variant_reading_type ON dict_variant_reading
    FOR EACH ROW EXECUTE FUNCTION check_variant_reading_scope();


-- ---------------------------------------------------------------------
-- 5.3 读音（一条念法）
--   **一行 = 一种念法**，不是一个词。同一个（异读 × 方言点）下有几种
--   念法就有几行，靠 pron_serial 区分——那是又音（无意义区别的自由变读）。
--   多字条目的一行包含多个音节，故本表只存「整词串 + 音频 + 说明」。
--   ⚠ 调类外键不在这里，见 dict_pron_syllable。
--   若在这里存 tone_id，多字条目要么留空、要么只存首字调，两种都是错的。
-- ---------------------------------------------------------------------
CREATE TABLE dict_pron (
    id                 bigserial PRIMARY KEY,
    dictionary_id      bigint  NOT NULL REFERENCES dict_dictionary(id) ON DELETE CASCADE,
    variant_reading_id bigint  NOT NULL REFERENCES dict_variant_reading(id) ON DELETE CASCADE,
    region_id          bigint  NOT NULL REFERENCES dict_region(id),   -- 1 级地域：村镇方言点
    pron_serial        int     NOT NULL CHECK (pron_serial >= 1),
    roman_complete     text    NOT NULL,          -- 含声调：tshaon1（多字：zyoe-tshaon）。**一律记本调**
    -- 无声调形不手填：由 roman_complete 去调号自动算出（生成列），避免同一个音填两遍
    roman_no_tone      text    GENERATED ALWAYS AS (regexp_replace(roman_complete, '[0-9]', '', 'g')) STORED,
    ipa                text,                      -- 实际读音；**空则由音节拼**（本调与变调各一段），非空才是人工覆盖
    note_t             text    NOT NULL DEFAULT '',
    note_s             text    NOT NULL DEFAULT '',
    note_t_status      text    NOT NULL DEFAULT '自动' CHECK (note_t_status IN ('自动', '已核', '已改')),
    note_s_status      text    NOT NULL DEFAULT '自动' CHECK (note_s_status IN ('自动', '已核', '已改')),
    -- 来源类型：这一条念法是凭什么记下来的。**只有类型，没有具体凭据**——
    -- 具体凭据分两条路走：文献 → dict_citation(target_type=''读音'')，
    -- 语料 → dict_pron_corpus。类型是「凭据有多硬」的声明，指针是实例，
    -- 两者不能合并（一条读音可以既有文献书证、又有田野录音）。
    source_type        text    NOT NULL DEFAULT '待考'
                       CHECK (source_type IN ('文献', '田野', '本站首发', '待考')),
    source_note        text,
    created_at         timestamptz NOT NULL DEFAULT now(),
    updated_at         timestamptz NOT NULL DEFAULT now(),
    created_by         bigint  REFERENCES dict_user(id),
    UNIQUE (variant_reading_id, region_id, pron_serial)
);
COMMENT ON TABLE  dict_pron IS '读音：一个词在一个方言点的一种念法。**同一读音组下可以有多行**（pron_serial 区分），那是又音——无意义区别的自由变读；有意义区别的已在上一层分成异读（单字）或同形条目（多字）。整词拼音是权威值（连读变调无法由单字拼出）';
COMMENT ON COLUMN dict_pron.id IS '自增主键。跨表引用只认它，不用字面或业务键';
COMMENT ON COLUMN dict_pron.dictionary_id IS '冗余自异读，便于按辞典过滤';
COMMENT ON COLUMN dict_pron.variant_reading_id IS '所属异读。多字条目的读音挂在它那条 type=none 的默认异读行下';
COMMENT ON COLUMN dict_pron.region_id IS '方言点，1 级地域（村镇）。同一异读在不同点的不同念法，是不同读音行';
COMMENT ON COLUMN dict_pron.pron_serial IS '又音序号。同一（异读 × 方言点）下有几种念法就有几行，1 为主读音。文白两读用在同一个词里而不区别意义，就落在这里，不另建异读行（§7.5.1）';
COMMENT ON COLUMN dict_pron.roman_complete IS '完整拼音（含调）。**一律记本调**：多字的每个音节取 dict_pron_syllable.tone_id（本调），不取 sandhi_tone_id——拼音不设计变调写法，读者看到的拼写就是字的本调。多字用连字符连接，如 zyoe-tshaon';
COMMENT ON COLUMN dict_pron.roman_no_tone IS '无声调拼音，如 tshaon。**生成列：由 roman_complete 去掉调号自动算出，不接受写入**。拼音检索与 Rime 词库取这一列';
COMMENT ON COLUMN dict_pron.ipa IS '整词 IPA。**空着是常态**：由各音节按 initial/final 的 ipa + 本调调值拼出，有变调的音节再拼成「本调⁻变调」（如 ɕi⁴⁴ dɛ¹¹³⁻⁴⁴）。只有拼不出来、或实际读音偏离音系表时才手填——手填即覆盖，系统不再拼。与 roman_complete 分工：拼音记本调，IPA 记实际读法（含变调）';
COMMENT ON COLUMN dict_pron.note_t IS '这条念法的说明（繁体）：特殊音值、来源、发音人习惯。与异读层 note_t 分工——那层说「有几种读法」，这层说「这一种怎么念」';
COMMENT ON COLUMN dict_pron.note_s IS 'note_t 的简体';
COMMENT ON COLUMN dict_pron.note_t_status IS '自动 / 已核 / 已改，管 note_t 这一格';
COMMENT ON COLUMN dict_pron.note_s_status IS '自动 / 已核 / 已改，管 note_s 这一格';
COMMENT ON COLUMN dict_pron.source_type IS '这条念法的凭据类型：文献（书证）/ 田野（采集）/ 本站首发 / 待考。**与 dict_variant_reading.source_type 不是一回事**：异读那一层说的是「这个字在本点有文读」这个判断的来源，读音这一层说的是「这个念法本身」的出处——同一个异读层下的两个又音可以一条来自方志、一条来自录音。类型与具体凭据分开：类型只是声明，具体指针见 dict_citation（文献）与 dict_pron_corpus（语料）。**不阻断提交**：待考也合法（§6.4），缺口由 v_pron_source_gap 摊开';
COMMENT ON COLUMN dict_pron.source_note IS '凭据的具体说明：页码、录音编号、调查日期。具体指针另走 dict_citation 与 dict_pron_corpus';
COMMENT ON COLUMN dict_pron.created_at IS '创建时间，插入时自动写入';
COMMENT ON COLUMN dict_pron.updated_at IS '最后更新时间，由 set_updated_at() 触发器自动维护';
COMMENT ON COLUMN dict_pron.created_by IS '创建人，dict_user.id；系统导入留空';

CREATE INDEX idx_pron_variant ON dict_pron (variant_reading_id);
CREATE INDEX idx_pron_region  ON dict_pron (dictionary_id, region_id);
-- 拼音检索：roman_complete 与 roman_no_tone 双列 + trgm（文档 §7.2.2 第 6 条）
CREATE INDEX idx_pron_roman_trgm ON dict_pron USING gin (roman_no_tone gin_trgm_ops);


-- ---------------------------------------------------------------------
-- 5.4 音节（逐字读音）
--   单字条目＝seq=1 的特例，一套代码处理两类。
--   声母 / 韵母 / 本调 / 连读变调都在这里，指向 dict_phonology。
--   连读变调单独两列：sandhi_value（人填的调值，如 44）+ sandhi_tone_id
--   （调值与本点某个调类同值且唯一时由系统回填，人不选；否则留空）。
--
--   ⚠ 这里**没有音频列，也不要加**。单字音频是孤立念的，进了词已经连读
--     变调（sandhi_value 记的就是变过的调），播单字音频等于教一个错的念法。
--     示範音頻只挂 dict_pron 整行（4.2），逐字音节在界面上只有拼音与调值
--     两个字段，不出播放键（文档 §7.5.3）。
--
--   ⚠ 这四个外键只保证「这个 id 存在」，不保证「是本方言点实际生效的那一项」：
--     裸外键允许 硖石 的读音引用 许村 的韵母，也允许声母列指向一条调类，
--     还允许引用一条被本点标为「缺席」的基准项。
--     所以第十段挂了触发器，按「差异合并后实际生效」的顺序校验。
-- ---------------------------------------------------------------------
-- 读音行 ↔ 音频 多对多。
--   为什么不是 dict_pron 上一列 audio_id：一行只能挂一条，等于替编者先做了
--   「哪条更好」的判断。要允许 0..N（两位发音人各念一遍、同一人留两版），
--   就得把关系放到关联表上。
--   为什么音频表本身也不带 pron_id：**一段录音可以被多行读音共用**——
--   单字按音节上传时，念同一个音节的所有单字条目（艙 / 倉 / 舱…）本该
--   同时出现播放键，而它们在库里是各自独立的读音行。音频挂 pron_id 就
--   必须复制 N 份文件与 N 份元数据，改一处元数据要改 N 遍。
--   所以：录音实体只存一份（dict_reference_audio），挂到哪几行由本表决定。
CREATE TABLE dict_pron_audio (
    pron_id    bigint  NOT NULL REFERENCES dict_pron(id) ON DELETE CASCADE,
    audio_id   bigint  NOT NULL REFERENCES dict_reference_audio(id) ON DELETE CASCADE,
    is_primary boolean NOT NULL DEFAULT false,   -- 条目页那个播放键放的就是它
    sort_order int     NOT NULL DEFAULT 0,
    note       text,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (pron_id, audio_id)
);

-- 一条读音至多一条主音频。部分唯一索引：is_primary=false 不参与，
-- 于是「先挂三条、再指定一条为主」不会互相打架。
CREATE UNIQUE INDEX uq_pron_audio_primary
    ON dict_pron_audio (pron_id) WHERE is_primary;
CREATE INDEX ix_pron_audio_audio ON dict_pron_audio (audio_id);

COMMENT ON TABLE  dict_pron_audio IS '读音行 ↔ 示范音频，多对多。一行读音可挂 0..N 条，其中至多一条 is_primary（部分唯一索引）。**音频实体可被多行共用**：单字按音节批量上传时，同一音节的多条读音行指向同一条录音（§6.11）';
COMMENT ON COLUMN dict_pron_audio.is_primary IS '主音频。条目页/检索结果里的播放键放这一条；其余收在「还有 N 条」里。为空表示该行有音频但没指定主音频，界面按 sort_order 取第一条';


-- ---------------------------------------------------------------------
-- 5.4 逐字音节：IPA 与声韵调是同一件事的两种写法
--
--   一个音节 = 声母 + 韵母 + 本调（+ 可选的连读变调）。音系表里这三项各自带
--   ipa 与 roman（声母 tsʰ、韵母 ɑ̃、调值 445），所以：
--     敲拼音（ci1） → 按本点生效音系最长匹配，切成三段回填三个外键；
--     三段齐了       → 拼音与 IPA 都由音系表拼出，不需要手打。
--   **录入是打字，不是下拉**（6.2.14 / 6.10.7c）；**IPA 不是输入项**——音标
--   分段本身有歧义（tɕ 与 t+ɕ、ɛ 与 e），拿它反推三项等于让机器猜。两条路走
--   同一张表，不存在「录入时匹配一套、显示时再拼一套」的分叉。
--
--   连读变调单独一格：人只填**调值**（sandhi_value，如 44）；该调值若与本点
--   某个调类同值且唯一，系统回填 sandhi_tone_id，否则留空。展示时把本调与
--   变调同时给出，中间用上标减号连接：
--     ɕi⁴⁴          本调 44，无变调
--     dɛ¹¹³⁻⁴⁴      本调 113，变调 44
--   拼音不写变调（6.10.7b）：读者看到的拼写是字的本调，实际怎么念由 IPA 与音频回答。
--   这种写法比「只显示变调」信息多，比「两列并排」省地方，也不需要读者自己减。
-- ---------------------------------------------------------------------
CREATE TABLE dict_pron_syllable (
    id              bigserial PRIMARY KEY,
    dictionary_id   bigint  NOT NULL REFERENCES dict_dictionary(id) ON DELETE CASCADE,
    pron_id         bigint  NOT NULL REFERENCES dict_pron(id) ON DELETE CASCADE,
    seq             int     NOT NULL CHECK (seq >= 1),
    char_id         bigint  REFERENCES dict_character(id),   -- 可空：有音无字、借字
    surface_t       text    NOT NULL DEFAULT '',
    surface_s       text    NOT NULL DEFAULT '',
    initial_id      bigint  REFERENCES dict_phonology(id),   -- 必须是 type=initial
    final_id        bigint  REFERENCES dict_phonology(id),   -- 必须是 type=final
    tone_id         bigint  REFERENCES dict_phonology(id),   -- 本调，必须是 type=tone
    sandhi_tone_id  bigint  REFERENCES dict_phonology(id),   -- 变调值对应的调类，系统回填
    sandhi_value    text,                                    -- 连读实际调值，如 '44'；显示作 本调⁻变调
    ipa             text,                                    -- 空则由声韵调拼；非空为手工覆盖
    roman           text,                                     -- 该音节完整拼音，如 tshaon1
    roman_no_tone   text GENERATED ALWAYS AS (regexp_replace(roman, '[0-9]', '', 'g')) STORED,
    note            text,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (pron_id, seq)
);
COMMENT ON TABLE  dict_pron_syllable IS '逐字音节。单字条目＝seq=1 的特例；多字允许只填整词串、音节留空后补（6.2.14）。声母/韵母/本调三项是主数据，拼音与 IPA 都可由它们拼出；ipa / roman 两列留空即为「按音系表拼」，非空为人工覆盖';
COMMENT ON COLUMN dict_pron_syllable.id IS '自增主键。跨表引用只认它，不用字面或业务键';
COMMENT ON COLUMN dict_pron_syllable.dictionary_id IS '冗余自读音行，便于按辞典过滤';
COMMENT ON COLUMN dict_pron_syllable.pron_id IS '所属整词读音。单字条目下只有一个音节，多字有几个字就有几行';
COMMENT ON COLUMN dict_pron_syllable.seq IS '音节序号，从 1 起，与字序一致（UNIQUE(pron_id, seq)）。单字条目恒为 1';
COMMENT ON COLUMN dict_pron_syllable.char_id IS '指向词条内的单字条目，可空。为空表示该音节有音无字或为借字，此时靠 surface_t 显示';
COMMENT ON COLUMN dict_pron_syllable.surface_t IS '这个音节写出来的字（繁体）。有音无字或借字时靠本列显示，char_id 留空';
COMMENT ON COLUMN dict_pron_syllable.surface_s IS 'surface_t 的简体';
COMMENT ON COLUMN dict_pron_syllable.initial_id IS '声母，必须指向 type=initial、同辞典、且 region 为空或等于本读音方言点的音系项。由触发器校验，裸外键拦不住跨方言点误用';
COMMENT ON COLUMN dict_pron_syllable.final_id IS '韵母，引用 dict_phonology(type=final)。必须是本方言点生效项（同辞典、region 为空或等于本点），由触发器校验';
COMMENT ON COLUMN dict_pron_syllable.tone_id IS '本调，引用 dict_phonology(type=tone)。调类条数不设上限，10 调以上不改代码';
COMMENT ON COLUMN dict_pron_syllable.sandhi_tone_id IS '变调值对应的调类，系统回填：sandhi_value 与本点某个调类同值且唯一时才填，否则为空（连读调值常不在本调清单里）';
COMMENT ON COLUMN dict_pron_syllable.sandhi_value IS '连读实际调值，如 44。**这是人填的那一格**——本调必须填调类（tone_id），变调只填调值；该调值若与本点某个调类同值且唯一，系统回填 sandhi_tone_id，否则留空（连读调值常常不在本调清单里）。展示时与本调调值用上标减号连接（113⁻44），两者都要给——只给变调读者会以为那是本调';
COMMENT ON COLUMN dict_pron_syllable.ipa IS '该音节 IPA。**空着是常态**：由 initial_id / final_id 的 ipa 加本调调值拼出，有变调再拼成「本调⁻变调」。手填即覆盖（音系表缺 IPA、或实际音值偏离基准时用）。与 roman 的关系：IPA 是音值，roman 是拼写，两者都由同三项推出，互不换算';
COMMENT ON COLUMN dict_pron_syllable.roman IS '该音节完整拼音，如 tshaon1。由 initial.roman + final.roman + tone.roman 按序拼成（零声母跳过第一段），**记本调**；留空则由系统拼';
COMMENT ON COLUMN dict_pron_syllable.roman_no_tone IS '该音节无声调拼音，如 tshaon。**生成列：由 roman 去调号自动算出**；roman 为空时它也为空，显示时由声母与韵母拼';
COMMENT ON COLUMN dict_pron_syllable.note IS '该音节的说明：特殊音值、文白、训读等。按音节记，不按整词记';
COMMENT ON COLUMN dict_pron_syllable.created_at IS '创建时间，插入时自动写入';
COMMENT ON COLUMN dict_pron_syllable.updated_at IS '最后更新时间，由 set_updated_at() 触发器自动维护';

CREATE INDEX idx_syllable_pron ON dict_pron_syllable (pron_id, seq);
CREATE INDEX idx_syllable_char ON dict_pron_syllable (char_id);


-- ---------------------------------------------------------------------
-- 5.5 释义
-- ---------------------------------------------------------------------
CREATE TABLE dict_meaning (
    id                 bigserial PRIMARY KEY,
    dictionary_id      bigint  NOT NULL REFERENCES dict_dictionary(id) ON DELETE CASCADE,
    variant_reading_id bigint  NOT NULL REFERENCES dict_variant_reading(id) ON DELETE CASCADE,
    meaning_serial     int     NOT NULL CHECK (meaning_serial >= 1),
    meaning_class      text,
    meaning_main_t     text    NOT NULL,
    meaning_main_s     text    NOT NULL DEFAULT '',
    meaning_main_t_status text NOT NULL DEFAULT '自动' CHECK (meaning_main_t_status IN ('自动', '已核', '已改')),
    meaning_main_s_status text NOT NULL DEFAULT '自动' CHECK (meaning_main_s_status IN ('自动', '已核', '已改')),
    source_type        text    NOT NULL DEFAULT '待考'
                       CHECK (source_type IN ('文献', '田野', '本站首发', '待考')),
    source_note        text,
    created_at         timestamptz NOT NULL DEFAULT now(),
    updated_at         timestamptz NOT NULL DEFAULT now(),
    created_by         bigint  REFERENCES dict_user(id),
    UNIQUE (variant_reading_id, meaning_serial)
);
COMMENT ON TABLE  dict_meaning IS '释义挂在异读下：同一字不同异读各自有释义，页面随 Tab 切换';
COMMENT ON COLUMN dict_meaning.id IS '自增主键。跨表引用只认它，不用字面或业务键';
COMMENT ON COLUMN dict_meaning.dictionary_id IS '冗余自异读，便于按辞典过滤';
COMMENT ON COLUMN dict_meaning.variant_reading_id IS '所属异读。同一字不同异读各有释义，条目页随 Tab 切换';
COMMENT ON COLUMN dict_meaning.meaning_serial IS '义项序号，同一异读内从 1 起（UNIQUE(variant_reading_id, meaning_serial)）。页面上按此顺序编号 ①②③';
COMMENT ON COLUMN dict_meaning.meaning_class IS '词性：名词/动词/形容词/数词/量词/代词/副词/介词/连词/助词/叹词/拟声词/不成词语素/文言名动形/熟语';
COMMENT ON COLUMN dict_meaning.meaning_main_t IS '释义正文（繁体）。一条只说一件事——几个义项写进同一格，后面就再也拆不开';
COMMENT ON COLUMN dict_meaning.meaning_main_s IS '释义正文（简体），由繁体转出或人工校对';
COMMENT ON COLUMN dict_meaning.meaning_main_t_status IS '自动 / 已核 / 已改，管 meaning_main_t 这一格';
COMMENT ON COLUMN dict_meaning.meaning_main_s_status IS '自动 / 已核 / 已改，管 meaning_main_s 这一格';
COMMENT ON COLUMN dict_meaning.source_type IS '文献引用 / 田野采集 / 本站首发 / 待考。非文献不要求填文献，但本站首发必须记贡献者与首次时间';
COMMENT ON COLUMN dict_meaning.source_note IS '来源说明：据哪部书哪一页，或哪位发音人、哪次调查。original 必须记贡献者与首次时间';
COMMENT ON COLUMN dict_meaning.created_at IS '创建时间，插入时自动写入';
COMMENT ON COLUMN dict_meaning.updated_at IS '最后更新时间，由 set_updated_at() 触发器自动维护';
COMMENT ON COLUMN dict_meaning.created_by IS '创建人，dict_user.id；系统导入留空';

CREATE INDEX idx_meaning_variant ON dict_meaning (variant_reading_id);


-- ---------------------------------------------------------------------
-- 5.6 例句
--   原列名 explaination 拼错，改为 explanation；meaning_serial 实为外键。
-- ---------------------------------------------------------------------
CREATE TABLE dict_sentence (
    id                bigserial PRIMARY KEY,
    dictionary_id     bigint  NOT NULL REFERENCES dict_dictionary(id) ON DELETE CASCADE,
    meaning_id        bigint  NOT NULL REFERENCES dict_meaning(id) ON DELETE CASCADE,
    sentence_serial   int     NOT NULL CHECK (sentence_serial >= 1),
    sentence_type     text    NOT NULL DEFAULT '现代'
                      CHECK (sentence_type IN ('现代', '文言')),
    sentence_main_t   text    NOT NULL,
    sentence_main_s   text    NOT NULL DEFAULT '',
    sentence_main_t_status text NOT NULL DEFAULT '自动' CHECK (sentence_main_t_status IN ('自动', '已核', '已改')),
    sentence_main_s_status text NOT NULL DEFAULT '自动' CHECK (sentence_main_s_status IN ('自动', '已核', '已改')),
    explanation_t     text    NOT NULL DEFAULT '',
    explanation_s     text    NOT NULL DEFAULT '',
    source_type       text    NOT NULL DEFAULT '待考'
                      CHECK (source_type IN ('文献', '田野', '本站首发', '待考')),
    source_note       text,
    created_at        timestamptz NOT NULL DEFAULT now(),
    updated_at        timestamptz NOT NULL DEFAULT now(),
    created_by        bigint  REFERENCES dict_user(id),
    UNIQUE (meaning_id, sentence_serial)
);
COMMENT ON TABLE dict_sentence IS '例句挂在释义下：一条释义可有多条例句，当代例句与古籍用典靠 sentence_type 区分。例句是释义的证据，不是装饰';
COMMENT ON COLUMN dict_sentence.id IS '自增主键。跨表引用只认它，不用字面或业务键';
COMMENT ON COLUMN dict_sentence.dictionary_id IS '冗余自释义，便于按辞典过滤';
COMMENT ON COLUMN dict_sentence.meaning_id IS '所属义项。一句例句只证一个义项，跨义项请另录一条';
COMMENT ON COLUMN dict_sentence.sentence_serial IS '例句序号，同一义项内从 1 起（UNIQUE(meaning_id, sentence_serial)）';
COMMENT ON COLUMN dict_sentence.sentence_type IS 'contemporary 当代例句 / classical 用典（古籍用例）';
COMMENT ON COLUMN dict_sentence.sentence_main_t IS '例句正文（繁体），方言原话。不要先写普通话再回译';
COMMENT ON COLUMN dict_sentence.sentence_main_s IS '例句正文（简体）';
COMMENT ON COLUMN dict_sentence.sentence_main_t_status IS '自动 / 已核 / 已改，管 sentence_main_t 这一格';
COMMENT ON COLUMN dict_sentence.sentence_main_s_status IS '自动 / 已核 / 已改，管 sentence_main_s 这一格';
COMMENT ON COLUMN dict_sentence.explanation_t IS '例句的普通话解释 / 译文（繁体）。读例句的人多数看不懂方言，这一格尽量不留空';
COMMENT ON COLUMN dict_sentence.explanation_s IS '解释的简体';
COMMENT ON COLUMN dict_sentence.source_type IS '文献 / 田野 / 本站首发 / 待考。用典类例句一般来自文献';
COMMENT ON COLUMN dict_sentence.source_note IS '来源说明：书名页码，或调查记录编号';
COMMENT ON COLUMN dict_sentence.created_at IS '创建时间，插入时自动写入';
COMMENT ON COLUMN dict_sentence.updated_at IS '最后更新时间，由 set_updated_at() 触发器自动维护';
COMMENT ON COLUMN dict_sentence.created_by IS '创建人，dict_user.id；系统导入留空';


CREATE INDEX idx_sentence_meaning ON dict_sentence (meaning_id);


-- ---------------------------------------------------------------------
-- 5.7 其他写法（挂释义）
--   辞典只推荐一种写法（＝字头本身），其余写法一律记这里，不分等价 /
--   并存竞争 / 已弃用——「哈裏」和旧稿写法都只是「其他写法」（v1.49）。
--   挂释义而非条目：写法随义项与用法变。单字也一样——「上」某义写「浪」、
--   「無」白读在有些辞典写「嘸」，都是某条释义下的其他写法。
--   异体字（等价可互换）是底层字位的客观字形清单，不在这里判断关系（§7.1.2）。
--   表名沿用 dict_variant_character，改名要动外键，收益为零。
-- ---------------------------------------------------------------------
CREATE TABLE dict_variant_character (
    id                       bigserial PRIMARY KEY,
    dictionary_id            bigint  NOT NULL REFERENCES dict_dictionary(id) ON DELETE CASCADE,
    meaning_id               bigint  NOT NULL REFERENCES dict_meaning(id) ON DELETE CASCADE,
    variant_character_serial int     NOT NULL CHECK (variant_character_serial >= 1),
    variant_character_t      text    NOT NULL,
    variant_character_s      text    NOT NULL DEFAULT '',
    note                     text,
    created_at               timestamptz NOT NULL DEFAULT now(),
    updated_at               timestamptz NOT NULL DEFAULT now(),
    created_by               bigint  REFERENCES dict_user(id),
    UNIQUE (meaning_id, variant_character_serial)
);
COMMENT ON TABLE  dict_variant_character IS '其他写法表。辞典只推荐一种写法（字头），其余写法记这里，不分等价/竞争/弃用；挂释义，随义项与用法变；单字多字一视同仁。表名沿用，改名要动外键';
COMMENT ON COLUMN dict_variant_character.variant_character_t IS '其他写法的繁体字形；_s 为对应简体。不为「等价 / 并存 / 弃用」分类';

CREATE INDEX idx_variant_character ON dict_variant_character (meaning_id);


-- ---------------------------------------------------------------------
-- 5.7b 示范音频工作台：批量上传 → 按文件名比对 → 人工核对 → 提交审核
--
--   单独做一张「批次」表而不是直接把文件塞进 dict_reference_audio：
--   批量上传必然出现「对不上」的情况（文件名写错、同形条目、该读音还没建），
--   这些不能算数据错误，只能算「待人工判断」。塞进正式表就等于把半成品
--   当成成品；退回重来又会丢掉已经传完的文件和时长。
--   所以：批次先落暂存（这两张表），人工核对通过后才生成 dict_reference_audio
--   行，再走正常的修订/审核流程（§6.2.15）。
--
--   比对口径由 scope 决定（§6.11）：
--     syllable —— 单字入口：文件名按**音节**比对（roman_complete 去调号后
--                 与 dict_pron_syllable.roman_no_tone 比），一个音节命中后，
--                 所有念这个音节的**单字条目**同时获得该音频
--     entry    —— 多字入口：文件名按**整词**比对（词形繁/简 + 可选又音号），
--                 命中 dict_character 后定位到该条目下各点的读音行
--   同形条目（同一 char_key 有多条例目）不自动选，标 homoform 交人挑。
-- ---------------------------------------------------------------------

CREATE TABLE dict_audio_import_batch (
    id             bigserial PRIMARY KEY,
    dictionary_id  bigint  NOT NULL REFERENCES dict_dictionary(id) ON DELETE CASCADE,
    region_id      bigint  NOT NULL REFERENCES dict_region(id),   -- 这批音频属于哪个方言点
    scope          text    NOT NULL CHECK (scope IN ('音节', '条目')),
    speaker_id     bigint  REFERENCES dict_speaker(id),           -- 整批同一个发音人；也可留空逐条选
    file_count     int     NOT NULL DEFAULT 0,
    matched_count  int     NOT NULL DEFAULT 0,
    ambiguous_count int    NOT NULL DEFAULT 0,
    unmatched_count int    NOT NULL DEFAULT 0,
    status         text    NOT NULL DEFAULT '解析中'
                   CHECK (status IN ('解析中', '审核中', '已提交', '已废弃')),
    note           text,
    created_at     timestamptz NOT NULL DEFAULT now(),
    updated_at     timestamptz NOT NULL DEFAULT now(),
    created_by     bigint  REFERENCES dict_user(id)
);

CREATE TABLE dict_audio_import_item (
    id              bigserial PRIMARY KEY,
    batch_id        bigint  NOT NULL REFERENCES dict_audio_import_batch(id) ON DELETE CASCADE,
    file_name       text    NOT NULL,             -- 原始文件名，保留原样用于回溯
    storage_key     text    NOT NULL,             -- 上传后的对象存储 key
    duration_ms     int     CHECK (duration_ms > 0),
    match_status    text    NOT NULL DEFAULT '未匹配'
                    CHECK (match_status IN ('已匹配', '同形', '多候选', '未匹配')),
    matched_pron_id bigint  REFERENCES dict_pron(id),        -- 唯一命中时直接定到读音行
    matched_char_id bigint  REFERENCES dict_character(id),   -- 按条目比对时命中到字条
    candidate_count int     NOT NULL DEFAULT 0,   -- 同形/同名候选数，人工挑选时显示
    review_status   text    NOT NULL DEFAULT '待审'
                    CHECK (review_status IN ('待审', '已采纳', '已驳回')),
    reviewed_by     bigint  REFERENCES dict_user(id),
    reviewed_at     timestamptz,
    created_audio_id bigint REFERENCES dict_reference_audio(id),  -- 采纳后生成的那条音频
    note            text,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (batch_id, file_name)
);

COMMENT ON TABLE  dict_audio_import_batch IS '批量上传批次。**暂存区，不是正式数据**：核对通过前不进 dict_reference_audio，也就不出现在任何条目页。status=submitted 之后整批只读';
COMMENT ON COLUMN dict_audio_import_batch.scope IS 'syllable＝单字入口，按音节比对；entry＝多字入口，按整词比对。同一批只允许一种口径，混着传必然错配';
COMMENT ON COLUMN dict_audio_import_batch.speaker_id IS '整批默认发音人。逐条可覆盖（同一批里换人录音很常见），为空则每条必须单独指定才能提交';
COMMENT ON TABLE  dict_audio_import_item IS '批次内单个文件与比对结果。match_status=homoform 表示命中了多条例目（同形字/同形词），必须人工选一条，系统不替人判';
COMMENT ON COLUMN dict_audio_import_item.file_name IS '原文件名，**比对依据就是这个串**（去扩展名后）：单字入口比对音节拼写，多字入口比对词形。改文件名重传比改结构简单';
COMMENT ON COLUMN dict_audio_import_item.matched_pron_id IS '唯一命中时填入。为空且 match_status=matched 的情况不存在——对不上就是 unmatched 或 ambiguous';


--
-- ---------------------------------------------------------------------
-- 5.9 构词成分（多字条目，含熟语）
--   条目级：全方言点共用一份。与音节表刻意分开——
--   构词是「船舱 = 船 + 舱」，音节是「硖石怎么念」，
--   合并会让同一个构词关系在每个方言点重复一遍。
-- ---------------------------------------------------------------------
CREATE TABLE dict_word_component (
    id             bigserial PRIMARY KEY,
    dictionary_id  bigint  NOT NULL REFERENCES dict_dictionary(id) ON DELETE CASCADE,
    character_id   bigint  NOT NULL REFERENCES dict_character(id) ON DELETE CASCADE,  -- 词条
    seq            int     NOT NULL CHECK (seq >= 1),
    char_id        bigint  REFERENCES dict_character(id),   -- 可空：有音无字、借用字
    surface_t      text    NOT NULL DEFAULT '',
    surface_s      text    NOT NULL DEFAULT '',
    note           text,
    created_at     timestamptz NOT NULL DEFAULT now(),
    UNIQUE (character_id, seq)
);
COMMENT ON TABLE  dict_word_component IS '构词成分。char_id 可空以容纳有音无字；同时支撑「以某字领词」反查（§6.3.12）';

CREATE INDEX idx_component_char ON dict_word_component (char_id);


-- ---------------------------------------------------------------------
-- 5.10 字头归一（人工映射）
--   自动算不出来的（异体、罕见字、造字）在这里人工指定归一键。
--   跨辞典对照唯一需要落表的就是这一张——对照本身是查询时算的。
-- ---------------------------------------------------------------------
CREATE TABLE dict_character_alias (
    id             bigserial PRIMARY KEY,
    dictionary_id  bigint  NOT NULL REFERENCES dict_dictionary(id) ON DELETE CASCADE,
    surface        text    NOT NULL,          -- 原始录法，如 艣
    char_key       text    NOT NULL,          -- 归一到哪个键
    note           text,
    created_at     timestamptz NOT NULL DEFAULT now(),
    created_by     bigint  REFERENCES dict_user(id),
    UNIQUE (dictionary_id, surface)
);
COMMENT ON TABLE dict_character_alias IS '人工归一键：自动规范化失败的异体、罕见字、造字在此指定。对照查询先查本表，再退回自动 char_key';
COMMENT ON COLUMN dict_character_alias.surface IS '按原始字面精确匹配，不做模糊——模糊匹配会让「差一点点的两个字」被误并';


-- ---------------------------------------------------------------------
-- 5.11 条目配图（原 picture_id 单值 → 关联表，支持多图与排序）
-- ---------------------------------------------------------------------
CREATE TABLE dict_character_picture (
    id            bigserial PRIMARY KEY,
    character_id  bigint  NOT NULL REFERENCES dict_character(id) ON DELETE CASCADE,
    picture_id    bigint  NOT NULL REFERENCES dict_picture(id) ON DELETE CASCADE,
    sort_order    int     NOT NULL DEFAULT 0,
    is_cover      boolean NOT NULL DEFAULT false,
    UNIQUE (character_id, picture_id)
);
COMMENT ON TABLE dict_character_picture IS '一条目可挂多图。无图时条目页配图区整块不渲染（与「无音频不显示暂无」同一原则）';

CREATE UNIQUE INDEX uq_character_picture_cover ON dict_character_picture (character_id) WHERE is_cover;


-- =====================================================================
-- 六、编纂链路：分类 / 修订 / 草稿 / 内链 / 讨论
--   主干是「提交即生成修订（待审）→ 审核通过才上线」，
--   未审内容不得进正文（A1）。所以条目表里存的永远是已通过的内容，
--   待审内容在 dict_revision.snapshot 里。
-- =====================================================================

CREATE TABLE dict_category (
    id             bigserial PRIMARY KEY,
    dictionary_id  bigint  NOT NULL REFERENCES dict_dictionary(id) ON DELETE CASCADE,
    parent_id      bigint  REFERENCES dict_category(id),
    name_t         text    NOT NULL,
    name_s         text    NOT NULL DEFAULT '',
    sort_order     int     NOT NULL DEFAULT 0,
    created_at     timestamptz NOT NULL DEFAULT now(),
    updated_at     timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE dict_category IS '分类树，每部辞典自定义，可增删改与调整父级（6.1.4）';

CREATE TABLE dict_character_category (
    character_id  bigint NOT NULL REFERENCES dict_character(id) ON DELETE CASCADE,
    category_id   bigint NOT NULL REFERENCES dict_category(id) ON DELETE CASCADE,
    PRIMARY KEY (character_id, category_id)
);
COMMENT ON TABLE dict_character_category IS '条目可挂多个分类';


-- ---------------------------------------------------------------------
-- 6.1 修订（提交 → 待审 → 通过 / 驳回 / 存疑）
--   snapshot 存该次提交的完整条目内容（含全部子表），
--   审核通过时才展开写回正文表；被驳回的修订留在原地可对比。
-- ---------------------------------------------------------------------
CREATE TABLE dict_revision (
    id               bigserial PRIMARY KEY,
    dictionary_id    bigint  NOT NULL REFERENCES dict_dictionary(id) ON DELETE CASCADE,
    character_id     bigint  NOT NULL REFERENCES dict_character(id) ON DELETE CASCADE,
    version_no       int     NOT NULL,
    base_version_id  bigint  REFERENCES dict_revision(id),  -- 冲突检测基线（6.2.5）
    status           text    NOT NULL DEFAULT '待审'
                     CHECK (status IN ('待审', '已通过', '已驳回', '存疑')),
    summary          text    NOT NULL CHECK (char_length(summary) >= 5),   -- 编辑摘要必填，少于 5 字不允许提交
    source_variant   text    NOT NULL DEFAULT '繁' CHECK (source_variant IN ('繁', '简')),
    snapshot         jsonb   NOT NULL,
    is_rollback      boolean NOT NULL DEFAULT false,
    reviewed_by      bigint  REFERENCES dict_user(id),
    reviewed_at      timestamptz,
    review_comment   text,
    created_by       bigint  REFERENCES dict_user(id),
    created_at       timestamptz NOT NULL DEFAULT now(),
    updated_at       timestamptz NOT NULL DEFAULT now(),
    UNIQUE (character_id, version_no)
);
COMMENT ON TABLE  dict_revision IS '修订。status：待审 / 已通过（生成版本）/ 已驳回 / 存疑（上线但条目显示存疑）';
COMMENT ON COLUMN dict_revision.base_version_id IS '提交时比对基线版本号；期间已有新修订提交则拦截并要求合并或放弃';
COMMENT ON COLUMN dict_revision.summary IS '编辑摘要，char_length >= 5 是库级约束：界面置灰之外再加一道，防止绕过前端提交';
COMMENT ON COLUMN dict_revision.source_variant IS '本次录入用的是繁体还是简体，决定哪一侧是已改、哪一侧是自动';
COMMENT ON COLUMN dict_revision.snapshot IS '该版完整内容快照（含读音、释义、例句）。审核通过时由程序展开写回正文表';

CREATE INDEX idx_revision_queue  ON dict_revision (dictionary_id, status, created_at);
CREATE INDEX idx_revision_char   ON dict_revision (character_id, version_no DESC);


-- ---------------------------------------------------------------------
-- 6.2 字段级差异（版本对比用）
-- ---------------------------------------------------------------------
CREATE TABLE dict_revision_field (
    id           bigserial PRIMARY KEY,
    revision_id  bigint  NOT NULL REFERENCES dict_revision(id) ON DELETE CASCADE,
    field_path   text    NOT NULL,          -- 如 meanings[2].sentences[1].sentence_main_t
    change_type  text    NOT NULL CHECK (change_type IN ('新增', '修改', '删除')),
    old_value    jsonb,
    new_value    jsonb,
    UNIQUE (revision_id, field_path)
);
COMMENT ON COLUMN dict_revision_field.field_path IS '带下标的路径，才能精确定位到「补了一条例句」所在的那一行，而不是笼统说「释义有改动」';


-- ---------------------------------------------------------------------
-- 6.3 草稿（未提交内容本地 + 云端双存，换设备可续编）
-- ---------------------------------------------------------------------
CREATE TABLE dict_draft (
    id                bigserial PRIMARY KEY,
    dictionary_id     bigint  NOT NULL REFERENCES dict_dictionary(id) ON DELETE CASCADE,
    user_id           bigint  NOT NULL REFERENCES dict_user(id) ON DELETE CASCADE,
    character_id      bigint  REFERENCES dict_character(id) ON DELETE CASCADE,  -- 可空：新建条目时还没有条目
    payload           jsonb   NOT NULL,
    client_updated_at timestamptz,
    server_updated_at timestamptz NOT NULL DEFAULT now()
);
COMMENT ON COLUMN dict_draft.character_id IS '可空表示这是一份「新建条目」的草稿；草稿不参与正文，也不进审核队列';

-- character_id 为空时也要唯一：一人对一部辞典的新建草稿只有一份。
-- NULLS NOT DISTINCT 让 NULL 参与唯一性判断（否则可以存无数份空条目草稿）。
CREATE UNIQUE INDEX uq_draft_owner
    ON dict_draft (user_id, dictionary_id, character_id) NULLS NOT DISTINCT;


-- ---------------------------------------------------------------------
-- 6.4 内链与反向链接（[[条目]] / [[弗要]]）
--   不建反向链接表：反向关系由 target_character_id 上的索引即时查得。
--   合音字（覅 ← 弗要）就是靠这张表，不另建字源关系表。
-- ---------------------------------------------------------------------
CREATE TABLE dict_entry_link (
    id                   bigserial PRIMARY KEY,
    dictionary_id        bigint  NOT NULL REFERENCES dict_dictionary(id) ON DELETE CASCADE,
    source_character_id  bigint  NOT NULL REFERENCES dict_character(id) ON DELETE CASCADE,
    source_field         text,                        -- 链接出现在哪个字段，便于原位渲染
    target_text          text    NOT NULL,            -- 方括号里写的原文
    target_character_id  bigint  REFERENCES dict_character(id),  -- 目标不存在则空，指向「创建条目」并预填字头
    created_at           timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE dict_entry_link IS '内链。目标条目尚不存在时 target_character_id 为空，页面渲染为「创建条目」并带上预填字头（6.2.12）';

CREATE INDEX idx_link_source ON dict_entry_link (source_character_id);
CREATE INDEX idx_link_target ON dict_entry_link (target_character_id);
CREATE INDEX idx_link_text   ON dict_entry_link (dictionary_id, target_text);


-- ---------------------------------------------------------------------
-- 6.5 讨论（M6 简化：发帖、回复、@；置顶与锁定留字段不做界面）
-- ---------------------------------------------------------------------
CREATE TABLE dict_discussion_topic (
    id             bigserial PRIMARY KEY,
    dictionary_id  bigint  NOT NULL REFERENCES dict_dictionary(id) ON DELETE CASCADE,
    character_id   bigint  REFERENCES dict_character(id) ON DELETE CASCADE,  -- 空＝辞典级讨论
    title          text    NOT NULL,
    body           text    NOT NULL DEFAULT '',
    is_pinned      boolean NOT NULL DEFAULT false,
    is_locked      boolean NOT NULL DEFAULT false,
    created_by     bigint  REFERENCES dict_user(id),
    created_at     timestamptz NOT NULL DEFAULT now(),
    updated_at     timestamptz NOT NULL DEFAULT now()
);
COMMENT ON COLUMN dict_discussion_topic.character_id IS '挂在具体条目上，则该讨论出现在条目页；为空是辞典层面的讨论';

CREATE TABLE dict_discussion_post (
    id           bigserial PRIMARY KEY,
    topic_id     bigint  NOT NULL REFERENCES dict_discussion_topic(id) ON DELETE CASCADE,
    body         text    NOT NULL,
    reply_to_id  bigint  REFERENCES dict_discussion_post(id),
    created_by   bigint  REFERENCES dict_user(id),
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now()
);
COMMENT ON COLUMN dict_discussion_post.body IS '纯文本 + 引用。不做富文本、图片、表情：讨论是学术考证，不是社交';


-- =====================================================================
-- 七、通知 / 审计 / 风控
-- =====================================================================

-- 通知只发「需要你行动」的事：被驳回、被 @、被回复、待我审核、关注的条目被他人修改。
-- 两条规则直接落成约束，不靠程序自觉：
--   ① 不给自己发通知 → CHECK (actor_id <> user_id)
--   ② 同类事件合并 → UNIQUE (user_id, dedup_key) + aggregate_count 累加
CREATE TABLE dict_notification (
    id               bigserial PRIMARY KEY,
    user_id          bigint  NOT NULL REFERENCES dict_user(id) ON DELETE CASCADE,
    actor_id         bigint  REFERENCES dict_user(id),      -- 触发者；无触发者（系统）可空
    dictionary_id    bigint  REFERENCES dict_dictionary(id) ON DELETE CASCADE,
    type             text    NOT NULL
                     CHECK (type IN ('驳回', '提及', '回复', '分配审核', '关注变更', '举报')),
    payload          jsonb   NOT NULL DEFAULT '{}'::jsonb,
    dedup_key        text    NOT NULL,      -- 人 × 辞典 × 日期 × 类型 拼成的合并键
    aggregate_count  int     NOT NULL DEFAULT 1,
    is_read          boolean NOT NULL DEFAULT false,
    created_at       timestamptz NOT NULL DEFAULT now(),
    updated_at       timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT notification_not_to_self CHECK (actor_id IS NULL OR actor_id <> user_id)
);
COMMENT ON TABLE  dict_notification IS '站内通知，只回答「要你做什么」。日志回答「发生了什么」——两者混用就会一天发几十条';
COMMENT ON COLUMN dict_notification.dedup_key IS '同一人 × 同一辞典 × 同一天 × 同一类型 → 一条摘要。审核 23 条只收到 1 条「23 条修订已通过」';
COMMENT ON COLUMN dict_notification.aggregate_count IS '合并计数。新事件命中同一 dedup_key 时 count+1 并刷新 updated_at，不插新行';

CREATE UNIQUE INDEX uq_notification_dedup ON dict_notification (user_id, dedup_key);
CREATE INDEX idx_notification_unread ON dict_notification (user_id, is_read, updated_at DESC);


-- 审计日志：只追加，不允许修改与删除（6.8.2）
CREATE TABLE dict_audit_log (
    id             bigserial PRIMARY KEY,
    dictionary_id  bigint  REFERENCES dict_dictionary(id),
    actor_id       bigint  REFERENCES dict_user(id),
    action         text    NOT NULL,    -- create / update / review / delete / ban / export …
    target_type    text,
    target_id      bigint,
    detail         jsonb   NOT NULL DEFAULT '{}'::jsonb,
    ip             inet,
    created_at     timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE dict_audit_log IS '审计日志。库里用触发器禁止 UPDATE / DELETE，任何界面都不给删除入口';

CREATE INDEX idx_audit_time   ON dict_audit_log (dictionary_id, created_at DESC);
CREATE INDEX idx_audit_actor  ON dict_audit_log (actor_id, created_at DESC);

CREATE TRIGGER trg_audit_no_update BEFORE UPDATE ON dict_audit_log
    FOR EACH ROW EXECUTE FUNCTION forbid_mutation();
CREATE TRIGGER trg_audit_no_delete BEFORE DELETE ON dict_audit_log
    FOR EACH ROW EXECUTE FUNCTION forbid_mutation();


-- 敏感词（全局 + 单辞典）
CREATE TABLE dict_sensitive_word (
    id             bigserial PRIMARY KEY,
    dictionary_id  bigint  REFERENCES dict_dictionary(id) ON DELETE CASCADE,  -- 空＝全局
    word           text    NOT NULL,
    action         text    NOT NULL DEFAULT '封禁' CHECK (action IN ('封禁', '标记')),
    created_at     timestamptz NOT NULL DEFAULT now()
);
COMMENT ON COLUMN dict_sensitive_word.dictionary_id IS '为空表示全平台生效；非空只对该辞典生效（6.8.1）';

CREATE UNIQUE INDEX uq_sensitive_word
    ON dict_sensitive_word (dictionary_id, word) NULLS NOT DISTINCT;


-- 举报工单
CREATE TABLE dict_report (
    id             bigserial PRIMARY KEY,
    dictionary_id  bigint  REFERENCES dict_dictionary(id) ON DELETE CASCADE,
    target_type    text    NOT NULL CHECK (target_type IN ('条目', '讨论帖', '语料', '用户')),
    target_id      bigint  NOT NULL,
    reason         text    NOT NULL,
    reporter_id    bigint  REFERENCES dict_user(id),
    status         text    NOT NULL DEFAULT '待处理' CHECK (status IN ('待处理', '已处理', '已驳回')),
    handled_by     bigint  REFERENCES dict_user(id),
    handled_at     timestamptz,
    handled_note   text,
    created_at     timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX idx_report_open ON dict_report (status, created_at) WHERE status = '待处理';


-- =====================================================================
-- 八、文献 / 引用 / 语料 / 计量
-- =====================================================================

-- 文献著录 + 授权五字段（§6.4.1）。授权不写进备注，全部结构化
CREATE TABLE dict_document (
    id              bigserial PRIMARY KEY,
    dictionary_id   bigint  NOT NULL REFERENCES dict_dictionary(id) ON DELETE CASCADE,
    code            text    NOT NULL,       -- 文献号：引用、填表时用的短名，同一辞典内唯一
    title           text    NOT NULL,       -- 书名：工作语言（简体），不分繁简两份
    author          text,
    publisher       text,
    publish_year    int,
    edition         text,                   -- 版次：同一书不同版次分别登记
    volume          text,
    total_pages     int,
    series          text,
    holding_url     text,
    language        text,
    note            text,

    -- 授权五字段
    license_type    text    NOT NULL DEFAULT '未知'
                    CHECK (license_type IN ('已授权', '公有领域', '未授权', '未知')),
    license_holder  text,
    license_scope   text    NOT NULL DEFAULT '仅参考'
                    CHECK (license_scope IN ('全文引用', '仅格式', '仅参考')),
    license_expire  date,                   -- 空＝长期
    source_url      text,

    related_document_id bigint REFERENCES dict_document(id),  -- 版次关系：另一版次指向主版
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    created_by      bigint  REFERENCES dict_user(id)
);
COMMENT ON TABLE  dict_document IS '文献库。授权五字段必填，决定引用能展示到哪一级（L1/L2/L3）';
COMMENT ON COLUMN dict_document.code IS '文献号：引用与填表时指代这本书的短名（如 haining-fangyanzhi-2006），同一辞典内唯一。不是书名、不是 ISBN；同一书另一版次另起一个号';
COMMENT ON COLUMN dict_document.title IS '书名。用工作语言（简体）单列著录，不再分繁简两份；原书名为繁体也统一转简体';
COMMENT ON COLUMN dict_document.license_type IS '已授权 / 公有领域 / 未授权 / 未知';
COMMENT ON COLUMN dict_document.license_scope IS '全文引用（可到 L2/L3）/ 仅格式（仅可引格式引文）/ 仅参考（仅内部参校，L1）';
COMMENT ON COLUMN dict_document.license_expire IS '到期后引用自动降级为 L1。为空表示长期有效';

CREATE UNIQUE INDEX uq_document_code ON dict_document (dictionary_id, code);
CREATE INDEX idx_document_title_trgm ON dict_document USING gin (title gin_trgm_ops);
CREATE INDEX idx_document_license ON dict_document (dictionary_id, license_scope, license_expire);


-- 引用：条目 / 读音 / 释义 / 例句 / 中古音 / 语料 ↔ 文献 + 页码 + 性质
--
--   ⚠ 这里只管**文献**。读音的**语料**出处在 dict_pron_corpus，不在这张表：
--     语料的定位单位是毫秒（哪段录音的第几秒），这张表的定位单位是页码。
--     同一个读音可以两条都挂：书上有记载（引用）、我们也录到了（语料）。
CREATE TABLE dict_citation (
    id             bigserial PRIMARY KEY,
    dictionary_id  bigint  NOT NULL REFERENCES dict_dictionary(id) ON DELETE CASCADE,
    document_id    bigint  NOT NULL REFERENCES dict_document(id),
    target_type    text    NOT NULL
                   CHECK (target_type IN ('条目', '释义', '例句', '读音', '中古音', '语料')),
    target_id      bigint  NOT NULL,
    page_from      int,
    page_to        int,
    quote_type     text    NOT NULL DEFAULT '直引'
                   CHECK (quote_type IN ('直引', '参见', '争鸣')),
    excerpt        text,                    -- 原文摘录：工作语言（简体）单列
    note           text,
    sort_order     int     NOT NULL DEFAULT 0,
    created_at     timestamptz NOT NULL DEFAULT now(),
    created_by     bigint  REFERENCES dict_user(id)
);
COMMENT ON TABLE  dict_citation IS '文献引用。target_type 区分引用落在哪一类对象上；**读音（pron）也在这张表**——读音的书证按页定位。语料不出处在这里（见 dict_pron_corpus），两者可以同时存在。「同一事实引两部文献、页码不同」就插两行，按 sort_order 排列。图片附件见 dict_source_attachment';
COMMENT ON COLUMN dict_citation.excerpt IS '原文摘录：从书上抄下的一句原文（工作语言简体，单列不分繁简）。与 note 分工：excerpt 是书上原话，note 是编辑者自己的话';
COMMENT ON COLUMN dict_citation.note IS '编辑者文字注释：引这条书证时想说的内部备注——版本取舍、疑误、田野背景。与 excerpt 不同：excerpt 是原文摘录，note 是编辑者自己的话。**内部可见**：公开页是否显示跟随该引用的授权级别（L1/L2/L3）';
COMMENT ON COLUMN dict_citation.quote_type IS '直引 直接引用 / 参见 参校 / 争鸣 存疑待证（6.4.3）';

CREATE INDEX idx_citation_target   ON dict_citation (target_type, target_id);
CREATE INDEX idx_citation_document ON dict_citation (document_id);


-- 语料：录音 + 转写 + IPA + 译文 + 时间戳
CREATE TABLE dict_corpus (
    id                  bigserial PRIMARY KEY,
    dictionary_id       bigint  NOT NULL REFERENCES dict_dictionary(id) ON DELETE CASCADE,
    region_id           bigint  NOT NULL REFERENCES dict_region(id),   -- 语料所属方言点：采集就必须定，事后补不回来

    speaker_id          bigint  REFERENCES dict_speaker(id),   -- 发音人：与示範音頻共用发音人库（4.1）

    recorded_at         timestamptz,
    recorded_by         bigint  REFERENCES dict_user(id),
    audio_url           text    NOT NULL,   -- 对象存储 key
    duration_seconds    numeric(10, 2),

    text_t              text    NOT NULL DEFAULT '',
    text_s              text    NOT NULL DEFAULT '',
    text_t_status       text    NOT NULL DEFAULT '自动' CHECK (text_t_status IN ('自动', '已核', '已改')),
    text_s_status       text    NOT NULL DEFAULT '自动' CHECK (text_s_status IN ('自动', '已核', '已改')),
    ipa                 text,
    translation_t       text    NOT NULL DEFAULT '',
    translation_s       text    NOT NULL DEFAULT '',
    time_start_ms       int,
    time_end_ms         int,
    segments            jsonb   NOT NULL DEFAULT '[]'::jsonb,   -- [{start,end,text_t,text_s,ipa}]

    license_status      text    NOT NULL DEFAULT '未知'
                        CHECK (license_status IN ('已签', '口头', '未知')),
    consent_note        text,
    source_type         text    NOT NULL DEFAULT '田野'
                        CHECK (source_type IN ('文献', '田野', '本站首发', '待考')),
    note                text,
    created_at          timestamptz NOT NULL DEFAULT now(),
    updated_at          timestamptz NOT NULL DEFAULT now(),
    created_by          bigint  REFERENCES dict_user(id),
    -- 田野采集必须有发音人；文献摘录、本站首发不要求（§6.5.1）。
    -- 没有这条，会出现「采了一段话但不知道谁说的」，而这正是最该查的一项。
    CONSTRAINT ck_corpus_fieldwork_speaker
        CHECK (source_type <> '田野' OR speaker_id IS NOT NULL)
);
COMMENT ON TABLE  dict_corpus IS '语料。四件套：整段转写（繁简双份）+ 整段 IPA + 普通话译文 + 时间戳';
COMMENT ON COLUMN dict_corpus.license_status IS '已签 已签署 / 口头 口头同意 / 未知 不明。未知不得公开展示，仅内部可见（6.5.4）';
COMMENT ON COLUMN dict_corpus.segments IS '分段结构。1.0 不做对齐编辑界面，只支持粘贴导入与按段查看（6.5.7）';
COMMENT ON COLUMN dict_corpus.region_id IS '语料所属方言点（region_kind=''方言点''），必填。采集时就得定下来：一条不知道是哪个点的录音，事后无法补判——听的人不是本地人，判不了';
COMMENT ON COLUMN dict_corpus.speaker_id IS '发音人，指向共享发音人库（4.1）。本表只要求「有档案」，不要求这个人的归属点与本条语料一致——采集现场常有口音混杂的发音合作人（如本地人的外地配偶），如实记下比拒收有用；不一致由视图 v_corpus_speaker_region_mismatch 摊开可见';

CREATE INDEX idx_corpus_region ON dict_corpus (dictionary_id, region_id);


CREATE TABLE dict_corpus_character (
    corpus_id     bigint NOT NULL REFERENCES dict_corpus(id) ON DELETE CASCADE,
    character_id  bigint NOT NULL REFERENCES dict_character(id) ON DELETE CASCADE,
    PRIMARY KEY (corpus_id, character_id)
);
COMMENT ON TABLE dict_corpus_character IS '语料 ↔ 条目 多对多。关联后条目页底部出现「相关语料」（1.0 只列条目名 + 播放）';

CREATE INDEX idx_corpus_character_char ON dict_corpus_character (character_id);


-- ---------------------------------------------------------------------
-- 读音行 ↔ 语料：这条念法的**出处是哪段录音的哪几秒**（§7.5.5）。
--
--   为什么不用 dict_citation：那张表的定位单位是**页码**（page_from /
--   page_to）。语料的定位单位是**毫秒**——一条十分钟的语料里，这个词
--   在第 3 分 12 秒。拿页码装时间码，整数列存得下，语义却是错的：导出
--   时会印成「p.192000」，按页查也查不出东西。
--
--   为什么不用 dict_corpus_character：那是「这段语料里提到了这个词」，
--   挂在**条目**上，用于条目页底部的「相关语料」。同一段语料里提到三
--   个词就有三条关联，但只有其中一个是「靠这段话定音」的——前者是
--   提及，后者是证据，粒度必须到读音行。两者可以并存：给读音挂了出处，
--   界面上顺带勾一下「同时算作条目的相关语料」即可，不自动写。
--
--   为什么不下到音节：读音行是「整词的念法」，出处就是「这个词在哪听
--   到的」。拆到音节就变成「这个字的音从哪本书来」，那是中古音
--   （底层字位 dict_base_character 的中古音）在做的事，两件事不能混（§7.5.5）。
-- ---------------------------------------------------------------------
CREATE TABLE dict_pron_corpus (
    pron_id       bigint  NOT NULL REFERENCES dict_pron(id) ON DELETE CASCADE,
    corpus_id     bigint  NOT NULL REFERENCES dict_corpus(id) ON DELETE CASCADE,
    time_start_ms int     CHECK (time_start_ms >= 0),   -- 空＝整段都在说这个词
    time_end_ms   int     CHECK (time_end_ms >= 0),
    is_primary    boolean NOT NULL DEFAULT false,        -- 首选书证：条目页读音旁直接显示的那条
    sort_order    int     NOT NULL DEFAULT 0,
    note          text,
    created_at    timestamptz NOT NULL DEFAULT now(),
    created_by    bigint  REFERENCES dict_user(id),
    PRIMARY KEY (pron_id, corpus_id),
    -- 起止都填了就得有先后。只填起点合法（「从 3:12 起」），只填终点也
    -- 合法（「到 3:20 为止」）——现场记录常常只记得住一头。
    CONSTRAINT ck_pron_corpus_span
        CHECK (time_start_ms IS NULL OR time_end_ms IS NULL OR time_start_ms <= time_end_ms)
);

-- 一条读音至多一条首选书证。与 uq_pron_audio_primary 同一手法：
-- is_primary=false 不参与，先挂三条再指定首条不会打架。
CREATE UNIQUE INDEX uq_pron_corpus_primary
    ON dict_pron_corpus (pron_id) WHERE is_primary;
CREATE INDEX ix_pron_corpus_corpus ON dict_pron_corpus (corpus_id);

COMMENT ON TABLE  dict_pron_corpus IS '读音行 ↔ 语料：这一条念法的**直接书证**。与 dict_corpus_character（条目 ↔ 语料，「这段录音里提到了这个词」）分工不同：那里是提及，这里是证据。带毫秒区间，因为语料的定位单位是时间，不是页码';
COMMENT ON COLUMN dict_pron_corpus.time_start_ms IS '词起始毫秒。空＝整段都是。起止都不填也允许（先挂上去、回头再标），此时界面显示「整段」，不猜时间';
COMMENT ON COLUMN dict_pron_corpus.is_primary IS '首选书证。条目页读音旁直接显示「据 2019 硖石录音 3:12」这一条，其余收在展开里。至多一条（部分唯一索引）';

-- 凭据附件：编辑者在引用上上传的图片——书影、扫描页、田野笔记照片。
-- 为什么一张表挂两种引用：文献引用（dict_citation）与语料引用（dict_pron_corpus）
-- 都可能要传图，附件结构一样（文件 + 图注），合一张省两张；
-- target_type 区分指向，检索走 (target_type, target_id)。
-- 文字注释不在这张表——注释是文本，直接存 dict_citation.note / dict_pron_corpus.note。
-- **内部可见**：未授权文献、授权不明语料的原件图片只有编辑者团队能看，
-- 公开页是否渲染跟随所挂引用的授权级别，挡的是读者不是编辑者。
CREATE TABLE dict_source_attachment (
    id             bigserial PRIMARY KEY,
    dictionary_id  bigint  NOT NULL REFERENCES dict_dictionary(id) ON DELETE CASCADE,
    target_type    text    NOT NULL
                   CHECK (target_type IN ('citation', 'pron_corpus')),
    target_id      bigint  NOT NULL,
    file_name      text    NOT NULL,            -- 原始文件名，保留原样用于回溯
    storage_key    text    NOT NULL,            -- 对象存储路径（平台内部存储）
    mime_type      text,
    caption_t      text,                        -- 图注（繁），随修订提交
    caption_s      text,                        -- 图注（简）
    sort_order     int     NOT NULL DEFAULT 0,
    created_at     timestamptz NOT NULL DEFAULT now(),
    created_by     bigint  REFERENCES dict_user(id)
);
COMMENT ON TABLE  dict_source_attachment IS '凭据附件：引用上的图片（书影、扫描页、田野笔记照片）。target_type 区分挂在文献引用还是语料引用上；文字注释不在这里（见 dict_citation.note / dict_pron_corpus.note）。**内部可见**：编辑端完全可见，公开页按所挂引用的授权级别决定是否渲染';

CREATE INDEX idx_source_attachment_target ON dict_source_attachment (target_type, target_id);


-- 分层标注【留接口】：建表不建界面
CREATE TABLE dict_corpus_annotation (
    id            bigserial PRIMARY KEY,
    corpus_id     bigint  NOT NULL REFERENCES dict_corpus(id) ON DELETE CASCADE,
    layer         text    NOT NULL,        -- char / word / sentence / tone …
    target_type   text,
    target_id     bigint,
    value         jsonb   NOT NULL DEFAULT '{}'::jsonb,
    start_ms      int,
    end_ms        int,
    created_at    timestamptz NOT NULL DEFAULT now(),
    created_by    bigint  REFERENCES dict_user(id)
);
COMMENT ON TABLE dict_corpus_annotation IS '分层标注。标注规范尚未成型，1.0 只建表，避免将来加表要动存量';


-- 工作量台账（事件流水，双轨：系统记产出 + 本人报工时）
CREATE TABLE dict_contributor_work (
    id               bigserial PRIMARY KEY,
    dictionary_id    bigint  NOT NULL REFERENCES dict_dictionary(id) ON DELETE CASCADE,
    user_id          bigint  NOT NULL REFERENCES dict_user(id),
    work_type        text    NOT NULL
                     CHECK (work_type IN ('entry_create', 'entry_edit', 'review', 'corpus_record',
                                          'corpus_transcribe', 'document_catalog', 'output_maintain')),
    unit             text    NOT NULL CHECK (unit IN ('entry', 'event', 'audio_minute', 'document', 'pr')),
    quantity         numeric(10, 2) NOT NULL DEFAULT 1,
    equivalent_hours numeric(6, 2),          -- 参考等效工时，不是工资依据
    ref_type         text,
    ref_id           bigint,
    occurred_at      timestamptz NOT NULL DEFAULT now(),
    is_reported      boolean NOT NULL DEFAULT false,  -- 本人自报 vs 系统自动记
    confirmed_by     bigint  REFERENCES dict_user(id),
    note             text,
    created_at       timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE  dict_contributor_work IS '工作量台账。1.0 只记工时、不折钱；审核必须计（否则没人愿意审）';
COMMENT ON COLUMN dict_contributor_work.is_reported IS 'false＝系统自动记的产出事件；true＝本人自报并被确认的工时';
COMMENT ON COLUMN dict_contributor_work.equivalent_hours IS '起点数字，一季度校准一次。规则写死又改不动，志愿者会觉得被算计';

CREATE INDEX idx_work_user ON dict_contributor_work (user_id, occurred_at);
CREATE INDEX idx_work_dict ON dict_contributor_work (dictionary_id, work_type, occurred_at);


-- 报酬台账【留接口】：建表不做界面
CREATE TABLE dict_payout (
    id            bigserial PRIMARY KEY,
    user_id       bigint  NOT NULL REFERENCES dict_user(id),
    period_start  date    NOT NULL,
    period_end    date    NOT NULL,
    amount        numeric(12, 2) NOT NULL,
    currency      text    NOT NULL DEFAULT 'CNY',
    status        text    NOT NULL DEFAULT '草稿'
                  CHECK (status IN ('草稿', '已确认', '已发放')),
    note          text,
    created_at    timestamptz NOT NULL DEFAULT now(),
    updated_at    timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE dict_payout IS '报酬台账。1.0 只建表：分配规则要先有共识，程序不替人做决定（Q3）';


-- =====================================================================
-- 九、应用输出（网页配置 → 预览 → 生成 → 下载）
-- =====================================================================

CREATE TABLE dict_output_profile (
    id             bigserial PRIMARY KEY,
    dictionary_id  bigint  REFERENCES dict_dictionary(id) ON DELETE CASCADE,  -- 空＝跨辞典
    collection_id  bigint  REFERENCES dict_collection(id),                    -- 以集合为范围导出
    name           text    NOT NULL,
    template       text    NOT NULL CHECK (template IN ('rime', 'csv', 'excel')),
    filters        jsonb   NOT NULL DEFAULT '{}'::jsonb,
    params         jsonb   NOT NULL DEFAULT '{}'::jsonb,
    is_shared      boolean NOT NULL DEFAULT false,
    share_token    text    UNIQUE,
    owner_id       bigint  REFERENCES dict_user(id),
    created_at     timestamptz NOT NULL DEFAULT now(),
    updated_at     timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE  dict_output_profile IS '输出方案：筛选条件 + 模板 + 格式参数。网页配置是主线，API / CLI 是同一能力的其他入口（A7）';
COMMENT ON COLUMN dict_output_profile.filters IS '如 {"sections":["一级字表"],"pos":["名词"],"has_audio":false,"has_sentence":true}。has_audio 的粒度是条目：至少一条读音带音频即算有（§6.6.1）';
COMMENT ON COLUMN dict_output_profile.template IS 'rime Rime 单字词库 / csv 词表 / excel 词表。模板遇到空音频留空该格，不写「暂无」';

CREATE TABLE dict_output_record (
    id            bigserial PRIMARY KEY,
    profile_id    bigint  NOT NULL REFERENCES dict_output_profile(id) ON DELETE CASCADE,
    item_count    int     NOT NULL DEFAULT 0,
    file_url      text,
    generated_by  bigint  REFERENCES dict_user(id),
    created_at    timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE dict_output_record IS '生成记录：谁、何时、用什么方案、多少条。产物可重下，方案相同则结果可复现（除时间戳）';

CREATE INDEX idx_output_record ON dict_output_record (profile_id, created_at DESC);


-- =====================================================================
-- 十、收尾：补外键、约束、触发器、示例视图
-- =====================================================================

-- dict_phonology.region_id 指向地域（建表顺序所限，这里补外键）
ALTER TABLE dict_phonology
    ADD CONSTRAINT dict_phonology_region_fk
    FOREIGN KEY (region_id) REFERENCES dict_region(id) ON DELETE CASCADE;

-- 合并去向必须同类、同辞典（复合外键，依赖上面的 uq_phonology_id_dict_type）
ALTER TABLE dict_phonology
    ADD CONSTRAINT fk_phonology_merge_same_type
    FOREIGN KEY (merged_into_id, dictionary_id, type)
    REFERENCES dict_phonology (id, dictionary_id, type);

-- 音频与读音行的关系见第五节 dict_pron_audio（多对多 + 主音频部分唯一索引）


-- ---------------------------------------------------------------------
-- 音系引用校验：这里是「方言点各有一套音系」真正落地的地方
--
--   裸外键的问题：initial_id 只要指向一条存在的 dict_phonology 就通过。
--   于是四种错都能写进库，而且页面显示出来还是「对的」：
--     · 初声列指向一条调类   → 显示「声母：阴平」
--     · 硖石的字用许村的韵母 → 显示该韵母，实际这个点没有它
--     · A 辞典的字用 B 辞典的调类 → 跨辞典串数据
--     · 音节 dictionary_id 与所属读音组不同 → 一个条目挂到两个辞典
--   这些错不报错、不崩溃，只是数据悄悄错了，等发现时已经录了几百条。
--
--   region 的语义是「差异」，不是「归属」：
--     音系项 region_id 为空  → 辞典基准
--     音系项 region_id = R   → 该点的差异行（改写 / 缺席标记）
--   外键表达不了这个（NULL 在复合外键里会跳过检查），所以用触发器。
--   判定顺序就是「实际生效」的合并顺序：
--     ① type 相符 ② 同辞典 ③ 不是缺席标记
--     ④ 差异行只能给本方言点用
--     ⑤ 引用基准行时，本点不得已改写（应引改写行）、不得已标缺席
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION assert_syllable_phonology(
    p_dict_id    bigint,
    p_region_id  bigint,
    p_initial_id bigint,
    p_final_id   bigint,
    p_tone_id    bigint,
    p_sandhi_id  bigint
) RETURNS void AS $$
DECLARE
    r           record;
    ph          record;
    ph_override record;
BEGIN
    FOR r IN
        SELECT * FROM (VALUES
            ('声母', p_initial_id),
            ('韵母',   p_final_id),
            ('调类',    p_tone_id),
            ('调类',    p_sandhi_id)
        ) AS v(expected_type, ph_id)
        WHERE ph_id IS NOT NULL
    LOOP
        SELECT id, type, code, dictionary_id, region_id, is_absent
          INTO ph
          FROM dict_phonology WHERE id = r.ph_id;

        IF NOT FOUND THEN
            RAISE EXCEPTION '音系项 % 不存在', r.ph_id;
        END IF;

        IF ph.type <> r.expected_type THEN
            RAISE EXCEPTION '音系项 %(%) 类型不符：该列要求 type=%',
                r.ph_id, ph.code, r.expected_type;
        END IF;

        IF ph.dictionary_id <> p_dict_id THEN
            RAISE EXCEPTION '音系项 %(%) 属辞典 %，与读音所属辞典 % 不一致',
                r.ph_id, ph.code, ph.dictionary_id, p_dict_id;
        END IF;

        IF ph.is_absent THEN
            RAISE EXCEPTION '音系项 %(%) 是缺席标记：该方言点没有这一项，不能引用',
                r.ph_id, ph.code;
        END IF;

        IF ph.region_id IS NOT NULL AND ph.region_id IS DISTINCT FROM p_region_id THEN
            RAISE EXCEPTION '音系项 %(%) 属方言点 %，不能用于方言点 % 的读音',
                r.ph_id, ph.code, ph.region_id, p_region_id;
        END IF;

        IF ph.region_id IS NULL AND p_region_id IS NOT NULL THEN
            SELECT o.id, o.is_absent
              INTO ph_override
              FROM dict_phonology o
             WHERE o.dictionary_id = p_dict_id
               AND o.region_id = p_region_id
               AND o.type = ph.type
               AND o.code = ph.code;

            IF FOUND THEN
                IF ph_override.is_absent THEN
                    RAISE EXCEPTION '方言点 % 没有音系项 %(%)',
                        p_region_id, ph.type, ph.code;
                ELSE
                    RAISE EXCEPTION '方言点 % 已改写音系项 %(%) 为 id=%，读音应引用改写后的那一行',
                        p_region_id, ph.type, ph.code, ph_override.id;
                END IF;
            END IF;
        END IF;
    END LOOP;
END;
$$ LANGUAGE plpgsql;

-- 方言点由所属读音组决定，所以这里先取一次 dict_pron.region_id，
-- 再把这个值（而不是重新查一次）传给校验函数。
-- 注意必须传值：BEFORE UPDATE 触发器里再查同一行会读到旧值。
CREATE OR REPLACE FUNCTION trg_syllable_phonology() RETURNS trigger AS $$
DECLARE
    v_dict_id   bigint;
    v_region_id bigint;
BEGIN
    SELECT p.dictionary_id, p.region_id INTO v_dict_id, v_region_id
    FROM dict_pron p WHERE p.id = NEW.pron_id;

    IF NOT FOUND THEN
        RAISE EXCEPTION '读音组 % 不存在', NEW.pron_id;
    END IF;

    IF NEW.dictionary_id IS DISTINCT FROM v_dict_id THEN
        RAISE EXCEPTION '音节的 dictionary_id(%) 与所属读音组(%) 不一致', NEW.dictionary_id, v_dict_id;
    END IF;

    PERFORM assert_syllable_phonology(
        v_dict_id, v_region_id,
        NEW.initial_id, NEW.final_id, NEW.tone_id, NEW.sandhi_tone_id);
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_syllable_phonology_ins
    BEFORE INSERT OR UPDATE ON dict_pron_syllable
    FOR EACH ROW EXECUTE FUNCTION trg_syllable_phonology();

-- 改读音的方言点会让它下面所有音节的音系引用失效，必须连带复查。
-- 这一条容易漏：触发器只管音节表，改的是 dict_pron.region_id。
-- BEFORE UPDATE 里读 dict_pron 仍是旧行，所以直接用 NEW.region_id。
CREATE OR REPLACE FUNCTION trg_pron_region_recheck() RETURNS trigger AS $$
DECLARE
    r record;
BEGIN
    IF NEW.region_id IS NOT DISTINCT FROM OLD.region_id THEN
        RETURN NEW;
    END IF;

    FOR r IN
        SELECT initial_id, final_id, tone_id, sandhi_tone_id
        FROM dict_pron_syllable WHERE pron_id = NEW.id
    LOOP
        PERFORM assert_syllable_phonology(
            NEW.dictionary_id, NEW.region_id,
            r.initial_id, r.final_id, r.tone_id, r.sandhi_tone_id);
    END LOOP;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_pron_region_recheck
    BEFORE UPDATE OF region_id ON dict_pron
    FOR EACH ROW EXECUTE FUNCTION trg_pron_region_recheck();


-- ---------------------------------------------------------------------
-- 树深度由父链算出来，不接受手填
--   手填必错，而且是那种当场看不出、事后才知道错的错：
--     · 插子节点时，父节点的深度未必已经定下来（批量导入的顺序不保证）；
--     · 改挂上级（把一个点从「许村」挪到「长安」名下）时，它的 depth 该变，
--       它自己下面整棵子树的 depth 也都该变，手填的人只会改那一行。
--   所以 BEFORE 里按 parent 算自己，AFTER 里级联重算子树。
--
--   防环放在 BEFORE：上级不能是自己、也不能是自己的后代。
--   parent_id 只有外键，成环时外键一路都成立，insert 不报错，
--   而任何依赖递归的查询（面包屑、按层统计、导出）都会挂死。
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION trg_region_depth() RETURNS trigger AS $$
DECLARE
    v_parent_depth int;
BEGIN
    IF NEW.parent_id IS NULL THEN
        NEW.depth := 1;
        RETURN NEW;
    END IF;

    IF NEW.id IS NOT NULL THEN
        IF NEW.parent_id = NEW.id THEN
            RAISE EXCEPTION '地域「%」的上级不能是自己', NEW.region_name_t;
        END IF;
        IF EXISTS (
            WITH RECURSIVE up AS (
                SELECT r.id, r.parent_id FROM dict_region r WHERE r.id = NEW.parent_id
                UNION ALL
                SELECT r.id, r.parent_id FROM dict_region r JOIN up ON r.id = up.parent_id
            )
            SELECT 1 FROM up WHERE id = NEW.id
        ) THEN
            RAISE EXCEPTION '不能把「%」挂到自己的后代「%」下面：地域树会成环',
                NEW.region_name_t,
                (SELECT region_name_t FROM dict_region WHERE id = NEW.parent_id);
        END IF;
    END IF;

    SELECT depth INTO v_parent_depth FROM dict_region WHERE id = NEW.parent_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION '上级地域 id=% 不存在', NEW.parent_id;
    END IF;
    NEW.depth := v_parent_depth + 1;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_region_depth
    BEFORE INSERT OR UPDATE OF parent_id ON dict_region
    FOR EACH ROW EXECUTE FUNCTION trg_region_depth();

CREATE OR REPLACE FUNCTION trg_region_depth_cascade() RETURNS trigger AS $$
BEGIN
    IF NEW.parent_id IS DISTINCT FROM OLD.parent_id THEN
        WITH RECURSIVE sub AS (
            SELECT id, parent_id, NEW.depth AS d FROM dict_region WHERE id = NEW.id
            UNION ALL
            SELECT r.id, r.parent_id, sub.d + 1
            FROM dict_region r JOIN sub ON r.parent_id = sub.id
        )
        UPDATE dict_region r
           SET depth = sub.d
          FROM sub
         WHERE r.id = sub.id
           AND r.depth <> sub.d;
    END IF;
    RETURN NULL;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_region_depth_cascade
    AFTER UPDATE OF parent_id ON dict_region
    FOR EACH ROW EXECUTE FUNCTION trg_region_depth_cascade();


-- ---------------------------------------------------------------------
-- 「属于哪个方言点」这件事，只能填方言点（region_kind = '方言点'）
--   四个地方要填点：音系行、拼写规则行、发音人的归属点、语料的所属点。
--   挂在县级（county）上不会报错，但 v_phonology_effective 只展开 point，
--   于是音系那几行永远不生效——写了等于没写，而且看不出来。
--   读音挂在 point（dict_pron.region_id），两边必须同一档，否则
--   「这个点的音系」和「这个点的读音」永远对不上。
--   发音人与语料同理：归属点填成县级，4.2 的「人 × 点」比对就永远不等，
--   而报错会说「两个点不一致」——查半天才发现是类型填错了。
--
--   注意判的是 region_kind 而不是 depth：一个点可以在第 4 层（吴语→太湖片
--   →海宁→硖石），它仍然是 point。深度与「能不能挂读音」是两件事。
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION trg_region_must_be_point() RETURNS trigger AS $$
DECLARE
    v_region bigint;
    v_kind   text;
    v_col    text;
BEGIN
    -- 列名不统一：音系/拼写/读音用 region_id，发音人用 home_region_id。
    IF TG_TABLE_NAME = 'dict_speaker' THEN
        v_region := NEW.home_region_id;
        v_col    := 'home_region_id';
    ELSE
        v_region := NEW.region_id;
        v_col    := 'region_id';
    END IF;

    IF v_region IS NULL THEN
        RETURN NEW;          -- 只有音系与拼写规则有基准集行（region_id 为空＝全辞典基准）
    END IF;

    SELECT region_kind INTO v_kind FROM dict_region WHERE id = v_region;
    IF v_kind IS DISTINCT FROM '方言点' THEN
        RAISE EXCEPTION '% 的 % = % 不是方言点（region_kind=%，应为 point）：读音、发音人、语料只能挂在方言点上',
            TG_TABLE_NAME, v_col, v_region, v_kind;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_phonology_region_point
    BEFORE INSERT OR UPDATE ON dict_phonology
    FOR EACH ROW EXECUTE FUNCTION trg_region_must_be_point();

CREATE TRIGGER trg_speaker_region_point
    BEFORE INSERT OR UPDATE OF home_region_id ON dict_speaker
    FOR EACH ROW EXECUTE FUNCTION trg_region_must_be_point();

CREATE TRIGGER trg_corpus_region_point
    BEFORE INSERT OR UPDATE OF region_id ON dict_corpus
    FOR EACH ROW EXECUTE FUNCTION trg_region_must_be_point();


-- ---------------------------------------------------------------------
-- 差异行必须挂在基准项上：基准集里要有同 type + code 的项
--   基准集取**并集**，所以任何真实存在的音都该在基准里。于是差异行只有
--   两件事可做——改音值、标缺席；它**不能扩充音系**。
--
--   反过来说，这条约束在两种录入动作上都会弹错，而两者的处理方式相反：
--     · 标缺席 → 基准里没有这一项，说明这音根本不该被否定，多半 code 打错
--     · 记改写 → 某点独有的音，正确做法是**先补进基准集**，再让没有的点标缺席
--   若允许第二种「新增」直接落库，就等于把「基准集还没并全」这个临时状态
--   固化进数据；以后每加一个点都会有人重犯，而页面上看不出来。
--
--   由此定了时序：**先建基准集，再逐点标差异**。这也是编纂的自然顺序
--   （先并出全书音系总表，再逐点记差异），不是为迁就数据库而设的限制。
--
--   反向风险拦不住：基准项的 code 事后被改，旧差异行就成了孤儿。
--   那属于跨行时序问题，用视图 v_phonology_diff_orphan 定期清理。
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION trg_phonology_diff_needs_base() RETURNS trigger AS $$
BEGIN
    IF NEW.region_id IS NULL THEN
        RETURN NEW;                     -- 基准行自身，无需检查
    END IF;

    -- 先确认挂的是方言点，再谈基准集。
    -- 两个 BEFORE 触发器按**名字**的字节序执行（diff_base < region_point），
    -- 所以层级检查本来排在后面；一条挂错层级的行会先撞上「基准集没有这一项」，
    -- 报错把人指向错误的方向（去补基准集），而真正的问题是层级填错。
    -- 这里前置一次同样的检查，纯粹为了让报错落在正确的因上。
    PERFORM 1 FROM dict_region WHERE id = NEW.region_id AND region_kind = '方言点';
    IF NOT FOUND THEN
        RAISE EXCEPTION 'region_id % 不是方言点（region_kind 应为 point）：音系差异行只能挂在方言点上，挂到县级或归类层永远不生效', NEW.region_id;
    END IF;

    PERFORM 1
    FROM dict_phonology b
    WHERE b.dictionary_id = NEW.dictionary_id
      AND b.region_id IS NULL
      AND b.type = NEW.type
      AND b.code = NEW.code
      AND b.id <> NEW.id;

    IF FOUND THEN
        RETURN NEW;
    END IF;

    IF NEW.is_absent THEN
        RAISE EXCEPTION
            '不能把 %(%) 标为缺席：基准集里没有这一项。缺席只能否定基准已有的音；若该点确有基准未收的音，请先把它补进基准集（基准集取各点并集），再给没有它的点标缺席',
            NEW.type, NEW.code;
    ELSE
        RAISE EXCEPTION
            '不能在方言点 % 记 %(%)：基准集里没有这一项。某点独有的音应当补进基准集、让各点继承，没有它的点再标缺席；差异行只能调整基准项，不能扩充音系',
            NEW.region_id, NEW.type, NEW.code;
    END IF;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_phonology_diff_base
    BEFORE INSERT OR UPDATE ON dict_phonology
    FOR EACH ROW EXECUTE FUNCTION trg_phonology_diff_needs_base();


-- 音系项被停用后可以继续被历史读音引用，但「停用且已被合并」的项
-- 不应再出现在新录入里；这条靠应用层解析过滤，不在库里拦——
-- 库里拦会把「从旧数据复制一条读音」也一并挡死。

-- 输出方案至少要指定一个范围，否则「导出全平台」这种危险默认值会悄悄生效
ALTER TABLE dict_output_profile
    ADD CONSTRAINT output_profile_scope_chk
    CHECK (dictionary_id IS NOT NULL OR collection_id IS NOT NULL);

-- 所有带 updated_at 的表统一挂触发器，业务代码不必手动维护该列
DO $$
DECLARE
    r record;
BEGIN
    FOR r IN
        SELECT table_name
        FROM information_schema.columns
        WHERE table_schema = 'public'
          AND column_name = 'updated_at'
    LOOP
        EXECUTE format(
            'CREATE TRIGGER trg_%1$s_updated BEFORE UPDATE ON %1$I
             FOR EACH ROW EXECUTE FUNCTION set_updated_at()',
            r.table_name);
    END LOOP;
END;
$$;


-- ---------------------------------------------------------------------
-- 视图：某方言点实际生效的音系
--   音系表里存的是「基准一套 + 各点的差异行」，界面要的却是
--   「这个点到底有哪些声母 / 韵母 / 调类、各是什么音值」。
--   合并规则写在这里，只写一次——录入解析、声韵调表、导出、校验都取这个视图。
--   若把合并散在应用层各处，迟早在某一处漏掉 is_absent，
--   于是「该点缺某项」这件事在某个页面上又冒出来。
--
--   phonology_id 列是「该点该项实际应引用的行」，录入解析直接用这一列，
--   不要用 dict_phonology.id——后者会让编辑器选到基准行，
--   而这个点其实已经改写过它了。
-- ---------------------------------------------------------------------
CREATE VIEW v_phonology_effective AS

-- 1) 基准那一套自身
SELECT
    p.dictionary_id,
    NULL::bigint        AS region_id,
    p.type,
    p.code,
    p.name_t,
    p.name_s,
    p.ipa,
    p.tone_value,
    p.sort_order,
    p.id                AS phonology_id,
    p.is_active,
    false               AS is_overridden
FROM dict_phonology p
WHERE p.region_id IS NULL

UNION ALL

-- 2) 各方言点：继承基准项，或被本点改写
SELECT
    b.dictionary_id,
    r.id,
    b.type,
    b.code,
    COALESCE(o.name_t,     b.name_t),
    COALESCE(o.name_s,     b.name_s),
    COALESCE(o.ipa,        b.ipa),
    COALESCE(o.tone_value, b.tone_value),
    COALESCE(o.sort_order, b.sort_order),
    COALESCE(o.id,         b.id),
    COALESCE(o.is_active,  b.is_active),
    o.id IS NOT NULL
FROM dict_phonology b
JOIN dict_region r
  ON r.dictionary_id = b.dictionary_id
 AND r.region_kind = '方言点'
LEFT JOIN dict_phonology o
  ON o.dictionary_id = b.dictionary_id
 AND o.region_id = r.id
 AND o.type = b.type
 AND o.code = b.code
 AND NOT o.is_absent
WHERE b.region_id IS NULL
  AND (
        o.id IS NOT NULL
        OR NOT EXISTS (
             SELECT 1 FROM dict_phonology a
             WHERE a.dictionary_id = b.dictionary_id
               AND a.region_id = r.id
               AND a.type = b.type
               AND a.code = b.code
               AND a.is_absent)
      );

COMMENT ON VIEW v_phonology_effective IS '某方言点实际生效的音系＝基准集 + 该点差异行（三态里的改写与缺席，完全继承＝无行），并剔除 is_absent 的项。**某点缺某项时，本视图里干脆没有这一行**，所以「有没有」必须另看 v_phonology_absent。phonology_id 是录入时应引用的行 id；name_t 只有调类有值（声母韵母不设名称）';


-- ---------------------------------------------------------------------
-- 视图：各点缺项清单（不是校对工具，是资料）
--   v_phonology_effective 回答「这个点有哪些音」，本视图回答「这个点缺哪些音」。
--   后者在方言学上是正面的信息：某点无某声母、无某韵母、少一个调，
--   正是音系比较要看的差异，不是数据残缺。所以要能查、能导出、能进对照表，
--   不能在页面上静默消失。
--
--   多点对照表里尤其要用：缺项必须显式占位（「—」），否则各点列会错位，
--   读者会把「没有这一项」误读成「排到下一个去了」。
-- ---------------------------------------------------------------------
CREATE VIEW v_phonology_absent AS
SELECT
    a.dictionary_id,
    a.region_id,
    r.region_name_t,
    a.type,
    a.code,
    b.name_t,
    b.name_s,
    b.ipa,
    b.tone_value,
    b.sort_order,
    a.note
FROM dict_phonology a
JOIN dict_phonology b
  ON b.dictionary_id = a.dictionary_id
 AND b.region_id IS NULL
 AND b.type = a.type
 AND b.code = a.code
JOIN dict_region r
  ON r.id = a.region_id
WHERE a.is_absent;
COMMENT ON VIEW v_phonology_absent IS '各方言点的缺项清单：本点没有、基准集里有的音系项。缺项在方言学上是资料（某点无某声母/韵母/调），能查能导出，不许在页面上静默消失';


-- ---------------------------------------------------------------------
-- 视图：孤儿差异行（基准项的 code 事后被改掉）
--   差异行靠 dict_phonology 内部关联（同辞典 + type + code），没有外键能管住
--   「基准项的 code 被改」。于是可能留下一条指向已不存在的 code 的记录：
--   标缺席的它不再否定任何东西，记改写的它的音值再也没人读。
--   这类行在 v_phonology_effective 里也不出现（基准集没有这个 code，
--   第 2 段 JOIN 不上），所以不查这个视图就永远发现不了。
--   注意约束只在写入时检查，改基准 code 不会回头复查已有的差异行。
-- ---------------------------------------------------------------------
CREATE VIEW v_phonology_diff_orphan AS
SELECT
    a.id,
    a.dictionary_id,
    a.region_id,
    r.region_name_t,
    a.type,
    a.code,
    a.is_absent,
    a.ipa,
    a.tone_value,
    a.created_at
FROM dict_phonology a
LEFT JOIN dict_region r ON r.id = a.region_id
WHERE a.region_id IS NOT NULL
  AND NOT EXISTS (
        SELECT 1 FROM dict_phonology b
        WHERE b.dictionary_id = a.dictionary_id
          AND b.region_id IS NULL
          AND b.type = a.type
          AND b.code = a.code);
COMMENT ON VIEW v_phonology_diff_orphan IS '孤儿差异行：所对应的基准项已不存在（多为基准项 code 被改）。标缺席的不再否定任何音、记改写的音值没人读，两者都不报错，需人工清理或改指新 code';


-- ---------------------------------------------------------------------
-- 校对视图：引用了基准行，但本方言点其实已改写过该项
--   这是「差异存储」唯一的隐患：先录了条目（引用基准行），
--   后来才给这个点加了改写行，旧数据就停在旧音值上。
--   不自动迁移（会动历史读音），列出来让人逐条决定。
-- ---------------------------------------------------------------------
CREATE VIEW v_syllable_phonology_stale AS
SELECT
    s.id            AS syllable_id,
    s.pron_id,
    p.dictionary_id,
    p.region_id,
    x.slot,
    x.used_id,
    better.id       AS better_id,
    used.code,
    used.type
FROM dict_pron_syllable s
JOIN dict_pron p ON p.id = s.pron_id
CROSS JOIN LATERAL (
    VALUES ('声母', s.initial_id),
           ('韵母',   s.final_id),
           ('调类',    s.tone_id),
           ('sandhi',  s.sandhi_tone_id)
) AS x(slot, used_id)
JOIN dict_phonology used ON used.id = x.used_id
JOIN dict_phonology better
  ON better.dictionary_id = p.dictionary_id
 AND better.region_id = p.region_id
 AND better.type = used.type
 AND better.code = used.code
 AND NOT better.is_absent
WHERE used.region_id IS NULL
  AND p.region_id IS NOT NULL;

COMMENT ON VIEW v_syllable_phonology_stale IS '引用了基准音系行、但本方言点已改写该项的音节。差异存储产生的滞留数据，供人工逐条决定是否改指向';


-- ---------------------------------------------------------------------
-- 示例视图：跨辞典对照的取数口径
--   文档 §7.4 明确「对照是查询时算出来的，不建冗余对照表」。
--   这个视图只定义「一个条目对外的摘要口径」：
--   首读音 = 第一个异读下的第一个方言点的第一个读音；
--   首义   = 同一个异读下的第一条释义。
--   对照页再按 char_key 分组、按辞典/方言点并列，未收录的辞典由应用层补「未收录」行。
--
--   性能取舍：这里用相关子查询，5 万条目量级约几十毫秒到百毫秒。
--   若将来变慢，改物化视图 + 按需刷新，不要改成「存一份对照表」——
--   那会引入同步失败导致的数据不一致。
-- ---------------------------------------------------------------------
CREATE VIEW v_character_summary AS
SELECT
    c.id                    AS character_id,
    c.dictionary_id,
    c.char_key,
    c.char_key_s,
    mc.unicode_codepoint,      -- 从底层字位取：条目层不再存
    c.homoform_order,
    c.character_type,
    -- 中古音签名：跨辞典匹配的第二条路径（§6.3.7 ①、§7.4 ③）。
    -- 三项齐全才算签名；只有正文的不参与——「七岡切」与「音媚」不是同一个坐标系。
    COALESCE(NULLIF(concat_ws('/', mc.mc_initial_id::text, mc.mc_final_id::text, mc.mc_tone_id::text), ''), '') AS mc_sig,
    mc.rhyme_scheme,
    (
        SELECT p.roman_complete
        FROM dict_variant_reading vr
        JOIN dict_pron p ON p.variant_reading_id = vr.id
        WHERE vr.character_id = c.id
        ORDER BY vr.variant_reading_serial, p.region_id, p.pron_serial
        LIMIT 1
    ) AS first_pron,
    (
        SELECT m.meaning_main_t
        FROM dict_variant_reading vr
        JOIN dict_meaning m ON m.variant_reading_id = vr.id
        WHERE vr.character_id = c.id
        ORDER BY vr.variant_reading_serial, m.meaning_serial
        LIMIT 1
    ) AS first_meaning_t
FROM dict_character c
LEFT JOIN dict_base_character mc ON mc.id = c.base_character_id AND c.char_origin_type = '本字';

COMMENT ON VIEW v_character_summary IS '跨辞典对照取数口径示例。主匹配 char_key，char_key_s 供同字头聚合（简体查「发」能带出 發/髮 两条）；中古音签名（mc_sig + rhyme_scheme）供辅助匹配，空签名不参与。只并排，不合并、不做字段级对齐';


-- ---------------------------------------------------------------------
-- 校对视图：中古音不是引自《廣韵》的字
--   编纂顺序是「有《廣韵》就只写《廣韵》，没有才去看别的书」。
--   所以 source_book 不是廣韵这件事本身，就等于「《廣韵》未收此字」。
--   按 mc_status 分组看，能直接分出三种情况：
--     not_found → 查过若干书都没有，编辑者写了「无」
--     unknown   → 已建档，但还没人查（缺口，不是结论）
--     attested  → 在《集韵》等后出韵书里找到了依据
--   前两种要分开统计：混在一起，就分不清「查不到」和「没查」。
-- ---------------------------------------------------------------------
CREATE VIEW v_char_mc_non_guangyun AS
SELECT
    c.dictionary_id,
    c.id                    AS character_id,
    c.char_key,
    c.char_origin_type,
    b.mc_status,
    rb.name_t               AS source_book,
    rb.code                 AS source_book_code,
    b.searched_scope,
    b.rhyme_scheme,
    b.mc_text
FROM dict_base_character b
JOIN dict_character c ON c.base_character_id = b.id AND c.char_origin_type = '本字'
LEFT JOIN dict_rhyme_book rb ON rb.id = b.rhyme_book_id
WHERE rb.code IS DISTINCT FROM '广韵';

COMMENT ON VIEW v_char_mc_non_guangyun IS '《廣韵》未收、改引他书的字。韵书为空（待考）也在此列出，因为它同样没有廣韵依据。判定用 source_book_code 比 code 而不是比书名文本：写「广韵」「《廣韵》」都不会漏';


-- ---------------------------------------------------------------------
-- 校对视图：没有释义的条目（单字可空、多字必填，§7.5.2 / Q18）
--
--   单字释义允许留空：多数字与普通话同义，写一条「同普通话」不加信息，
--   却要占掉编纂时间；而编纂的先后必然是先把有特点的字写完（本字考、
--   训读、其他写法、义项与普通话有别的），普通字先立条目、录音、记中古音，
--   释义慢慢补。若在这里硬拦，等于逼人给三万个「和普通话一样」各写一
--   遍废话，进度卡在第一屏。
--
--   多字相反：词形往往看不出义（「赫裏」「弗要」），读音能听、意义
--   不能猜，词条本身就是释义单位。所以多字缺释义必须挡住提交。
--
--   为什么用视图而不是触发器：
--     草稿与批量导入需要「先立骨架、后补内容」，库里硬拦会把半成品
--     这个正常状态判成非法，逼得人绕过约束（关约束导入），反而更糟。
--     校验交给提交前的应用层与审核台，本视图给出唯一口径——
--     两处各写一遍判断，迟早不一致。
-- ---------------------------------------------------------------------
CREATE VIEW v_entry_missing_meaning AS
SELECT
    c.id                    AS character_id,
    c.dictionary_id,
    c.char_key,
    c.char_key_s,
    c.character_type,
    c.section_name,
    c.homoform_order,
    c.status,
    (c.character_type = '多字') AS blocks_submit
FROM dict_character c
WHERE NOT EXISTS (
        SELECT 1
        FROM dict_variant_reading vr
        JOIN dict_meaning m ON m.variant_reading_id = vr.id
        WHERE vr.character_id = c.id
      );
COMMENT ON VIEW v_entry_missing_meaning IS '没有释义的条目。blocks_submit=true 只出现在多字条目上（多字必填释义）；单字为 false，页面显示「释义待补」但不拦提交。用视图不用触发器：草稿与导入需要先立骨架（§7.5.2、Q18）';


-- ---------------------------------------------------------------------
-- 编辑侧视图：条目在哪些方言点上还没有读音（§6.2.16 / Q23）
--
--   公开页与这里刚好相反：条目页只渲染**有读音**的点，没有读音的点
--   不占行、不上图、不写「暂无」（§6.3.3b）。但编辑必须能看到缺口，
--   否则录了一个点就以为完工——所以「缺」这件事只能在这个视图里看见，
--   不出现在读者面前。
--
--   只在 level 1 的点上算（读音只能挂这一级，§4.3.1）。
--   用法限定条目：WHERE character_id = ?；不限定就是全表笛卡尔积，
--   条目数 × 点数，只适合统计覆盖率，不要拿它做列表分页。
-- ---------------------------------------------------------------------
CREATE VIEW v_entry_region_gap AS
SELECT
    c.id             AS character_id,
    c.dictionary_id,
    c.char_key,
    c.char_key_s,
    c.character_type,
    r.id             AS region_id,
    r.region_name_t,
    r.region_name_s
FROM dict_character c
JOIN dict_region r
  ON r.dictionary_id = c.dictionary_id
 AND r.region_kind = '方言点'
WHERE NOT EXISTS (
        SELECT 1
        FROM dict_variant_reading vr
        JOIN dict_pron p ON p.variant_reading_id = vr.id
        WHERE vr.character_id = c.id
          AND p.region_id = r.id
      );
COMMENT ON VIEW v_entry_region_gap IS '条目 × 方言点的**缺口**：该点在辞典里存在，但这个词在这个点还没有读音。只给录入侧用（「已录 M / 共 N」与待办清单），公开页反过来只渲染有读音的点（§6.3.3b）。缺口不是错误，不拦提交。注意它是笛卡尔积，查询务必带 character_id';


-- ---------------------------------------------------------------------
-- 校对视图：可能该合并的同形条目（单字按字形／中古音／简化字分，§7.5.1 / Q17）
--
--   单字分条四种情况：① 字形（繁体正字）不同；② 字形相同而中古音不同；
--   ③ 字形相同、中古音相同而简化字或异体字不同——这三条按顺序比；
--   ④ 借用字额外单立（性质判定，不在比较之列）。①②③ 都不成立才是
--   同一个字（多义并列多条释义、文白成层记异读、层内自由变读记又音）。
--   本视图查的是第②条的反面：同一个 char_key（同字形）下两条例目而中古音
--   完全一样——要么该并成一条多义字，要么其中一条中古音填错了，要么它们其实
--   属于第③条（同形同音、简化字不同），需要人工补上区分依据。
--   中古音在这里只是「同音」的信号，不证明同字：「發／髮」同为方伐切却走①
--   （字形不同），「夥」一个正字一个音照样是两条（走③，简化方案不同）。
--   视图只列出来，不自动改——合并会动释义与读音的归属，是人的判断，不是程序的判断。
--
--   签名怎么算：优先「声母/韵/调」，退一步用正文（mc_text）。
--   中古音字段很少填全，这个顺序保证「只写了切语」「只写了正文」的
--   条目也能参与比对；宁可漏报（两边写法不同、实际同音），不误报。
--
--   两个排除：
--     · 借用字不参与（char_origin_type=''借用字''）：它记的是所借之字的
--       音，与本字来源不同，本来就不该合并——两边任一为借用字就跳过。
--     · mc_status=''查证确无'' 不参与：那是「查过，韵书里都没有」的结论，
--       两条都写着「无」并不说明它们同音，只是都没查到。
--   两边中古音都空时单列 reason='both_missing'：它们不是「同音」，而是
--   「无法区分」，同样需要人看一眼（多半是待补，不是待合并）。
-- ---------------------------------------------------------------------
CREATE VIEW v_homoform_suspect AS
WITH single_mc AS (
    SELECT
        c.id,
        c.dictionary_id,
        c.char_key,
        c.homoform_order,
        c.char_origin_type,
        c.status,
        COALESCE(mc.mc_status, '尚未查证') AS mc_status,
        COALESCE(
            NULLIF(concat_ws('/',
                mc.mc_initial_id::text,
                mc.mc_final_id::text,
                mc.mc_tone_id::text), ''),
            NULLIF(mc.mc_text, '')
        ) AS mc_sig
    FROM dict_character c
    LEFT JOIN dict_base_character mc ON mc.id = c.base_character_id AND c.char_origin_type = '本字'
    WHERE c.character_type = '单字'
)
SELECT
    a.dictionary_id,
    a.char_key,
    a.id                AS character_id_1,
    a.homoform_order    AS homoform_order_1,
    a.mc_status         AS mc_status_1,
    a.mc_sig            AS mc_sig_1,
    b.id                AS character_id_2,
    b.homoform_order    AS homoform_order_2,
    b.mc_status         AS mc_status_2,
    b.mc_sig            AS mc_sig_2,
    CASE WHEN COALESCE(a.mc_sig, '') = '' THEN 'both_missing' ELSE 'same_mc' END AS reason
FROM single_mc a
JOIN single_mc b
  ON b.dictionary_id = a.dictionary_id
 AND b.char_key      = a.char_key
 AND b.id            > a.id
 AND a.char_origin_type <> '借用字'
 AND b.char_origin_type <> '借用字'
 AND a.mc_status        <> '查证确无'
 AND b.mc_status        <> '查证确无'
 AND COALESCE(a.mc_sig, '') = COALESCE(b.mc_sig, '');
COMMENT ON VIEW v_homoform_suspect IS '可能该合并（或该改中古音）的单字同形条目：同一个 char_key 下两条例目的中古音签名相同。reason=same_mc 为「同音却分了两条」，both_missing 为「两条都没填，无法区分」。只列不改——合并与否是编纂判断（§7.5.1、Q17）';


-- ---------------------------------------------------------------------
-- 发音人贡献（§3.4 / 6.7.8）
--   统计按 speaker_id 汇总，**不按上传人**：编辑代传的音频，功劳记在发音人头上。
--   这也说明为什么示范音频要单独存表：音频记的是「谁的声音」，
--   修订与审计记的是「谁动的手」，两者不是一个人。
-- ---------------------------------------------------------------------
CREATE VIEW v_speaker_contribution AS
SELECT
    s.id                          AS speaker_id,
    s.dictionary_id,
    s.code,
    s.name_t,
    s.user_id,
    s.claim_status,
    COALESCE(a.audio_count, 0)    AS audio_count,       -- 提供的读音音频条数
    COALESCE(c.corpus_count, 0)   AS corpus_count,      -- 提供的语料条数
    COALESCE(c.corpus_seconds, 0) AS corpus_seconds,    -- 语料时长合计
    COALESCE(p.pron_used_count, 0) AS pron_used_count   -- 已挂进读音（即实际上线使用）的条数
FROM dict_speaker s
LEFT JOIN (
    SELECT speaker_id, COUNT(*) AS audio_count
    FROM dict_reference_audio
    GROUP BY speaker_id
) a ON a.speaker_id = s.id
LEFT JOIN (
    SELECT speaker_id,
           COUNT(*)                 AS corpus_count,
           COALESCE(SUM(duration_seconds), 0) AS corpus_seconds
    FROM dict_corpus
    WHERE speaker_id IS NOT NULL
    GROUP BY speaker_id
) c ON c.speaker_id = s.id
LEFT JOIN (
    -- 一条读音可挂多条音频，一条音频也可被多行读音共用，所以数的是
    -- **读音行**（DISTINCT）：同一个人给同一行录了两版，贡献仍是 1 条读音
    SELECT ra.speaker_id, COUNT(DISTINCT pa.pron_id) AS pron_used_count
    FROM dict_pron_audio pa
    JOIN dict_reference_audio ra ON ra.id = pa.audio_id
    GROUP BY ra.speaker_id
) p ON p.speaker_id = s.id;

COMMENT ON VIEW v_speaker_contribution IS '发音人贡献：读音条数、语料条数与时長、已上线读音数。按 speaker_id 汇总，不按上传人（6.7.8）';


-- ---------------------------------------------------------------------
-- 来源集中度（§3.4）
--   一部辞典最容易被忽视的风险不是缺数据，是**声音全来自一个人**。
--   一个人做一部辞典时必然如此（诸暨那种情况），所以不做告警、不做阻断，
--   只让它可见：某点 N 条音频里有几条出自同一人，占多少。
--   用途是自查，不是考核。
-- ---------------------------------------------------------------------
CREATE VIEW v_region_speaker_concentration AS
WITH per AS (
    SELECT dictionary_id, region_id, speaker_id, COUNT(*) AS n
    FROM dict_reference_audio
    GROUP BY dictionary_id, region_id, speaker_id
)
SELECT
    per.dictionary_id,
    per.region_id,
    per.speaker_id,
    s.code                                         AS speaker_code,
    s.name_t                                       AS speaker_name,
    per.n                                          AS audio_from_this_speaker,
    SUM(per.n) OVER (PARTITION BY per.dictionary_id, per.region_id) AS audio_total,
    ROUND(100.0 * per.n / SUM(per.n) OVER (PARTITION BY per.dictionary_id, per.region_id), 1) AS pct
FROM per
JOIN dict_speaker s ON s.id = per.speaker_id;

COMMENT ON VIEW v_region_speaker_concentration IS '每个方言点的音频来源集中度：某点多少条音频出自同一发音人、占比多少。自查用，不告警、不阻断（§3.4）';


-- ---------------------------------------------------------------------
-- 语料点与发音人归属点不一致的条目（§3.3）
--   语料不强制「人 × 点」一致：采集现场本来就常有口音混杂的人（如本地人
--   的外地配偶、只会说几句的发音合作人），如实记下比拒收有用得多。
--   但这类条目不该无声地混在语料里——研究时要能一眼看出「这段不是本点
--   母语者说的」。所以只列出、只标注，不拦、不报错。
--   示范音频不同：那里必须一致，由 check_reference_audio_speaker 拦。
-- ---------------------------------------------------------------------
CREATE VIEW v_corpus_speaker_region_mismatch AS
SELECT
    c.id                                           AS corpus_id,
    c.dictionary_id,
    c.region_id                                    AS corpus_region_id,
    cr.region_name_t                               AS corpus_region_name,
    c.speaker_id,
    s.code                                         AS speaker_code,
    s.name_t                                       AS speaker_name,
    s.home_region_id                               AS speaker_home_region_id,
    sr.region_name_t                               AS speaker_home_region_name,
    c.recorded_at
FROM dict_corpus c
JOIN dict_speaker s ON s.id = c.speaker_id
LEFT JOIN dict_region cr ON cr.id = c.region_id
LEFT JOIN dict_region sr ON sr.id = s.home_region_id
WHERE s.home_region_id IS DISTINCT FROM c.region_id;

COMMENT ON VIEW v_corpus_speaker_region_mismatch IS '语料点 ≠ 发音人归属点的条目。语料不拦（采集现场本就常有口音混杂者），只摊开标注；示范音频不受此宽免，那里必须一致（§3.3）';


-- ---------------------------------------------------------------------
-- 校对视图：读音行声明的来源类型，与它实际挂着的凭据对不上
--
--   读音行有 source_type（凭据类型）与两条凭据通道：
--     文献 → dict_citation(target_type=''读音'')
--     语料 → dict_pron_corpus
--   类型与凭据是分开存的，所以要防「说了来源、却没有那个来源」：
--
--     document   却没有一条引用   → 多半是引用填在条目上、没落到读音；
--                                   读者在读音旁看不到出处
--     fieldwork  却没有一条语料   → 「田野采集」四个字，查不到是哪一次
--     original   却没有 created_by → 首发记录要能追到人（§6.4.7）
--     unknown    且两条都没有     → 待考，合法但值得清理
--
--   **全部只提示、不拦提交**（§6.4 的口径）：编纂顺序常是先录读音、
--   后补出处，硬拦会逼人先造一条引用。这个视图给的是「还差什么」，
--   不是「你做错了」。
-- ---------------------------------------------------------------------
CREATE VIEW v_pron_source_gap AS
WITH base AS (
    SELECT
        p.id                AS pron_id,
        p.dictionary_id,
        p.variant_reading_id,
        p.region_id,
        p.pron_serial,
        p.roman_complete,
        p.source_type,
        p.created_by,
        vr.character_id,
        c.char_key,
        c.char_key_s,
        r.region_name_t,
        r.region_name_s,
        (SELECT count(*) FROM dict_citation ci
          WHERE ci.target_type = '读音' AND ci.target_id = p.id) AS n_citation,
        (SELECT count(*) FROM dict_pron_corpus pc
          WHERE pc.pron_id = p.id) AS n_corpus
    FROM dict_pron p
    JOIN dict_variant_reading vr ON vr.id = p.variant_reading_id
    JOIN dict_character       c  ON c.id  = vr.character_id
    JOIN dict_region         r  ON r.id  = p.region_id
)
SELECT
    b.*,
    CASE
        WHEN b.source_type = '文献'  AND b.n_citation = 0 THEN 'mismatch_document'
        WHEN b.source_type = '田野' AND b.n_corpus   = 0 THEN 'mismatch_fieldwork'
        WHEN b.source_type = '本站首发'  AND b.created_by IS NULL THEN 'mismatch_original'
        WHEN b.source_type = '待考'   AND b.n_citation = 0 AND b.n_corpus = 0 THEN 'no_evidence'
    END AS issue
FROM base b
WHERE CASE
        WHEN b.source_type = '文献'  AND b.n_citation = 0 THEN true
        WHEN b.source_type = '田野' AND b.n_corpus   = 0 THEN true
        WHEN b.source_type = '本站首发'  AND b.created_by IS NULL THEN true
        WHEN b.source_type = '待考'   AND b.n_citation = 0 AND b.n_corpus = 0 THEN true
        ELSE false
      END;

COMMENT ON VIEW v_pron_source_gap IS '读音行「说了来源、却没有那个来源」的清单（§7.5.5）：文献无引用 / 田野无语料 / 本站首发无首发记录 / 待考且两条凭据皆空。只提示不拦提交。修法通常是回读音行补一条引用或一条语料，而不是把 source_type 改成 待考';


-- =====================================================================
-- 统计：9 张原有表（已按 1.0 结构重建，与 db/schema.sql 一致）
--      + 45 张新增表 = 54 张表
--      + 13 个视图（音系合并与校对 4 个、条目摘要 1 个、中古音校对 1 个、
--        发音人 3 个、语料点校对 1 个、释义必填性 1 个、同形嫌疑 1 个、
--        **读音缺口 1 个**、**读音凭据缺口 1 个**）
--      + 10 个函数、11 个触发器（另有 updated_at 由 DO 块批量挂）
-- v1.28 起不再有 dict_syllable_rule（拼写规则表）：拼法写在
-- dict_phonology.roman 上，按序拼接。
-- 0.1 阶段的原则：界面可以粗糙，表结构必须按 1.0 设计。
-- 表结构返工的代价远高于界面返工。
-- =====================================================================

COMMIT;






