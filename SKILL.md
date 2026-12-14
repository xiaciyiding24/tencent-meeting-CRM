---
name: crm-sales-support
display_name: CRM 销售支持
display_name_en: CRM Sales Support
description_zh: "CRM 销售支持与客户管理系统：客户档案（基本信息/公司/联系方式/来源渠道/DISC 画像/购买阶段/ABCD 分级/状态流转/完整沟通时间线/下次跟进/预计金额与成交日/成交与流失记录）、销售日历（会前邀约/线上会议/线下拜访/会后跟进/待办五类事件，冲突检测/超期提醒/ICS 导出）、销售流程自动化（Phase A→E 全链路自动沉淀）、会中智能辅助（DISC/异议/红线提示卡，OCR 字幕为可选录入手段）、四维评分与方案书/报价单生成。v5.1 新增加权销售预测、数据质量审计、每日作战简报，AI 洞察 7 类模板。v5.2 新增跟进日历同步、销售周报与数据备份/恢复。v5.3 新增成交/流失登记（close/lose）与业绩目标达成看板（quota_board），MCP 扩展至 35 个工具，并按 WorkBuddy 规范重整包结构（仅 SKILL.md + references/scripts/templates）。"
description_en: "CRM sales support & customer management: customer profiles (contact info, source channel, DISC, buying stage, A-D grading, status flow, full interaction timeline, next follow-up, deal amount, expected close date, won/lost records), unified sales calendar (pre-invites, online meetings, offline visits, follow-ups, todos with conflict detection, overdue alerts, ICS export), sales process automation (Phase A-E auto-archiving), in-meeting intelligence (DISC/objection/red-line hint cards, OCR captions as one optional input), 4-dimension scoring, proposals and quotes. v5.1 adds weighted sales forecasting, data quality audit, and a daily action brief with 7 AI insight templates. v5.2 adds follow-up-to-calendar sync, a weekly review report, and backup/restore. v5.3 adds deal closing (close/lose) and a quota attainment board, with 35 MCP tools and a spec-compliant package layout (SKILL.md plus references/scripts/templates only)."
description: >
  CRM 销售支持与客户管理系统（v5.1）。以**客户关系管理**为核心，覆盖销售全流程：
  会前（多平台会议通知/客户预热/资料清单/销售目标/邀约排期）、会中（字幕转写或**线下拜访
  速记** → 人性推测模型生成应答提示卡，含 DISC/购买阶段/异议处理/合规红线；OCR 仅为可选
  录入手段之一）、会后（客户分级 A/B/C/D → 跟进节奏 → **销售日历** → 持续促单）、考核
  （四维加权评分 + 团队排名）、**客户材料生成**（方案书/报价单/产品介绍/案例分享/跟进材料包，
  Word+PDF+Excel+PPT）、**销售日历**（线上会议+线下拜访统一排期，冲突检测/超期提醒/ICS 导出）、
  **客户跟踪**（轻量客户档案：DISC 画像/购买阶段/沟通时间线/分级流转/去重合并/超期告警，
  Phase A→E 全链路自动沉淀）。

  v5.1 新增经营决策层：**加权销售预测**（金额×阶段概率，分阶段/分级/成交月，输出管道与加权金额）、
  **数据质量审计**（缺失字段/超期/静默/重复候选 + 健康分）、**每日作战简报**（合并客户库与
  销售日历，生成按优先级排序的今日行动清单）；MCP 服务扩展至 **29 个工具**，AI 洞察引擎扩展至
  **7 类模板**（新增丢单复盘与老客户增购计划），SQLite 派生索引同步支持管道金额统计。

  v5.2 新增数据闭环：**跟进同步**（客户档案 next_followup_date → 销售日历 followup 事件，
  幂等去重、超期项改到今天补做，`dry_run` 可预演）、**销售周报**（本周概览/触达/会议/
  成单流失/风险/下周计划/建议动作，输出 Markdown 或 JSON）、**数据备份与恢复**
  （打包客户库与日历、manifest 记录大小与 SHA256、恢复前自动安全备份、拒绝 zip-slip
  与哈希不符的包）。

  v5.3 新增**成交闭环**：**成交登记**（`customer_tracker.py close`：状态转 won，
  落成交金额/成交日，追加成交时间线，金额必填不允许 0 元入账）、**流失登记**
  （`lose`：原因必填，作为丢单复盘依据）、**业绩目标看板**（`quota_board.py`：
  月目标 / 已成交 / 缺口 / 日均需求 / 本月加权机会 / 预计达成率 / 建议动作）；
  周报的成交归属从 updated_at 近似改为真实成交日。MCP 服务扩展至 **35 个工具**；
  包结构按 WorkBuddy 规范重整为 `SKILL.md + references/ + scripts/ + templates/`
  （原 `profiles/`、`samples/` 扁平并入 `references/`，`tests/`、`tools/` 不进上传包）。

  v5.0 能力：**MCP stdio 服务**（任何 MCP 客户端可直接调用）、**AI 洞察引擎**（提示词模式与
  DeepSeek 可选生成，无 key 自动降级、数据不出本机）、**SQLite 派生索引**（从 JSON 单向构建
  只读分析索引，可随时丢弃重建）。

  支持多个会议平台（腾讯会议 / Zoom / Teams / 飞书 / 企微 / 钉钉 / 通用）与**线下拜访**
  场景，腾讯会议仅是支持的渠道之一而非核心。内置 4 套行业场景 profile（通用/在线课程/
  保险理财/B2B SaaS）+ 2 套平台/场景 profile（腾讯会议/线下拜访），双维度可叠加
  （如 “保险行业 + 腾讯会议”、”课程销售 + 线下拜访”）。行业特定逻辑只放 references/，
  核心脚本行业中立，default profile 不预设任何行业假设，开箱即用于任意行业。

  纯 Python 标准库脚本零依赖（OCR / 报表库按需安装）。客户档案与日历为本地 JSON
  文本存储（schema 带版本迁移，迁移前自动备份，落盘原子化），SQLite 仅为派生只读
  索引（不入 skill 包、可丢弃重建），JSON 仍是唯一事实源，支持快速部署，适配所有行业与
  所有业务场景（线上会议 / 线下拜访 / 电话 / 微信触达）。

  Triggers include: 客户管理、CRM、客户档案、销售跟进、销售日历、客户跟踪、销售支持、
  销售考核、会前通知、会中提示、人性推测、客户画像、异议处理、销售话术、会后跟进、促单、
  跟进日历、销售评分、在线销售、导出报告、销售复盘、考核 PPT、方案书生成、报价单、
  产品介绍 PPT、案例分享、跟进材料包、多平台会议、腾讯会议、线下拜访、上门拜访、
  拜访纪要、超期提醒、冲突检测、ICS 导出、OCR 字幕（可选录入）、MCP 服务、AI 洞察、
  AI 纪要、异议应答话术、周复盘、经营分析、SQL 查询客户数据、销售预测、成交金额、
  管道金额、数据质量、每日简报、今日待办、丢单复盘、增购计划、销售周报、周报、
  跟进同步、日历同步、数据备份、数据恢复、客户数据导出、成交登记、签约了、客户成交、
  流失登记、客户流失、业绩目标、目标达成、达成率、业绩看板、缺口、月目标、业绩统计。
version: 5.3.0
author: "meng24"
examples_zh:
  - "下周三上门拜访李姐，帮我发拜访通知并排进销售日历"
  - "王总今天签约了 18 万，帮我登记成交，再看这个月目标达成到哪了"
  - "这个月能成多少？哪些客户资料不全？今天先做什么？"
examples_en:
  - "Schedule an offline visit to Ms. Li next Wednesday and add it to my sales calendar"
  - "Mr. Wang signed for 180k today - log the deal and show me how this month's quota is tracking"
  - "How much can close this month? Which customer records are incomplete? What should I do today?"
tags:
  - CRM
  - 客户管理
  - 客户档案
  - 销售跟进
  - 销售日历
  - 客户跟踪
  - 销售支持
  - 销售考核
  - 人性推测
  - 异议处理
  - 会后跟进
  - 促单转化
  - DISC
  - Word导出
  - PDF导出
  - Excel导出
  - PPT导出
  - 报告生成
  - 方案书
  - 报价单
  - 产品介绍
  - 案例分享
  - 跟进材料包
  - 多平台会议
  - 腾讯会议
  - Zoom
  - Teams
  - 飞书
  - 线下拜访
  - 拜访纪要
  - 超期提醒
  - ICS导出
  - MCP服务
  - AI洞察
  - DeepSeek
  - SQLite索引
  - 经营分析
  - 销售预测
  - 管道管理
  - 数据质量
  - 每日简报
  - 丢单复盘
  - 增购计划
  - 成交登记
  - 流失登记
  - 业绩看板
  - 目标达成
  - 达成率
---

# CRM 销售支持与客户管理系统

以**客户关系管理（CRM）**为核心，把每一场销售活动（线上会议、线下拜访、电话、微信触达）沉淀为可持续经营的客户资产：**客户档案**（基本信息/DISC 画像/购买阶段/A-D 分级/状态流转/完整沟通时间线/下次跟进）+ **销售日历**（五类事件统一排期/冲突检测/超期提醒/ICS 导出）+ **销售流程自动化**（Phase A→E 全链路自动沉淀）。会中智能辅助（人性推测提示卡）与客户材料一键生成（方案书/报价单/产品介绍/案例分享/跟进材料包，Word/PDF/Excel/PPT）为 CRM 数据的生产力工具。

智能分析（画像推断、话术生成、纪要总结）由 agent 完成；确定性计算（打分、计划排期、字幕采集、材料生成、日历与档案读写）由 `scripts/` 下脚本完成（基础零依赖，OCR / 报表库按需安装）。

**v4.0 定位变更**：
- 品牌从「OCR 销售支持」升级为「**CRM 销售支持与客户管理系统**」；OCR 字幕识别降级为**会中信息录入的可选手段之一**（与手动粘贴/转写文件/线下速记并列），不再是核心卖点
- skill `name` 从 `ocr-sales-support` 改为 `crm-sales-support`；description/tags/触发词全面围绕 CRM 语义（客户管理、销售跟进、客户档案、销售日历）
- 功能与数据格式完全向后兼容：v3.0 的 `crm/customers.json`、`sales-calendar/calendar.json`、profiles、templates 零迁移成本
- 脚本文件名保留 `ocr_capture.py` / `ocr_enhance.py`（兼容旧部署与既有测试），仅文档表述降级

**v5.0 新增能力**（向后兼容，数据自动迁移；v5.1 已在其上扩展）：
- 🔌 **MCP stdio 服务**（`scripts/mcp_server.py`）：26 个工具覆盖环境检测/客户库/日历/分析三件套/材料生成/AI 洞察/SQLite 索引，任何 MCP 客户端（Qoder/Claude/IDE）以 stdio 拉起即可，无需记忆 CLI 参数
- 🤖 **AI 洞察引擎**（`scripts/ai_insight_engine.py`）：提示卡/异议应答/纪要提炼/档案研判/周复盘 5 类模板；默认输出渲染好的提示词交给 agent，配置 `DEEPSEEK_API_KEY` 后 `--run` 直接生成，无 key 或调用失败自动降级，**数据不出本机**
- 🗄 **SQLite 派生索引**（`scripts/data_index.py`）：从 JSON 单向构建只读分析索引（customers/timeline_events/calendar_events 三表），支持跨表 SQL 与经营快照；索引位于运行期目录 `crm/sales_index.db`，可随时丢弃重建，JSON 仍是唯一事实源
- 🛡 **脚本全面审查加固**：存储层原子写（tmp→fsync→.bak→replace）+ 跨进程文件锁、加载即修复半损坏记录、OCR/材料/导出多类边界崩溃修复（详见 v5.0.0 更新日志）

**v5.1 新增能力**（客户库 schema 自动 1→2 迁移，旧 CLI 不变）：
- 💰 **加权销售预测**（`customer_tracker.py forecast`）：客户新增可选 `deal_amount`（预计金额）与 `expected_close`（预计成交日）；预测只统计 active，概率优先取购买阶段（认知10/兴趣25/比较50/决策75/行动90），无阶段按分级（A70/B40/C20/D5），输出管道金额、加权金额、覆盖率、分阶段/分级/成交月与重点机会 Top10；金额缺失客户单列 `unforecasted` 提醒补齐
- 🔍 **客户数据质量审计**（`customer_tracker.py audit`）：检查缺分级/缺联系方式/未排跟进/超期/非法日期/缺金额/长期静默/重复候选，输出健康分与高/中/低问题清单；**只提示，不自动改数据**
- 🌅 **每日作战简报**（`scripts/daily_brief.py`）：合并客户库与销售日历，按优先级输出超期跟进、今日日程、今日/近期跟进、未排跟进、风险提示与管道概览，支持 `--json` 供自动化；只读聚合，执行后仍需 `log`/`done` 回写
- 🔌 **协议与分析层扩展**：MCP 新增 `crm_forecast` / `crm_audit` / `daily_brief`（26→29 工具）；AI 模板新增 `lost-review` / `expansion-plan`（5→7）；索引 customers 表新增金额/成交日并统计管道加权

**v5.2 新增能力**（纯新增脚本，旧 CLI、数据格式、MCP 旧工具零改动）：
- 🔁 **跟进同步**（`scripts/followup_sync.py`）：把客户档案 `next_followup_date` 幂等物化为销售日历 `followup` 事件；超期项改到今天补做并保留原定日期；`--dry-run` 预演，重复执行不重复建
- 📊 **销售周报**（`scripts/weekly_review.py`）：只读聚合客户库与日历，输出本周概览/触达/会议/成单流失/风险/下周计划/建议动作七章，支持 Markdown 与 `--json`
- 🛡 **数据备份与恢复**（`scripts/crm_backup.py`）：打包 crm/ 与日历，manifest 记录大小与 SHA256；恢复前自动安全备份，拒绝 zip-slip、绝对路径与哈希不符的包；只覆盖不删除
- 🔌 **MCP 29→32 工具**：新增 `followup_sync` / `weekly_review` / `crm_backup`（restore 需 `confirm=true`）
- 📦 **上传前自检**（`tools/validate_skill.py`）：frontmatter 必填项、目录结构、二进制/缓存污染、JSON 可解析、脚本可编译一次过检

**v5.3 新增能力**（客户库 schema 2→3 自动迁移；旧 CLI、旧 MCP 工具零改动）：
- 💰 **成交登记**（`customer_tracker.py close`）：状态转 `won`，落 `won_amount`/`won_date` 并追加 `deal_won` 时间线；金额缺省复用档案预计金额，两者皆空直接报错（不允许 0 元成交污染业绩）；同客户同金额同日期重复登记不重复记账；成交后清空下次跟进（不再进超期清单）
- 📉 **流失登记**（`customer_tracker.py lose`）：状态转 `lost`，**原因必填**（丢单复盘第一手依据），落 `lost_reason`/`lost_date` 并追加 `deal_lost` 时间线
- 🎯 **业绩目标看板**（`scripts/quota_board.py`）：`crm/quota.json` 存月目标；输出目标 / 已成交 / 达成率 / 缺口 / 日均需求 / 本月加权机会 / 预计达成率 / 状态（达成在望·有风险·明显落后）/ 成交明细 / 建议动作；`set` 写目标，`--target` 可临时试算
- 📅 **口径修正**：周报的成交/流失归属优先用 `won_date`/`lost_date`，缺失才退回 `updated_at` 并标注「近似」；`forecast` 的已成交金额改用实际 `won_amount`；`audit` 新增「成交缺金额/缺日期」两类提示
- 🔌 **MCP 32→35 工具**：新增 `crm_close` / `crm_lose` / `quota_board`
- 📦 **包结构规范化**：按 WorkBuddy 规范只保留 `SKILL.md + references/ + scripts/ + templates/`；原 `profiles/`、`samples/` 并入 `references/`；`tests/`、`tools/` 为开发资产不进包；打包器改为白名单出包 + 读回 zip 复验

## 快速决策树（什么时候用什么）

```
用户说"分析对话" / "客户说 XX 怎么回"  → Phase B（infer_customer.py）
用户说"做个方案书" / "报价单" / "PPT"  → Phase E（generate_materials.py）
用户说"约会议" / "发通知"            → Phase A（pre-meeting-notice.md）
用户说"明天拜访王总"                 → Phase A 线下（visit-notice.md + sales_calendar add）⭐ v3.0
用户说"排跟进计划" / "怎么催单"       → Phase C（followup_plan.py）
用户说"打分" / "评估这场会"           → Phase D（score_meeting.py）
用户说"这周有哪些安排" / "日历冲突"    → 销售日历（sales_calendar.py）⭐ v3.0
用户说"王总最近怎么样" / "客户列表"    → 客户档案（customer_tracker.py）⭐ v3.0
用户说"哪些客户好久没跟"              → 超期告警（check / check-overdue）⭐ v3.0
用户说"这个月能成多少" / "管道金额"    → 销售预测（forecast）⭐ v5.1
用户说"客户资料全不全" / "数据质量"    → 数据审计（audit）⭐ v5.1
用户说"今天先做什么" / "每日简报"      → 每日作战简报（daily_brief.py）⭐ v5.1
用户说"跟进日期同步到日历" / "补跟进"  → 跟进同步（followup_sync.py）⭐ v5.2
用户说"这周做了什么" / "出个周报"      → 销售周报（weekly_review.py）⭐ v5.2
用户说"备份客户数据" / "恢复数据"      → 数据备份（crm_backup.py）⭐ v5.2
用户说"签了/成交了/打款了"            → 成交登记（customer_tracker.py close）⭐ v5.3
用户说"丢了/不做了/选了别家"          → 流失登记（customer_tracker.py lose）⭐ v5.3
用户说"这个月目标多少/还差多少/达成率" → 业绩看板（quota_board.py）⭐ v5.3
用户说"帮我在 IDE/MCP 客户端里直接操作" → MCP 服务（mcp_server.py）⭐ v5.0
用户说"生成应答话术/纪要/周复盘/丢单复盘" → AI 洞察引擎（ai_insight_engine.py）⭐ v5.0
用户说"统计一下客户数据" / "跑个 SQL"   → 派生索引分析（data_index.py）⭐ v5.0
```

**一句话选用指南**：
- 需要智能分析 → 让 agent 直接做（不调脚本）
- 需要确定性计算/格式输出 → 调 `scripts/` 下脚本
- 需要 Word/PDF/PPT 文件 → v2.0 起优先用 `generate_materials.py`（专用模板），考核报告用 `export_reports.py`

## Step 0: 识别意图并加载上下文

| 用户请求 | 路由到 | 示例 |
|---|---|---|
| 发销售会议通知 / 邀约客户 | Phase A 会前 | "帮我约王总周四讲方案" |
| **安排线下拜访 / 拜访准备** | **Phase A 线下** | "下周三上门拜访李姐"、"拜访前通知发一下" |
| 会议进行中需要话术辅助 | Phase B 会中 | "客户说太贵了怎么回"、"分析这段对话" |
| 会后跟进客户 / 促单 | Phase C 会后 | "排个跟进计划"、"怎么催单" |
| 给销售会议打分 / 团队排名 | Phase D 考核 | "评估这场会的效果"、"团队排个名" |
| **生成客户材料** | **Phase E 材料生成** | "**给王总做个方案书**"、"**报价单发我**"、"**做个产品介绍 PPT**" |
| **查/排日程、导日历、查冲突** | **销售日历** | "这周有哪些拜访"、"把跟进计划导入日历" |
| **查客户、记沟通、合并去重、超期告警** | **客户跟踪** | "王总档案看一下"、"刚电话沟通了记一下" |
| **客户签了 / 客户跑了** | **成交闭环（v5.3）** | "王总今天签了 18 万"、"李姐说选别家了" |
| **目标多少 / 还差多少 / 达成率** | **业绩看板（v5.3）** | "这个月目标达成到哪了"、"还差多少才完成" |

**歧义默认**：无法判断时询问；meeting-id 目录已存在时读 `state.json` 的 `current_phase` 推进下一阶段。

**双维度 profile 体系（v2.0 新增）**：
- **行业 profile**（`references/profile-*.md`）：决定异议库、合规加严项、话术风格 → default / course-sales / insurance-finance / b2b-saas
- **平台/场景 profile**（`references/platform-*.md`）：决定字幕采集区域（OCR 可选）、入会入口格式、场景特定合规与考核字段语义 → tencent-meeting / zoom / teams / feishu / **offline-visit（v3.0 线下拜访）**

两者可叠加（如 "保险行业 + 腾讯会议"、"课程销售 + 线下拜访"）。无匹配时用 default + generic。

## Step 1: 环境自检（Agent 执行）

**Python 检测**：
- 有 Python 3.8+ → 全部脚本可用，**基础零第三方依赖**（score_meeting / infer_customer / followup_plan / sales_calendar / customer_tracker）
- 无 Python → 降级为纯模板手工执行（`templates/` 复制填写），部署指南见 `references/deployment.md`

**可选依赖**（按需安装）：
```bash
# 字幕采集（可选 OCR 手段之一，任选其一；也可纯手动粘贴/转写文件，无需安装）
pip install rapidocr-onnxruntime        # 推荐，轻量离线（v2.0 起 ocr_enhance.py 支持）
pip install paddleocr paddlepaddle     # 备选
pip install pytesseract pillow         # 备选（需先装 Tesseract 引擎）

# 客户材料生成（generate_materials.py 需要）
pip install python-docx                # Word（方案书/报价单/跟进包）
pip install reportlab                  # PDF（报价单/案例分享/跟进包）
pip install openpyxl                   # Excel（报价单）
pip install python-pptx                # PPT（方案书/产品介绍/案例分享）

# AI 洞察引擎直接生成（ai_insight_engine.py --run，零安装，只需环境变量）
# 不配置则自动降级为提示词模式，数据不发往任何外部 API；MCP 服务与 SQLite 索引均为纯标准库
set DEEPSEEK_API_KEY=sk-xxx            # Windows（可选 DEEPSEEK_BASE_URL / DEEPSEEK_MODEL）
# export DEEPSEEK_API_KEY=sk-xxx       # Linux / macOS
```

**依赖矩阵**（按材料类型）：
| 材料类型 | docx | reportlab | openpyxl | pptx |
|---|---|---|---|---|
| 方案书 | ✓ | — | — | ✓ |
| 报价单 | ✓ | ✓ | ✓ | — |
| 产品介绍 | — | — | — | ✓ |
| 案例分享 | — | ✓ | — | ✓ |
| 跟进材料包 | ✓ | ✓ | — | — |

缺失时返回 `{"error": "需要安装 XXX"}`，不抛异常。

## Step 1.5: 状态管理（跨阶段持久化）

**每会议状态**：每个 meeting 在 `./sales-meetings/<meeting-id>/` 下维护 `state.json`：

```json
{
  "meeting_id": "王总-2026-08-09",
  "current_phase": "B",
  "profile_industry": "b2b-saas",
  "profile_platform": "tencent-meeting",
  "customer_name": "王总",
  "meeting_date": "2026-08-09",
  "phase_a": { "notice_sent": true, "brief_filled": true },
  "phase_b": { "disc_main": "D", "stage": "决策", "redline_count": 0 },
  "phase_c": { "grade": "A", "followup_plan_path": "followups/王总-plan.md" },
  "phase_d": { "score": 78.0, "grade": "B" },
  "phase_e": { "materials_generated": ["方案书.docx", "报价单.pdf"] }
}
```

**跨会议持久层（v3.0 新增，本地 JSON 文本存储）**：
- `./crm/customers.json` — 客户档案库（schema_version=3 + 每客户：DISC/阶段/分级/金额/成交与流失记录/时间线/下次跟进）
- `./sales-calendar/calendar.json` — 销售日历库（五类事件）
- `./crm/quota.json` — 月度业绩目标（v5.3，`{"targets": {"2026-12": 500000}}`）
- 客户库与日历均带 schema 版本迁移链（旧格式自动迁移，迁移前备份 `.bak.<时间戳>` 文本副本）；
  运行期数据目录不入 skill 包（见 `references/customer-tracking.md` / `references/sales-calendar.md` / `references/deal-closing.md`）

## Step 2: Phase A — 会前（通知与备战）

模板在 `templates/`，执行三个动作：

1. **会议通知**：填 `templates/pre-meeting-notice.md`（时间/议题/参会人/会议入口/客户需准备事项/录音告知）。**v2.0**：根据 `profile_platform` 自动选择入口格式（腾讯会议号 / Zoom 链接 / Teams 会议 ID 等）。**线下拜访（v3.0）**：改填 `templates/visit-notice.md`（地址/时长/携带材料/录音同意告知）。
2. **销售简报**：填 `templates/meeting-brief.md`：客户背景、历史接触、本次会议**唯一目标**（下单/约复聊/挖需求）、预案异议 Top3、必问开放式问题 5 个。线下拜访同样适用。
3. **考核预埋**：通知提前小时数、资料是否备齐记入 `state.json`，作为 Phase D 的 `pre.*` 输入。
4. **邀约排期入日历（v3.0）**：确认时间后写入销售日历，会前邀约与会议/拜访自动关联：
```bash
python scripts/sales_calendar.py add --type pre_invite --title "与王总确认演示时间" --date 2026-09-11 --time 10:00 --customer 王总
python scripts/sales_calendar.py add --type meeting_offline --title "上门拜访李姐" --date 2026-09-13 --time 10:00 --duration 90 --customer 李姐 --location "客户公司·国贸中心 32F" --strict
```

**铁律**：通知至少提前 24h；内容含「本次会议将做记录」的告知（合规）；线下拜访录音必须事先征得同意。

## Step 3: Phase B — 会中（实时人性推测辅助）

核心参考：`references/human-nature-model.md`（DISC 词库/购买阶段/异议话术/红线词库）。

**三种输入模式**（按现场条件选，OCR 仅为可选手段之一）：

| 模式 | 用法 | 适用 |
|---|---|---|
| ① 手动粘贴（零依赖，推荐起步） | 把字幕/聊天记录复制给 agent 或 `python scripts/infer_customer.py transcript.txt` | 任何环境 |
| ② 字幕文件模式 | 「字幕→导出」或转写文件落盘，`python scripts/infer_customer.py file.txt --window 30` | 常规会议 |
| ③ 字幕采集模式（可选 OCR） | **v2.0 新版**：`python scripts/ocr_enhance.py --platform tencent-meeting --watch shots/ --out live.txt`<br>**v1.0 兼容**：`python scripts/ocr_capture.py --watch shots/ --out live.txt` | 需要全自动时 |

**线下拜访模式（v3.0，`references/platform-offline-visit.md`）**：无字幕时三选一 —— 手动录入速记 / 粘贴录音转写文本 / 会后补纪要，同样走 `infer_customer.py` 分析（输入格式不变：`销售：`/`客户：` 交替）。拜访结束后用 `templates/visit-minutes.md` 生成拜访纪要（含线下特有的【现场观察】维度）。

**v2.0 字幕采集特性**（ocr_enhance.py，可选 OCR 手段）：
- 多引擎：`--backend auto|rapidocr|paddleocr|tesseract`
- 多平台：`--platform tencent-meeting|zoom|teams|feishu|wechat-work|dingtalk|generic`（自动设置字幕区域）
- 可选 PIL 预处理：`--enhance`（裁剪 + 二值化 + 对比度增强）
- JSON Lines 输出：`--format jsonl`（带时间戳 + 置信度 + 引擎名 + 说话人）
- 说话人自动识别启发式（销售 / 客户 / 未知）

**agent 分析职责**（比脚本更智能的路径）：读对话 → 按 `references/human-nature-model.md` 四层模型推断 → 输出提示卡（格式见 `templates/realtime-hint-card.md`）：客户画像（DISC+沟通策略）、购买阶段、异议+2 条应答话术、成交信号/流失信号、下一步动作、合规告警。

**红线**：客户方说啥都行；销售方（用户自己）的话术建议**不得**触碰 `references/compliance.md` 红线（保本承诺/虚假稀缺/贬低竞品等）。用户发来的自己话术若触线，先警告再给替代说法。

## Step 4: Phase C — 会后（跟进促单）

核心参考：`references/followup-playbook.md`。

1. **30 分钟内**：生成纪要（线上 `templates/meeting-minutes.md` / 线下 `templates/visit-minutes.md`）+ 客户分级（A/B/C/D，分级标准见 playbook 第 1 节，必须写依据）。
2. **2 小时内**：发出感谢+纪要消息（`templates/followup-message.md` 的 T0 模板）。
3. **排跟进计划**：`python scripts/followup_plan.py --grade A --name 王总 --product XX --ics followups/wang.ics` → Markdown 计划 + 日历文件。**v3.0 联动**：`--calendar sales-calendar/calendar.json` 把触点同步进销售日历，`--save-customer 王总` 把分级/下次跟进沉淀进客户档案（两者可独立使用）。
4. **每次触达后**：更新 `followups/<客户>.md` 记录（时间/渠道/反馈/下一步），或直接 `python scripts/customer_tracker.py log --name 王总 --type call --summary "电话确认方案已读" --next-followup 2026-09-15`；到点未成交按 playbook 降级，有进展升级。
5. **促单动作**：按 playbook 第 3 节工具箱（备选成交/行动确认/顾虑显性化/社会认同/真实稀缺），目标明确——**下单**。

## Step 5: Phase D — 考核评定

核心参考：`references/assessment-rubric.md`（评分公式唯一权威来源）。

1. 汇总指标：从 `state.json` + 会中观察 + 跟进记录组装 metrics JSON。
2. 打分：`python scripts/score_meeting.py --metrics m.json` → 总分/等级/维度条/改进建议。
3. 团队排名：`python scripts/score_meeting.py --team metrics_dir/`。
4. 自定义权重：`--weights w.json`（如重会中轻结果）。
5. 考核结论归档到 `sales-meetings/<id>/score-report.md`，C/D 级必须输出复盘要点。

**v2.0 修复**：`_half_up` 负数舍入改为"远离零"（-1.5 → -2，符合中文"四舍五入"约定）。

### 5.1 多格式报告导出（v1.0 起）

把考核结果 / 提示卡 / 跟进计划渲染为可视化报告：

```bash
python scripts/export_reports.py --type score --demo --output exports/张三
python scripts/export_reports.py --type followup --demo
python scripts/export_reports.py --type hint --demo
```

输出格式：Word / PDF / Excel / PPT，中文双字体 + 真表格 + 斑马纹 + 图表字体设置。

## Step 5.5: Phase E — 客户材料生成（v2.0 新增）

**新增的第五阶段**。把客户/产品/会议信息一键渲染为销售常用 5 大材料：

| 材料类型 | 命令 | 输出格式 |
|---|---|---|
| 方案书（产品方案书） | `--type proposal` | Word + PPT |
| 报价单 | `--type quotation` | Word + PDF + Excel |
| 产品介绍 | `--type brochure` | PPT |
| 案例分享 | `--type case_study` | PPT + PDF |
| 跟进材料包 | `--type followup_pack` | Word + PDF |

### 5.5.1 用法示例

**演示模式**（内置示例数据）：
```bash
python scripts/generate_materials.py --type proposal --demo --output exports/王总
python scripts/generate_materials.py --type quotation --demo --output exports/王总
```

**自定义数据**（从 JSON 输入）：
```bash
python scripts/generate_materials.py --type proposal --input data.json --output exports/王总
```

`data.json` 示例结构（见脚本 `_data_*_demo()`）：
```json
{
  "customer_name": "王总",
  "company_name": "示例科技有限公司",
  "product_name": "智能客户管理系统",
  "industry": "电商零售",
  "pain_points": ["线索分散", "跟进混乱", "新人上手慢"],
  "solution": [{"name": "线索池统一", "desc": "全渠道线索自动归集", "value": "效率提升 80%"}],
  "pricing": [{"plan": "标准版", "seats": "10 席", "price": "¥3,800/年", "support": "在线客服"}]
}
```

### 5.5.2 Python 模块调用

```python
from scripts.generate_materials import generate

result = generate(
    material_type="proposal",
    data={
        "customer_name": "王总",
        "product_name": "智能客户管理系统",
        "pain_points": [...],
        "solution": [...],
    },
    output_dir="exports/王总",
)
# 返回 {"results": [{"file": "...", "format": "docx"}, ...], "count": 2}
```

### 5.5.3 与其他阶段联动

- **会前（Phase A）**：根据 `meeting-brief.md` 自动渲染方案书初稿 → `方案书.docx` 给客户预览
- **会中（Phase B）**：识别到客户说「价格」「合同」时自动推荐「报价单」生成
- **会后（Phase C）**：客户分级 + 跟进计划 → 一键生成「跟进材料包」发给客户
- **考核（Phase D）**：考核报告导出（PPT/Word/PDF）+「案例分享」PPT 用于团队复盘

### 5.5.4 模板字段速查

| 字段 | 适用类型 | 说明 |
|---|---|---|
| `customer_name` | 全部 | 客户名（必填） |
| `company_name` | 全部 | 我方公司名 |
| `product_name` | proposal / brochure / quotation / followup_pack | 产品名 |
| `industry` | proposal / brochure / case_study | 行业 |
| `pain_points` | proposal / followup_pack | 客户痛点列表 |
| `solution` | proposal / case_study | 方案模块列表 |
| `implementation` | proposal | 实施阶段列表 |
| `pricing` | proposal / quotation | 报价方案列表 |
| `items` | quotation | 报价单明细 |
| `highlights` | brochure | 核心亮点 |
| `features` | brochure | 功能模块（六宫格） |
| `customers` | brochure | 客户 LOGO 列表 |
| `challenges` | case_study | 客户挑战 |
| `results` | case_study | 数据成效（before/after/change） |
| `testimonial` | case_study | 客户证言 |
| `meeting_summary` | followup_pack | 会议要点 |
| `action_items` | followup_pack | 行动项列表 |

## Step 5.6: 销售日历与客户跟踪（v3.0 双引擎）

两大持久化引擎把单次销售动作沉淀为长期资产。权威规范：`references/sales-calendar.md` / `references/customer-tracking.md`。

### 5.6.1 销售日历（sales_calendar.py）

统一管理五类事件：`pre_invite`（会前邀约）/ `meeting_online`（线上会议）/ `meeting_offline`（线下拜访）/ `followup`（跟进触达）/ `todo`（待办）。

```bash
# 添加（默认仅警告时间冲突，--strict 拒绝；全天事件与同日定时事件不算冲突）
python scripts/sales_calendar.py add --type meeting_offline --title "拜访李姐" --date 2026-09-13 --time 10:00 --duration 90 --customer 李姐 --location "国贸 32F"
# 查询（按客户/类型/时间段/状态；--json 机读）
python scripts/sales_calendar.py list --customer 王总 --from 2026-09-01 --to 2026-09-30
# 跟进计划一键导入（按 playbook 节奏表批量生成触点）
python scripts/sales_calendar.py import-followup --grade A --name 王总 --date 2026-09-10
# 超期检查（每天开工第一件事）
python scripts/sales_calendar.py check
# 完成打卡（幂等）
python scripts/sales_calendar.py done --id evt-xxxx
# ICS 导出（可过滤，可设提醒提前量）
python scripts/sales_calendar.py ics --customer 王总 --output exports/wang.ics
```

**设计要点**：JSON 为单一事实源，ICS 只导出不回读；事件 id 全局唯一（evt-<uuid8>）；同日同时段重叠（区间相交）才判冲突，相切不算；`--demo` 演示不落盘。

### 5.6.2 客户跟踪（customer_tracker.py）

轻量客户档案：基本信息 + DISC 画像 + 购买阶段 + A-D 分级 + 沟通时间线（十二类事件）+ 下次跟进日期 + 状态（active/won/lost/archived）+ 成交/流失记录（v5.3）。

```bash
# 建档（同名拒绝，用 merge 合并重复）
python scripts/customer_tracker.py add --name 王总 --company ABC科技 --grade A --disc D --stage 决策
# 记录一次沟通（不存在自动建档，顺带更新下次跟进）
python scripts/customer_tracker.py log --name 李姐 --type visit --summary "现场签约面谈" --next-followup 2026-09-15
# 成交登记（v5.3）：状态转 won + 成交金额/日期 + 时间线；重复登记幂等
python scripts/customer_tracker.py close --name 王总 --amount 180000 --date 2026-12-01 --note "签三年"
# 流失登记（v5.3）：原因必填，作为丢单复盘依据
python scripts/customer_tracker.py lose --name 李姐 --reason "预算冻结" --date 2026-12-01
# 查看档案（完整时间线） / 列表过滤
python scripts/customer_tracker.py show --name 王总
python scripts/customer_tracker.py list --grade A --overdue
python scripts/customer_tracker.py list --status won
# 跨会议沉淀：导入某场会议的 state.json（platform=offline-visit 自动记为 meeting_offline）
python scripts/customer_tracker.py import-meeting --meeting-id 王总-2026-09-10
# 去重合并（secondary 时间线并入 primary，空字段吸收，下次跟进取较早）
python scripts/customer_tracker.py merge --primary 王总 --secondary 王总-ABC
# 超期告警（active 且 next_followup_date 已过）
python scripts/customer_tracker.py check-overdue
# 合规删除（客户行使删除权，需 --yes 确认）
python scripts/customer_tracker.py delete --name 王总 --yes
```

**设计要点**：`update`/`patch` 仅允许白名单字段（防误写，成交/流失字段只能由 `close`/`lose` 写）；
考核评分（scoring）只追加时间线不覆盖客户分级；v0 旧格式（顶层数组）自动迁移到 v1 并备份原文件；
`close`/`lose` 是状态流转的**唯一入口**——直接 `update --status won` 会缺成交金额与日期，
导致业绩看板与周报统计失真（`audit` 会以 `won_missing_amount`/`won_missing_date` 提示）。

### 5.6.3 工作流自动沉淀（opt-in，--demo 永不写入）

| 命令 | 沉淀内容 | 时间线类型 |
|---|---|---|
| `infer_customer.py X --save-customer 王总` | DISC/阶段/异议/红线 → 同步档案字段 | `analysis` |
| `followup_plan.py ... --save-customer 王总 [--calendar db]` | 分级/下次跟进 + 计划文件路径；触点同步日历 | `followup_plan` / 日历 `followup` 事件 |
| `score_meeting.py --metrics m.json --save-customer 王总` | 考核总分/等级（不覆盖分级） | `scoring` |
| `generate_materials.py ... --save-customer 王总` | 材料类型与文件清单 | `materials` |
| `customer_tracker.py import-meeting --meeting-id X` | state.json 汇总（画像+分级+考核） | `meeting_online` / `meeting_offline` |
| `customer_tracker.py close/lose`（v5.3） | 成交金额/日期 或 流失原因/日期 + 状态流转 | `deal_won` / `deal_lost` |

## Step 5.7: MCP 服务、AI 洞察与经营分析（v5.0 新增，v5.1 扩展）

### 5.7.1 MCP stdio 服务（mcp_server.py）

把全部脚本能力协议化，供 MCP 客户端直接调用（JSON-RPC 2.0 over stdio，Content-Length 帧）。

```bash
# 安装自检（输出工具清单 JSON，不发协议帧）
python scripts/mcp_server.py --check
# 客户端配置示例（stdio 拉起，路径可按需覆盖）
python scripts/mcp_server.py --crm crm/customers.json --calendar sales-calendar/calendar.json
```

35 个工具分组：`check_environment`；客户库 `crm_list/show/add/log/update/merge/overdue/delete`；
成交 `crm_close/crm_lose`（v5.3）；经营决策 `crm_forecast/crm_audit/daily_brief/weekly_review/quota_board`；
日历 `calendar_add/list/done/check/import_followup/export_ics/followup_sync`；
分析 `infer_customer/score_meeting/followup_plan`；材料 `generate_materials/export_report`；
AI `ai_list_templates/ai_build_prompt/ai_generate`；索引 `index_rebuild/index_query/index_stats`；
数据安全 `crm_backup`（create/list/restore）。

**安全默认**：脚本内部 print 一律被 `_silent` 吞掉不污染协议帧；`crm_delete` 必须显式 `confirm=true`；
`generate_materials` 必须显式 `data/input_path` 或 `use_demo=true`；`index_query` 仅允许单条 SELECT/WITH；
`quota_board` 的 `action=set` 才写配置，`show` 与 `--target` 试算均只读。

### 5.7.2 AI 洞察引擎（ai_insight_engine.py）

七类模板把"由 agent 完成的智能提取/总结/研判"沉淀为可复用提示词，可选调用 DeepSeek 直接生成。

| 模板 | 阶段 | 用途 |
|---|---|---|
| `hint-card` | Phase B | 转录/速记 → 完整应答提示卡 |
| `objection-response` | Phase B | 客户异议原话 → 3 条合规应答话术 + 追问 |
| `minutes` | Phase C | 转录/速记 → 纪要（线下拜访自动追加【现场观察】） |
| `profile-synthesis` | CRM | 客户档案 JSON → 分级复核/流失风险/跟进策略 |
| `week-review` | Phase C/D | 日历+时间线+评分 → 周复盘报告 |
| `lost-review` | Phase C/D | 丢单/停滞材料 → 根因归因、可挽回性与预防清单 |
| `expansion-plan` | CRM | 老客户档案+交付记录 → 增购/转介绍机会与话术 |

```bash
python scripts/ai_insight_engine.py --list-templates
# 默认模式：只输出渲染好的 system+user 提示词（零网络、零依赖），交给当前 agent 使用
python scripts/ai_insight_engine.py --template objection-response --text "客户：太贵了"
# 生成模式：需环境变量 DEEPSEEK_API_KEY（可选 DEEPSEEK_BASE_URL/DEEPSEEK_MODEL）
python scripts/ai_insight_engine.py --template minutes --input transcript.txt --run --output minutes.md
```

**降级纪律**：无 key 或 API 失败时静默降级回提示词模式（stderr 说明，stdout 仍是干净结果），
流程不中断；客户数据只有在显式 `--run` 且配置了 key 时才发往模型 API。提示词内置合规红线
（保本承诺/虚假稀缺/伪造资质/贬低竞品禁用）。

### 5.7.3 SQLite 派生索引（data_index.py）

只读分析层：从 `crm/customers.json` + `sales-calendar/calendar.json` 单向构建 `crm/sales_index.db`
（三表：customers / timeline_events / calendar_events + meta）。**索引是派生物**：源 JSON 更新后
按 mtime 自动重建，坏了直接删掉重建即可，绝不影响事实源；索引文件在运行期目录，不入 skill 包。

```bash
python scripts/data_index.py rebuild                    # 全量重建
python scripts/data_index.py tables                     # 查看表结构
python scripts/data_index.py query --sql "SELECT c.name, COUNT(t.date) AS touches FROM customers c LEFT JOIN timeline_events t ON t.customer_id=c.id GROUP BY c.name"
python scripts/data_index.py stats                      # 经营快照（分级/阶段/超期/近7天活动/管道加权）
```

仅允许单条 SELECT/WITH 查询（写语句与多语句被拒绝），返回行数上限 5000。customers 表包含
`deal_amount`、`expected_close`，`stats` 额外输出管道金额、加权预测、分阶段与分月汇总。
数据量在百级客户/千级事件时直接用 JSON 即可；需要跨表聚合、漏斗统计时再启用索引。

### 5.7.4 经营决策三件套（v5.1 新增）

```bash
# 1) 加权销售预测：管道金额/加权金额/覆盖率/分阶段/分月/Top10
python scripts/customer_tracker.py forecast --json
# 先给客户补金额与预计成交日（也可在 add 时直接传）
python scripts/customer_tracker.py update --name 王总 --amount 180000 --expected-close 2026-10-30

# 2) 数据质量审计：缺字段/超期/静默/重复候选 + 健康分（只提示不改数据）
python scripts/customer_tracker.py audit --stale-days 30
python scripts/customer_tracker.py audit --json

# 3) 每日作战简报：客户库 + 销售日历 → 按优先级排序的今日行动清单
python scripts/daily_brief.py --days 3
python scripts/daily_brief.py --now 2026-10-21 --json
```

预测口径必须向用户说明：**只统计 active 客户**，概率优先取购买阶段（认知10/兴趣25/比较50/
决策75/行动90），无阶段按分级（A70/B40/C20/D5），均缺省 10%；金额缺失客户不参与加权，
单独列入"未填金额"提醒。预测是管理参考，不是对客户的承诺。

MCP 对应工具：`crm_forecast` / `crm_audit` / `daily_brief`（均支持 `now` 参数复现历史快照；
前两者支持 `format=text`，简报默认返回结构化 JSON）。

第四件套是 v5.3 的**业绩目标看板**（`quota_board.py`，目标 vs 实际），见 Step 5.9.2。

## Step 5.8: 跟进同步、销售周报与数据备份（v5.2 新增）

### 5.8.1 跟进同步（followup_sync.py）

客户档案的 `next_followup_date` 只是字段，不会自己出现在日历里，也不会被 `calendar check`
提醒。本脚本把它幂等地物化为日历事件，打通"档案 → 日历 → 提醒/ICS"：

```bash
python scripts/followup_sync.py --days 7              # 同步未来 7 天
python scripts/followup_sync.py --only-overdue        # 只补已超期的
python scripts/followup_sync.py --dry-run --json      # 先预演，给用户确认
```

必须向用户说明的规则：

- 同一客户 + 同一日期已有未完成 `followup` → 跳过，重复执行不会重复建；
- **超期项落到今天补做**，事件备注保留"原定 YYYY-MM-DD，已超期 N 天"，不会往过去写事件；
- **只加不删**：客户改期后旧事件不自动删除，需要时用 `sales_calendar.py done` 或手工改期；
- `--strict` 时时间冲突跳过该条；默认冲突只提示仍写入。

### 5.8.2 销售周报（weekly_review.py）

`daily_brief` 回答"今天做什么"，周报回答"这周发生了什么、下周怎么打"：

```bash
python scripts/weekly_review.py                        # 终端摘要 + 建议动作
python scripts/weekly_review.py --days 14 --json       # 机读（含 markdown 字段）
python scripts/weekly_review.py --out exports/week.md  # 完整 Markdown 周报
```

固定七章：本周概览 / 客户触达 / 会议与拜访 / 成单与流失 / 风险与数据质量 / 下周计划 /
建议动作。口径必须如实转述：

- 新增客户按 `created_at`；成交/流失**优先按 `close`/`lose` 登记的 `won_date`/`lost_date` 归属**（v5.3），
  缺失才退回 `updated_at` 并在明细标注"按更新时间近似"；
- 管道金额与加权金额是**当前快照**，不做周初差值；
- 触达按时间线事件日期统计，会议按日历事件统计；无记录就是最重要的信号，别粉饰。

### 5.8.3 数据备份与恢复（crm_backup.py）

客户库与日历是本地 JSON 事实源，误删/误合并不可逆，备份链路是底线能力：

```bash
python scripts/crm_backup.py create                     # 打包 crm/ + sales-calendar/ + followups/
python scripts/crm_backup.py list
python scripts/crm_backup.py restore --file backups/crm-backup-20261202-101500.zip --dry-run
python scripts/crm_backup.py restore --file <zip> --yes
```

安全约束（必须保留，不要"优化"掉）：只恢复 `crm/` `sales-calendar/` `followups/`
`sales-meetings/` 白名单目录；拒绝绝对路径、盘符与 `..` 穿越；manifest 的 SHA256 对不上
整体拒绝；恢复前默认自动打 `crm-backup-prerestore-*.zip`；**只覆盖不删除**。
备份包是 zip，属上传排除物，不要放进技能包。

## Step 5.9: 成交闭环与业绩看板（v5.3 新增）

前三层是"经营客户"，这一层回答"**这个月到底完成了多少**"。权威口径：`references/deal-closing.md`。

### 5.9.1 成交/流失登记（customer_tracker.py close / lose）

```bash
# 成交：金额缺省复用档案预计金额；都没有则报错（不允许 0 元入账）
python scripts/customer_tracker.py close --name 王总 --amount 180000 --date 2026-12-01 --note "签三年"
# 流失：原因必填，是丢单复盘的依据
python scripts/customer_tracker.py lose --name 李姐 --reason "预算冻结" --date 2026-12-01
# 机读
python scripts/customer_tracker.py close --name 王总 --json
```

写入的字段（schema v3 新增）：`won_amount` / `won_date` / `lost_reason` / `lost_date`，
并追加时间线 `deal_won` / `deal_lost`。规则：

- **幂等**：同客户、同金额、同日期、无备注的重复登记不会重复追加时间线；
- **互斥**：`close` 会清空流失字段，`lose` 会清空成交字段；
- **清理**：登记后清空 `next_followup_date`（不再进超期清单）；续费/回款需重新排期；
- **唯一入口**：不要用 `update --status won` 代替 `close`，否则业绩统计缺金额与成交日。

### 5.9.2 业绩目标看板（quota_board.py）

```bash
python scripts/quota_board.py set --month 2026-12 --target 500000   # 写目标（crm/quota.json）
python scripts/quota_board.py                                       # 看本月
python scripts/quota_board.py --month 2026-12 --json
python scripts/quota_board.py --target 300000                       # 临时试算，不写配置
```

输出：目标 / 已成交 / 达成率 / 缺口 / 日均需求 / 本月加权机会 / 预计达成 / 状态
（`已达成`·`达成在望`·`有风险`·`明显落后`）/ 成交明细（标注近似日期）/ 待落地 Top10 / 建议动作。

必须向用户说明的口径：

- 已成交是**事实**（`won_date` 归属目标月），加权是**概率**，两者不可混为一谈；
- 预计达成 = 已成交 + 本月加权机会，是"如果都按概率推进"的管理参考，不是承诺；
- 没填 `expected_close` 的在跟客户不会进本月看板，会单列提醒补齐；
- 历史只改过 `status=won` 的旧数据按 `updated_at` 近似归属，建议用 `close --date` 补登。

MCP 对应工具：`crm_close` / `crm_lose` / `quota_board`（`action=set` 才写目标）。

## Step 6: 结构化输出（每次执行后）

1. **当前阶段与 meeting-id**
2. **本次摘要**（做了什么、关键结论：客户类型/分级/分数/材料文件清单）
3. **产出文件清单**（路径+用途）
4. **待用户决策项**（分级确认、发送前预览、权重调整）
5. **下一步建议**（下一阶段入口提示词）

## 合规底线（任何时候不得突破）

- 录音/转写/字幕采集前确认已告知参会人并取得同意（Phase A 通知里预埋）
- 话术建议永不触碰：收益承诺、虚假稀缺、伪造资质、贬低竞品（完整清单 `references/compliance.md`）
- 客户数据本地存储，不上传第三方；敏感行业（保险/金融）按对应 profile 加严
- 客户材料生成严格按真实数据，禁止虚构案例 / 伪造价格 / 承诺未排期功能

## 故障排查速查

| 症状 | 原因 | 解决 |
|------|------|------|
| `infer_customer.py` 输出「关键词不足」 | 客户发言太少 | 引导客户多表达，或扩大 `--window` |
| `score_meeting.py` 输出异常警告 | 输入数据明显不合理 | 检查 metrics JSON 中的数值 |
| `followup_plan.py` 日期与预期不符 | 周末自动跳过 | 用 `--no-skip-weekends` 关闭 |
| 字幕采集结果为空 | 截图质量或 OCR 后端未安装 | 先用 `--demo` 确认脚本正常，再检查 OCR 后端；或改用手动粘贴/转写文件模式 |
| 脚本报编码错误 | Windows 控制台编码问题 | 脚本已内置 `reconfigure(encoding='utf-8')`，用 `--json` 输出绕过 |
| meeting-id 不明确 | 用户未指定 | 按 `客户名-日期` 自动生成 |
| `generate_materials.py` 报错"需要安装 XXX" | 缺少对应依赖 | 按提示 `pip install python-docx` 等 |
| `sales_calendar.py add` 被拒（--strict） | 同日同时段已有安排 | 换时间，或去掉 `--strict` 改为冲突警告 |
| `customer_tracker.py add` 返回 2 | 同名客户已存在 | 确认是否同一人 → `merge` 合并；否则改名重建 |
| 日历/客户库 JSON 损坏 | 手工编辑出错 | 迁移备份 `.bak.<ts>` 可恢复；或按 `--db`/`--crm` 重建 |
| 考核字段线下含义不明（如 camera_ok） | 线下拜访场景 | 按 `platform-offline-visit.md` 字段映射表填写 |
| `export_score_to_ppt` 报"metrics 列表为空" | 空列表传参 | 已修复 BUG-001：返回 `{"error": "..."}` |
| `followup_plan.py` RRULE 无限循环警告 | 无 COUNT/UNTIL | 已修复 BUG-004：加 `COUNT=12` |
| `export_reports.main()` 报 `UnboundLocalError: datetime` | 局部变量遮蔽 | 已修复 BUG-006：移除 main() 内多余 `import datetime` |
| MCP 客户端连不上 / 无响应 | 依赖或路径问题 | 先跑 `python -B scripts/mcp_server.py --check` 自检；确认客户端以 stdio 拉起且未手工占用 stdin |
| `ai_generate` 返回 `degraded: true` | 未配置 DEEPSEEK_API_KEY 或 API 失败 | 属预期降级：拿返回的 prompt 交给当前 agent 完成，或配置 key 后重试 |
| `index_query` 报"仅允许 SELECT/WITH" | 传了写语句/多语句 | 索引为只读分析层；改数据走 crm_*/calendar_* 工具或 CLI，再 `index_rebuild` |
| `data_index.py stats` 数据像旧的 | 源 JSON 已变但索引未刷新 | ensure_index 按 mtime 自动重建；仍异常手动 `rebuild` 或直接删 `crm/sales_index.db` |
| `forecast` 加权金额为 0 / 覆盖率低 | 客户未填金额或预计成交日 | 先 `update --amount ... --expected-close ...`；A/B 客户可用 `audit` 的 `missing_amount` 定位 |
| `audit` 报 `duplicate_candidate` | 客户名/电话高度相似 | 人工确认是否同一人 → `merge --primary ... --secondary ...`；勿直接删除 |
| 客户库加载后提示迁移 v2 | v5.0 旧库自动升级 | 正常行为：迁移前保留 `.bak.<时间戳>` 文本备份，新增字段默认 0/空，可原样回退 |
| PDF 材料未生成 | 未安装可选依赖 reportlab | 按提示 `pip install reportlab`；未安装时其余格式正常生成，测试自动跳过 PDF 用例 |
| `close` 报"成交金额必须大于 0" | 未传 `--amount` 且档案没有预计金额 | 用 `--amount` 指定实际签约金额；0 元成交不允许入账 |
| `lose` 报"流失原因必填" | `--reason` 为空 | 补原因（预算冻结/选竞品/需求取消…），这是复盘依据 |
| 业绩看板显示"未设目标" | `crm/quota.json` 没有该月目标 | `quota_board.py set --month YYYY-MM --target 金额`；或 `--target` 临时试算 |
| 看板已成交金额偏低 | 历史数据只改过 status，缺 `won_date` | 用 `close --name X --amount N --date YYYY-MM-DD` 补登（幂等，不会重复记账） |
| 看板"待落地机会"为空 | 在跟客户没填 `expected_close` | `update --expected-close YYYY-MM-DD` 补齐；看板会单列未填数量 |
| 周报成交日期标注"近似" | 该客户没走 `close` 登记 | 正常提示：按 `updated_at` 近似；补登成交日后自动改为真实日期 |
| 上传包被判解析失败 | 目录多了一层或混入 `tests/` `tools/` | 用 `tools/build_skill.py` 出包（白名单 + zip 复验），别手工压缩整个目录 |
| 报「未找到 SKILL.md，请确保该路径文件存在」 | ① zip 里 `SKILL.md` 不在解析器找的那一层；② 按路径导入时选到了父目录；③ 手工压缩导致层级打平 | 改用 `--layout flat` 的包（`SKILL.md` 在 zip 根目录）或 `--layout folder`（`{name}/SKILL.md`）二选一重传；按路径导入请选解包目录 `crm-sales-support/`（其下必须直接是 `SKILL.md`） |

## v5.3.0 更新日志（2026-12-02）

**主题：成交闭环 + 业绩目标 + 交付规范**。v5.2 之前只能"预测能成多少"，无法登记"已经成了多少"；
本版补上成交/流失登记与目标达成看板，并按 WorkBuddy 技能规范重整包结构。

### 新增能力
- 💰 **成交登记**（`customer_tracker.py close`）：status→won，落 `won_amount`/`won_date`，追加 `deal_won`；
  金额缺省复用档案预计金额、皆空报错（拒绝 0 元成交）；同金额同日期重复登记幂等；
  成交后清空下次跟进（不再进超期清单）
- 📉 **流失登记**（`customer_tracker.py lose`）：原因必填，落 `lost_reason`/`lost_date`，追加 `deal_lost`；
  登记后清空成交字段与下次跟进
- 🎯 **业绩目标看板**（`scripts/quota_board.py`）：`set` 写月目标（`crm/quota.json`）、`show` 看板；
  输出目标/已成交/达成率/缺口/日均需求/本月加权机会/预计达成/状态/成交明细/建议动作；
  `--target` 支持临时试算不写配置
- 📅 **统计口径修正**：`weekly_review` 成交归属优先 `won_date`/`lost_date`（缺失才退回
  `updated_at` 并标注近似）；`forecast` 已成交金额改用 `won_amount` 并输出成交/流失单数；
  `audit` 新增 `won_missing_amount` / `won_missing_date`
- 🔌 **MCP 32→35**：`crm_close` / `crm_lose` / `quota_board`
- 📦 **包结构按规范重整**：只保留 `SKILL.md + references/ + scripts/ + templates/`；
  原顶层 `profiles/` 的行业 profile 改为 `references/profile-*.md`、平台 profile 改为
  `references/platform-*.md`，原 `samples/` 改为 `references/sample_*`
  （全部扁平在 references/ 下，保持两层目录深）；
  `tests/`、`tools/` 定位为开发资产，不进上传包
- 🛠 **打包链路加固**：`validate_skill.py` 增加规范外顶层条目提示、MCP 工具数与 SKILL.md
  声明一致性校验；`build_skill.py` 改白名单出包并**读回 zip 复验**（根目录/必需文件/规范外路径），
  复验失败自动删除产物

### 数据与兼容
- ✅ `CURRENT_SCHEMA = 3`：v2 → v3 迁移链只补 `won_amount/won_date/lost_reason/lost_date` 默认值，
  旧库加载即升级并保留 `.bak.<时间戳>` 备份
- ✅ 旧 CLI、旧 MCP 工具、日历库格式零变化；未使用成交登记的老数据按 `updated_at` 近似归属
- ⚠️ `update --status won` 仍可用但**不落成交金额/日期**，业绩与周报口径会打折，`audit` 会提示

### 测试与交付
- ✅ 新增 `tests/test_v530.py`：成交/流失登记与幂等、schema 3 迁移、目标看板口径、
  周报成交归属、MCP 35 工具一致性、包结构白名单
- ✅ 全套测试通过；`tools/validate_skill.py` 0 错误；`build_skill.py` 产出经 zip 复验

## v5.2.0 更新日志（2026-12-02）

**主题：补齐"数据闭环"与"上传规范"**。新增跟进同步、销售周报、数据备份/恢复三个脚本，
MCP 扩到 32 工具；同时按 WorkBuddy 技能规范补齐 frontmatter 必填项、双语示例与上传自检。

### 新增能力
- 🔁 **跟进同步**（`followup_sync.py`）：`next_followup_date` → 日历 followup 事件；按客户+日期去重，
  超期项落到今天并保留原定日期，`--dry-run/--strict/--json` 齐备；只读客户库，不改档案
- 📊 **销售周报**（`weekly_review.py`）：七章 Markdown + `--json`；触达/会议/成单/风险/下周计划/建议动作；
  明确标注"成交归属为近似值、管道为当前快照"
- 🛡 **备份与恢复**（`crm_backup.py`）：zip + manifest（大小/SHA256）；create/list/restore；
  zip-slip 与哈希校验、白名单目录、恢复前安全备份、只覆盖不删除
- 🔌 **MCP 29→32**：`followup_sync` / `weekly_review` / `crm_backup`（restore 需 `confirm=true`，支持 dry_run）
- 📦 **规范合规**：frontmatter 补 `author`、`examples_zh`、`examples_en`；新增
  `tools/validate_skill.py`（必填字段/目录/二进制污染/JSON/语法自检）与 `tools/build_skill.py`（按 skill 名打 zip）
- 📚 **新增参考**：`references/data-ops.md`（同步/周报/备份的口径与安全边界）

### 兼容性
- ✅ 三个新脚本独立运行，不改动客户库/日历 schema，旧 CLI 与 MCP 旧工具零变化
- ✅ 备份包默认落在 `backups/`，已在 `gitignore_rules.txt` 中排除，不会混入技能包
- ✅ `weekly_review` 与 `followup_sync` 只读客户库；唯一写入是 `followup_sync` 追加日历事件

### 测试与交付
- ✅ 新增 `tests/test_v520.py`：同步幂等/超期改期/窗口过滤、周报口径与空数据、备份往返与
  zip-slip/哈希篡改拒绝、MCP 工具规格一致性
- ✅ 全套测试 317 → 350+，跑完零产物；`tools/validate_skill.py` 上传前一键过检

## v5.1.0 更新日志（2026-10-21）

**主题：从"记录客户"升级到"经营决策"**。补齐销售预测、数据质量与每日行动三个决策层能力，并扩展 MCP/AI/索引；客户库 schema 1→2 自动迁移，旧 CLI 全部保持可用。

### 新增能力
- 💰 **销售预测**（`customer_tracker.py forecast`）：客户档案新增 `deal_amount` / `expected_close`；阶段概率优先、分级概率兜底；输出管道金额、加权金额、覆盖率、分阶段/分级/成交月、重点机会 Top10 与未填金额客户清单
- 🔍 **数据质量审计**（`customer_tracker.py audit`）：9 类问题（缺分级/联系方式/下次跟进/金额、超期、非法日期、长期静默、重复候选），健康分 = 100 − 高×8 − 中×4 − 低×1；只提示不修改
- 🌅 **每日作战简报**（`daily_brief.py`）：合并客户库与销售日历，按高/中/低优先级输出超期跟进、今日日程、近期跟进、未排跟进、风险与机会 Top3；`--json` 可接入自动化
- 🔌 **MCP 26→29 工具**：新增 `crm_forecast` / `crm_audit` / `daily_brief`；`crm_add` 支持金额与成交日
- 🤖 **AI 5→7 模板**：新增 `lost-review`（丢单/停滞复盘）与 `expansion-plan`（老客户增购/转介绍）
- 🗄 **索引 schema 2**：customers 表新增金额与成交日；`stats` 输出管道金额、加权预测、分阶段与分月汇总；缺 `id` 的记录按序号兜底，避免主键冲突静默丢行

### 数据与兼容
- ✅ `CURRENT_SCHEMA = 2`：v0 顶层数组 → v1 → v2 迁移链；加载时自动补齐金额/成交日并保留 `.bak.<时间戳>` 备份
- ✅ `add`/`update` 新增 `--amount`/`--expected-close`（金额非负、日期校验）；`update --amount 0` 可清空金额
- ✅ 现有 CLI 参数、函数签名、日历库格式不变；未填金额的旧客户不参与加权预测，不影响其他功能

### BUG 修复
- 🐛 `followup_plan.py --demo` 仍会写 `followups/示例客户-plan.md`，违反"演示零落盘"：改为只打印示例（显式 `--ics` 除外），测试后不再残留运行期目录
- 🐛 `data_index.py` 对缺 `id` 的客户全部落入空主键，`INSERT OR REPLACE` 导致只保留最后一行：改为按序号生成 `cus-anon-<n>` 兜底

### 测试与交付
- ✅ 新增 `tests/test_v510.py` 覆盖预测口径、审计规则、简报排序、schema 迁移与文档版本链
- ✅ MCP 子进程测试新增 `crm_forecast`/`crm_audit`/`daily_brief` 端到端调用
- ✅ PDF 相关用例在缺少可选依赖 `reportlab` 时自动跳过，不再出现"环境缺库=测试失败"的假红灯
- ✅ 全套 312 passed / 8 skipped（PDF 用例在缺 `reportlab`/`pdfplumber` 时跳过）；跑完测试零产物，可直接上传

## v5.0.0 更新日志（2026-10-04）

**主题：能力协议化与分析层升级**。新增 MCP stdio 服务、AI 洞察引擎、SQLite 派生索引三大能力，并对全部既有脚本做一轮审查加固。数据格式与 CLI 完全向后兼容，零迁移成本。

### 新增能力
- 🔌 **MCP stdio 服务**（`scripts/mcp_server.py`，26 工具）：JSON-RPC 2.0 over Content-Length 帧；环境/客户库(9)/日历(6)/分析(3)/材料(2)/AI(3)/索引(3) 全协议化；handler 在 `_silent` 上下文执行防 stdout 污染协议帧；工具异常统一转 isError 不打断服务；`--check` 安装自检；`crm_delete` 需 `confirm=true`，`index_query` 仅读
- 🤖 **AI 洞察引擎**（`scripts/ai_insight_engine.py`，5 模板）：hint-card / objection-response / minutes（线下追加【现场观察】）/ profile-synthesis / week-review；默认零网络输出提示词，配置 `DEEPSEEK_API_KEY` 可 `--run` 直接生成，无 key/失败静默降级；提示词内置合规红线与"待确认不猜测"纪律；超长输入截断保护
- 🗄 **SQLite 派生索引**（`scripts/data_index.py`）：customers/timeline_events/calendar_events 三表 + meta；按源 JSON mtime 自动重建（`ensure_index`）；只读查询守卫（单条 SELECT/WITH、行数上限）；`stats` 经营快照（分级/阶段/超期/近 7 天活动/触达 Top）；`--demo` 用临时库不落盘。定位修正：v3.0 "不采用 SQLite"针对的是**事实存储**，v5.0 的 SQLite 仅为运行期目录里的**可丢弃派生物**，JSON 仍是唯一事实源，上传交付仍零二进制
- 🛡 **原子存储层**（`scripts/atomic_json.py`）：tmp→fsync→滚动 `.bak`→`os.replace` 原子落盘 + best-effort 跨进程文件锁（fcntl/msvcrt，失败降级无锁），两个 JSON 库的 `save_store` 全部切换，崩溃/断电不再损坏数据

### 脚本审查修复（本次全量审计）
- 🐛 **存储**：customer_tracker 迁移备份原为 `os.replace` 改名（等于删原件）→ 改 `copyfile` 文本副本；每次加载无条件补齐缺失字段，半损坏记录不再 KeyError；sales_calendar 新增 `_repair_event` 同样加载即修复；`overdue_events` 坏日期记录跳过不阻断；`_event_start_minutes` 兼容 `HH:MM:SS` 与坏时长
- 🐛 **分析/输出**：`infer_customer.format_card` 自定义词库建议项越界 IndexError；`score_meeting.format_team` 空数据守卫；材料构建缺字段由裸 traceback 改为 `{"error": "输入数据缺少必要字段…"}`（`_safe_build`）；`export_reports` 提示卡 PDF 导出丢失 warning 区块、评分 JSON 二次评估丢字段两处修复
- 🐛 **OCR**：rapidocr/paddle 构造异常视为后端不可用继续降级（不再崩溃）；移除未实现的 baidu/tencent 伪后端选项；图片句柄 with 管理不再泄漏；CLI 层识别失败返回 exit 2 而非 traceback
- 🧹 **一致性**：全部脚本 stderr `reconfigure(utf-8)`；面向流程的"已沉淀/已同步"类提示统一改走 stderr，`--json` 的 stdout 保持纯净

### 兼容性
- ✅ 数据格式不变：`crm/customers.json`、`sales-calendar/calendar.json` schema 与 v3/v4 一致（新增的仅是原子写与更激进的加载修复）
- ✅ 全部既有 CLI 命令、模块函数签名不变；profiles/templates/references 不变
- ✅ MCP / AI 引擎 / 索引均为增量文件（`mcp_server.py` / `ai_insight_engine.py` / `data_index.py` / `atomic_json.py`），不使用即零影响

### 测试
- ✅ 新增 `tests/test_v500.py`（存储原子性/加载修复/回归 + AI 引擎 + 索引层）与 `tests/test_mcp_server.py`（真实子进程 stdio 端到端：initialize/tools/list/tools/call、_silent 防污染、只读/确认守卫）
- ✅ 全套 280 passed（207 → 280，新增 73 个 v5.0 测试）；跑完测试零产物（无 `.pyc`/`__pycache__`/`.pytest_cache`/`.db`/运行期目录），可直接上传

## v4.0.0 更新日志（2026-09-10）

**主题：品牌与定位迁移 —— 从「OCR 销售支持」升级为「CRM 销售支持与客户管理系统」**。OCR 字幕识别降级为会中信息录入的可选手段之一，CRM（客户档案 + 销售日历 + 流程自动化）成为核心定位。

### 定位迁移
- 🔄 **品牌迁移**：`name: ocr-sales-support → crm-sales-support`；`display_name: OCR 销售支持 → CRM 销售支持`；description/tags/触发词全面围绕 CRM 语义（客户管理/客户档案/销售跟进/销售日历），保留腾讯会议、线下拜访等场景触发能力
- 🔄 **OCR 降级**：OCR 字幕识别从「核心卖点」降级为「会中信息录入的可选手段之一」，与手动粘贴/转写文件/线下速记并列；脚本文件名保留 `ocr_capture.py`/`ocr_enhance.py`（兼容旧部署与既有测试）
- 🔄 **文档迁移**：SKILL.md / README.md / references / profiles 中所有以 OCR 为核心的定位表述统一改为 CRM 核心表述

### 兼容性（零迁移成本）
- ✅ 数据格式不变：`crm/customers.json`、`sales-calendar/calendar.json` schema 与 v3.0 完全一致
- ✅ 脚本 API 不变：所有命令行参数、模块函数签名与 v3.0 一致
- ✅ profiles/templates/references 内容不变（仅定位表述更新）
- ✅ 目录名保留 `tencent-meeting-OCR`（兼容旧部署路径）

### 测试
- ✅ 新增品牌守卫测试：断言 SKILL.md name 为 `crm-sales-support`、标题含「CRM」、OCR 不作为核心定位词
- ✅ 全套 202+ passed；跑完测试零产物

## v3.0.0 更新日志（2026-09-10）

**主题：从「单场会议辅助」升级为「跨会议销售经营」**。新增销售日历与客户跟踪双引擎，销售跟踪场景从线上会议扩展到线下拜访。

### 新增能力
- ✨ **销售日历**（`scripts/sales_calendar.py`）：五类事件统一排期（会前邀约/线上会议/线下拜访/跟进触达/待办）；时间区间重叠冲突检测（`--strict` 拒绝 / 默认警告）；按客户/类型/时间段/状态查询（`--json` 机读）；超期提醒（`check`）；ICS 导出（RFC 5545 折叠 + UID 唯一 + 自定义提醒提前量）；`import-followup` 按 playbook 节奏表批量导入触点；中文类型别名（如 `--type 线下拜访`）
- ✨ **客户跟踪**（`scripts/customer_tracker.py`）：轻量客户档案（基本信息/DISC/阶段/A-D 分级/十类时间线事件/下次跟进/状态）；`add/show/list/update/log/merge/check-overdue/import-meeting/delete` 九个子命令；去重合并（时间线并入 + 空字段吸收 + 下次跟进取较早）；超期告警（仅 active）；合规删除（`--yes`）；v0 旧格式自动迁移 + `.bak` 文本备份
- ✨ **线下拜访场景**（`references/platform-offline-visit.md` + `templates/visit-notice.md` + `templates/visit-minutes.md`）：手动速记/录音转写/会后补纪要三种输入复用 `infer_customer.py` 全部分析能力；考核字段语义映射表（camera_ok→职业形象等，不改核心脚本）；线下合规加严（录音告知/信息最小化/保险双录）
- ✨ **Phase A→E 自动沉淀**：`infer_customer` / `followup_plan` / `score_meeting` / `generate_materials` 新增 `--save-customer <客户名>` + `--crm <路径>`（opt-in，`--demo` 永不写入）；`followup_plan` 另支持 `--calendar <db>` 把触点同步日历
- ✨ **样例数据**：`references/sample_calendar.json`（五类事件各一）/ `references/sample_customers.json`（两份完整档案）
- ✨ **新 references**：`sales-calendar.md`（日历数据模型/冲突规则/联动纪律）、`customer-tracking.md`（档案模型/沉淀表/流转/去重/隐私）；`compliance.md` 增补存储路径与线下加严项、`followup-playbook.md` 增补联动参数与一致性守则、`deployment.md` 增补双引擎用法

### 设计决策（主动补充项）
- **存储选 JSON 而非 SQLite**：WorkBuddy 禁二进制，`.db` 文件会被拒；JSON 纯文本可 diff 可备份，量级（百级客户/千级事件）下性能足够
- **schema_version + 迁移链**：`_MIGRATIONS` 钩子逐级升版，迁移前备份原文件；旧 v0 格式（顶层数组）兼容加载
- **单一事实源**：JSON 为源，ICS 只导出不回读（避免双向同步冲突）；日历与档案通过 `--calendar`/`--save-customer` 参数单向联动
- **依赖方向**：`sales_calendar` → `followup_plan` 单向复用节奏表与 ICS 工具；其余脚本函数内延迟 import，无循环依赖
- **线下评分不改核心**：考核字段语义映射放在 profile，核心脚本保持行业中立、平台中立
- **隐私合规**：本地存储不外传；`delete --yes` 支持被遗忘权；PATCHABLE 白名单防误写；敏感行业按 profile 加严

### BUG 修复（v3.0 开发中发现）
- 🐛 **BUG-011** 子命令 CLI 的 `--db`/`--crm` 原先只挂在主 parser，放在子命令之后会被 argparse 拒绝（unrecognized arguments）。**修复**：主/子 parser 共享 common（`parents` + `default=argparse.SUPPRESS`），子命令前后均可传
- 🐛 **BUG-012** 双向别名表（`TYPE_LABEL`/`TIMELINE_LABEL`）反查用 `.get(key, key)` 会把英文枚举键误映射成中文标签，导致 `add --type meeting_offline` 误报「未知事件类型」。**修复**：先按英文枚举直查，未命中再反查中文；`TIMELINE_LABEL` 补齐中文反查

### 测试
- ✅ 新增 `tests/test_v300.py` 72 个测试：双引擎存储/冲突/过滤/超期/ICS/迁移/合并/删除/CLI 全覆盖，四脚本联动沉淀，线下场景资产，交付守卫（零二进制 + 零运行期目录 + 两级目录约束）
- ✅ 全套 202 passed（130 → 202）；跑完测试零产物（无 exports 二进制 / 无 `.pyc` / 无 `__pycache__` / 无 `.pytest_cache` / 无 `crm` `sales-calendar` 运行期目录）

## v2.0.2 更新日志（2026-08-18）

### BUG 修复
- 🐛 **BUG-007** `ocr_enhance.py`：paddleocr 3.x 移除了构造参数 `show_log`/`use_angle_cls`，旧代码传入直接抛 `ValueError: Unknown argument`，且 `_load_paddleocr` 只捕获 `ImportError` → `load_backend("auto")` 整体崩溃。**修复**：`inspect.signature` 探测版本（构造器含 `show_log` → 2.x），2.x/3.x 分支适配（3.x 改用 `predict()` + `rec_texts`/`rec_scores`/`rec_polys` 解析），构造失败视为后端不可用返回 None 交给 auto 继续降级
- 🐛 **BUG-008** `ocr_capture.py`：同样的 2.x 旧参数写法被 `except Exception` 静默吞掉 → 装了 paddleocr 3.x 的环境里该后端永远加载失败。**修复**：同样的版本探测 + 双分支适配
- 🐛 **BUG-009** `tests/test_v200.py`：两个 `main(["--type","score","--demo"])` 用例未指定 `--output`，每次跑测试向真实 `exports/` 写 docx/pdf/pptx/xlsx 二进制 → 上传 skill 时被拒（禁止上传二进制文件）。**修复**：改用 `tempfile` + `--output`；`run_tests.py` 另加 exports/ 兜底清理
- 🐛 **BUG-010** 测试套中 8 处 `subprocess.run` 调用未带 `-B`，子进程向 `scripts/__pycache__/` 写 `.pyc` → 上传同样被拒。**修复**：全部补 `-B`（CLI 用例另加 `PYTHONDONTWRITEBYTECODE`）；`run_tests.py` 的 `_cleanup_pyc` 改为 rmtree 全清 `__pycache__`/`.pytest_cache`

### 测试
- ✅ 新增 `tests/test_bugfix_v202.py` 13 个回归测试（fake paddleocr 模块注入，覆盖 2.x/3.x 双分支解析、bytes→PIL 转换、构造失败降级，不依赖真实 OCR 环境）
- ✅ 全套 130 passed（117 → 130）；跑完测试后目录零产物（无 exports 二进制 / 无 `.pyc` / 无 `__pycache__` / 无 `.pytest_cache`），可直接上传

## v2.0.0 更新日志（2026-08-09）

**重大定位变更**：腾讯会议从「核心」降为「支持的会议平台之一」。skill 名称从 `tencent-meeting-OCR` 改为 `ocr-sales-support`，定位为「OCR 销售支持与客户材料生成系统」。

### 新增能力
- ✨ **Phase E 客户材料生成**（`scripts/generate_materials.py`）：5 大材料 × 多格式输出（方案书 Word+PPT / 报价单 Word+PDF+Excel / 产品介绍 PPT / 案例分享 PPT+PDF / 跟进材料包 Word+PDF）
- ✨ **多平台 OCR**（`scripts/ocr_enhance.py`）：tencent-meeting / zoom / teams / feishu / wechat-work / dingtalk / generic 七平台字幕区域预设
- ✨ **OCR 引擎可插拔**：`--backend auto|rapidocr|paddleocr|tesseract`，智能选择 + 显式指定
- ✨ **OCR JSON Lines 输出**：带时间戳 + 置信度 + 引擎名 + 说话人（便于后处理）
- ✨ **OCR PIL 预处理**：`--enhance` 启用二值化 + 对比度增强，提高低质截图识别率
- ✨ **OCR 说话人识别**：启发式识别「销售/客户/未知」并自动加前缀
- ✨ **双维度 profile 体系**：行业 profile（`references/`）+ 平台 profile（`references/platform-*.md`）可叠加

### BUG 修复
- 🐛 **BUG-001** `export_reports.py`：`export_score_to_ppt` 当 metrics 是空列表 `[]` 时直接 IndexError。**修复**：返回 `{"error": "metrics 列表为空，无法导出 PPT"}`
- 🐛 **BUG-002** `export_reports.py`：PDF 表格列宽二次缩放破坏 `max(1cm)` 最小宽度约束。**修复**：二次缩放后统一补一次 `max(1.0*cm, w)` 保护
- 🐛 **BUG-003** `ocr_capture.py`：IMAGE_EXTS 缺 `.bmp`/`.webp`/`.gif`/`.tiff`。**修复**：扩展为 7 种格式
- 🐛 **BUG-004** `followup_plan.py`：C4 月度保温的 RRULE 无 COUNT/UNTIL 无限循环。**修复**：加 `INTERVAL=1;COUNT=12` 限定为 1 年
- 🐛 **BUG-005** `export_reports.py`：`main()` 缺 `argv=None` 参数与其他脚本不一致。**修复**：补齐以支持测试注入 argv

### 兼容性
- ✅ `ocr_capture.py`（v1.0）保留不删，与 `ocr_enhance.py`（v2.0）并存，老用户零迁移成本
- ✅ `export_reports.py`（v1.0）+ `generate_materials.py`（v2.0）并存，按场景选择
- ✅ 行业 profile（default / course-sales / insurance-finance / b2b-saas）行为不变

## v1.0.1 更新日志（2026-08-08）

- 🐛 修复 ICS 长行未折叠（RFC 5545 §3.1）— `followup_plan.build_ics`
- 🐛 修复客户名含特殊字符 OSError — `followup_plan._safe_filename`
- 🐛 修复 `_half_up` 负数舍入退化为截向零 — `score_meeting._half_up`
- ✅ 新增 26 个回归测试（13 → 39）

## v1.0.0 更新日志（2026-07-28）

本版本发布四大阶段闭环 + 多格式报告导出能力：
- Phase A 会前 / B 会中 / C 会后 / D 考核 + 多格式报告导出
- 4 套行业场景 profile
- 零依赖（基础脚本）

## Reference Files

- `references/human-nature-model.md` — 人性推测模型：DISC/购买阶段/异议话术/红线词库
- `references/assessment-rubric.md` — 考核评分细则：公式/权重/等级/报告格式
- `references/followup-playbook.md` — 跟进手册：客户分级/A-D 节奏表/促单工具箱/日历与档案联动
- `references/compliance.md` — 各行业合规红线与数据隐私（含线下拜访加严项）
- `references/deployment.md` — 快速部署指南：安装/验证/卸载/常见平台/双引擎用法
- `references/sales-calendar.md` — 销售日历权威规范：数据模型/冲突规则/超期规则/联动纪律（v3.0）
- `references/customer-tracking.md` — 客户跟踪权威规范：档案模型/金额字段/沉淀表/状态流转/去重合并/隐私合规（v3.0，v5.1/v5.3 增补）
- `references/pipeline-forecast.md` — 销售预测、数据质量审计与每日简报的权威口径（v5.1 新增）
- `references/data-ops.md` — 跟进同步、销售周报、备份恢复的口径与安全边界（v5.2 新增）
- `references/deal-closing.md` — 成交/流失登记与目标达成看板的权威口径：字段/幂等/归属/统计纪律（v5.3 新增）
- `tools/validate_skill.py` — 上传前自检：frontmatter 必填字段/目录结构/二进制污染/JSON/语法/工具数一致性（v5.2 新增，v5.3 加固）
- `tools/build_skill.py` — 打包为 `crm-sales-support-vX.Y.Z.zip`（白名单出包 + zip 复验，根目录为 skill 名）（v5.2 新增，v5.3 加固）
- `references/profile-*.md` — 行业场景包：default / course-sales / insurance-finance / b2b-saas（扁平放在 references/，两层目录深）
- `references/platform-*.md` — 平台/场景 profile：tencent-meeting / offline-visit（v3.0 线下拜访）等
- `templates/` — 会议通知/销售简报/提示卡/纪要/跟进消息/拜访通知（v3.0）/拜访纪要（v3.0）
- `references/sample_*.json|txt` — 样例数据：转写/指标/权重（v1.0）+ 日历库/客户库（v3.0；v5.1 金额、v5.3 成交字段）
- `scripts/` — 工具脚本：score_meeting.py / infer_customer.py / followup_plan.py / ocr_capture.py（v1.0）/ ocr_enhance.py（v2.0）/ export_reports.py（v1.0）/ generate_materials.py（v2.0）/ **sales_calendar.py**（v3.0）/ **customer_tracker.py**（v3.0，v5.1 预测/审计，v5.3 成交登记）/ **atomic_json.py**（v5.0 原子存储）/ **mcp_server.py**（v5.0 MCP 服务，v5.3 35 工具）/ **ai_insight_engine.py**（v5.0 AI 洞察，v5.1 7 模板）/ **data_index.py**（v5.0 派生索引）/ **daily_brief.py**（v5.1 每日简报）/ **followup_sync.py**（v5.2 跟进同步）/ **weekly_review.py**（v5.2 销售周报）/ **crm_backup.py**（v5.2 备份恢复）/ **quota_board.py**（v5.3 业绩目标看板）