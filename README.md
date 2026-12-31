# CRM 销售支持与客户管理系统

<a id="top"></a>

![封面：腾讯会议 销售 CRM — CRM Sales Support](assets/cover.png)

> **中文** · CRM 销售支持：客户档案与 DISC 画像、销售日历、会中转写与应答提示卡、会后纪要跟进，覆盖销售全流程
>
> **English** · CRM sales support: customer profiles with DISC, sales calendar, live transcription with response-prompt cards, post-meeting minutes and follow-ups

**Start here / 从这里开始** · [⚡ Quickstart / 30 秒上手](#quickstart) · [English](#english) · [Download ZIP / 下载](https://github.com/xiaciyiding24/tencent-meeting-CRM/releases/latest/download/tencent-meeting-CRM.zip) · [All 30 Skills / 全部合集](https://github.com/xiaciyiding24/xiaciyiding24)

**中文** · [English](#english)

---

<!-- quickstart:start -->
## ⚡ 30 秒上手 · 30-second quickstart

**1. 让 Agent 自己装（推荐）**：把本仓库链接发给支持 `SKILL.md` 的 Agent（Claude Code / Codex / WorkBuddy 等），直接说：

> 帮我安装这个 Skill：https://github.com/xiaciyiding24/tencent-meeting-CRM。阅读 SKILL.md 后，用 CRM 销售支持帮我建立客户档案，并生成今天的跟进计划。

**Let your Agent install it (English)**: send this repo URL to a `SKILL.md`-compatible Agent and say:

> Install this skill: https://github.com/xiaciyiding24/tencent-meeting-CRM. Read SKILL.md and help me with my first task.

**2. 下载 ZIP / Download ZIP**

[![Download ZIP](https://img.shields.io/badge/Download_ZIP-2ea44f?style=for-the-badge&logo=github&logoColor=white)](https://github.com/xiaciyiding24/tencent-meeting-CRM/releases/latest/download/tencent-meeting-CRM.zip) [![All 30 Skills](https://img.shields.io/badge/All_30_Skills-0969da?style=for-the-badge&logo=github&logoColor=white)](https://github.com/xiaciyiding24/xiaciyiding24)

⭐ [喜欢就点个 Star / Star this repo](https://github.com/xiaciyiding24/tencent-meeting-CRM/stargazers) — 你的 Star 会帮助更多人发现这个 Skill。/ Your star helps more people discover it.

解压后，把仓库根目录（`SKILL.md` 所在处）放进 Agent 的 Skills 目录；也可以从命令行安装：

```bash
# 一条命令安装（推荐，自动识别 SKILL.md）/ one-command install via skills CLI
npx skills@latest add xiaciyiding24/tencent-meeting-CRM
# 或者 / or clone the repo
git clone https://github.com/xiaciyiding24/tencent-meeting-CRM.git
```

**English**: unzip the download and put the repository root (where `SKILL.md` lives) into your Agent’s skills directory, or run the git clone command above.

**环境 / Requires**：Skill name crm-sales-support · 35 MCP tools · [完整说明 / Docs ↓](#english) · [回到顶部 / Top ↑](#top)
<!-- quickstart:end -->

---
> v4.0 起，品牌从「OCR 销售支持」升级为「**CRM 销售支持与客户管理系统**」：以**客户关系管理**为核心，OCR 字幕识别降级为会中信息录入的可选手段之一。
> 核心能力：**客户档案管理** + **销售日历** + **销售流程自动化**（Phase A→E 全链路沉淀）+ **会中智能辅助**（人性推测提示卡）+ **客户材料一键生成**。
> v5.0 新增：**MCP stdio 服务** + **AI 洞察引擎** + **SQLite 派生索引** + **原子存储加固**。
> v5.1 新增：**加权销售预测** + **客户数据质量审计** + **每日作战简报**；MCP 扩展至 29 工具，AI 洞察 7 类模板，索引同步支持管道统计。
> v5.2 新增：**跟进同步**（档案→日历）+ **销售周报** + **数据备份/恢复**；MCP 扩展至 32 工具，并附上传前自检脚本。
> v5.3 新增：**成交/流失登记**（close/lose）+ **业绩目标达成看板**（quota_board）；MCP 扩展至 35 工具，包结构按 WorkBuddy 规范重整为 `SKILL.md + references/ + scripts/ + templates/`。

## 30 秒上手

直接对 AI 说人话即可：

| 场景 | 话术示例 |
|------|---------|
| 会前准备 | "帮我约王总周四下午讲方案" / "下周三上门拜访李姐，发个拜访通知" |
| 会中辅助 | "客户说太贵了怎么回？" / "分析这段对话" / "刚拜访完，帮我分析速记" |
| 会后跟进 | "排个跟进计划" / "怎么催单" |
| 考核评分 | "评估这场会的效果" / "团队排个名" |
| **客户材料**（v2.0） | "**给王总做个方案书**"、"**做个报价单**"、"**做个产品介绍 PPT**" |
| **销售日历**（v3.0） | "**这周有哪些拜访**"、"**把跟进计划导入日历**"、"**导出王总的 ICS**" |
| **客户跟踪**（v3.0） | "**王总最近怎么样**"、"**刚电话沟通了记一下**"、"**哪些客户好久没跟**" |
| **AI 洞察**（v5.0） | "**客户说太贵了，给我三条应答话术**" / "**把这段速记提炼成纪要**" / "**给我出个周复盘**" |
| **经营分析**（v5.0） | "**统计各分级客户的触达次数**" / "**给我一份经营快照**" |
| **经营决策**（v5.1） | "**这个月能成多少**"、"**客户资料全不全**"、"**今天先做什么**" |
| **数据闭环**（v5.2） | "**把跟进日期同步到日历**"、"**出个本周销售周报**"、"**备份/恢复客户数据**" |
| **成交与业绩**（v5.3） | "**王总今天签了 18 万，登记一下**"、"**这个月目标达成到哪了**"、"**李姐说选别家了**" |
| **MCP 调用**（v5.0） | IDE/MCP 客户端配置 `python scripts/mcp_server.py` 后直接说"把李姐标记成交"，走 `crm_close` 工具 |

**基础零依赖** — score_meeting / infer_customer / followup_plan / sales_calendar / customer_tracker / daily_brief 用纯 Python 标准库。
**可选依赖**：字幕采集 OCR 后端（rapidocr / paddleocr / tesseract，可选手段之一）、报表库（python-docx / reportlab / openpyxl / python-pptx）按需安装。

## 核心能力

### 1. 客户档案管理（CRM 核心，v3.0 新增；v5.1 扩展金额）⭐

轻量客户档案（本地 `crm/customers.json`，schema 带版本迁移）：基本信息 + 公司 + 联系方式 + 来源渠道 + DISC 画像 + 购买阶段 + A-D 分级 + 状态流转（潜在/跟进中/已成交/已流失）+ 完整沟通时间线 + 下次跟进 + **预计金额与预计成交日（v5.1）**。Phase A→E 全链路自动沉淀（`--save-customer`，opt-in）：

```bash
python scripts/customer_tracker.py add --name 王总 --company ABC科技 --grade A --disc D --stage 决策 --amount 180000 --expected-close 2026-10-30
python scripts/customer_tracker.py log --name 李姐 --type visit --summary "现场签约面谈" --next-followup 2026-09-15
python scripts/customer_tracker.py show --name 王总
python scripts/customer_tracker.py update --name 王总 --stage 决策 --amount 200000   # v5.1 金额/成交日
python scripts/customer_tracker.py close --name 王总 --amount 180000 --date 2026-12-01   # v5.3 成交登记
python scripts/customer_tracker.py lose --name 李姐 --reason "预算冻结"                  # v5.3 流失登记
python scripts/customer_tracker.py merge --primary 王总 --secondary 王总-ABC   # 去重合并
python scripts/customer_tracker.py check-overdue                              # 超期告警
python scripts/customer_tracker.py delete --name 王总 --yes                   # 合规：被遗忘权
```

### 1.1 成交闭环与业绩看板（v5.3 新增）⭐

`close`/`lose` 是状态流转的**唯一入口**：成交落 `won_amount`/`won_date`，流失落 `lost_reason`/`lost_date`，
业绩统计与周报才有可信依据（金额缺省复用预计金额，拒绝 0 元成交；重复登记幂等）。

```bash
python scripts/quota_board.py set --month 2026-12 --target 500000   # 写月目标（crm/quota.json）
python scripts/quota_board.py                                       # 目标/已成交/缺口/日均需求/预计达成
python scripts/quota_board.py --month 2026-12 --json                # 机读
python scripts/quota_board.py --target 300000                       # 临时试算，不写配置
```

口径：已成交是事实（按 `won_date` 归属），加权是概率（阶段/分级概率与 forecast 一致），
两者不合并成一个数字讲。详见 `references/deal-closing.md`。

### 2. 销售活动管理（销售日历，v3.0 新增）⭐

线上会议 + 线下拜访统一排期，五类事件（会前邀约/线上会议/线下拜访/会后跟进触达/待办提醒）：

```bash
python scripts/sales_calendar.py add --type meeting_offline --title "拜访李姐" --date 2026-09-13 --time 10:00 --duration 90 --customer 李姐 --strict
python scripts/sales_calendar.py import-followup --grade A --name 王总 --date 2026-09-10   # 跟进计划一键导入
python scripts/sales_calendar.py list --customer 王总 --from 2026-09-01 --to 2026-09-30
python scripts/sales_calendar.py check            # 超期提醒（每天开工第一件事）
python scripts/sales_calendar.py ics --customer 王总 --output exports/wang.ics
```

时间冲突自动检测（`--strict` 拒绝 / 默认警告）；JSON 为单一事实源，ICS 只导出不回读；本地 `sales-calendar/calendar.json`。

### 3. 经营决策三件套（v5.1 新增）⭐

从"记录客户"升级到"经营决策"，三个只读分析入口，所有预测字段均可回溯到客户档案：

```bash
# 加权销售预测：金额 × 阶段概率，输出管道/加权/覆盖率/分阶段/成交月
python scripts/customer_tracker.py forecast
python scripts/customer_tracker.py forecast --json
python scripts/customer_tracker.py forecast --now 2026-10-21        # 复现历史快照

# 数据质量审计：9 类问题 + 健康分，只提示不自动改数据
python scripts/customer_tracker.py audit
python scripts/customer_tracker.py audit --stale-days 45

# 每日作战简报：客户库 + 销售日历 → 按优先级排序的今日行动清单
python scripts/daily_brief.py                     # 今天 + 未来 3 天
python scripts/daily_brief.py --days 5 --json
```

预测口径：只统计 `active` 客户；概率优先取购买阶段（认知 10 / 兴趣 25 / 比较 50 / 决策 75 / 行动 90），无阶段按分级（A70 / B40 / C20 / D5），均缺省 10%；金额缺失客户不参与加权，单独列入 `unforecasted` 提醒补齐。审计健康分 = 100 − 高×8 − 中×4 − 低×1。

### 4. 人性推测模型（Phase B，会中实时）

把客户对话丢给 AI，自动输出一张"提示卡"（**线上会议与线下拜访同样适用** —— 手动粘贴/转写文件/线下速记均可录入，OCR 字幕为可选手段之一）：
- **客户画像** — DISC 人格类型（支配/影响/稳健/谨慎）+ 沟通策略 + 禁忌
- **购买阶段** — 认知期 / 兴趣期 / 比较期 / 决策期 / 行动期
- **异议处理** — 六类异议（价格/信任/需求/时间/权力/竞争）各两条应答话术
- **成交信号** — 检测"怎么付款""合同""发票"等推进窗口
- **流失信号** — 即刻告警"太贵了""我再想想""不需要"
- **合规红线** — 自动检测"保本""稳赚""100%"等违规用语

### 5. 考核评分（Phase D，会后）

四个维度加权打分：`总分 = 会前准备×20% + 会中表现×40% + 会后跟进×30% + 结果产出×10% − 红线扣分`
支持单人会评 + 团队排名 + 自定义权重 + 改进建议。线下拜访场景按 `platform-offline-visit.md` 字段映射表填写。

### 6. 跟进计划（Phase C，会后）

按客户分级 A/B/C/D 自动生成触达节奏表 + ICS 日历文件。**v3.0 联动**：`--calendar` 触点一键同步销售日历，`--save-customer` 分级/下次跟进沉淀客户档案。

### 7. 字幕采集（可选 OCR 手段，v2.0 强化）

支持 **7 个会议平台** + **3 种 OCR 引擎**（OCR 仅为会中信息录入的可选手段之一，也可纯手动粘贴/转写文件）：
- 平台：腾讯会议 / Zoom / Teams / 飞书 / 企微 / 钉钉 / 通用
- 引擎：rapidocr（推荐） / paddleocr / tesseract
- 输出：纯文本（兼容 infer_customer）/ JSON Lines（带时间戳 + 置信度 + 说话人）
- 可选 PIL 预处理（裁剪 + 二值化 + 对比度增强）

### 8. 客户材料一键生成（v2.0 新增）⭐

销售常用 **5 大材料** + **多格式输出**：

| 材料 | 命令 | 输出 |
|---|---|---|
| 方案书 | `--type proposal` | Word + PPT |
| 报价单 | `--type quotation` | Word + PDF + Excel |
| 产品介绍 | `--type brochure` | PPT |
| 案例分享 | `--type case_study` | PPT + PDF |
| 跟进材料包 | `--type followup_pack` | Word + PDF |

```bash
# 演示模式（内置示例）
python scripts/generate_materials.py --type proposal --demo --output exports/王总

# 自定义数据
python scripts/generate_materials.py --type quotation --input data.json --output exports/王总
```

### 9. MCP stdio 服务（v5.0 新增；v5.1 扩展）⭐

`scripts/mcp_server.py` 把全部能力封装为 **32 个 MCP 工具**（JSON-RPC 2.0 over stdio），Qoder/Claude/其他 IDE 配置后即可直接调用，无需拼命令行：

```bash
python scripts/mcp_server.py --check   # 安装自检：输出 serverInfo + 工具清单
```

覆盖：环境检测 1 + 客户库 9（crm_list/show/add/log/update/merge/overdue/delete）+ 经营决策 4（crm_forecast/crm_audit/daily_brief/**weekly_review**）+ 日历 7（add/list/done/check/import_followup/export_ics/**followup_sync**）+ 分析 3（infer_customer/score_meeting/followup_plan）+ 材料 2（generate_materials/export_report）+ AI 3（list_templates/build_prompt/generate）+ 索引 3（rebuild/query/stats）+ 数据安全 1（**crm_backup**）。
安全默认：破坏性删除需 `confirm=true`；索引查询仅允许只读 SQL；脚本内部打印被隔离，不污染协议帧。

### 10. AI 洞察引擎（v5.0 新增；v5.1 扩展）⭐

`scripts/ai_insight_engine.py` 沉淀 **7 类**可复用提示词模板（均内置合规红线与"缺失写待确认、不许编造"纪律）：

| 模板 | 用途 |
|---|---|
| `hint-card` | 转录/速记 → 完整应答提示卡（Phase B） |
| `objection-response` | 一句客户异议 → 3 条合规应答 + 追问建议 |
| `minutes` | 转录/速记 → 纪要（线下拜访追加【现场观察】） |
| `profile-synthesis` | 客户档案 JSON → 分级复核/流失风险/跟进策略 |
| `week-review` | 日历+时间线+评分 → 周复盘报告 |
| `lost-review`（v5.1） | 丢单/长期停滞 → 根因归因/可挽回性/教训/预防清单 |
| `expansion-plan`（v5.1） | 已成交客户 → 资产盘点/机会信号/增购与转介绍切入话术 |

```bash
python scripts/ai_insight_engine.py --list-templates
python scripts/ai_insight_engine.py --template objection-response --text "客户：太贵了"   # 输出提示词（零网络）
python scripts/ai_insight_engine.py --template minutes --input transcript.txt --run      # 需 DEEPSEEK_API_KEY，无 key 自动降级
```

### 11. SQLite 派生索引 · 经营分析（v5.0 新增；v5.1 管道统计）⭐

`scripts/data_index.py` 从两份 JSON 单向构建只读分析索引（`crm/sales_index.db`，三表 + meta），做跨表聚合与经营快照；**索引可随时丢弃重建，JSON 仍是唯一事实源**：

```bash
python scripts/data_index.py rebuild
python scripts/data_index.py query --sql "SELECT c.name, COUNT(t.date) AS touches FROM customers c LEFT JOIN timeline_events t ON t.customer_id=c.id GROUP BY c.name"
python scripts/data_index.py stats    # 分级/阶段分布、超期客户、近 7 天活动、触达 Top + 管道金额/加权预测
```

源 JSON 变更按 mtime 自动重建；仅允许单条 SELECT/WITH，返回上限 5000 行。索引 schema 2 的 `customers` 表包含 `deal_amount` / `expected_close`，可直接用 SQL 复核预测口径。

### 12. 数据闭环与数据安全（v5.2 新增）⭐

三个新脚本补齐"档案 → 日历 → 复盘 → 备份"的闭环，全部零依赖：

```bash
# 跟进同步：客户档案 next_followup_date → 日历 followup 事件（幂等，超期改今天补做）
python scripts/followup_sync.py --days 7
python scripts/followup_sync.py --only-overdue --dry-run --json

# 销售周报：本周概览/触达/会议/成单/风险/下周计划/建议动作（七章 Markdown）
python scripts/weekly_review.py --days 7
python scripts/weekly_review.py --out exports/week.md --json

# 备份/恢复：manifest + SHA256，恢复前自动安全备份，拒绝 zip-slip 与哈希不符
python scripts/crm_backup.py create
python scripts/crm_backup.py list
python scripts/crm_backup.py restore --file backups/crm-backup-20261202-101500.zip --dry-run
python scripts/crm_backup.py restore --file <zip> --yes
```

| 能力 | 幂等/安全边界 |
|---|---|
| `followup_sync` | 同客户同日期已有未完成 followup 则跳过；超期项落到今天并在备注保留原定日期；只加不删；只读客户库 |
| `weekly_review` | 只读聚合；成交/流失按 `updated_at` 近似归属，管道金额为当前快照（不做假差值） |
| `crm_backup` | 仅白名单目录（crm/、sales-calendar/、followups/、sales-meetings/）；绝对路径/`..`/哈希不符整体拒绝；默认先打 pre-restore 备份；只覆盖不删除 |

## 十七个工具脚本

| 脚本 | 功能 | 阶段 | 依赖 |
|------|------|------|------|
| `infer_customer.py` | 人性推测：DISC + 购买阶段 + 异议 + 合规红线（支持 `--save-customer`） | B 会中 | 零依赖 |
| `score_meeting.py` | 四维度加权评分（支持 `--save-customer`） | D 考核 | 零依赖 |
| `followup_plan.py` | 跟进计划 + ICS 日历（支持 `--calendar` / `--save-customer`） | C 会后 | 零依赖 |
| `sales_calendar.py` | **v3.0 新增**：销售日历（排期/冲突/查询/超期/ICS/导入） | 全阶段 | 零依赖 |
| `customer_tracker.py` | **v3.0 新增**：客户档案（CRUD/时间线/合并/告警/删除）；**v5.1**：金额/预测/审计 | 全阶段 | 零依赖 |
| `daily_brief.py` | **v5.1 新增**：每日作战简报（客户库 + 日历 → 优先级行动清单） | 全阶段 | 零依赖 |
| `ocr_capture.py` | 字幕采集 v1.0（兼容，可选 OCR 手段） | B 会中 | rapidocr / paddleocr |
| `ocr_enhance.py` | **v2.0 强化**：多平台 + 多引擎 + JSONL + 说话人识别（可选 OCR 手段） | B 会中 | rapidocr / paddleocr / tesseract / PIL |
| `export_reports.py` | 报告导出为 Word/PDF/Excel/PPT | D 考核 | python-docx / reportlab / openpyxl / python-pptx |
| `generate_materials.py` | **v2.0 新增**：5 大客户材料生成（支持 `--save-customer`） | E 材料 | python-docx / reportlab / openpyxl / python-pptx |
| `atomic_json.py` | **v5.0 新增**：原子落盘 + 滚动备份 + 文件锁（存储层加固） | 底座 | 零依赖 |
| `mcp_server.py` | **v5.0 新增；v5.1/v5.2/v5.3 扩展**：MCP stdio 服务，35 工具全能力协议化 | 全阶段 | 零依赖 |
| `ai_insight_engine.py` | **v5.0 新增；v5.1 扩展**：7 类洞察模板；提示词输出或 DeepSeek 直接生成（静默降级） | B/C/D/CRM | 零依赖（生成需 DEEPSEEK_API_KEY） |
| `data_index.py` | **v5.0 新增；v5.1 扩展**：SQLite 派生索引 + 只读 SQL + 经营快照（含管道预测） | 经营分析 | 零依赖（标准库 sqlite3） |
| `followup_sync.py` | **v5.2 新增**：客户档案下次跟进 → 日历 followup 事件（幂等/预演/超期改今天） | 全阶段 | 零依赖 |
| `weekly_review.py` | **v5.2 新增**：销售周报（七章 Markdown + JSON，v5.3 成交按真实日期归属） | 周复盘 | 零依赖 |
| `crm_backup.py` | **v5.2 新增**：数据备份/校验/恢复（manifest+SHA256+zip-slip 防护） | 数据安全 | 零依赖 |
| `quota_board.py` | **v5.3 新增**：业绩目标达成看板（目标/已成交/缺口/日均需求/预计达成） | 经营决策 | 零依赖 |

## 双维度 profile 体系（v2.0 新增）

- **行业 profile**（`references/`）：default / course-sales / insurance-finance / b2b-saas
- **平台/场景 profile**（`references/platform-*.md`）：tencent-meeting / zoom / teams / feishu / **offline-visit（v3.0 线下拜访）**

两者可叠加（如 "保险行业 + 腾讯会议"、"课程销售 + 线下拜访"）。行业特定逻辑只放 references/，核心脚本行业中立，default profile 不预设任何行业假设。

## 文件结构

按 WorkBuddy 技能规范（https://open.workbuddy.cn/docs/skill ），**上传包 = `SKILL.md` + `references/` + `scripts/` + `templates/` 四部分**；
`tests/`、`tools/` 是开发资产，由打包器自动排除。

```
crm-sales-support/             # 上传包根目录 = 技能 name
├── SKILL.md                   # AI 执行手册（v5.3）——包里唯一的根文件
├── references/                # 权威规范 + profile + 样例数据（全部扁平，两层深）
│   ├── human-nature-model.md
│   ├── assessment-rubric.md
│   ├── followup-playbook.md
│   ├── compliance.md
│   ├── deployment.md
│   ├── sales-calendar.md      # v3.0 日历规范
│   ├── customer-tracking.md   # v3.0 客户跟踪规范（v5.1 金额/v5.3 成交）
│   ├── pipeline-forecast.md   # v5.1 预测口径与审计规则
│   ├── data-ops.md            # v5.2 同步/周报/备份口径
│   ├── deal-closing.md        # v5.3 成交登记与目标看板口径
│   ├── profile-default.md / profile-course-sales.md
│   ├── profile-insurance-finance.md / profile-b2b-saas.md
│   ├── platform-tencent-meeting.md / platform-offline-visit.md
│   └── sample_metrics.json / sample_transcript.txt / sample_weights.json
│       sample_calendar.json / sample_customers.json
├── scripts/                   # 工具脚本（基础零依赖）
│   ├── infer_customer.py      # 人性推测引擎（支持 --save-customer）
│   ├── score_meeting.py       # 考核评分引擎（支持 --save-customer）
│   ├── followup_plan.py       # 跟进计划生成器（--calendar/--save-customer）
│   ├── sales_calendar.py      # v3.0 销售日历引擎
│   ├── customer_tracker.py    # v3.0 客户档案引擎（v5.1 预测/审计，v5.3 成交登记）
│   ├── daily_brief.py         # v5.1 每日作战简报（只读聚合）
│   ├── quota_board.py         # v5.3 业绩目标达成看板
│   ├── atomic_json.py         # v5.0 原子存储底座
│   ├── mcp_server.py          # v5.0 MCP stdio 服务（v5.3 共 35 工具）
│   ├── ai_insight_engine.py   # v5.0 AI 洞察引擎（7 模板 + DeepSeek 可选）
│   ├── data_index.py          # v5.0 SQLite 派生索引（含管道/成交统计）
│   ├── followup_sync.py       # v5.2 跟进同步（档案 → 日历，幂等）
│   ├── weekly_review.py       # v5.2 销售周报（七章 Markdown）
│   ├── crm_backup.py          # v5.2 数据备份/校验/恢复
│   ├── export_reports.py      # 多格式报告导出
│   ├── generate_materials.py  # v2.0 客户材料生成器
│   └── ocr_capture.py / ocr_enhance.py   # 字幕采集（可选 OCR 手段）
└── templates/                 # 销售流程模板
    ├── pre-meeting-notice.md / meeting-brief.md / realtime-hint-card.md
    ├── meeting-minutes.md / followup-message.md
    └── visit-notice.md / visit-minutes.md   # v3.0 线下拜访
```

开发资产（不进上传包）：本 `README.md`、`tests/`（pytest 用例）、`tools/`（`validate_skill.py` 自检 + `build_skill.py` 打包）、`run_tests.py`、`gitignore_rules.txt`。

运行期数据目录（不入包）：`exports/`（材料/报告）、`followups/`（计划）、`sales-meetings/`（会议状态）、`crm/`（客户库 schema v3 + 目标 `quota.json` + 派生索引 `sales_index.db`，索引可丢弃重建）、`sales-calendar/`（日历库）、`backups/`（v5.2 备份包，含恢复前安全备份）。JSON 库的 `.bak` / `.bak.<时间戳>` 为自动迁移/滚动备份。

上传前自检与打包：

```bash
python tools/validate_skill.py                       # 必填字段/目录/二进制污染/JSON/语法/工具数一致性
python tools/build_skill.py --out-dir "<目标目录>"     # 默认同时出两种布局 + 解包目录
python tools/build_skill.py --layout folder          # 只出 {name}/SKILL.md 形态
python tools/build_skill.py --layout flat            # 只出 SKILL.md 在包根目录的形态
```

产物（三种，按平台行为任选其一上传）：

| 产物 | 形态 | 适用 |
|---|---|---|
| `crm-sales-support-v5.3.0.zip` | 包内 `crm-sales-support/SKILL.md` | 文档标准目录树形态 |
| `crm-sales-support-v5.3.0-flat.zip` | 包根直接 `SKILL.md` + 三个目录 | 解析器只在 zip 根找 `SKILL.md` 时用这个（报「未找到 SKILL.md」优先试它） |
| `crm-sales-support/`（解包目录） | 文件夹，内含 `SKILL.md` | 支持"按路径导入"时选这个目录 |

包内文本统一转为 LF、剥离 BOM，避免解析器被 `\r`/BOM 干扰。

## 合规底线

1. 录音/转写/字幕采集前须告知参会人并取得同意；**线下拜访录音必须事先征得客户同意**
2. 话术建议绝不触碰：收益承诺、虚假稀缺、伪造资质、贬低竞品
3. 客户数据本地存储（JSON 文本），不上传第三方；客户行使删除权时用 `customer_tracker.py delete --yes`
4. 客户材料严格按真实数据，禁止虚构案例 / 伪造价格；预测金额仅为内部管理参考，不得作为对客户的承诺

## 更新日志

### v5.3.0 (2026-12-02) — 成交闭环与业绩目标
- 新增 **成交登记**（`customer_tracker.py close`）：状态转 `won`，落 `won_amount`/`won_date` + `deal_won` 时间线；金额缺省复用预计金额、皆空报错（拒绝 0 元成交）；重复登记幂等
- 新增 **流失登记**（`customer_tracker.py lose`）：原因必填，落 `lost_reason`/`lost_date` + `deal_lost`；登记后清空成交字段与下次跟进
- 新增 **业绩目标看板**（`quota_board.py`）：`set` 写月目标（`crm/quota.json`），`show` 输出目标/已成交/达成率/缺口/日均需求/本月加权机会/预计达成/建议动作；`--target` 可临时试算
- **口径修正**：周报成交归属优先 `won_date`/`lost_date`（缺失才退回 `updated_at` 并标注近似）；`forecast` 已成交改用 `won_amount`；`audit` 新增 `won_missing_amount`/`won_missing_date`；`data_index` 增加成交列与分月统计
- **MCP 32→35 工具**：`crm_close` / `crm_lose` / `quota_board`
- **包结构规范化**：只保留 `SKILL.md + references/ + scripts/ + templates/`；`profiles/` → `references/`、`samples/` → `references/`；`tests/`、`tools/` 不进包
- **打包链路加固**：`validate_skill.py` 增加规范外顶层条目提示与 MCP 工具数一致性校验；`build_skill.py` 白名单出包 + 读回 zip 复验，失败自动删产物
- 客户库 `schema v3` 自动迁移；旧 CLI、旧 MCP 工具、日历库格式零变化

### v5.2.0 (2026-12-02) — 数据闭环与上传规范
- 新增 **跟进同步**（`followup_sync.py`）：客户档案 `next_followup_date` 幂等物化为销售日历 `followup` 事件；同客户同日期去重，超期项改到今天补做并保留原定日期；`--dry-run` 预演，只读客户库
- 新增 **销售周报**（`weekly_review.py`）：七章 Markdown（概览/触达/会议/成单流失/风险/下周计划/建议动作）+ `--json`；明确标注成交归属为近似值、管道金额为当前快照
- 新增 **数据备份/恢复**（`crm_backup.py`）：zip + manifest（大小/SHA256）；`create/list/restore`；拒绝绝对路径/`..`/哈希不符，恢复前自动安全备份，只覆盖不删除
- **MCP 29→32 工具**：`followup_sync` / `weekly_review` / `crm_backup`（restore 需 `confirm=true`）
- **规范合规**：frontmatter 补齐 `author` 与 `examples_zh/examples_en`；新增 `tools/validate_skill.py` 与 `tools/build_skill.py`，按 `name` 打 zip 根目录，避免上传解析失败
- **新增参考**：`references/data-ops.md`；`gitignore_rules.txt` 排除 `backups/`
- 旧 CLI、数据格式、MCP 旧工具零变化；全套测试通过，跑完零产物

### v5.1.0 (2026-10-21) — 经营决策层
- 新增 **加权销售预测**（`customer_tracker.py forecast`）：客户档案新增 `deal_amount` / `expected_close`（schema 1→2 自动迁移）；阶段概率优先（10/25/50/75/90）、分级兜底（70/40/20/5）；输出管道金额、加权金额、覆盖率、分阶段/分级/成交月、重点机会 Top10 与未填金额清单
- 新增 **数据质量审计**（`customer_tracker.py audit`）：缺分级/联系方式/下次跟进/金额、超期、非法日期、长期静默、重复候选 9 类问题；健康分 = 100 − 高×8 − 中×4 − 低×1；只提示不自动改数据
- 新增 **每日作战简报**（`daily_brief.py`）：客户库 + 销售日历只读聚合，按高/中/低优先级输出超期跟进、今日日程、近期触点、未排跟进、风险与机会 Top3；`--json` 可接自动化
- **MCP 26→29 工具**：新增 `crm_forecast` / `crm_audit` / `daily_brief`，`crm_add` 支持金额与成交日
- **AI 洞察 5→7 模板**：新增 `lost-review`（丢单复盘）与 `expansion-plan`（增购计划）
- **SQLite 索引 schema 2**：customers 表新增金额/成交日，`stats` 输出管道金额与分月预测；缺 `id` 记录按序号兜底，不静默丢行
- **修复**：`followup_plan.py --demo` 不再写 `followups/示例客户-plan.md`，演示模式真正零落盘
- PDF 测试在缺少可选依赖 `reportlab` 时自动跳过；全套测试通过，跑完零产物；旧 CLI 与日历格式不变

### v5.0.0 (2026-10-04) — 能力协议化与分析层升级
- 新增 **MCP stdio 服务**（`mcp_server.py`）：工具覆盖环境/客户库/日历/分析/材料/AI/索引；`--check` 自检；`_silent` 防协议帧污染；删除需 `confirm=true`、索引只读
- 新增 **AI 洞察引擎**（`ai_insight_engine.py`）：提示卡/异议应答/纪要/档案研判/周复盘 5 模板；无 key 降级提示词、有 key `--run` 直接生成；内置合规红线
- 新增 **SQLite 派生索引**（`data_index.py`）：JSON 单向构建只读三表索引，跨表 SQL + 经营快照，mtime 自动重建，索引可丢弃（JSON 仍是唯一事实源）
- 新增 **原子存储**（`atomic_json.py`）：tmp→fsync→滚动 `.bak`→`os.replace` + 跨进程文件锁
- 全量脚本审查修复：迁移备份不再改名删原件、加载即修复半损坏记录、OCR 后端构造异常降级、材料缺字段返回错误 dict、格式卡片越界、导出丢区块、stdout/stderr 职责分离等
- 数据格式与既有 CLI/API 零迁移成本；新增 `tests/test_v500.py` + `tests/test_mcp_server.py`（真实子进程 stdio 端到端）

### v4.0.0 (2026-09-10) — 定位迁移：OCR → CRM
- 品牌从「OCR 销售支持」升级为「**CRM 销售支持与客户管理系统**」；`name: ocr-sales-support → crm-sales-support`
- OCR 字幕识别降级为**会中信息录入的可选手段之一**（与手动粘贴/转写文件/线下速记并列），不再是核心卖点
- description/tags/触发词全面围绕 CRM 语义（客户管理/客户档案/销售跟进/销售日历），保留腾讯会议、线下拜访等场景触发
- 数据格式与脚本 API 零迁移成本；目录名保留 `tencent-meeting-OCR` 兼容旧部署

### v3.0.0 (2026-09-10) — 重大升级：销售日历 + 客户跟踪 + 线下拜访
- 新增 **销售日历**（`sales_calendar.py`）：线上会议+线下拜访统一排期，五类事件，冲突检测/查询/超期提醒/ICS 导出/跟进计划一键导入
- 新增 **客户跟踪**（`customer_tracker.py`）：轻量客户档案（DISC/阶段/分级/时间线/下次跟进），去重合并、超期告警、合规删除、v0 旧格式自动迁移
- 新增 **线下拜访场景**：`platform-offline-visit.md` + 拜访通知/纪要模板；手动速记/录音转写复用全部分析能力；线下合规加严（录音告知/信息最小化/保险双录）
- **Phase A→E 自动沉淀**：四脚本新增 `--save-customer`（opt-in，--demo 永不写入）；`followup_plan` 支持 `--calendar` 同步日历
- 新增 `references/sample_calendar.json` / `sample_customers.json`；新增 `references/sales-calendar.md` / `customer-tracking.md`；更新 compliance / deployment / followup-playbook

### v2.0.2 (2026-08-18) — BUG 修复
- 修复 paddleocr 3.x 不兼容：`ocr_enhance.py` 构造崩溃 / `ocr_capture.py` 后端静默失效（版本探测 + 2.x/3.x 双分支适配）

### v2.0.0 (2026-08-09) — 重大升级
- 新增 **Phase E 客户材料生成**（5 大材料 × 多格式）
- 新增 **多平台 OCR**（7 平台 × 3 引擎 + JSONL + 说话人识别）
- 腾讯会议从核心降为支持渠道之一
- 修复 5 类真实 BUG

### v1.0.1 (2026-08-08) — BUG 修复
- 修复 ICS 长行未折叠 / 客户名特殊字符 OSError / `_half_up` 负数舍入

### v1.0.0 (2026-07-28) — 首发
- 四大阶段闭环 + 多格式报告导出 + 4 套行业 profile
## English

**CRM sales support & customer management (v5.3), built around Tencent Meeting.** Pre-meeting: multi-platform invites, client warm-ups, material checklists and sales targets. In-meeting: live transcription or offline-visit shorthand feeding a humanized response-prompt card engine (DISC, buying stage, objection handling, compliance red lines). Post-meeting: minutes and follow-ups across the full sales cycle. Current v5.3 adds weighted sales forecasting, a data-quality audit, a daily action brief, weekly reviews, backup/restore, deal close/loss registration, a quota attainment board and 35 MCP tools.

<p align="right"><sub><a href="#top">↑ 中文 / Back to top</a></sub></p>

---



## 使用边界 / Usage boundaries

- **中文**：请先阅读 `SKILL.md` 与仓库内的 `references/`；核验输入、来源、假设与输出，再用于实际决策。涉及外部发送、提交、付款、投资或隐私数据时，最终操作由用户确认。
- **English**: Read `SKILL.md` and the repository references first. Verify inputs, sources, assumptions and outputs before acting. For external messages, submissions, payments, investments or private data, the user should make the final decision.

## License / 许可

MIT License © 2026 xiaciyiding24 · 可自由使用、复制、修改、合并、发布、分发、再许可及销售，须保留版权与许可声明。见 [LICENSE](LICENSE)。

<p align="right"><sub><a href="#top">↑ 中文 / Back to top</a></sub></p>
