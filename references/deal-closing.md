# 成交闭环与业绩看板规范 (Deal Closing & Quota)

v5.3 新增。`customer_tracker.py close/lose` 与 `scripts/quota_board.py` 的权威口径。
一句话分工：**forecast 说"可能成多少"，close 说"已经成了多少"，quota_board 说"和目标的差距"**。

## 1. 为什么要单独一层

v5.2 之前，状态只能靠 `update --status won` 改，档案里没有"实际成交金额/成交日期"，
导致三个问题：

1. 业绩只能按 `updated_at` 近似归属，跨月一改记录就跑偏；
2. 成交金额只能借用"预计金额"，折扣或加购都无法体现；
3. 流失没有原因字段，丢单复盘只能靠记忆。

v5.3 把成交/流失做成**带事实字段的登记动作**，业绩统计从此有唯一可信来源。

## 2. 数据字段（客户库 schema v3）

| 字段 | 类型 | 写入方 | 说明 |
|---|---|---|---|
| `won_amount` | number | `close` | 实际成交金额（>0）；未成交客户为 0 |
| `won_date` | `YYYY-MM-DD` | `close` | 实际成交日，业绩归属依据 |
| `lost_reason` | string | `lose` | 流失原因（必填），复盘依据 |
| `lost_date` | `YYYY-MM-DD` | `lose` | 流失日 |

配套行为：`close` 清空 `lost_*`，`lose` 清空 `won_*`；两者都清空 `next_followup_date`
（已结束的客户不该继续出现在超期清单里，续费请重新排期）。
时间线追加 `deal_won` / `deal_lost`，摘要带金额/原因，便于回溯。

## 3. 登记规则（硬约束）

| 规则 | 说明 |
|---|---|
| 金额必填 | `--amount` 缺省时复用 `deal_amount`；两者都为空直接报错。**不接受 0 元成交**，否则业绩与成交均价全失真 |
| 日期合法 | `--date` 必须是 `YYYY-MM-DD`，缺省今天 |
| 幂等 | 同客户、同金额、同日期、无备注的重复 `close` 不重复追加时间线；`lose` 同理 |
| 互斥 | 同一客户不能同时是 won 与 lost，后一次登记覆盖前一次的结论字段 |
| 原因必填 | `lose --reason` 为空直接报错——没有原因的流失等于没复盘 |
| 唯一入口 | 不要用 `update --status won` 代替 `close`；`audit` 会以 `won_missing_amount` / `won_missing_date` 提示 |

## 4. 业绩看板口径（quota_board.py）

目标存放：`crm/quota.json`（运行期文件，不入技能包）

```json
{"schema_version": 1, "targets": {"2026-12": 500000}, "updated_at": "2026-12-02T10:00:00"}
```

### 4.1 指标定义

| 指标 | 公式 |
|---|---|
| 目标 `target` | `targets[YYYY-MM]`，或用 `--target` 临时覆盖（不写配置） |
| 已成交 `achieved` | Σ `won_amount`（`status=won` 且 `won_date` 落在目标月） |
| 达成率 `attainment` | `achieved / target`（目标为 0 时返回 0，状态 `未设目标`） |
| 缺口 `gap` | `max(0, target - achieved)` |
| 本月加权 `weighted` | Σ `deal_amount × 概率`（`status=active` 且 `expected_close` 在目标月） |
| 预计可达 `projected` | `achieved + weighted` |
| 预计达成率 | `projected / target` |
| 日均需求 `daily_needed` | `gap / days_left`（目标月结束前剩余天数，含当天） |
| 成交率 `win_rate` | `成交单数 / (成交单数 + 流失单数)`（按目标月归属） |

概率与 `forecast` 完全一致：阶段优先（认知10/兴趣25/比较50/决策75/行动90），
无阶段按分级（A70/B40/C20/D5），均缺省 10%。

### 4.2 状态阈值

| 状态 | 条件 | 建议动作基调 |
|---|---|---|
| `未设目标` | `target <= 0` | 先设目标，否则看板无意义 |
| `已达成` | `attainment >= 100%` | 转向续费/转介绍与下月管道储备 |
| `达成在望` | 预计达成率 >= 100% | 保住节奏，别松口 |
| `有风险` | 预计达成率 70%~100% | 优先推加权最高的 2-3 个机会 |
| `明显落后` | 预计达成率 < 70% | 补新机会，而不是只催现有客户 |

### 4.3 归属边界（必须如实说明）

- 有 `won_date` 按真实成交日归属；缺失才退回 `updated_at`，并在成交明细标「近似」；
- 目标月之前的成交不计入本月；跨月签约就是跨月业绩，不做"挪单"；
- 管道金额/加权是**当前快照**，没有历史快照就不做周初差值；
- 未填 `expected_close` 的在跟客户不进本月看板，会单列 `unscheduled_active` 提醒补齐；
- 看板只读客户库与目标配置，除 `set` 外不写任何文件。

## 5. 与其他能力的联动

| 能力 | 联动方式 |
|---|---|
| `forecast` | 已成交金额改用 `won_amount`；输出 `won_count/lost_count` |
| `weekly_review` | 成交/流失优先按 `won_date`/`lost_date` 归属，缺失标注近似 |
| `audit` | 新增 `won_missing_amount` / `won_missing_date`（低优先级，只提示） |
| `data_index` | customers 表新增 `won_amount`/`won_date`；`stats` 输出已成交金额与分月 |
| `daily_brief` | 不受影响：won/lost 不在 active 池，不进今日清单 |
| `ai_insight_engine` | `lost-review` 模板可读 `lost_reason` 做丢单归因；`expansion-plan` 可读 won 客户做增购 |

## 6. 汇报纪律

1. 报业绩必须区分**已成交（事实）**与**加权预测（概率）**，不能合并成一个数字讲；
2. 报达成率必须同时给出目标值与口径（含不含税、含不含续费按客户自己的定义，但要说清）；
3. 近似归属的成交要主动说明，别让用户以为日期是准的；
4. 目标未达成时先看缺口与日均需求，再谈策略——不要用"预计能达成"覆盖事实差距。
