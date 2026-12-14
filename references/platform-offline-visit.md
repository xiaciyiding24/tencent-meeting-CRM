# 线下拜访场景 profile（platform-offline-visit，v3.0 新增）

> **定位**：v3.0 起销售跟踪场景从线上会议扩展到**线下见面/面对面拜访**。本 profile 是
> 「平台/场景」维度 profile，与行业 profile（default / course-sales / insurance-finance /
> b2b-saas）叠加使用，如「课程销售 + 线下拜访」。
>
> 线下场景**没有 OCR 字幕**，分析输入改为：手动录入纪要 / 粘贴录音转写文本 / 现场速记。
> 全部分析能力（DISC 画像、购买阶段、异议、红线检测）通过 `infer_customer.py` 原样复用。

## 1. 输入模式（无 OCR）

| 模式 | 用法 | 适用 |
|---|---|---|
| ① 现场速记/手动纪要 | 拜访后按 `王总：…` / `销售：…` 前缀整理对话 → `python scripts/infer_customer.py notes.txt --save-customer 王总` | 所有线下场景（推荐） |
| ② 录音转写粘贴 | 手机录音 → 转写 App 出文本 → 粘贴/落盘后同上分析 | 长面谈（签约/深度需求） |
| ③ 关键句摘录 | 只记客户原话关键句（异议/信号词），直接贴给 agent 分析 | 快速拜访 |

前缀规范与线上一致：含「销售/顾问/客服」或「我」前缀 → 销售方；其余（王总/李姐…）→ 客户方。

**注意**：录音必须事先告知并取得同意（见第 4 节合规）；未取得同意时只用模式 ①/③。

## 2. 日历与档案联动

```bash
# 拜访安排进统一销售日历（type=meeting_offline，与线上会议同一本日历）
python scripts/sales_calendar.py add --type meeting_offline --customer 王总 \
    --title 上门拜访·方案讲解 --date 2026-09-12 --time 14:00 --duration 90 \
    --location "客户公司·国贸中心 32F" --channel offline --stage 决策

# 拜访后手动记录到时间线
python scripts/customer_tracker.py log --name 王总 --type visit --summary "现场演示，客户关注实施周期"
```

## 3. 考核评分字段映射（线下场景）

`score_meeting.py` 核心逻辑保持场景中立，线下拜访按下表映射指标语义（不改脚本、不改权重）：

| metrics 字段 | 线上含义 | 线下含义 |
|---|---|---|
| `during.camera_ok` | 开启摄像头 | 职业着装与商务礼仪（自评） |
| `during.hint_card_used` | 参考会中提示卡 | 拜访前回顾客户档案/提示卡 |
| `pre.notice_lead_hours` | 会议通知提前小时数 | 拜访邀约提前小时数（≥24h 同样适用） |
| `during.actual_minutes` | 会议时长 | 拜访时长（含交通后现场时长） |
| `post.crm_complete` | 当天录入 CRM | 当天更新客户档案（customer_tracker） |

## 4. 线下场景合规加严项

在 `references/compliance.md` 通用红线基础上，线下场景追加：

- **录音/拍照告知**：现场录音、拍白板/合同/名片照片前必须口头告知并取得同意；未同意不得偷录
- **个人信息最小化**：名片信息只录入开展业务必需字段（姓名/公司/职务）；身份证号、家庭住址等敏感信息**不录**
- **公共场所隐私**：咖啡馆等公共场所不讨论客户第三方敏感数据；投屏/翻资料注意周边视线
- **当面承诺**：口头承诺（价格/交付/服务）与线上同受红线约束，重要承诺当场书面确认（微信文字/邮件补发）
- **样品/礼品**：如涉及样品赠送或商务礼品，遵守双方公司礼品政策与商业贿赂红线（价值上限以公司制度为准）
- **金融/保险双录**：保险理财类线下面谈按监管要求执行「双录」（录音+录像），见行业 profile 加严项

## 5. 模板与脚本对照

| 环节 | 线上 | 线下（本 profile） |
|---|---|---|
| 会前通知 | `templates/pre-meeting-notice.md` | `templates/visit-notice.md` |
| 简报 | `templates/meeting-brief.md` | 同左（"会议目标"→"拜访目标"） |
| 会中提示卡 | OCR 字幕 → `templates/realtime-hint-card.md` | 速记/转写 → 同左（事后复盘生成） |
| 纪要 | `templates/meeting-minutes.md` | `templates/visit-minutes.md`（含现场观察维度） |
| 跟进 | followup_plan.py（A-D 节奏同用） | 同左 |
