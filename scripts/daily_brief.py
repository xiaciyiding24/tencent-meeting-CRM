# -*- coding: utf-8 -*-
"""每日作战简报（daily_brief.py）v5.1 新增

把客户库（crm/customers.json）与销售日历（sales-calendar/calendar.json）
合成一张"今天先做什么"的行动清单：超期跟进、今日待办、未来 N 天触点、
高优风险与管道概览。全程只读，不修改任何数据。

用法：
  python daily_brief.py                     # 今天 + 未来 3 天
  python daily_brief.py --now 2026-10-21 --days 5
  python daily_brief.py --json              # 机读输出（供 MCP/自动化）
  python daily_brief.py --demo              # 内置样例（不落盘）

行动优先级：
  高  超期跟进（A/B 级）/ 今日会议 / 超期日历事件 / 今日到期跟进
  中  未来窗口内的会议与跟进、A/B 级缺下次跟进、静默客户
  低  普通待办与远期触点
"""
import argparse
import datetime
import json
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

import customer_tracker
import sales_calendar

MEETING_TYPES = ("pre_invite", "meeting_online", "meeting_offline")
PRIORITY_ORDER = {"high": 0, "medium": 1, "low": 2}
PRIORITY_LABEL = {"high": "高", "medium": "中", "low": "低"}

KIND_LABEL = {
    "overdue_followup": "超期跟进",
    "followup_today": "今日跟进",
    "followup_soon": "近期跟进",
    "calendar_overdue": "超期日程",
    "calendar_today": "今日日程",
    "event_soon": "近期日程",
    "missing_next_followup": "未排跟进",
}
KIND_HINT = {
    "overdue_followup": "今天优先联系，确认卡点并重约下一步",
    "followup_today": "按约定完成跟进，记录时间线并重排下次日期",
    "followup_soon": "提前准备材料，确认对方时间",
    "calendar_overdue": "标记完成或改期，避免日历失真",
    "calendar_today": "按议程执行，会后 30 分钟内记录纪要",
    "event_soon": "确认参会人、地点与材料",
    "missing_next_followup": "今天约定下一次具体时间",
}


def _parse_date(text):
    return datetime.datetime.strptime(str(text), "%Y-%m-%d").date()


def _event_view(ev):
    return {
        "id": ev.get("id", ""), "type": ev.get("type", ""),
        "type_label": sales_calendar.EVENT_TYPES.get(
            ev.get("type"), sales_calendar.TYPE_LABEL.get(ev.get("type"), ev.get("type", ""))),
        "title": ev.get("title", ""), "customer": ev.get("customer", ""),
        "date": ev.get("date", ""), "time": ev.get("time", ""),
        "duration": ev.get("duration", 30), "status": ev.get("status", "open"),
        "stage": ev.get("stage", ""),
    }


def _action(priority, kind, customer="", date="", time="", title="", detail=""):
    return {"priority": priority, "kind": kind, "kind_label": KIND_LABEL[kind],
            "customer": customer, "date": date, "time": time,
            "title": title or customer, "detail": detail,
            "suggested": KIND_HINT[kind]}


def build_brief(crm_store, cal_store, now=None, days=3):
    """聚合客户库与日历，返回可序列化的行动简报。只读。"""
    now = now or datetime.datetime.now()
    today = now.date()
    days = max(0, int(days))
    horizon = today + datetime.timedelta(days=days)
    actions = []
    data_issues = []

    customers = [c for c in crm_store.get("customers", []) if isinstance(c, dict)]
    active = [c for c in customers if c.get("status", "active") == "active"]
    hot = lambda c: c.get("grade") in ("A", "B")

    overdue_items = customer_tracker.overdue_customers(crm_store, now)
    overdue_names = set()
    for c, overdue_days in overdue_items:
        overdue_names.add(c.get("name", ""))
        actions.append(_action(
            "high" if hot(c) else "medium", "overdue_followup",
            customer=c.get("name", ""), date=c.get("next_followup_date", ""),
            detail="已超期 %d 天%s" % (overdue_days,
                                       "，等级 %s" % c.get("grade") if c.get("grade") else "")))

    for c in active:
        name = c.get("name", "")
        next_text = str(c.get("next_followup_date") or "").strip()
        if next_text:
            try:
                next_date = _parse_date(next_text)
            except ValueError:
                data_issues.append("客户「%s」下次跟进日期非法：%r" % (name, next_text))
                next_date = None
            if next_date is not None and name not in overdue_names:
                if next_date == today:
                    actions.append(_action(
                        "high" if hot(c) else "medium", "followup_today",
                        customer=name, date=next_text,
                        detail="约定今天跟进%s" % ("，等级 %s" % c.get("grade")
                                                   if c.get("grade") else "")))
                elif today < next_date <= horizon:
                    actions.append(_action(
                        "medium" if hot(c) else "low", "followup_soon",
                        customer=name, date=next_text,
                        detail="还有 %d 天到期" % (next_date - today).days))
        elif hot(c):
            actions.append(_action(
                "medium", "missing_next_followup", customer=name,
                detail="%s 级客户没有下一次跟进日期" % c.get("grade")))

    today_events = []
    overdue_events = []
    upcoming_events = []
    for ev in cal_store.get("events", []):
        if not isinstance(ev, dict) or ev.get("status", "open") != "open":
            continue
        text = str(ev.get("date") or "").strip()
        try:
            ev_date = _parse_date(text)
        except ValueError:
            if text:
                data_issues.append("日历事件「%s」日期非法：%r"
                                   % (ev.get("title", ""), text))
            continue
        view = _event_view(ev)
        is_meeting = ev.get("type") in MEETING_TYPES
        if ev_date < today:
            overdue_events.append(view)
            actions.append(_action(
                "high" if is_meeting else "medium", "calendar_overdue",
                customer=ev.get("customer", ""), date=text, time=ev.get("time", ""),
                title=ev.get("title", ""),
                detail="已超期 %d 天未完成" % (today - ev_date).days))
        elif ev_date == today:
            today_events.append(view)
            actions.append(_action(
                "high" if is_meeting else "medium", "calendar_today",
                customer=ev.get("customer", ""), date=text, time=ev.get("time", ""),
                title=ev.get("title", ""),
                detail="全天安排" if not ev.get("time") else "今天 %s" % ev.get("time")))
        elif ev_date <= horizon:
            upcoming_events.append(view)
            actions.append(_action(
                "medium" if is_meeting else "low", "event_soon",
                customer=ev.get("customer", ""), date=text, time=ev.get("time", ""),
                title=ev.get("title", ""),
                detail="还有 %d 天" % (ev_date - today).days))

    actions.sort(key=lambda a: (PRIORITY_ORDER.get(a["priority"], 9), a["date"],
                                a["time"] or "99:99", a["kind"], a["title"]))
    seen, unique = set(), []
    for item in actions:
        key = (item["kind"], item["customer"], item["date"], item["time"],
               item["title"])
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)

    today_events.sort(key=lambda e: (e["time"] or "99:99", e["title"]))
    upcoming_events.sort(key=lambda e: (e["date"], e["time"] or "99:99"))
    overdue_events.sort(key=lambda e: (e["date"], e["time"] or "99:99"))

    forecast_payload = customer_tracker.forecast(crm_store, now)
    audit_payload = customer_tracker.audit_customers(crm_store, now)
    high_risks = [x for x in audit_payload["issues"] if x["severity"] == "high"][:8]
    counts = {}
    for item in unique:
        counts[item["kind"]] = counts.get(item["kind"], 0) + 1
    return {
        "generated_at": now.strftime("%Y-%m-%dT%H:%M:%S"),
        "date": today.isoformat(),
        "horizon_days": days,
        "horizon_end": horizon.isoformat(),
        "summary": {
            "active_customers": len(active),
            "pipeline_amount": forecast_payload["pipeline_amount"],
            "weighted_amount": forecast_payload["weighted_amount"],
            "coverage": forecast_payload["coverage"],
            "actions": len(unique),
            "high_actions": sum(1 for a in unique if a["priority"] == "high"),
            "overdue_followups": counts.get("overdue_followup", 0),
            "due_today": counts.get("followup_today", 0),
            "events_today": len(today_events),
            "overdue_events": len(overdue_events),
            "health_score": audit_payload["health_score"],
            "audit_issues": audit_payload["issue_count"],
        },
        "focus": forecast_payload["top_customers"][:3],
        "actions": unique,
        "today_events": today_events,
        "overdue_events": overdue_events,
        "upcoming_events": upcoming_events,
        "risks": high_risks,
        "data_issues": data_issues,
        "notes": "简报只做聚合提示，不修改客户或日历数据；执行后请用 log/done 回写。",
    }


def _money(value):
    return customer_tracker.format_money(value)


def format_brief(payload):
    s = payload["summary"]
    lines = [
        "════════ 每日作战简报 @ %s（未来 %d 天） ════════" % (
            payload["date"], payload["horizon_days"]),
        "经营面：在跟 %d 位｜管道 %s｜加权 %s｜数据健康 %d/100" % (
            s["active_customers"], _money(s["pipeline_amount"]),
            _money(s["weighted_amount"]), s["health_score"]),
        "今日：行动 %d 项（高优 %d）｜日程 %d 项｜超期跟进 %d 位｜今日跟进 %d 位" % (
            s["actions"], s["high_actions"], s["events_today"],
            s["overdue_followups"], s["due_today"]),
    ]
    if payload["focus"]:
        lines.append("机会 Top%d：%s" % (len(payload["focus"]), "；".join(
            "%s %s×%d%%=%s" % (x["name"], _money(x["deal_amount"]),
                               x["probability"], _money(x["weighted"]))
            for x in payload["focus"])))
    if not payload["actions"]:
        lines.append("✓ 今天没有待办，建议主动挖掘存量客户或补充档案")
    for priority in ("high", "medium", "low"):
        group = [a for a in payload["actions"] if a["priority"] == priority]
        if not group:
            continue
        lines.append("【%s优先级】%d 项" % (PRIORITY_LABEL[priority], len(group)))
        for a in group[:20]:
            when = a["date"] + (" " + a["time"] if a["time"] else "")
            who = ("｜%s" % a["customer"]
                   if a["customer"] and a["customer"] != a["title"] else "")
            lines.append("  - [%s] %s%s｜%s（%s）" % (
                a["kind_label"], a["title"], who, a["detail"],
                when or "未定日期"))
            lines.append("    → %s" % a["suggested"])
        if len(group) > 20:
            lines.append("  … 其余 %d 项见 --json" % (len(group) - 20))
    if payload["today_events"]:
        lines.append("今日日程：")
        for ev in payload["today_events"]:
            lines.append("  - %s %s（%s｜%s）" % (
                ev["time"] or "全天", ev["title"], ev["type_label"],
                ev["customer"] or "无客户"))
    if payload["risks"]:
        lines.append("风险提示：")
        for risk in payload["risks"]:
            lines.append("  - %s：%s" % (risk["customer"], risk["detail"]))
    if payload["data_issues"]:
        lines.append("数据异常 %d 条（已跳过，请修正）：" % len(payload["data_issues"]))
        for issue in payload["data_issues"][:5]:
            lines.append("  - %s" % issue)
    lines.append(payload["notes"])
    return "\n".join(lines)


def _parse_now(text):
    if not text:
        return datetime.datetime.now()
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="每日作战简报：超期跟进/今日日程/近期触点/管道概览（只读聚合）")
    ap.add_argument("--crm", default=customer_tracker.DEFAULT_CRM, help="客户库路径")
    ap.add_argument("--calendar", default=sales_calendar.DEFAULT_DB, help="销售日历路径")
    ap.add_argument("--now", help="模拟当前日期 YYYY-MM-DD [HH:MM]（测试用）")
    ap.add_argument("--days", type=int, default=3, help="未来窗口天数（默认 3）")
    ap.add_argument("--json", action="store_true", help="机读 JSON 输出")
    ap.add_argument("--demo", action="store_true", help="内置样例演示（不落盘）")
    args = ap.parse_args(argv)

    if args.demo:
        return _demo()
    now = _parse_now(args.now)
    if now is None:
        print("错误: --now 应为 YYYY-MM-DD [HH:MM]", file=sys.stderr)
        return 2
    try:
        crm = customer_tracker.load_store(args.crm)
        cal = sales_calendar.load_store(args.calendar)
    except ValueError as e:
        print("错误: %s" % e, file=sys.stderr)
        return 2
    payload = build_brief(crm, cal, now, args.days)
    print(json.dumps(payload, ensure_ascii=False, indent=2)
          if args.json else format_brief(payload))
    return 0


def _demo():
    now = datetime.datetime(2026, 10, 21, 9, 0)
    crm = {"schema_version": 2, "customers": [
        {"id": "cus-demo0001", "name": "王总", "grade": "A", "stage": "决策",
         "status": "active", "next_followup_date": "2026-10-21",
         "deal_amount": 180000, "expected_close": "2026-10-30",
         "channel": "微信", "timeline": [
             {"date": "2026-10-18", "type": "meeting_online", "summary": "方案评审"}]},
        {"id": "cus-demo0002", "name": "李姐", "grade": "B", "stage": "比较",
         "status": "active", "next_followup_date": "2026-10-19",
         "deal_amount": 96000, "expected_close": "2026-11-15",
         "phone": "13800000000", "timeline": [
             {"date": "2026-10-10", "type": "visit", "summary": "上门拜访"}]},
        {"id": "cus-demo0003", "name": "陈经理", "grade": "C", "stage": "兴趣",
         "status": "active", "next_followup_date": "",
         "timeline": []},
    ]}
    cal = {"schema_version": 1, "events": [
        {"id": "evt-demo0001", "type": "meeting_offline", "title": "王总签约面谈",
         "customer": "王总", "date": "2026-10-21", "time": "10:30",
         "duration": 90, "status": "open"},
        {"id": "evt-demo0002", "type": "todo", "title": "补齐李姐采购预算",
         "customer": "李姐", "date": "2026-10-20", "status": "open"},
        {"id": "evt-demo0003", "type": "followup", "title": "陈经理二次触达",
         "customer": "陈经理", "date": "2026-10-23", "time": "15:00",
         "status": "open"},
    ]}
    print("════════ 每日简报演示（临时数据，不落盘） ════════")
    print(format_brief(build_brief(crm, cal, now, 3)))


if __name__ == "__main__":
    sys.exit(main())
