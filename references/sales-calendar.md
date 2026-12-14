# 统一销售日历规范 (Sales Calendar)

v3.0 新增。`scripts/sales_calendar.py` 的权威规范：一本日历覆盖**线上会议 + 线下拜访 + 跟进触达 + 待办**。

## 1. 数据模型

存储：本地 JSON `sales-calendar/calendar.json`（零依赖，纯文本）。事件字段：

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | str | `evt-` + 8 位随机 hex，库内唯一 |
| `type` | str | `pre_invite` 会前邀约 / `meeting_online` 线上会议 / `meeting_offline` 线下拜访 / `followup` 跟进触达 / `todo` 待办 |
| `title` | str | 标题（如「[A3] 王总 - 电话推进成交」） |
| `customer` | str | 关联客户名（与 crm/customers.json 客户名对应） |
| `date` | str | `YYYY-MM-DD` |
| `time` | str | `HH:MM` 可选；缺省为全天事件 |
| `duration` | int | 分钟，默认 30（仅定时事件有意义） |
| `location` | str | 地点/会议入口（会议号、链接或地址） |
| `channel` | str | 渠道：tencent-meeting / zoom / … / `offline` |
| `stage` | str | 客户所处购买阶段（认知/兴趣/比较/决策/行动） |
| `status` | str | `open` / `done` / `cancelled` |

## 2. 版本与迁移

- 文件带 `schema_version`；脚本加载时按迁移链 `_MIGRATIONS` 自动升级并备份 `.bak.<时间戳>` 文本副本
- 单一事实源原则：**calendar.json 为源，ICS 只导出不回读**（避免实现 ICS 解析器；导入外部日历属日历 App 职责）

## 3. 冲突处理规则

- **冲突**（同日定时事件时间区间重叠）：默认打印警告后保存；`--strict` 时拒绝保存（退出码 2）
- **提示**（同日已有其他安排，含全天事件）：仅提示不干预
- 判定公式：`start1 < end2 && start2 < end1`（分钟数区间相交）

## 4. 超期提醒规则（check）

事件 `status=open` 且满足其一视为超期：
- `date < 今天`
- `date == 今天` 且结束时刻（time+duration）已过

建议动作：A/B 级客户超期触点当天补救；连续两次未执行按 followup-playbook 降级。
配合系统定时任务（Windows 任务计划 / cron）每日运行 `check` 实现自动提醒。

## 5. 与其他模块的联动

| 入口 | 命令 | 效果 |
|---|---|---|
| 跟进计划同步 | `followup_plan.py --calendar <路径>` | 按 A-D 节奏自动写入触点事件 |
| 节奏批量导入 | `sales_calendar.py import-followup --grade A --name 王总 --date …` | 同上（双入口） |
| ICS 导出 | `sales_calendar.py ics --customer 王总 --output plan.ics` | 导入 Outlook/手机日历 |
| 客户档案 | `customer_tracker.py` 的 `next_followup_date` | 与日历触点日期保持一致（由 followup_plan 联动写入） |

## 6. 使用纪律

- 日历库存放本地，不上传第三方；含客户姓名的 ICS 导出文件对外发送前需脱敏确认
- 每日开盘（销售术语：开始工作）先跑 `check`，收盘（结束工作）前把当日完成事件 `done`
- `gitignore_rules.txt` 已排除 `sales-calendar/` 运行期目录；上传 skill 包时不含任何日历数据
