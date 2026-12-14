# -*- coding: utf-8 -*-
"""会后跟进计划生成脚本（followup_plan.py）

严格按 references/followup-playbook.md 的 A/B/C/D 节奏表生成 Markdown 计划与 ICS 日历。
用法：
  python followup_plan.py --grade A --name 王总 --product 企业版 --date 2026-07-20 \
      --ics plan.ics [--out followups/王总-plan.md]
  python followup_plan.py --demo
"""
import argparse
import datetime
import os
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

# ── 节奏表（时间偏移/目标/话术要点/达标标准以 followup-playbook.md 第 1、2 节为准） ──
# offset 为天偏移；None 表示「每月 1 次」循环触点
PLAYBOOK = {
    "A": {
        "label": "A 级 · 强意向",
        "strategy": "7 天内促成成交，高密度跟进",
        "touchpoints": [
            ("A1", 0, "感谢+纪要+确认行动项",
             "「感谢今天的时间，纪要如上。您提到的 XX 需求，我们的方案是…下一步按约定的 XX 推进」（2 小时内发出）",
             "纪要发出且客户已读/回复"),
            ("A2", 1, "递方案/合同+社会认同",
             "发定制方案+同行业客户案例：「XX 公司上线后 3 个月效果…」",
             "客户打开方案并提出问题/确认"),
            ("A3", 2, "电话/语音推进成交",
             "直接问决策：「方案看了吗？还有什么顾虑？本周签约可以享受 XX 权益」",
             "明确成交时间或剩余异议清单"),
            ("A4", 4, "促单（真实权益截止提醒）",
             "「XX 优惠/名额 XX 号截止，需要我先帮您锁定吗？」（仅限真实权益，见合规红线）",
             "下单 / 约定签约时间"),
            ("A5", 7, "收口或降级",
             "未成交则问清卡点，降级为 B 进入培育",
             "成交 / 明确降级原因"),
        ],
    },
    "B": {
        "label": "B 级 · 有兴趣",
        "strategy": "15 天培育推进，每周触达",
        "touchpoints": [
            ("B1", 0, "感谢+纪要",
             "「感谢今天的时间，纪要如上。您提到的 XX 需求，我们的方案是…下一步按约定的 XX 推进」",
             "纪要发出"),
            ("B2", 2, "价值资料",
             "发针对性资料/案例/对比表，解答会上遗留异议",
             "客户有反馈"),
            ("B3", 5, "回访答疑",
             "「资料看了吗？哪块想再聊聊？」可约二次会议",
             "约到复聊 / 异议清零"),
            ("B4", 10, "权益/活动邀约",
             "邀直播、体验课、试用、报价锁定",
             "升级 A / 参与"),
            ("B5", 15, "评估升降级",
             "有进展升 A；无回应降 C",
             "分级更新"),
        ],
    },
    "C": {
        "label": "C 级 · 弱意向",
        "strategy": "月度培育，内容种草",
        "touchpoints": [
            ("C1", 1, "感谢+干货", "发行业干货/白皮书，不推销", "—"),
            ("C2", 7, "价值触达", "客户案例短视频/文章：「想到您的情况，这篇可能有用」", "—"),
            ("C3", 21, "再邀约", "新品/新活动/新权益邀约二次会议", "—"),
            ("C4", None, "保温", "节日问候+行业资讯，保持存在感（每月 1 次）", "—"),
        ],
    },
    "D": {
        "label": "D 级 · 无意向",
        "strategy": "礼貌收尾归档，30 天后激活一次",
        "touchpoints": [
            ("D1", 3, "礼貌收尾", "「感谢交流，后续有需要随时找我」+ 留资（加微/关注）", "—"),
            ("D2", 30, "激活尝试", "新卖点/新优惠触发一次；仍无回应正式归档", "—"),
        ],
    },
}

WEEKEND_NOTE = "如遇周末/节假日可顺延 1 个工作日（脚本自动跳过周六日）"


def _next_business_day(d, skip_weekends=True):
    """日期跳过周末（周六→下周一，周日→下周一）。skip_weekends=False 时不跳过。"""
    if not skip_weekends:
        return d
    while d.weekday() >= 5:  # 5=Saturday, 6=Sunday
        d = d + datetime.timedelta(days=1)
    return d


def touchpoint_date(meeting_date, offset, skip_weekends=True):
    if offset is None:
        return _next_business_day(
            meeting_date + datetime.timedelta(days=30), skip_weekends)
    return _next_business_day(
        meeting_date + datetime.timedelta(days=offset), skip_weekends)


def build_plan(grade, meeting_date, name, product, skip_weekends=True):
    info = PLAYBOOK[grade]
    lines = []
    lines.append("# 跟进计划：%s（%s）" % (name, info["label"]))
    lines.append("")
    lines.append("- 会议日期: %s" % meeting_date.isoformat())
    lines.append("- 产品: %s" % product)
    lines.append("- 策略: %s" % info["strategy"])
    note = WEEKEND_NOTE if skip_weekends else "如遇周末/节假日可顺延 1 个工作日"
    lines.append("- 备注: %s" % note)
    lines.append("")
    lines.append("| 触点 | 日期 | 目标 | 话术要点 | 达标标准 |")
    lines.append("|---|---|---|---|---|")
    for code, offset, goal, script, criteria in info["touchpoints"]:
        if offset is None:
            date_str = "每月 1 次"
        else:
            date_str = "%s (T+%d)" % (touchpoint_date(meeting_date, offset, skip_weekends).isoformat(), offset)
        lines.append("| %s | %s | %s | %s | %s |" % (code, date_str, goal, script, criteria))
    lines.append("")
    lines.append("> 每次触达请记录：时间、渠道、内容摘要、客户反馈、下一步。")
    return "\n".join(lines)


def _ics_escape(text):
    """RFC 5545 文本值转义：\\ ; , \\n 四个必须转义字符。"""
    return (text.replace("\\", "\\\\")
            .replace(";", "\\;")
            .replace(",", "\\,")
            .replace("\n", "\\n"))


def _ics_fold(line, max_octets=75):
    """RFC 5545 §3.1 长行折叠：超过 75 octets 必须以 CRLF + 单个空格续行。

    中文 UTF-8 编码每字符 3 字节，按字节切分而非字符切分才不破坏字符边界。

    续行首字符是 CRLF + 单个空格（1 字节），故每段内容上限为 max_octets-1=74 octets，
    这样续行整体（含前导空格）仍 ≤ 75 octets。
    """
    encoded = line.encode("utf-8")
    if len(encoded) <= max_octets:
        return line
    # 续行首字符是 1 字节空格，剩余内容预算 = max_octets - 1
    chunk_budget = max_octets - 1
    chunks = []
    buf = b""
    for ch in line:
        b = ch.encode("utf-8")
        if buf and len(buf) + len(b) > chunk_budget:
            chunks.append(buf.decode("utf-8"))
            buf = b""
        buf += b
    if buf:
        chunks.append(buf.decode("utf-8"))
    return "\r\n ".join(chunks)


def _safe_filename(name):
    """Windows 文件名非法字符替换为 '_'；保留中文/英文/数字。

    Windows 非法字符：< > : " / \\ | ? *，控制字符 0-31。
    Linux 仅 '/' 为路径分隔符。两平台统一替换以保证跨平台一致。
    """
    if not name:
        return "未命名客户"
    cleaned = name.strip().strip(".")
    illegal = '<>:"|?*\\/' + "".join(chr(c) for c in range(32))
    for ch in illegal:
        cleaned = cleaned.replace(ch, "_")
    # 避免 Windows 保留名
    reserved = {"CON", "PRN", "AUX", "NUL",
                "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
                "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9"}
    base = cleaned.split(".")[0].upper()
    if base in reserved:
        cleaned = "_" + cleaned
    return cleaned or "未命名客户"


def build_ics(grade, meeting_date, name, product, skip_weekends=True):
    """生成合法 iCalendar：每触点一个全天 VEVENT + VALARM 提前 1 小时。"""
    from datetime import timezone as _tz
    info = PLAYBOOK[grade]
    dtstamp = datetime.datetime.now(_tz.utc).strftime("%Y%m%dT%H%M%SZ")
    out = ["BEGIN:VCALENDAR", "VERSION:2.0",
           "PRODID:-//tencent-meeting-OCR//followup_plan//CN", "CALSCALE:GREGORIAN"]
    for code, offset, goal, script, criteria in info["touchpoints"]:
        start = touchpoint_date(meeting_date, offset, skip_weekends)
        end = start + datetime.timedelta(days=1)
        # RFC 5545 §3.1：所有行 ≤ 75 octets，超长须 CRLF+空格续行（统一过 _ics_fold）。
        out.append(_ics_fold("BEGIN:VEVENT"))
        out.append(_ics_fold("UID:%s-%s-%s@tencent-meeting-ocr" % (code, start.isoformat(), name)))
        out.append(_ics_fold("DTSTAMP:%s" % dtstamp))
        out.append(_ics_fold("DTSTART;VALUE=DATE:%s" % start.strftime("%Y%m%d")))
        out.append(_ics_fold("DTEND;VALUE=DATE:%s" % end.strftime("%Y%m%d")))
        out.append(_ics_fold("SUMMARY:%s" % _ics_escape("[%s] %s - %s" % (code, name, goal))))
        desc = "客户: %s | 产品: %s | 目标: %s | 话术: %s" % (name, product, goal, script)
        out.append(_ics_fold("DESCRIPTION:%s" % _ics_escape(desc)))
        if offset is None:
            # 修复 BUG-004：无限循环 RRULE 加 COUNT=12 限定为 1 年
            out.append(_ics_fold("RRULE:FREQ=MONTHLY;INTERVAL=1;COUNT=12"))
        out.append(_ics_fold("BEGIN:VALARM"))
        out.append(_ics_fold("ACTION:DISPLAY"))
        out.append(_ics_fold("TRIGGER:-PT1H"))
        out.append(_ics_fold("DESCRIPTION:%s" % _ics_escape("跟进提醒 [%s] %s" % (code, name))))
        out.append(_ics_fold("END:VALARM"))
        out.append(_ics_fold("END:VEVENT"))
    out.append(_ics_fold("END:VCALENDAR"))
    return "\r\n".join(out) + "\r\n"


def _next_followup_date(grade, meeting_date, skip_weekends=True, today=None):
    """取最早的未过期触点日期（全部已过期则取最后一个），作为客户档案下次跟进时间。"""
    today = today or datetime.date.today()
    info = PLAYBOOK[grade]
    dates = [touchpoint_date(meeting_date, offset, skip_weekends)
             for code, offset, goal, script, criteria in info["touchpoints"]
             if offset is not None]
    if not dates:
        return meeting_date.isoformat()
    future = [d for d in dates if d >= today]
    return (min(future) if future else max(dates)).isoformat()


def _sync_calendar(calendar_path, grade, meeting_date, name, product, skip_weekends=True):
    """把跟进触点写入统一销售日历（延迟 import，避免模块级依赖）。"""
    try:
        import sales_calendar
    except ImportError:
        print("错误: 找不到 sales_calendar 模块（应与本脚本同目录）", file=sys.stderr)
        return 2
    try:
        store = sales_calendar.load_store(calendar_path)
    except ValueError as e:
        print("错误: %s" % e, file=sys.stderr)
        return 2
    events = sales_calendar.followup_events(grade, meeting_date, name, product,
                                              skip_weekends=skip_weekends)
    for ev in events:
        sales_calendar.add_event(store, ev)
    try:
        sales_calendar.save_store(calendar_path, store)
    except OSError as e:
        print("写入日历失败: %s" % e, file=sys.stderr)
        return 2
    print("已同步 %d 个跟进触点到销售日历: %s" % (len(events), calendar_path),
          file=sys.stderr)
    return 0


def _save_to_crm(crm_path, grade, meeting_date, name, plan_path, skip_weekends=True):
    """把客户分级与下次跟进时间沉淀到客户档案（延迟 import）。"""
    try:
        import customer_tracker
    except ImportError:
        print("错误: 找不到 customer_tracker 模块（应与本脚本同目录）", file=sys.stderr)
        return 2
    next_date = _next_followup_date(grade, meeting_date, skip_weekends)
    _, err = customer_tracker.upsert_event(
        crm_path, name,
        {"date": meeting_date.isoformat(), "type": "followup_plan",
         "summary": "跟进计划生成: %s 级（%s），计划表: %s" % (
             grade, PLAYBOOK[grade]["label"], plan_path)},
        patch={"grade": grade, "next_followup_date": next_date})
    if err:
        print("写入客户档案失败: %s" % err, file=sys.stderr)
        return 2
    print("已沉淀到客户档案: %s（分级 %s，下次跟进 %s）" % (name, grade, next_date),
          file=sys.stderr)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="按客户分级生成会后跟进计划（Markdown 计划表 + 可选 ICS 日历）"
    )
    parser.add_argument("--grade", choices=["A", "B", "C", "D"], help="客户分级：A 强意向 / B 有兴趣 / C 弱意向 / D 无意向")
    parser.add_argument("--date", help="会议日期 YYYY-MM-DD，默认今天")
    parser.add_argument("--name", help="客户名")
    parser.add_argument("--product", default="未指定产品", help="产品名")
    parser.add_argument("--ics", help="生成 iCalendar 日历文件到指定路径（每触点一个 VEVENT + VALARM 提前 1 小时）")
    parser.add_argument("--out", help="计划表输出路径，默认 followups/<客户名>-plan.md")
    parser.add_argument("--skip-weekends", action="store_true", default=True,
                        help="自动跳过周六日（默认开启）；用 --no-skip-weekends 关闭")
    parser.add_argument("--no-skip-weekends", action="store_false", dest="skip_weekends",
                        help="不跳过周末")
    parser.add_argument("--demo", action="store_true", help="内置样例演示（A 级客户），无需任何参数")
    parser.add_argument("--calendar", help="同步写入统一销售日历（sales-calendar/calendar.json 或指定路径）")
    parser.add_argument("--save-customer", dest="save_customer",
                        help="沉淀到客户档案（crm/customers.json，自动建档）")
    parser.add_argument("--crm", default=os.path.join("crm", "customers.json"),
                        help="客户库路径（默认 crm/customers.json）")
    args = parser.parse_args(argv)

    if args.demo:
        if args.calendar or args.save_customer:
            print("提示: 演示模式不写入日历/客户档案", file=sys.stderr)
        grade = "A"
        name = "示例客户"
        product = "示例产品"
        meeting_date = datetime.date.today()
    else:
        if not args.grade or not args.name:
            print("错误: 必须提供 --grade 和 --name（或用 --demo 查看示例）", file=sys.stderr)
            return 2
        grade = args.grade
        name = args.name
        product = args.product
        if args.date:
            try:
                meeting_date = datetime.datetime.strptime(args.date, "%Y-%m-%d").date()
            except ValueError:
                print("日期格式错误，应为 YYYY-MM-DD: %s" % args.date, file=sys.stderr)
                return 2
        else:
            meeting_date = datetime.date.today()

    plan = build_plan(grade, meeting_date, name, product, args.skip_weekends)
    out_path = args.out or os.path.join("followups", "%s-plan.md" % _safe_filename(name))
    if args.demo:
        # 演示默认零落盘（避免测试/试用污染 followups/）；仅显式 --ics 时导出示例日历
        print(plan)
        print("")
        print("（演示模式：不写计划文件、日历或客户档案%s）" % (
            "，仅导出显式指定的 ICS" if args.ics else ""))
    else:
        try:
            os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
            with open(out_path, "w", encoding="utf-8", newline="\n") as f:
                f.write(plan + "\n")
        except OSError as e:
            print("写入计划文件失败: %s" % e, file=sys.stderr)
            return 2
        print(plan)
        print("")
        print("计划已写入: %s" % out_path)

    if args.ics:
        try:
            with open(args.ics, "w", encoding="utf-8", newline="") as f:
                f.write(build_ics(grade, meeting_date, name, product, args.skip_weekends))
        except OSError as e:
            print("写入 ICS 文件失败: %s" % e, file=sys.stderr)
            return 2
        print("ICS 日历已写入: %s" % args.ics)

    if args.calendar and not args.demo:
        rc = _sync_calendar(args.calendar, grade, meeting_date, name, product,
                            args.skip_weekends)
        if rc:
            return rc
    if args.save_customer and not args.demo:
        rc = _save_to_crm(args.crm, grade, meeting_date, name, out_path,
                          args.skip_weekends)
        if rc:
            return rc
    return 0


if __name__ == "__main__":
    sys.exit(main())
