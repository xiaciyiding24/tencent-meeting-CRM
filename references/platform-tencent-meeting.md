# 腾讯会议平台 profile（v2.0 新增）

> **本项目定位变更说明**：v4.0 起，本 skill 是「CRM 销售支持与客户管理系统」，腾讯会议是「支持的会议平台之一」，
> 字幕 OCR 仅为会中信息录入的可选手段之一（与手动粘贴/转写文件/线下速记并列）。其他支持的平台见 `profiles/platform-*.md`：
> - `platform-tencent-meeting.md`（本文件） — 腾讯会议
> - `platform-zoom.md` — Zoom（待补充）
> - `platform-teams.md` — Microsoft Teams（待补充）
> - `platform-feishu.md` — 飞书会议（待补充）
> - `platform-wechat-work.md` — 企微会议（待补充）
> - `platform-dingtalk.md` — 钉钉会议（待补充）

本文件聚焦腾讯会议的特定适配点（字幕采集区域、入会方式、字幕导出等），与行业 profile（default / course-sales / insurance-finance / b2b-saas）叠加使用。

## 1. 字幕采集区域预设（OCR 可选手段）

腾讯会议字幕默认显示在底部居中偏下位置，按 1080p 屏幕换算成比例：

- 横屏字幕区域：`(0.30, 0.65, 0.95, 0.95)` — 屏幕宽度 30%-95%，高度 65%-95%
- 竖屏/小窗：需用 `--region` 自定义

使用示例：
```bash
python scripts/ocr_enhance.py --platform tencent-meeting --watch shots/ --out live.txt
```

## 2. 字幕导出与录入方式选择

腾讯会议自带「字幕→导出」功能（云端录制 → 字幕轨），优先用：
1. 会后从云端录制下载 SRT/VTT → 转纯文本 → `infer_customer.py` 分析
2. 实时字幕 OCR（开会时）→ `ocr_enhance.py --platform tencent-meeting`

## 3. 入会入口生成

```markdown
会议时间：{{X月X日 HH:MM}}（约 {{30}} 分钟）
会议入口：腾讯会议号 {{XXX-XXX-XXXX}}
入会链接：https://meeting.tencent.com/dm/{{会议号}}
```
完整模板见 `templates/pre-meeting-notice.md`。

## 4. 腾讯会议特有合规

- 开启「云端录制」前需告知参会人并取得同意（个人信息保护法）
- 字幕导出文件包含全员发言，转发前需去敏感化（客户姓名/手机号等）
- 内部归档时建议把会议号 / 个人 ID 替换为 meeting-id