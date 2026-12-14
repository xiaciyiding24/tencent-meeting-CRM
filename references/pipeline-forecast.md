# 销售预测与数据审计规范 (Pipeline Forecast & Data Audit)

v5.1 新增。本文是 `scripts/customer_tracker.py`（`forecast` / `audit`）与 `scripts/daily_brief.py` 的权威口径说明。
所有金额与概率均由本地客户档案确定性计算，agent 不得改写数字、不得替客户补造金额。

## 1. 数据前提

预测与审计只读取客户档案中的以下字段：

| 字段 | 用途 | 缺失时行为 |
|---|---|---|
| `status` | 是否进入管道 | 缺省视为 `active` |
| `stage` | 概率（优先）与阶段汇总 | 归入「未判定」，改按分级 |
| `grade` | 概率兜底、优先级、审计加严 | 归入「未分级」 |
| `deal_amount` | 管道金额 | 按 0 处理，客户进入 `unforecasted` |
| `expected_close` | 成交月分布 | 进入「未填」月桶 |
| `next_followup_date` | 超期与简报 | 触发 `missing_next_followup` |
| `timeline[]` | 长期静默判断 | 回退到 `created_at` |

金额维护：`add/update --amount`（非负，保留 2 位小数）；`--amount 0` 等同清空。
日期维护：`add/update --expected-close`，格式 `YYYY-MM-DD`，空字符串可清空。

## 2. 概率口径（阶段概率优先、分级兜底）

| 购买阶段 | 概率 | | 客户分级 | 概率 |
|---|---|---|---|---|
| 认知 | 10% | | A | 70% |
| 兴趣 | 25% | | B | 40% |
| 比较 | 50% | | C | 20% |
| 决策 | 75% | | D | 5% |
| 行动 | 90% | | 均缺失 | 10% |

优先级：`won` = 100%（仅用于单客户查询）；`lost` / `archived` = 0%；active 客户先看阶段，
阶段不在枚举内再看分级，都没有则 10%。**不允许把概率当作成交承诺对外表达。**

## 3. 预测计算与输出

只统计 `status=active` 的客户；`won_amount` / `lost_amount` 单独汇总，不进入管道。
v5.3 起已成交金额优先取 `close` 写入的实际成交额（`won_amount`），缺失才退回 `deal_amount`，
并同时输出 `won_count` / `lost_count`；"目标 vs 实际"的达成分析见 `references/deal-closing.md`。

```
单客户加权 = deal_amount × 概率 / 100
管道金额   = Σ active.deal_amount（仅金额 > 0）
加权金额   = Σ 单客户加权
覆盖率     = 有金额的 active 客户数 / active 客户数 × 100%
```

`forecast()` 输出字段：

| 字段 | 含义 |
|---|---|
| `active_customers` / `pipeline_customers` / `coverage` | 在跟数、有金额数、覆盖率 |
| `pipeline_amount` / `weighted_amount` | 管道金额 / 加权预测 |
| `won_amount` / `lost_amount` | 已成交 / 已流失金额（按 deal_amount 汇总） |
| `by_stage` / `by_grade` | 分阶段/分级的 count、amount、weighted（含「未判定」「未分级」桶） |
| `by_month` | 按 `expected_close` 的 `YYYY-MM` 汇总；无日期→「未填」，坏日期→「日期异常」 |
| `top_customers` | 按加权金额降序的 Top10（同级按金额、姓名排序） |
| `unforecasted` | 金额 ≤ 0 的 active 客户（name/grade/stage），提示补齐 |
| `method` | 口径自述，必须随报告一起展示 |

**汇报纪律**：任何预测数字必须同时说明口径与覆盖率；覆盖率过低时先补金额，不要用
"加权金额"下结论。金额、成交日只能来自客户或销售确认，禁止估算填充。

## 4. 数据质量审计

`audit_customers()` 只检查 `active` 客户，输出 `health_score`、`by_severity`、`by_code`、
`issues[]`（按严重度/问题码/客户排序）与 `duplicate_candidates[]`。审计只提示，不修改数据。

| 问题码 | 严重度 | 触发条件 |
|---|---|---|
| `missing_grade` | 中 | 未设置 A/B/C/D |
| `missing_contact` | 中 | `phone` 与 `channel` 均为空 |
| `missing_next_followup` | 高（A/B）/ 中（C/D） | 未安排下次跟进 |
| `overdue_followup` | 高（A/B）/ 中（C/D） | `next_followup_date < 今天` |
| `invalid_next_followup` | 高 | 下次跟进日期无法解析 |
| `invalid_expected_close` | 中 | 预计成交日无法解析 |
| `missing_amount` | 低 | A/B 级 `deal_amount <= 0` |
| `stale_contact` | 高（A/B）/ 中（C/D） | 最近沟通距今 > `--stale-days`（默认 30） |
| `duplicate_candidate` | 高 | 名称相同/包含，或规范化电话相同 |

重复判定细节：名称去除空白与非字母数字并小写后比较；长度 ≥2 才做包含判断；
电话仅保留数字、长度 ≥7 才比较。命中只生成 `merge` 建议，**必须人工确认**，禁止直接删除。

健康分：`100 − 高×8 − 中×4 − 低×1`，最低 0。健康分用于趋势跟踪，不作为考核依据。

## 5. 每日作战简报优先级

`daily_brief.py` 合并客户库与日历的 open 事件（未来 `--days` 天，默认 3），去重后按
（优先级、日期、时间、类型、标题）排序：

| 优先级 | 触发项 |
|---|---|
| 高 | A/B 级超期跟进、今日会议类日程、超期会议、今日到期跟进（A/B） |
| 中 | C/D 级超期跟进、今日跟进（C/D）、未来窗口会议/触点、A/B 缺下次跟进、超期待办 |
| 低 | 未来窗口普通待办、C/D 未来跟进 |

简报同时附带预测摘要（管道/加权/覆盖率/机会 Top3）、审计高风险 Top8、坏日期等
`data_issues`。**简报只读**：执行行动后必须用 `customer_tracker.py log` 与
`sales_calendar.py done` 回写，否则下次简报仍是旧状态。

## 6. 合规边界

- 金额、成交日、概率属内部经营信息，不写入对外材料，不作为对客户的承诺
- 预测与审计结果不得用于虚构业绩；汇报时保留 `method` 与 `coverage`
- 客户要求删除数据时，`delete --yes` 后预测自动剔除该客户；派生索引下次重建即同步
