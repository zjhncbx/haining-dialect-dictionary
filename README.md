# 潮人语 · 方言辞典协作平台

把方言著作、田野语料、志愿劳动，稳定地变成**可查询、可引用、可再利用**的数据。辞典是它面向公众的那一面。

**当前状态：0.2 — 数据层定稿，界面与接口一行都还没有。**
建库脚本在 PostgreSQL 16 上一次跑通（54 表 / 13 视图 / 42 触发器 / 319 条语句），
填报表 → 库的导入器 `db/import.py` 已跑通真实数据（4 个方言点、28 声母、46 韵母、8 调类、27 行差异）。
**没有页面、没有 API、没有登录**——这正是现在最缺人手的地方。

先公开表结构，是因为它返工的代价最高：界面可以粗糙，表结构不能将错就错。

---

## 现在最缺什么

按「一个人能不能独立开工」排的，具体到能当 issue 标题：

| 缺 | 做什么 | 难度 |
| --- | --- | --- |
| **后端骨架** | 建工程、连库、跑通一条只读接口（`/api/regions` 返回地域树） | 中 |
| **条目读取页** | 一个字的条目页：字头、读音、释义、来源。先只读，不涉及编辑 | 中 |
| **条目录入表单** | 单字条目新建 → 提交生成修订。读音区要能按「本点存在的音」给候选 | 大 |
| **登录与权限** | 本地账号、编纂者 / 审核者两级。不接第三方登录 | 中 |
| **导入器接进流程** | 现在 `import.py` 要命令行跑，做成上传 xlsx → 体检报告 → 确认入库 | 中 |
| **CI** | push 后自动建库 + 跑约束测试。测试脚本还在维护者本机，需先入库 | 小 |
| **部署** | 一台机器、docker compose、备份脚本、HTTPS | 小 |

**这些都不需要懂方言学。** 表结构、字段含义、为什么这么设计，`db/schema.sql` 的注释和 `docs/1.0需求说明书.md` §7 里都写了。看不懂的地方就开 issue 问——文档写不清是文档的问题。

数据侧不急：4 个点的声韵调已经进库，够开发用了；再加点是编纂者的事，跟写代码可以并行。

---

## 5 分钟跑起来

需要 [Docker Desktop](https://www.docker.com/products/docker-desktop/)。

```bash
git clone <仓库地址> dialect-dict
cd dialect-dict
cp .env.example .env
docker compose up -d
```

首次启动会自动执行 `db/schema.sql` 与 `db/seed/*.sql`。验证：

```bash
docker compose exec db psql -U dict -d dict -c "\dt" | head -8
```

看到 `dict_character`、`dict_pron`、`dict_meaning` 就是好了。看表总数：

```bash
docker compose exec db psql -U dict -d dict -Atc \
  "select count(*) from information_schema.tables
    where table_schema='public' and table_type='BASE TABLE'"
# 54
```

想往里灌真实数据（地域树、音系、中古音），用填报表导入器，见 `db/README.md`：

```bash
pip install openpyxl psycopg2-binary
python db/import.py 填报表.xlsx            # 只体检，不写库
python db/import.py 填报表.xlsx --apply    # 真写库
```

停止与重置：

```bash
docker compose down        # 停，保留数据
docker compose down -v     # 停并删库，下次启动重新建
```

> 初始化脚本**只在数据卷为空时执行一次**。改了 `db/schema.sql` 想重来，必须 `down -v`。

> 国内拉取 `postgres:16` 慢的话，把 `docker-compose.yml` 里的 `image` 换成镜像站地址（例如 `docker.m.daocloud.io/library/postgres:16`），或在 Docker Desktop 里配置 registry mirror。**不要**为此改 `compose` 的其他部分。

### 不用 Docker

本机装 PostgreSQL 16（需 `pg_trgm` 扩展，脚本里已 `CREATE EXTENSION IF NOT EXISTS pg_trgm`）：

```bash
createdb dict
psql -v ON_ERROR_STOP=1 -d dict -f db/schema.sql
```

端口被占用时改 `.env` 里的 `POSTGRES_PORT`。

---

## 仓库里有什么

| 路径 | 内容 |
| --- | --- |
| `db/schema.sql` | **建库脚本**，唯一权威的表结构。54 表 / 13 视图 / 42 触发器，含全部约束与注释 |
| `db/import.py` | 填报表 → 库。默认只体检，`--apply` 才写 |
| `db/seed/` | 只放「一部辞典必须有的那一行」和模板注释；真实数据走 `import.py`，见 `db/README.md` |
| `docs/1.0需求说明书.md` | **需求与验收标准**（v1.40）。判定「做没做完」看这里 |
| `docs/贡献任务清单.md` | 能直接开工的活，按依赖排好。**第一次参与先看这个** |
| `docs/项目背景备忘录.md` | 为什么做（痛点 P1–P4、五组架构） |
| `docs/功能板块.md` | 原始功能清单（M1–M9） |
| `docs/templates/` | 给编纂者的填报表（Excel）与生成脚本 |
| `docs/reference/` | 旧版数据架构表、缺口评审（只作追溯，不作依据） |
| `docker-compose.yml` | 本地开发用 PostgreSQL 16 |

读文档的顺序：`README` → `docs/贡献任务清单.md` → `docs/1.0需求说明书.md` 的 §1–§5（定位、术语、权限、范围）→ 想动数据再看 §7。

---

## 怎么参与

三类活，第一类**不需要懂方言**：

1. **工程**：前端页面、后端接口、导入脚本、部署、CI。先看 [`docs/贡献任务清单.md`](docs/贡献任务清单.md)
2. **数据整理**：把方言志里的字表、音系表录成结构化数据（要懂一点方言学，或愿意照着凡例核对）
3. **编纂**：录条目、审校、录音。需要本地人或方言学背景

流程、分支命名、提交信息格式、SQL 规范见 [CONTRIBUTING.md](CONTRIBUTING.md)。不确定能不能做，先开 issue 问，**不要闷头写一周再来 PR**。

**先说清一件事**：这个项目的数据协议是 CC BY-NC-SA 4.0（署名 + 非商业 + 相同方式共享），代码是 Apache-2.0。贡献的内容会按数据协议公开，商业使用需另行授权。不能接受这一点的话，请不要提交内容。

---

## 协议

- 代码：[Apache-2.0](LICENSE)
- 数据与文档：[CC BY-NC-SA 4.0](DATA-LICENSE.md)（商业用途另行授权）
- 平台托管收费与数据授权是两件事，见 `docs/1.0需求说明书.md` §7.5
