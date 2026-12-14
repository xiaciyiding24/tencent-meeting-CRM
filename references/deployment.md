# 快速部署指南 (Deployment)

目标：**5 分钟跑起来**。核心功能零依赖（客户档案/销售日历/流程自动化）；字幕 OCR 采集（可选录入手段）和客户材料生成按需装包。

## 1. 环境要求

| 项 | 最低要求 | 说明 |
|---|---|---|
| 宿主 | Claude Code / 任意支持 SKILL.md 的 agent | 把本目录放进其 skills 搜索路径 |
| Python | 3.8+ | 基础脚本零依赖；字幕 OCR（可选）/ 报表库按需装 |
| OS | Windows / macOS / Linux | 脚本全平台；Windows 控制台已做 UTF-8 兼容 |

## 2. 安装（三步）

```bash
# 1) 复制 skill 目录到宿主 skills 目录
cp -r "tencent-meeting-OCR" ~/.claude/skills/

# 2) 验证 Python
python --version    # 3.8+ 即可

# 3) 自检（基础 demo 全部应打印正常输出）
cd <skills 目录>/tencent-meeting-OCR
python scripts/score_meeting.py --demo
python scripts/infer_customer.py --demo
python scripts/followup_plan.py --demo
python scripts/ocr_capture.py --demo
python scripts/ocr_enhance.py --demo
python scripts/generate_materials.py --type proposal --demo --output exports/test
python scripts/export_reports.py --type score --demo --output exports/test
python scripts/sales_calendar.py --demo            # v3.0 销售日历
python scripts/customer_tracker.py --demo          # v3.0 客户跟踪（v5.1 含预测/审计演示）
python scripts/daily_brief.py --demo               # v5.1 每日作战简报
```

基础 demo 都跑通 = 部署完成（基础功能零依赖）。

## 3. 可选依赖（按需安装）

```bash
# 字幕 OCR 实时采集（可选录入手段之一，任选其一；也可纯手动粘贴/转写文件）
pip install rapidocr-onnxruntime        # 推荐，离线
pip install paddleocr paddlepaddle     # 备选
pip install pytesseract pillow         # 备选（需先装 Tesseract 引擎）

# 客户材料生成 + 报表导出（按需）
pip install python-docx                # Word
pip install reportlab                  # PDF
pip install openpyxl                   # Excel
pip install python-pptx                # PPT

# 全部装齐（约 1.5GB）
pip install rapidocr-onnxruntime python-docx reportlab openpyxl python-pptx pillow pytesseract
```

缺失依赖时脚本返回 `{"error": "需要安装 XXX"}`，不抛异常。

## 4. 字幕 OCR 实时采集模式（可选录入手段之一，v2.0 多平台）

```bash
# v2.0 强化版：支持 7 平台 × 3 引擎
pip install rapidocr-onnxruntime        # 推荐

# 工作流程：
# 1) 开会时用系统截图（Win+Shift+S / Snipaste 定时截图）保存到 shots/ 目录
# 2) 监控 + 识别 + 输出到 live.txt
python scripts/ocr_enhance.py --platform tencent-meeting --watch shots/ --out live.txt
# 3) 随时分析最新字幕
python scripts/infer_customer.py live.txt --window 30

# v1.0 兼容（旧脚本仍可用）
python scripts/ocr_capture.py --watch shots/ --out live.txt
```

**v2.0 强化特性**：
- 多平台：`--platform tencent-meeting|zoom|teams|feishu|wechat-work|dingtalk|generic`（自动设置字幕区域）
- 多引擎：`--backend auto|rapidocr|paddleocr|tesseract`
- JSON Lines：`--format jsonl`（带时间戳 + 置信度 + 引擎名 + 说话人）
- PIL 增强：`--enhance`（二值化 + 对比度增强，提高低质截图识别率）

## 5. 客户材料生成（v2.0 新增）

```bash
pip install python-docx reportlab openpyxl python-pptx

# 演示模式：内置示例数据
python scripts/generate_materials.py --type proposal --demo --output exports/王总
python scripts/generate_materials.py --type quotation --demo --output exports/王总
python scripts/generate_materials.py --type brochure --demo --output exports/王总
python scripts/generate_materials.py --type case_study --demo --output exports/王总
python scripts/generate_materials.py --type followup_pack --demo --output exports/王总

# 自定义数据
python scripts/generate_materials.py --type proposal --input data.json --output exports/王总
```

## 5.5 统一销售日历与客户跟踪（v3.0 新增，零依赖）

```bash
# 销售日历：线上会议 + 线下拜访 + 跟进触达 + 待办，同一本日历
python scripts/sales_calendar.py add --type meeting_offline --customer 王总 \
    --title 上门拜访 --date 2026-09-12 --time 14:00 --duration 90 --location "客户公司" --channel offline
python scripts/sales_calendar.py list --from 2026-09-01 --to 2026-09-30
python scripts/sales_calendar.py ics --customer 王总 --output 王总.ics   # 导入 Outlook/手机日历
python scripts/sales_calendar.py check                                   # 超期未完成提醒（可挂定时任务）

# 客户跟踪：档案 + 时间线 + 分级流转（v5.1 可选金额/成交日）
python scripts/customer_tracker.py add --name 王总 --company ABC科技 --grade A --amount 180000 --expected-close 2026-10-30
python scripts/customer_tracker.py log --name 王总 --type visit --summary "现场签约面谈"
python scripts/customer_tracker.py check-overdue

# 工作流自动沉淀（Phase B/C/D/E 一键入档）
python scripts/infer_customer.py notes.txt --save-customer 王总
python scripts/followup_plan.py --grade A --name 王总 --calendar sales-calendar/calendar.json --save-customer 王总
python scripts/score_meeting.py --metrics m.json --save-customer 王总
python scripts/generate_materials.py --type proposal --input data.json --output exports/王总 --save-customer 王总
```

规范见 `references/sales-calendar.md` 与 `references/customer-tracking.md`。
运行期数据在 `crm/` 与 `sales-calendar/`（已列入 gitignore_rules.txt，不入 skill 包）。

## 5.6 MCP 服务、AI 洞察与派生索引（v5.0 新增，零依赖）

```bash
# MCP stdio 服务：安装自检（应输出 serverInfo + 32 个工具名）
python scripts/mcp_server.py --check
# MCP 客户端（Qoder/Claude/IDE）配置示例：command=python, args=["-B","scripts/mcp_server.py"]
# 客户端以 stdio 拉起，勿在终端手工运行（会等待协议帧输入）

# AI 洞察引擎：默认输出提示词（零网络）；配 DEEPSEEK_API_KEY 后可直接生成
python scripts/ai_insight_engine.py --list-templates
python scripts/ai_insight_engine.py --template objection-response --text "客户：太贵了"
set DEEPSEEK_API_KEY=sk-xxx    # Windows；可选 DEEPSEEK_BASE_URL / DEEPSEEK_MODEL
python scripts/ai_insight_engine.py --template minutes --input transcript.txt --run --output minutes.md

# SQLite 派生索引：只读分析层，坏了直接删掉重建
python scripts/data_index.py rebuild
python scripts/data_index.py stats
python scripts/data_index.py query --sql "SELECT name, grade FROM customers WHERE grade='A'"
```

要点：三个新脚本均纯标准库；AI 引擎未配 key 时静默降级为提示词模式（数据不出本机）；
索引文件在运行期目录 `crm/sales_index.db`（不入包，二进制交付约束不受影响），JSON 仍是唯一事实源。

## 5.7 经营决策三件套（v5.1 新增，零依赖）

```bash
# 加权销售预测：只统计 active；阶段概率优先（10/25/50/75/90）、分级兜底（A70/B40/C20/D5）
python scripts/customer_tracker.py forecast
python scripts/customer_tracker.py forecast --json
python scripts/customer_tracker.py forecast --now 2026-10-21   # 复现历史快照

# 数据质量审计：9 类问题 + 健康分，只提示不自动改数据
python scripts/customer_tracker.py audit
python scripts/customer_tracker.py audit --stale-days 45

# 每日作战简报：客户库 + 销售日历 → 按优先级排序的行动清单（只读）
python scripts/daily_brief.py
python scripts/daily_brief.py --days 5 --json
```

客户金额用 `add/update --amount` 与 `--expected-close` 维护；未填金额的客户不参与加权，
会在 `unforecasted` 中单独列出。预测口径与审计规则详见 `references/pipeline-forecast.md`。
简报只做聚合提示，执行后仍需 `log` / `calendar done` 回写事实。

## 5.8 数据闭环与上传自检（v5.2 新增，零依赖）

```bash
# 跟进同步：客户档案 next_followup_date → 日历 followup 事件（幂等，可预演）
python scripts/followup_sync.py --dry-run            # 先预演
python scripts/followup_sync.py --days 7             # 同步未来 7 天
python scripts/followup_sync.py --only-overdue       # 只同步超期项

# 销售周报：本周概览/触达/会议/成单/风险/下周计划（只读聚合）
python scripts/weekly_review.py --days 7 --out exports/weekly.md

# 数据备份/校验/恢复：manifest + SHA256 校验，zip-slip 防护
python scripts/crm_backup.py create
python scripts/crm_backup.py list
python scripts/crm_backup.py restore --file backups/<包名>.zip --yes

# 上传前自检与打包（WorkBuddy 技能包）
python tools/validate_skill.py
python tools/build_skill.py          # 默认出 folder + flat 两种 zip，外加解包目录
```

要点：`followup_sync` 幂等（重复执行不产生重复事件）；`restore` 会先做一次安全备份再覆盖，
CLI 不带 `--yes`（MCP 工具不带 `confirm=true`）时默认拒绝；三个脚本均纯标准库。
口径与安全边界见 `references/data-ops.md`。

### 5.1 上传形态与「未找到 SKILL.md」排查

同一份内容按三种形态出包，平台认哪种就传哪种：

| 形态 | 包内第一层 | 命令 |
|---|---|---|
| folder（文档目录树） | `crm-sales-support/SKILL.md` | `python tools/build_skill.py --layout folder` |
| flat（解析器只在根找 SKILL.md 时用） | `SKILL.md` + `references/ scripts/ templates/` | `python tools/build_skill.py --layout flat` |
| 解包目录（按路径导入） | 文件夹，内部直接是 `SKILL.md` | 默认产物 `crm-sales-support/` |

frontmatter 字段硬限制（超限平台直接判解析失败）：`examples_zh` / `examples_en` **各最多 3 条**，
`description` 为必填长文本（本包约 2.2k 字符，已实测可解析）。`tools/validate_skill.py` 会对超限报错，
改完先跑一次自检再打包。

排查顺序：
1. 解压后**只看第一层**——folder 形态应只有一个 `crm-sales-support/`，其内第一层是 `SKILL.md`；flat 形态第一层直接是 `SKILL.md`；
2. 文件名逐字符核对 `SKILL.md`（Windows 隐藏扩展名易变成 `SKILL.md.txt`）；
3. 按路径导入时不要选父目录（如 `skill of me/`），要选到含 `SKILL.md` 的那一层；
4. 路径含中文/空格导致读取失败时，把解包目录复制到短路径（如 `D:\crm-sales-support`）再导入；
5. 包内文本已统一 LF 并剥离 BOM；手工压缩请勿保留 CRLF/`__MACOSX/`。

## 6. 目录结构速览（v5.3，按 WorkBuddy 规范出包）

上传包只有四部分：`SKILL.md` + `references/` + `scripts/` + `templates/`。

```
crm-sales-support/                  # 包根目录 = SKILL.md 的 name
├── SKILL.md                        # 主入口：五阶段工作流（A→B→C→D→E）+ 日历/档案/成交/决策四层
├── references/                     # 权威规则文档 + profile + 样例
│   ├── human-nature-model.md
│   ├── assessment-rubric.md
│   ├── followup-playbook.md
│   ├── sales-calendar.md           # v3.0 销售日历规范
│   ├── customer-tracking.md        # v3.0 客户跟踪规范（v5.1 金额 / v5.3 成交字段）
│   ├── pipeline-forecast.md        # v5.1 预测口径与数据审计规则
│   ├── data-ops.md                 # v5.2 同步/周报/备份口径与安全边界
│   ├── deal-closing.md             # v5.3 成交登记与目标看板口径
│   ├── deployment.md               # 本文件
│   ├── profile-default.md / profile-course-sales.md   # 行业 profile
│   ├── profile-insurance-finance.md / profile-b2b-saas.md
│   ├── platform-tencent-meeting.md / platform-offline-visit.md
│   └── sample_metrics.json / sample_transcript.txt / sample_weights.json
│       sample_calendar.json / sample_customers.json  # 离线样例输入
├── templates/                      # 通知/简报/提示卡/纪要/跟进消息/拜访模板
│   └── visit-notice.md / visit-minutes.md
└── scripts/                        # 工具脚本（基础零依赖）
    ├── infer_customer.py / score_meeting.py / followup_plan.py
    ├── sales_calendar.py / customer_tracker.py（v5.3 close/lose）
    ├── daily_brief.py / quota_board.py（v5.3 业绩看板）
    ├── atomic_json.py / mcp_server.py（35 工具）/ ai_insight_engine.py / data_index.py
    ├── followup_sync.py / weekly_review.py / crm_backup.py
    └── ocr_capture.py / ocr_enhance.py / export_reports.py / generate_materials.py
```

运行期生成（不入包，可删）：`crm/`（客户库 schema v3 + `quota.json` + `sales_index.db`）、
`sales-calendar/`、`sales-meetings/`、`followups/`、`exports/`、`backups/`。

开发资产（不进上传包）：`tests/`、`tools/`（`validate_skill.py` / `build_skill.py`）、`run_tests.py`。

## 7. 自定义

- **新增行业**：复制 `references/profile-default.md` 为新文件，改三张表（常见异议/加严红线/考核侧重点），SKILL.md 的 profile 表加一行。
- **新增平台/场景**：复制 `references/platform-tencent-meeting.md`（线上平台）或 `references/platform-offline-visit.md`（线下场景）为 `platform-<name>.md`，添加专属适配点（字幕区域/入会入口/合规要点）。
- **改考核权重**：`--weights my.json`，不动脚本。
- **扩充词库**：`infer_customer.py --lexicon my_lex.json`，不动脚本。
- **改跟进节奏**：编辑 `references/followup-playbook.md` + `scripts/followup_plan.py` PLAYBOOK 常量（日历 import-followup 与 --calendar 联动自动跟随）。
- **新增材料类型**：在 `scripts/generate_materials.py` 添加 `_data_*_demo()` + `_build_*_*()` 函数，注册到 `DEMO_DATA_FUNCS` 字典即可。

## 8. 卸载

删除 skill 目录即可。运行期数据（`sales-meetings/`）在 skill 目录内，随目录一起删除。

## 9. 故障排查

| 症状 | 处理 |
|------|------|
| 控制台中文乱码 | 脚本已自动 reconfigure UTF-8；仍乱码则 `chcp 65001` 后重试 |
| `python` 不存在 | 用 `python3`，或安装 Python 3.8+ 并加入 PATH |
| OCR 报退出码 2 | 按提示 `pip install rapidocr-onnxruntime`，或改用手动粘贴模式 |
| `generate_materials.py` 报"需要安装 XXX" | 按提示装对应 Python 包 |
| ICS 导入日历无效 | 用文本编辑器打开确认 `BEGIN:VCALENDAR`；仍失败则改用 Outlook 手工建事件 |
| `export_score_to_ppt` 报"metrics 列表为空" | v2.0 已修复，返回 `{"error": "..."}` |
| 日历/客户库报"不是合法 JSON" | 文件被手工改坏；按提示修复或删除该文件重建（迁移备份在 `.bak.<时间戳>`） |
| `add` 报"客户已存在" | 本库客户名唯一：同一人用 `merge` 合并，不同人加后缀区分 |
| `forecast` 加权金额为 0 / 覆盖率低 | 客户未填金额或预计成交日：`update --name 王总 --amount 180000 --expected-close 2026-10-30` |
| `audit` 报 `duplicate_candidate` | 人工确认是否同一人 → `merge --primary ... --secondary ...`，不要直接删除 |
| 客户库首次加载提示迁移 v2 | 正常：自动补 `deal_amount` / `expected_close` 默认值，迁移前留 `.bak.<时间戳>` |
| PDF 未生成 | 未装可选依赖 `reportlab`：其余格式照常生成，测试自动跳过 PDF 用例 |