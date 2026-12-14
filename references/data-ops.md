# 数据运维：跟进同步 / 销售周报 / 备份恢复（v5.2）

本文件定义 v5.2 三个新能力的**口径与安全边界**。执行时必须按此向用户解释，不要自行"优化"。

> **v5.3 口径变更**：周报的成交/流失归属改成"优先 `won_date`/`lost_date`，缺失才退回
> `updated_at` 并标注近似"。旧档案没走 `close`/`lose` 时行为与 v5.2 一致，不会突然变数。
> 成交登记与目标看板的口径见 `references/deal-closing.md`。

---

## 一、跟进同步（followup_sync.py）

### 为什么需要

客户档案里的 `next_followup_date` 是一个孤立字段：

- 不会出现在销售日历里，`calendar check` 看不到；
- 不会被导出到 ICS，手机日历不会提醒；
- 每日简报只能从客户库侧提示，容易出现"看到提醒但日程里没有"的割裂。

同步后形成闭环：档案 → 日历事件 → 超期提醒 / ICS / 每日简报。

### 幂等规则

| 场景 | 行为 |
|---|---|
| 同日已有未完成 `followup` 事件（同客户） | 跳过（`exists`） |
| 已超期，且已存在同源补跟进（备注一致） | 跳过（`exists`） |
| 未来窗口内、无重复 | 新建（`create`），日期 = 约定的跟进日 |
| 已超期 | 新建到**今天**，备注写"原定 YYYY-MM-DD，已超期 N 天" |
| 日期非法 | 记为 `invalid_date`，不创建，提示修正档案 |
| 不在窗口 | 记为 `out_of_window`，不创建 |

窗口：默认今天 ~ 今天+7 天；`--only-overdue` 时只看早于今天。

### 重要边界

1. **不修改客户档案**：脚本只读 `crm/customers.json`，`next_followup_date` 保持原样。
2. **只加不删**：客户改期后旧事件不会自动删除（避免误删人工安排）；需要时
   `sales_calendar.py done` 或手工改期。
3. **超期不写过去**：把过期事项写成过去时间会造成"日历全是超期"的噪音，
   所以统一落到今天补做，原定日期只留在备注里。
4. **冲突策略**：默认冲突仅提示仍写入；`--strict` 时冲突跳过该条并在结果里列出。

### 典型话术

> 已把 3 位客户的约定跟进同步到日历（今天补做 1 位，未来 7 天 2 位），
> 另有 1 位日期写错需要修正（2026-13-01）。同步只读档案，不会改你的客户资料。

---

## 二、销售周报（weekly_review.py）

### 定位

| 工具 | 回答的问题 | 时间尺度 |
|---|---|---|
| `daily_brief.py` | 今天先做什么 | 今天 ~ 未来 3 天 |
| `weekly_review.py` | 这周发生了什么、下周怎么打 | 过去 7 天 + 未来 7 天 |
| `ai_insight_engine.py --template week-review` | 把周报素材交给模型做定性复盘 | 同上 |

周报是**确定性统计**，AI 周复盘是**定性表达**；先用周报拿事实，再决定是否要 AI 复盘。

### 口径（必须在输出中如实说明）

1. **新增客户**：按 `created_at` 落在窗口内统计。
2. **成交/流失**：按 `updated_at` 落在窗口内且 `status` 为 won/lost 统计——这是**近似归属**，
   因为档案不保留状态变更历史；跨界客户可能被算到本周。
3. **触达**：按时间线事件 `date` 统计，一条事件算一次；不区分通话时长/消息条数。
4. **会议**：按日历事件 `date` + 类型 `pre_invite/meeting_online/meeting_offline` 统计。
5. **完成率**：窗口内 `done / (done + open)`；没有日程时为 0%，不要解释成"执行力差"。
6. **管道金额 / 加权金额**：**当前快照**，不做周初差值（没有历史快照，不做假对比）。
7. **健康分**：复用 `customer_tracker.py audit` 的口径（100 − 高×8 − 中×4 − 低×1）。

### 输出结构（七章）

1. 本周概览（表格）
2. 客户触达（按类型 + Top 客户）
3. 会议与拜访
4. 成单与流失
5. 风险与数据质量（超期 + 高优审计问题）
6. 下周计划（客户跟进 + 日历安排）
7. 建议动作（规则生成，最多 5 条）

建议动作规则：超期优先、金额覆盖率 <60%、A/B 客户零触达、日历完成率 <50%、
高优数据问题。没有命中时输出"节奏正常"而不是硬凑建议。

---

## 三、备份与恢复（crm_backup.py）

### 为什么必须有

客户库和日历是本地 JSON，`merge`、`delete`、迁移失败、手工改坏都不可逆。
备份是唯一能兜住"操作失误"的机制。

### 包结构

```
crm-backup-20261202-101500.zip
├── manifest.json          # schema / skill_version / created_at / files[path,size,sha256]
├── crm/customers.json
├── sales-calendar/calendar.json
└── followups/xxx-plan.md  # 如存在
```

默认不含：`crm/sales_index.db`（派生索引，可重建）、`.bak*`、`backups/` 自身。
需要时用 `--include-index` / `--include-backups` / `--include-meetings` 显式加入。

### 恢复安全链

1. 读 manifest（缺失/版本不符 → 拒绝）
2. 成员路径检查：拒绝绝对路径、盘符、`..`、反斜杠
3. 目录白名单：仅 `crm/`、`sales-calendar/`、`followups/`、`sales-meetings/`
4. 数量与体积上限：5000 文件 / 200MB（解压后）
5. 逐文件 SHA256 与大小校验，任一不符**整体拒绝**
6. 默认先打 `crm-backup-prerestore-*.zip` 安全备份
7. 逐文件 tmp → fsync → `os.replace` 原子覆盖

### 纪律

- **只覆盖不删除**：备份里没有的现存文件会保留，避免把新数据抹掉。
- **必须 `--yes`**：不加确认只能 `--dry-run` 预演。
- **备份包不入技能包**：`backups/` 已在 `gitignore_rules.txt` 排除；上传前用
  `tools/validate_skill.py` 复查。
- **恢复后复核**：`doctor`/`check_environment` 看数据文件是否存在，再跑
  `customer_tracker.py audit` 确认没有结构性问题。
