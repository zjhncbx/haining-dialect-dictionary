# db/ — 数据层

## 唯一权威：`schema.sql`

`db/schema.sql` 是表结构的**唯一权威**。文档里写「应该有个约束」，这里才有真正拦住它的东西；两者不一致时，以本文件为准，并回头改文档。

现状：**54 表 / 13 视图 / 42 触发器**，在 PostgreSQL 16.2（Windows x64，`initdb --locale=C`）上一次执行通过（2026-12-15 v1.62 于干净库复验：54 表 / 13 视图 / 42 触发器；数据层测试 18 通过 / 0 失败）。

文件顶部有【实测】段，记录最近一次实跑的环境、数量与踩到的坑。**改完脚本要重跑，并把结果更新到那里**——数字对不上时，下一个人不知道该信文档还是信脚本。

## 改完怎么验

```bash
python db/test/run_all.py
```

两层：**对象层**把库的实际结构（表／列／视图／触发器／约束／索引／函数）与 `db/test/baseline.json` 比对，**约束层**逐条构造违规数据、断言数据库真的拦得住。改过 `schema.sql` 之后要 `--update-baseline` 一起提交。详见 [`test/README.md`](test/README.md)。

## 怎么执行

### 用 Docker（推荐）

```bash
docker compose up -d
```

`deploy/init/00-run.sh` 会在数据卷为空时，按 `schema.sql` → `seed/*.sql` 的顺序执行。

改了脚本要重来：

```bash
docker compose down -v && docker compose up -d
```

### 手工

```bash
createdb dict
psql -v ON_ERROR_STOP=1 -d dict -f db/schema.sql
psql -v ON_ERROR_STOP=1 -d dict -f db/seed/10-dictionary.sql
psql -v ON_ERROR_STOP=1 -d dict -f db/seed/20-region.sql
psql -v ON_ERROR_STOP=1 -d dict -f db/seed/30-phonology.sql
```

`-v ON_ERROR_STOP=1` 不能省。整个脚本是一个事务，中途失败会整体回滚——不会留半截表，但也不会告诉你后面还有多少错，所以**报错停在第一条，改完从头再来**。

## 填报表 → 库：`import.py`

地域、音系、中古音三块的**真实数据只有一个入口**：编纂者填的 Excel 模板，
用 `db/import.py` 灌进去。seed 文件只留「一部辞典必须有的那一行」和模板注释。

```bash
python db/import.py db/demo/海宁吴语-基础数据-20261109.xlsx
#   ↑ 默认只体检，什么都不写。逐表报能进多少、哪些行会被拦、为什么

python db/import.py <同一文件> --apply            # 真写库
python db/import.py <同一文件> --apply --replace  # 先清掉该辞典的地域与音系，再重导
```

连接串取 `DICT_DSN`，缺省 `host=127.0.0.1 port=5432 user=dict password=dict_dev_only dbname=dict`。

三条设计取舍，改脚本前先读：

| 取舍 | 理由 |
| --- | --- |
| **先本地校验，再写库** | 触发器的报错是写给开发者的（「不能把 initial(x) 标为缺席：基准集里没有这一项」），编纂者读不懂也不知道改哪一行。所有能预判的错在这里先拦，报到「哪张表第几行、为什么」 |
| **按 code 挂关系，不按名字** | 只有地域树的「上级」按名字——那是表里唯一能互指的东西。音系项、组摄、韵书一律 code，名字只是给人看的 |
| **挂辞典的表只空库导** | `dict_region` / `dict_phonology` 是自增 id、没有天然主键，重复导会叠出两套：页面看着正常，某个点底下却有两套音系。已有数据时脚本会拒绝，除非 `--replace` |

中古音三张表（`dict_mc_group` / `dict_mc_phonology` / `dict_rhyme_book`）不挂辞典，
全平台一套坐标，重复导入就是 upsert，随便重跑。

## seed 的规矩

| 文件 | 内容 | 状态 |
| --- | --- | --- |
| `10-dictionary.sql` | 租户、品牌、辞典主体（`slug='haining'`） | ✅ 可用 |
| `20-region.sql` | 地域树 | ⬜ 只有模板：地域以填报表 01 为唯一入口，由 `import.py` 灌库 |
| `30-phonology.sql` | 音系基准集 + 方言点差异 | ⬜ 同上：以填报表 02–05 为入口 |
| `40-mc-phonology.sql` | 中古音韵书 + 四声 | ✅ 可用（声母、206 韵由填报表 06–10 导） |

三条要求：

1. **幂等**。每个 INSERT 都带 `WHERE NOT EXISTS`，重复执行不出重复行。seed 是要被反复重跑的。
2. **不硬编码自增 id**。用 `slug` 或名称定位，`SELECT ... FROM dict_dictionary WHERE slug='haining'`。写死 `dictionary_id = 1` 的脚本换台机器就废。
3. **顺序不能乱**。差异行（音系）要挂在基准项上，方言点（地域）要挂在县级下——依赖错了，库会拒，但报错不会告诉你去改哪个文件。

## 改表结构

**0.1 阶段：直接改 `schema.sql`，不要写 migration。** 现在没有生产数据，migration 是给「已经有人用」的系统准备的；此时写 migration 只会多一层没人读的中间层。

三条纪律：

- 改完必须重跑一次建库（`down -v` 或 `createdb` 重来），确认一次过
- 改了字段语义，同步改 `COMMENT ON`，它是数据字典的源头
- 改了表数量/视图数量/触发器数量，同步改文件顶部【实测】段与 `docs/1.0需求说明书.md` §10 第一条验收

**1.0 之后**（有真实数据、有外部使用者）再切 migration：每次改动一个编号文件，只前进不回滚，回滚靠备份。

## 测试

数据层测试在 `db/test/`：

```bash
docker compose up -d
python db/test/run_all.py                 # 14 条：对象层 2 + 约束层 12
python db/test/run_all.py --only constraints -k 地名
```

**对象层**把库抓成结构快照，与 `db/test/baseline.json` 比对（表 / 列 / 视图 / 触发器 / 约束 / 索引 / 函数）。改了 schema 要 `--update-baseline` 重新生成，否则会红——这是故意的，逼你看一眼结构真的按预期变了。

**约束层**逐条构造违规数据，断言数据库**真的报错**；另有两条正向用例，防约束把正常数据一起挡掉。夹具在 `db/test/fixture.sql`，事务内灌、跑完回滚，不落库。

验证它真会红：

```sql
alter table dict_region disable trigger trg_region_depth;
```

depth 用例立刻失败，恢复后转绿。绿勾不证明什么，红叉才证明。

详见 `db/test/README.md`。

## 条目填报表 → 库：`import_entries.py`

基础数据（方言点、音系）整批重导，条目逐条累积，所以用两份表，不要混：

```
docs/templates/潮人语辞典-条目填报表.xlsx     # 模板，第一张 sheet 是填写须知
```

另有一份**按库结构生成的试填表**，字段名、枚举值、中文注释全部来自 `db/schema.sql`。它是**结构评审用的试填表**（边填边挑 schema 的毛病，维护者自用），**不是编纂者的批量填报通道**——英文列名、要手工维护各表行号与参考 id 的填法不可能拿来批量录入。批量填报只走上面那份 21–25 五表模板与 `import_entries.py`：

```
tools/make_template_from_schema.py                        # 生成器，schema 改了重跑，不要手改 xlsx
docs/templates/潮人语辞典-条目填报表-按库结构.xlsx          # 产物
```

- 七张底层表各一个 sheet（底座字位 / 条目 / 异读 / 读音 / 音节 / 释义 / 例句），每张三行表头：真实字段名、schema 里的 `COMMENT` 原文、约束提示（必填 / 枚举 / 外键 / 默认值）
- `00-字段说明` 是竖排全量清单，七张表 133 个字段（另附参考表字段）一条不落——横向表里的注释格子窄，长句在那里读
- `01-参考-韵书` 列 `dict_rhyme_book` 的 20 本韵书与 id，填 `rhyme_book_id` 时来这儿查；韵书属基础数据，在这份表里不加行，要加改 `db/seed/40-mc-phonology.sql`
- `02-参考-中古音系`（`dict_mc_phonology` 251 项：41 声母 / 206 韵母 / 4 调类）、`04-参考-地域`（`dict_region`）同理，都是为了把 `mc_initial_id`、`region_id` 这些外键换成看得懂的 id
- `03-参考-方言音系` **按方言点展开**（视图 `v_phonology_effective`，397 行）：一行＝某点实际生效的一项，`phonology_id` 就是音节表要填的 id。`dict_phonology` 原始表是「基准集 + 各点差异行」，基准集只是各点的并集、不对应任何单点，**不能当某点的音系直接给编纂者看**
- `05-参考-缺项`（视图 `v_phonology_absent`，13 行）：某点没有、基准集里却有的音。在 03 查不到时先看这里——是这点确实没有，不是漏录
- 参考页只读、不参与导入；基础数据的口径在 `00-字段说明` 里也有完整注释出处
- `--example` 会连库把验证条目「喂」的真实链路填成示例行（库没开就自动跳过），正式填报整行删掉
- 七张表的 `COMMENT ON COLUMN` 已补齐，`schema.sql` 与运行库一致；缺注释时生成器会留空格，不会自己编

试填表用另一个导入器（七张表一次导完，字段名直接对表列；仅作结构评审/自用，不是编纂者批量导入通道）：

```bash
python db/import_entries_schema.py 按库结构填报表.xlsx           # 体检：枚举 / 外键 / 表内引用 / 唯一键重复
python db/import_entries_schema.py 按库结构填报表.xlsx --apply   # 真写，单事务，有阻断问题不写、写失败全回滚
```

- sheet 名就是表名；第 1–3 行是表头（字段 / 注释 / 约束提示），第 4 行起是数据
- 各表自己的 `id` 只是表内行号（别的 sheet 用它来指行），**不进库**；库内主键由序列重新发
- `rhyme_book_id` / `mc_*_id` / `region_id` / 音节的 `initial_id` 等参考列必须是**当前库**的 id（按填报表 01–05 参考页填）
- 幂等靠自然键 upsert：字位 身份五元组、条目 `(dictionary_id, char_key, homoform_order)`、异读 `(条目, 序号)`、读音 `(异读, 点, 序号)`、音节 `(读音, seq)`、释义 `(异读, 序号)`、例句 `(释义, 序号)`；重复导入只更新
- 生成列 `roman_no_tone`、触发器算的 `unicode_codepoint`、`created_at/updated_at/created_by` 不写
- 条目字头就是 `char_key` / `char_key_s`（v1.62 起不再有 `standard_character_*` 列）：`char_key = dict_char_key(t2hn(字头))`，NFKC 折平 → 半角标点归全角（`，；：？！（）～`）→ 去空白 → 小写；`char_key_s` 再由 `hn2s` 转简后走同一函数。库里有 CHECK 要求两者已是归一形，填表的 `char_key` 必须填归一形（导入器体检会直接给出应填的值）

五张表（21/22/23 靠「字头（繁）+ 同形序号」对齐；24-文献 用「文献号」；25-引用 指向前面几张表）：

| 表 | 落到哪 |
| --- | --- |
| 21-条目 | `dict_base_character`（缺则补）+ `dict_character` |
| 22-读音 | `dict_variant_reading` + `dict_pron` + `dict_pron_syllable` |
| 23-释义 | `dict_meaning`（挂异读下；同字同异读序号的所有点各挂一份） |
| 24-文献 | `dict_document`（参考文献库：`code` 文献号唯一；书名等用工作语言简体，单列不分繁简） |
| 25-引用 | `dict_citation`（脚注：挂 条目 / 读音 / 释义 + 文献号 + 页码 + 引用方式 + 原文摘录） |

```bash
python db/import_entries.py 填报.xlsx           # 体检
python db/import_entries.py 填报.xlsx --apply   # 真写
```

**拼音与 IPA 由声韵调三码拼**，编纂者只填字母：`roman = 声母 + 韵母 + 调号`（零声母跳过第一段），IPA 末尾挂调值上标（`ue` + 调类 5 → `ue⁴⁴⁵`）。填了 IPA 列就以手填为准。

重导幂等：条目按 `(dictionary_id, char_key, homoform_order)`、异读按 `(字, 序号)`（辞典层面，不分方言点）、读音按 `(异读, 点, 序号)` 认，重复导入只更新不新建；修订只在条目第一次出现时写 `version_no=1`。

`source_type`（来源类型）不手填，由导入器按凭据推导：有文献引用＝`文献`；读音另有语料（`dict_pron_corpus`）＝`田野`；都没有＝`本站首发`。`dict_meaning.source_note` 落 23-释义 的「备注」列。

25-引用 以表为准：表里出现的对象（同 `target_type + target_id`），其 `dict_citation` 整组替换为表里的行，表内行序即 `sort_order`；表里没出现的对象不动。同一对象可挂多行（多部文献、不同页码），页面按行序标 `[1][2]`。

这一版只做**单字**：多字与熟语跳过异读层，又音、例句、语料证据（`dict_pron_corpus`）还没接。导入的 `created_by` 统一挂非登录账号 `_import`（v1.51 的历史数据口径）。

## 几个容易踩的点

- **字符集与排序规则**：`initdb --locale=C` 是实测环境。换 locale 会影响 `dict_char_key()` 的正则行为（历史上 `[:punct:]` 在 C locale 下不认全角标点，踩过）。
- **`pg_trgm`**：脚本里有 `CREATE EXTENSION IF NOT EXISTS pg_trgm`，需要超级用户权限。托管数据库若不给，先把这几条索引注释掉，其余照建。
- **整份脚本是一个事务**：`COMMIT` 在文件末尾。中间 `\echo` 之类的 psql 元命令不要加，会破坏事务边界。
