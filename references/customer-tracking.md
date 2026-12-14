# 客户跟踪与档案规范 (Customer Tracking)

v3.0 新增。`scripts/customer_tracker.py` 的权威规范：轻量级本地客户档案库，打通 Phase A→E 全工作流。

## 1. 数据模型

存储：本地 JSON `crm/customers.json`（零依赖，纯文本）。客户档案字段：

| 字段 | 说明 |
|---|---|
| `id` | `cus-` + 8 位随机 hex |
| `name` | 客户名（**库内唯一**，同名拒绝建档） |
| `company` / `channel` / `phone` / `source` | 基本信息（phone 可选，最小化收集） |
| `disc` | `{main, secondary, mixed}` DISC 画像（infer_customer 自动沉淀） |
| `stage` | 购买阶段：认知/兴趣/比较/决策/行动 |
| `grade` | 客户分级 A/B/C/D（**意向分级**，区别于考核等级 S-D） |
| `status` | `active` 跟进中 / `won` 已成交 / `lost` 已流失 / `archived` 已归档 |
| `deal_amount` | v5.1：预计成交金额（非负，默认 0 = 未填），用于加权预测 |
| `expected_close` | v5.1：预计成交日 `YYYY-MM-DD`（默认空 = 未填），用于成交月分布 |
| `won_amount` | v5.3：实际成交金额（`close` 写入；0 表示未登记），业绩统计唯一来源 |
| `won_date` | v5.3：实际成交日 `YYYY-MM-DD`（业绩与周报归属依据） |
| `lost_reason` | v5.3：流失原因（`lose` 必填，丢单复盘依据） |
| `lost_date` | v5.3：流失日期 `YYYY-MM-DD` |
| `next_followup_date` | 下次跟进日期（超期告警依据；close/lose 后清空） |
| `timeline[]` | 历史沟通时间线：`{date, type, summary, details?}` |
| `created_at` / `updated_at` | 时间戳 |

时间线事件类型：`visit` 线下拜访 / `call` 电话 / `message` 消息 / `meeting_online` 线上会议 /
`meeting_offline` 线下会议 / `analysis` 画像分析 / `scoring` 考核评分 / `materials` 材料生成 /
`followup_plan` 跟进计划 / `deal_won` 成交登记 / `deal_lost` 流失登记 / `note` 备注。
前 3 种多由人工 `log`，`deal_*` 由 `close`/`lose` 写入，其余由工作流自动沉淀。

## 2. 版本与迁移

- `schema_version` + 迁移链 `_MIGRATIONS`：v0（无版本号/顶层数组）→ v1 自动补齐档案默认字段 → v2（v5.1）补齐 `deal_amount=0.0` / `expected_close=""` → v3（v5.3）补齐 `won_amount=0.0` / `won_date=""` / `lost_reason=""` / `lost_date=""`
- 迁移前自动备份 `.bak.<时间戳>` 文本副本；未来升格式不改此约定
- 加载时对每条记录做字段修复，半损坏记录不会导致后续命令 KeyError

## 3. 金额维护与销售预测（v5.1）

```bash
customer_tracker.py add --name 王总 --grade A --stage 决策 --amount 180000 --expected-close 2026-10-30
customer_tracker.py update --name 王总 --amount 200000 --expected-close 2026-11-15
customer_tracker.py update --name 王总 --amount 0          # 0 = 清空金额（不参与加权）
customer_tracker.py forecast                                # 文本报告
customer_tracker.py forecast --json --now 2026-10-21        # 机读 + 历史快照
```

预测口径（与 `references/pipeline-forecast.md` 一致）：

- 只统计 `status=active`；won/lost/archived 均不进入管道
- 单客户概率：购买阶段优先（认知 10 / 兴趣 25 / 比较 50 / 决策 75 / 行动 90）；
  无阶段时按分级（A 70 / B 40 / C 20 / D 5）；都没有则 10%
- 加权金额 = Σ(deal_amount × 概率)；`coverage` = 已填金额客户 / 在跟客户
- 未填金额的 active 客户不参与加权，列入 `unforecasted` 提醒补齐
- `by_month` 按 `expected_close` 的月份汇总；缺失成交日的金额进入 `unscheduled`

预测是内部管理参考，不是对客户的承诺；汇报时必须同时说明口径与覆盖率。

## 4. 数据质量审计（v5.1）

```bash
customer_tracker.py audit
customer_tracker.py audit --stale-days 45 --json
```

问题码：`missing_grade` / `missing_contact` / `missing_next_followup` / `overdue_followup` /
`invalid_next_followup` / `invalid_expected_close` / `missing_amount` / `stale_contact` /
`duplicate_candidate`。严重度分布后计算健康分：`100 − 高×8 − 中×4 − 低×1`（下限 0）。
审计**只提示不修改**：重复候选需人工确认后用 `merge` 处理，缺失字段由销售补录。

## 5. 工作流自动沉淀（Phase A→E 打通）

| 阶段 | 命令 | 沉淀内容 |
|---|---|---|
| B 会中/拜访后 | `infer_customer.py notes.txt --save-customer 王总` | DISC/阶段/异议/红线 → timeline(analysis) + patch disc/stage |
| C 会后 | `followup_plan.py --grade A --save-customer 王总` | 分级与下次跟进 → timeline(followup_plan) + patch grade/next_followup_date |
| D 考核 | `score_meeting.py --metrics m.json --save-customer 王总` | 考核分 → timeline(scoring)（不覆盖客户分级） |
| E 材料 | `generate_materials.py --type proposal --save-customer 王总` | 材料清单 → timeline(materials) |
| 批量回填 | `customer_tracker.py import-meeting --meeting-id 王总-2026-08-09` | 从既有 state.json 一次性沉淀 |

统一入口：`customer_tracker.upsert_event(路径, 客户名, 事件, patch)`——客户不存在自动建档。

## 6. 状态流转与告警规则

```
active ──close──▶ won（落 won_amount/won_date，清空下次跟进）
active ──lose（明确拒绝/预算冻结/选竞品）──▶ lost（落 lost_reason/lost_date）
active/lost ──长期培育/再激活──▶ archived（可 update 改回 active）
```

- **状态流转唯一入口是 `close`/`lose`**（v5.3）。`update --status won` 仍可用但不落成交金额与日期，
  会让业绩看板/周报口径失真，`audit` 以 `won_missing_amount`/`won_missing_date` 提示补齐
- 分级流转按 `references/followup-playbook.md`：有进展升 A、无回应降 C/D
- 超期告警（check-overdue）：`status=active` 且 `next_followup_date < 今天`
  A/B 级当天补救；C/D 级连续超期两次降级或归档
- won/lost 不再进超期清单；续费或回款需另排 `next_followup_date`

## 7. 去重与合并规则

- 客户名库内唯一：`add` 同名拒绝（提示用 merge 或加后缀如 `王总-ABC公司`）
- `merge --primary 王总 --secondary 王总(公司)`：secondary 时间线并入 primary 并按日期排序；
  字段以 primary 非空值优先，空字段吸收 secondary 值；`next_followup_date` 取较早者；
  合并后 secondary 删除（不可逆，建议先备份 customers.json）

## 8. 隐私与本地存储合规

- 客户数据仅存本地 `crm/`，不上传任何第三方服务（对齐 `references/compliance.md` 第 3 节）
- 最小化收集：身份证号、家庭住址等敏感信息不录入；`phone` 仅在业务必需时记录
- **被遗忘权**：客户要求删除数据时执行 `customer_tracker.py delete --name 王总 --yes`
  物理删除该档案及全部时间线（同时建议删除对应 `sales-meetings/<id>/` 目录与日历关联事件）
- `gitignore_rules.txt` 已排除 `crm/` 运行期目录；上传 skill 包时不含任何客户数据
