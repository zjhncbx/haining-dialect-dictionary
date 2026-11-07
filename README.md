# 潮人语 · 方言辞典协作平台

把方言著作、田野语料、志愿劳动，稳定地变成**可查询、可引用、可再利用**的数据。辞典是它面向公众的那一面。

**当前状态：0.1 — 只有数据层。** 建库脚本可在 PostgreSQL 16 上一次跑通（48 表 / 11 视图 / 40 触发器），**还没有界面、还没有接口**，也没有可以录入的种子数据。先公开表结构，是因为它返工的代价最高：界面可以粗糙，表结构不能将错就错。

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
# 48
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
| `db/schema.sql` | **建库脚本**，唯一权威的表结构。48 表 / 11 视图 / 40 触发器，含全部约束与注释 |
| `db/seed/` | 种子数据：地域树、音系、栏目。**当前为空**，见 `db/README.md` |
| `deploy/init/` | 容器首次启动时按顺序灌库的入口脚本 |
| `docs/1.0需求说明书.md` | **需求与验收标准**（v1.27）。判定「做没做完」看这里 |
| `docs/项目背景备忘录.md` | 为什么做（痛点 P1–P4、五组架构） |
| `docs/功能板块.md` | 原始功能清单（M1–M9） |
| `docs/reference/` | 旧版数据架构表、缺口评审、功能板块原始备份（只作追溯，不作依据） |
| `docker-compose.yml` | 本地开发用 PostgreSQL 16 |

读文档的顺序：`README` → `docs/1.0需求说明书.md` 的 §1–§5（定位、术语、权限、范围）→ 想动数据再看 §7。

---

## 怎么参与

三类活，第一类**不需要懂方言**：

1. **工程**：前端页面、后端接口、导入脚本、部署。看 issue 里带 `good first issue` 的
2. **数据整理**：把方言志里的字表、音系表录成结构化数据（要懂一点方言学，或愿意照着凡例核对）
3. **编纂**：录条目、审校、录音。需要本地人或方言学背景

流程、分支命名、提交信息格式、SQL 规范见 [CONTRIBUTING.md](CONTRIBUTING.md)。不确定能不能做，先开 issue 问，不要闷头写一周再来 PR。

**先说清一件事**：这个项目的数据协议是 CC BY-NC-SA 4.0（署名 + 非商业 + 相同方式共享），代码是 Apache-2.0。贡献的内容会按数据协议公开，商业使用需另行授权。不能接受这一点的话，请不要提交内容。

---

## 协议

- 代码：[Apache-2.0](LICENSE)
- 数据与文档：[CC BY-NC-SA 4.0](DATA-LICENSE.md)（商业用途另行授权）
- 平台托管收费与数据授权是两件事，见 `docs/1.0需求说明书.md` §7.5
