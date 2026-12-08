# db/test/ — 数据层测试

```bash
docker compose up -d                 # 库要先按最新 schema 建好
python db/test/run_all.py            # 全跑，约 2 秒
python db/test/run_all.py --only constraints -k 读音
python db/test/run_all.py --update-baseline    # 改完 schema.sql 后重存结构基线
```

依赖：`pip install psycopg2-binary`。连接串取 `DICT_DSN`，缺省与 compose 一致。

退出码 0 全过 / 1 有失败 / 2 连不上库或夹具进不去——CI 靠这个区分「测试挂了」和「环境没起来」。

## 为什么要有这一层

`schema.sql` 里 329 个约束、43 个触发器。「建库成功」只证明语法没错，不证明规则真的在拦。

实际踩过两次：

1. 容器里的库是两天前建的，缺 `dict_base_character`、`dict_source_attachment`，还留着两张已删除的旧表——**表数一样是 54**，光看数量看不出来。
2. 关掉 `trg_region_depth` 后，建库照样成功，四层地域的 depth 全成了 1，没有任何地方报错。

所以分两层测：结构对不对（对象层），规则拦不拦（约束层）。

## 两层各管什么

| 层 | 文件 | 做法 |
| --- | --- | --- |
| 对象层 | `objects.py` + `baseline.json` | 把库抓成结构快照（表／列／视图／触发器／约束计数／索引／函数），与 `baseline.json` 逐项比对 |
| 约束层 | `constraints.py` | 每条用例构造一份应被拒绝的数据，断言报错；另配几条正向用例，防止约束把正常数据也挡了 |

**基线不自动更新。** 改了 `schema.sql` 必须手动跑 `--update-baseline` 并一起提交，PR 里这份 diff 就是「这次动了哪些对象」的清单，reviewer 不用读 SQL。

## 夹具

`fixture.sql` 在一个事务里造出最小可用数据集（辞典 → 四层地域 → 三个音系项 → 字位 → 条目 → 异读 → 读音 → 释义），跑完整体 `ROLLBACK`，**不落库**。

它存在的原因是 seed 里地域与音系是空的（`20-region.sql`、`30-phonology.sql` 目前只有注释），没有夹具的话，连一条合法读音都造不出来，只能测空表。

用例里取 id：

```python
from harness import one
one(cur, "select id from fixture_ids where k = 'region_point'")
```

可用的键：`user`、`region_wu`、`region_taihu`、`region_county`、`region_point`、`region_point2`、`ph_initial`、`ph_final`、`ph_tone`、`base_wu`、`char_wu`、`vr_wen`、`pron_wen`、`meaning_1`。

## 加一条用例

```python
from harness import case, expect_error

@case("dict_phonology：某个规则 → 被某约束拦下", group="constraints")
def _something(cur):
    expect_error(cur, """
        insert into dict_phonology (...) select ... where ...
    """, code="23514", hint="ck_xxx")
```

- `code` 是 pgcode：`23514` CHECK、`23505` 唯一、`23503` 外键、`23502` NOT NULL。
- `hint` 传错误信息里该出现的片段。**PG 的 CHECK 报错带的是约束名，不带列名**，写 `ck_base_mc_searched` 而不是 `searched_scope`。
- 写操作必须用 `expect_error` / `expect_ok` / 自己的 `Tx` 包住，否则报错会把整个事务打断，夹具丢失、后面的用例全跳过。

## 还没写的部分

约束层现在 12 条，只覆盖了需求里点过名、风险最高的一批。**还差两块**，接 T02 的人按下面补：

1. **读音凭据**（§6.4）：`source_type='unknown'` 的读音在公开页不可见、`L1` 文献不得公开、`unknown` 授权录音不得作示范音频（`trg_audio_speaker_qualified`）。
2. **地域与归属**（§3.2）：读音必须挂 `point`、县级点不挂读音、`trg_region_depth_cascade` 改挂上级后子树深度级联。

补的时候一条用例对应需求表里的一行，名字里带节号，方便回头对账。
