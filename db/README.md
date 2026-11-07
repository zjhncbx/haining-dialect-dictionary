# db/ — 数据层

## 唯一权威：`schema.sql`

`db/schema.sql` 是表结构的**唯一权威**。文档里写「应该有个约束」，这里才有真正拦住它的东西；两者不一致时，以本文件为准，并回头改文档。

现状：**277 条语句 / 48 表 / 11 视图 / 40 触发器 / 10 函数**，在 PostgreSQL 16.2（Windows x64，`initdb --locale=C`）上一次执行通过。

文件顶部有【实测】段，记录最近一次实跑的环境、数量与踩到的坑。**改完脚本要重跑，并把结果更新到那里**——数字对不上时，下一个人不知道该信文档还是信脚本。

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

## seed 的规矩

| 文件 | 内容 | 状态 |
| --- | --- | --- |
| `10-dictionary.sql` | 租户、品牌、辞典主体（`slug='haining'`） | ✅ 可用 |
| `20-region.sql` | 地域树：县级 + 方言点 | ⬜ 只有模板，方言点待编纂者确认 |
| `30-phonology.sql` | 音系基准集 + 各方言点差异 | ⬜ 只有模板，音值待录入 |

三条要求：

1. **幂等**。每个 INSERT 都带 `WHERE NOT EXISTS`，重复执行不出重复行。seed 是要被反复重跑的。
2. **不硬编码自增 id**。用 `slug` 或名称定位，`SELECT ... FROM dict_dictionary WHERE slug='haining'`。写死 `dictionary_id = 1` 的脚本换台机器就废。
3. **顺序不能乱**。差异行（音系）要挂在基准项上，方言点（地域）要挂在县级下——依赖错了，库会拒，但报错不会告诉你去改哪个文件。

## 改表结构

**0.1 阶段：直接改 `schema.sql`，不要写 migration。** 现在没有生产数据，migration 是给「已经有人用」的系统准备的；此时写 migration 只会多一层没人读的中间层。

三条纪律：

- 改完必须重跑一次建库（`down -v` 或 `createdb` 重来），确认一次过
- 改了字段语义，同步改 `COMMENT ON`，它是数据字典的源头
- 改了表数量/视图数量/触发器数量，同步改文件顶部【实测】段与 `docs/1.0需求说明书.md` §11 第一条验收

**1.0 之后**（有真实数据、有外部使用者）再切 migration：每次改动一个编号文件，只前进不回滚，回滚靠备份。

## 测试

冒烟测试脚本目前**不在仓库里**——它含测试数据（具体条目、发音人、音频路径），混在建库脚本旁边会被人误当示例导入。0.2 阶段会把它脱敏成 `db/test/smoke.sql` 放进来，跑法写在这里。

在那之前，改了 schema 的最小自查：

```sql
-- 表数应为 48
SELECT count(*) FROM information_schema.tables
 WHERE table_schema='public' AND table_type='BASE TABLE';
-- 视图数应为 11
SELECT count(*) FROM information_schema.views WHERE table_schema='public';
-- 触发器数应为 40
SELECT count(*) FROM pg_trigger WHERE NOT tgisinternal;
```

## 几个容易踩的点

- **字符集与排序规则**：`initdb --locale=C` 是实测环境。换 locale 会影响 `dict_char_key()` 的正则行为（历史上 `[:punct:]` 在 C locale 下不认全角标点，踩过）。
- **`pg_trgm`**：脚本里有 `CREATE EXTENSION IF NOT EXISTS pg_trgm`，需要超级用户权限。托管数据库若不给，先把这几条索引注释掉，其余照建。
- **整份脚本是一个事务**：`COMMIT` 在文件末尾。中间 `\echo` 之类的 psql 元命令不要加，会破坏事务边界。
