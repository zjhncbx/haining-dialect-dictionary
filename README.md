# 潮人语 · 方言辞典协作平台

给一部方言辞典做的底座：把方言志、田野录音、志愿者的校对，变成能查、能引、能带走的数据。

现在做的是**海宁吴语**。代码里不写死「海宁」这两个字——接第二部辞典时希望只是配置，不是改代码。

---

## 现在到哪一步了

| | 状态 |
| --- | --- |
| 数据库结构 | ✅ 定稿。54 张表、13 个视图、43 个触发器，一条命令建起来 |
| 真实数据 | ✅ 4 个方言点的声韵调已进库（硖石、盐官、长安、袁花），公开在 [`db/demo/`](db/demo/) |
| 录入用的 Excel 填报表 | ✅ 能用，能自动导入 |
| 条目页版式 | ✅ 设计稿已定（[在线看](#先看长什么样)） |
| 网页、接口、登录 | ❌ **一行都没写** |

所以现在最缺的就是**写页面的人**。数据这块不急着往下填，够开发用了。

## 先看长什么样

条目页长这样——**在线看**：<https://dialect-dict-entry.app.workbuddy.host/?sharecode=F64I3QT33W>

也可以直接打开仓库里的 [`docs/design/entry-page.html`](docs/design/entry-page.html)，单文件、无外部依赖，浏览器双击就能看。

**这是版式稿，不是已经写好的前端。**页面上的数据是编的（一个字「艙」的三种读法），能点的只有繁简切换、异读 Tab、三块折叠、表格与地图联动。它回答的是「哪块信息放哪、占多大、什么时候收起」。

右下角有个「显示字段映射」开关，打开后每一块都会标出它对应哪张表哪一列——版式不是凭感觉排的，排不下的字段就是可以砍或后置的。写前端时照着做，不要重新设计。


## 想参与，从这里开始

- **第一步**：读 [`docs/项目速览.md`](docs/项目速览.md)——十分钟，人话讲清这个项目是什么、做到哪了、需要谁。
- **会写代码** → 看 [`docs/贡献任务清单.md`](docs/贡献任务清单.md)。按依赖排好了，标了难度和「怎么算做完」。不需要懂方言。
- **懂一点方言学** → 帮着核对音系表和字表。要做什么在 issue 里问。
- **本地人、会说海宁话** → 录音、审读音。这类活最缺人，也最没法替代。

---

## 跑起来

需要 Docker。第一次跑如果卡住，开 issue 贴报错。

```bash
git clone https://github.com/zjhncbx/haining-dialect-dictionary dialect-dict
cd dialect-dict
cp .env.example .env
docker compose up -d
```

等十来秒，然后数表：

```bash
docker compose exec db psql -U dict -d dict -Atc \
  "select count(*) from information_schema.tables
    where table_schema='public' and table_type='BASE TABLE'"
# 54
```

看到 54 就对了。想看表里有什么：

```bash
docker compose exec db psql -U dict -d dict -c "\dt" | head
docker compose exec db psql -U dict -d dict -c "select * from dict_region"
```

想把填报表里的真实数据导进去：

```bash
pip install openpyxl psycopg2-binary
python db/import.py db/demo/海宁吴语-基础数据-20261109.xlsx            # 只检查，不写库
python db/import.py db/demo/海宁吴语-基础数据-20261109.xlsx --apply    # 真写
```

改过 `schema.sql` 想重建：`docker compose down -v && docker compose up -d`。数据卷不清空，建表脚本不会再跑。

不用 Docker 的话，本机装 PostgreSQL 16（要 `pg_trgm` 扩展），`psql -d dict -f db/schema.sql` 一样。

---

## 仓库里有什么

| 路径 | 是什么 |
| --- | --- |
| `db/schema.sql` | 建库脚本。**表结构以它为准**，每条约束上方写了它挡的是什么错 |
| `db/import.py` | 填报表 → 数据库。默认只检查 |
| `db/demo/` | 4 个方言点的真实声韵调，导入器用这份数据就能跑通 |
| `db/seed/` | 只有「一部辞典必须有的那一行」，真实数据走 import |
| `docs/1.0需求说明书.md` | 做什么、不做什么、怎么算做完 |
| `docs/design/entry-page.html` | 条目页版式稿，单文件，浏览器直接打开 |
| `docs/贡献任务清单.md` | 能直接开工的活 |
| `docs/决策记录.md` | 为什么定成这样。**维护者备忘，读需求不用看** |
| `docs/templates/` | 给编纂者的 Excel 填报表 |
| `docker-compose.yml` | 本地开发用的数据库 |

---

## 协议

- 代码：[Apache-2.0](LICENSE)
- 数据和文档：[CC BY-NC-SA 4.0](DATA-LICENSE.md)——署名、非商业、相同方式共享

**这两条不一样，请看清**：代码拿去商用没人拦你，保留声明就行；**数据不行**。库里装的是别人的口音和田野记录，不能变成谁的私产。商业使用需另行授权。

提交内容前默认你接受这一点。
