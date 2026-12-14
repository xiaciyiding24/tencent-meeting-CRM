#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""weekly_review.py — 销售周报（v5.2 新增，v5.3 口径修正）

daily_brief 回答"今天先做什么"，本脚本回答"这一周到底发生了什么、下周怎么打"。
只读聚合客户库与销售日历，输出可发群 / 可存档的 Markdown 周报，也支持 `--json`
供自动化或后续接入 AI 周复盘模板。

口径说明（很重要，避免误读）：
- 客户「本周新增」按 `created_at` 落在窗口内统计；「本周成交/流失」优先按
  `close`/`lose` 登记的 `won_date`/`lost_date` 归属（v5.3），缺失才退回
  `updated_at` 近似，并在明细里标注「按更新时间近似」。
- 触达按时间线事件日期统计；会议按日历事件日期统计。
- 管道金额/加权金额是**当前快照**，不是周初对比（没有历史快照，不做假差值）。

用法：
    python scripts/weekly_review.py                       # 最近 7 天
    python scripts/weekly_review.py --days 14 --json
    python scripts/weekly_review.py --out exports/weekly.md
"""
import argparse
import datetime
import json
import os
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import customer_tracker  # noqa: E402
import sales_calendar    # noqa: E402

MEETING_TYPES = ("pre_invite", "meeting_online", "meeting_offline")


def _parse_date(text):
    return datetime.datetime.strptime(str(text).strip(), "%Y-%m-%d").date()


def _date_of(value):
    """把 'YYYY-MM-DD' 或 ISO 时间戳转 date；失败返回 None。"""
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return _parse_date(text[:10])
    except ValueError:
        return None


def _now(text=None):
    if not text:
        return datetime.datetime.now()
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.datetime.strptime(str(text).strip(), fmt)
        except ValueError:
            continue
    raise ValueError("无法解析时间 %r（建议 YYYY-MM-DD 或 ISO）" % text)


def _money(value):
    return customer_tracker.format_money(value)


def _type_label(event_type):
    return customer_tracker.TIMELINE_LABEL.get(event_type, event_type or "其他")


def build_review(crm_store, cal_store, now=None, days=7):
    """聚合一周经营数据（只读，纯函数）。"""
    now = now or datetime.datetime.now()
    today = now.date()
    days = max(1, int(days))
    start = today - datetime.timedelta(days=days - 1)
    next_end = today + datetime.timedelta(days=7)

    customers = [c for c in crm_store.get("customers", []) if isinstance(c, dict)]
    active = [c for c in customers if c.get("status", "active") == "active"]

    new_customers, won, lost, touches = [], [], [], []
    touch_by_type = {}
    touch_by_customer = {}
    for c in customers:
        name = str(c.get("name") or "")
        created = _date_of(c.get("created_at"))
        if created and start <= created <= today:
            new_customers.append({"name": name, "grade": c.get("grade", ""),
                                  "date": created.isoformat()})
        if c.get("status") in ("won", "lost"):
            # v5.3：优先用 close/lose 登记的真实成交/流失日，缺失才退回 updated_at
            key = "won_date" if c["status"] == "won" else "lost_date"
            day = _date_of(customer_tracker._deal_date(c, key))
            source = key
            if day is None:
                day = _date_of(c.get("updated_at"))
                source = "updated_at"
            if day and start <= day <= today:
                amount = (customer_tracker._won_amount_of(c) if c["status"] == "won"
                          else customer_tracker._amount_of(c))
                entry = {"name": name, "grade": c.get("grade", ""),
                         "amount": amount, "date": day.isoformat(),
                         "date_source": source}
                (won if c["status"] == "won" else lost).append(entry)
        for ev in c.get("timeline", []) or []:
            if not isinstance(ev, dict):
                continue
            day = _date_of(ev.get("date"))
            if not day or not (start <= day <= today):
                continue
            etype = str(ev.get("type") or "note")
            touches.append({"customer": name, "date": day.isoformat(),
                            "type": etype, "type_label": _type_label(etype),
                            "summary": str(ev.get("summary") or "")[:80]})
            touch_by_type[etype] = touch_by_type.get(etype, 0) + 1
            touch_by_customer[name] = touch_by_customer.get(name, 0) + 1

    # 日历：窗口内事件 + 完成率
    window_events, meetings = [], []
    done_count = 0
    for ev in cal_store.get("events", []):
        if not isinstance(ev, dict):
            continue
        day = _date_of(ev.get("date"))
        if not day or not (start <= day <= today):
            continue
        status = ev.get("status", "open")
        view = {"id": ev.get("id", ""), "type": ev.get("type", ""),
                "title": ev.get("title", ""), "customer": ev.get("customer", ""),
                "date": day.isoformat(), "time": ev.get("time", ""), "status": status}
        window_events.append(view)
        if status == "done":
            done_count += 1
        if ev.get("type") in MEETING_TYPES:
            meetings.append(view)

    completion = round(done_count * 100.0 / len(window_events), 1) if window_events else 0.0

    overdue = []
    for c, overdue_days in customer_tracker.overdue_customers(crm_store, now):
        overdue.append({"customer": c.get("name", ""), "grade": c.get("grade", ""),
                        "days": int(overdue_days),
                        "next_followup_date": c.get("next_followup_date", "")})

    forecast = customer_tracker.forecast(crm_store, now)
    audit = customer_tracker.audit_customers(crm_store, now)
    high_risks = [x for x in audit["issues"] if x.get("severity") == "high"]

    # 下周计划：客户跟进 + 日历安排
    next_followups = []
    for c in active:
        due = _date_of(c.get("next_followup_date"))
        if due and today < due <= next_end:
            next_followups.append({"customer": c.get("name", ""),
                                   "grade": c.get("grade", ""),
                                   "date": due.isoformat()})
    next_events = []
    for ev in cal_store.get("events", []):
        if not isinstance(ev, dict) or ev.get("status", "open") != "open":
            continue
        day = _date_of(ev.get("date"))
        if day and today < day <= next_end:
            next_events.append({"date": day.isoformat(), "time": ev.get("time", ""),
                                "title": ev.get("title", ""),
                                "customer": ev.get("customer", "")})
    next_followups.sort(key=lambda x: (x["date"], x["customer"]))
    next_events.sort(key=lambda x: (x["date"], x["time"] or "99:99"))

    # 建议动作：规则化，最多 5 条，不编造
    suggestions = []
    if overdue:
        top = sorted(overdue, key=lambda x: -x["days"])[:3]
        suggestions.append(
            "先清超期：%d 位客户已过跟进日，最久的是 %s（%d 天）"
            % (len(overdue), "、".join(x["customer"] for x in top), top[0]["days"]))
    if forecast["coverage"] < 60:
        suggestions.append(
            "管道信息不全：%d/%d 位在跟客户缺预计金额（覆盖率 %.1f%%），补齐后才能用于预测"
            % (len(forecast["unforecasted"]), forecast["active_customers"],
               forecast["coverage"]))
    untouched_hot = [c for c in active
                     if c.get("grade") in ("A", "B")
                     and c.get("name") not in touch_by_customer]
    if untouched_hot:
        suggestions.append(
            "重点客户零触达：%d 位 A/B 级客户本周没有记录任何沟通（%s）"
            % (len(untouched_hot),
               "、".join(str(c.get("name")) for c in untouched_hot[:3])))
    if window_events and completion < 50:
        suggestions.append(
            "日历执行率偏低：本周 %d 项日程仅完成 %d 项（%.1f%%），建议先补打卡再排新任务"
            % (len(window_events), done_count, completion))
    if high_risks:
        suggestions.append(
            "数据质量：%d 条高优问题待修（如缺分级/缺联系方式/长期静默），先修数据再谈策略"
            % len(high_risks))
    if not suggestions:
        suggestions.append("本周节奏正常：保持现有跟进频次，优先推进加权金额最高的 3 个机会")

    return {
        "generated_at": now.strftime("%Y-%m-%dT%H:%M:%S"),
        "period": {"start": start.isoformat(), "end": today.isoformat(), "days": days},
        "summary": {
            "active_customers": len(active),
            "new_customers": len(new_customers),
            "touches": len(touches),
            "meetings": len(meetings),
            "won": len(won),
            "lost": len(lost),
            "overdue": len(overdue),
            "calendar_events": len(window_events),
            "calendar_done": done_count,
            "completion_rate": completion,
            "pipeline_amount": forecast["pipeline_amount"],
            "weighted_amount": forecast["weighted_amount"],
            "coverage": forecast["coverage"],
            "health_score": audit["health_score"],
            "audit_issues": audit["issue_count"],
        },
        "touches_by_type": [
            {"type": k, "label": _type_label(k), "count": v}
            for k, v in sorted(touch_by_type.items(), key=lambda kv: (-kv[1], kv[0]))
        ],
        "top_touched": [
            {"name": k, "count": v}
            for k, v in sorted(touch_by_customer.items(), key=lambda kv: (-kv[1], kv[0]))[:5]
        ],
        "new_customer_list": sorted(new_customers, key=lambda x: x["date"]),
        "won_list": won,
        "lost_list": lost,
        "meetings": meetings,
        "overdue": overdue,
        "risks": [
            {"customer": x.get("customer", ""), "detail": x.get("detail", "")}
            for x in high_risks[:8]
        ],
        "top_opportunities": forecast["top_customers"][:5],
        "next_week": {"followups": next_followups, "events": next_events},
        "suggestions": suggestions,
        "notes": "周报只做只读聚合；成交/流失优先按 close/lose 登记的 won_date/"
                 "lost_date 归属，缺失才退回 updated_at（标注近似）；"
                 "管道金额为当前快照，不是周初对比。",
    }


def format_markdown(payload):
    s = payload["summary"]
    p = payload["period"]
    lines = [
        "# 销售周报 · %s ~ %s" % (p["start"], p["end"]),
        "",
        "> 生成于 %s｜共 %d 天｜只读聚合客户库与销售日历"
        % (payload["generated_at"][:16].replace("T", " "), p["days"]),
        "",
        "## 一、本周概览",
        "",
        "| 指标 | 数值 |",
        "|---|---|",
        "| 在跟客户 | %d 位 |" % s["active_customers"],
        "| 新增客户 | %d 位 |" % s["new_customers"],
        "| 沟通触达 | %d 次 |" % s["touches"],
        "| 会议/拜访 | %d 场 |" % s["meetings"],
        "| 成交 / 流失 | %d / %d |" % (s["won"], s["lost"]),
        "| 超期跟进 | %d 位 |" % s["overdue"],
        "| 日程完成率 | %d/%d（%.1f%%） |" % (
            s["calendar_done"], s["calendar_events"], s["completion_rate"]),
        "| 管道 / 加权 | %s / %s |" % (
            _money(s["pipeline_amount"]), _money(s["weighted_amount"])),
        "| 金额覆盖率 | %.1f%% |" % s["coverage"],
        "| 数据健康分 | %d/100（%d 条问题） |" % (s["health_score"], s["audit_issues"]),
        "",
        "## 二、客户触达",
        "",
    ]
    if payload["touches_by_type"]:
        lines.append("| 触达类型 | 次数 |")
        lines.append("|---|---|")
        for row in payload["touches_by_type"]:
            lines.append("| %s | %d |" % (row["label"], row["count"]))
        lines.append("")
        if payload["top_touched"]:
            lines.append("触达最密集：" + "、".join(
                "%s（%d 次）" % (x["name"], x["count"]) for x in payload["top_touched"]))
            lines.append("")
    else:
        lines.append("本周没有记录任何沟通触达——这是最重要的信号，先补记录。")
        lines.append("")

    lines += ["## 三、会议与拜访", ""]
    if payload["meetings"]:
        lines.append("| 日期 | 时间 | 事项 | 客户 | 状态 |")
        lines.append("|---|---|---|---|---|")
        for ev in payload["meetings"]:
            lines.append("| %s | %s | %s | %s | %s |" % (
                ev["date"], ev["time"] or "全天", ev["title"],
                ev["customer"] or "-", "已完成" if ev["status"] == "done" else "未完成"))
        lines.append("")
    else:
        lines.append("本周无线上会议或线下拜访记录。")
        lines.append("")

    lines += ["## 四、成单与流失", ""]
    if payload["won_list"] or payload["lost_list"]:
        for label, rows in (("成交", payload["won_list"]), ("流失", payload["lost_list"])):
            for row in rows:
                mark = "" if row.get("date_source", "won_date") != "updated_at" else "（按更新时间近似）"
                lines.append("- **%s** %s（%s）%s @ %s%s" % (
                    label, row["name"], row["grade"] or "未分级", _money(row["amount"]),
                    row["date"], mark))
        lines.append("")
    else:
        lines.append("本周无状态变更为成交或流失的客户。")
        lines.append("")

    lines += ["## 五、风险与数据质量", ""]
    if payload["overdue"]:
        lines.append("**超期跟进**：" + "；".join(
            "%s（%d 天）" % (x["customer"], x["days"]) for x in payload["overdue"][:8]))
        lines.append("")
    if payload["risks"]:
        lines.append("**高优数据问题**：")
        for risk in payload["risks"]:
            lines.append("- %s：%s" % (risk["customer"] or "全局", risk["detail"]))
        lines.append("")
    if not payload["overdue"] and not payload["risks"]:
        lines.append("本周无超期跟进与高优数据问题。")
        lines.append("")

    lines += ["## 六、下周计划", ""]
    if payload["next_week"]["followups"]:
        lines.append("**客户跟进**：" + "；".join(
            "%s %s" % (x["date"], x["customer"]) for x in payload["next_week"]["followups"][:10]))
        lines.append("")
    if payload["next_week"]["events"]:
        lines.append("**日历安排**：")
        for ev in payload["next_week"]["events"][:10]:
            lines.append("- %s %s %s（%s）" % (
                ev["date"], ev["time"] or "全天", ev["title"], ev["customer"] or "无客户"))
        lines.append("")

    lines += ["## 七、建议动作", ""]
    for idx, text in enumerate(payload["suggestions"], 1):
        lines.append("%d. %s" % (idx, text))
    lines += ["", "---", "", "*%s*" % payload["notes"]]
    return "\n".join(lines)


def _format_console(payload):
    s = payload["summary"]
    p = payload["period"]
    lines = [
        "════════ 销售周报 %s ~ %s ════════" % (p["start"], p["end"]),
        "在跟 %d｜新增 %d｜触达 %d｜会议 %d｜成交 %d｜流失 %d｜超期 %d"
        % (s["active_customers"], s["new_customers"], s["touches"], s["meetings"],
           s["won"], s["lost"], s["overdue"]),
        "管道 %s｜加权 %s｜覆盖率 %.1f%%｜健康分 %d"
        % (_money(s["pipeline_amount"]), _money(s["weighted_amount"]),
           s["coverage"], s["health_score"]),
        "",
        "建议动作：",
    ]
    for idx, text in enumerate(payload["suggestions"], 1):
        lines.append("  %d. %s" % (idx, text))
    lines.append("")
    lines.append("用 --out report.md 生成完整 Markdown 周报，或 --json 取结构化数据。")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="销售周报：本周概览/触达/会议/成单/风险/下周计划（只读聚合，v5.2）")
    ap.add_argument("--crm", default=customer_tracker.DEFAULT_CRM, help="客户库路径")
    ap.add_argument("--calendar", default=sales_calendar.DEFAULT_DB, help="销售日历路径")
    ap.add_argument("--now", help="模拟当前时间 YYYY-MM-DD [HH:MM]（测试用）")
    ap.add_argument("--days", type=int, default=7, help="统计窗口天数（默认 7）")
    ap.add_argument("--out", help="把完整 Markdown 周报写入该路径")
    ap.add_argument("--json", action="store_true", help="机读 JSON 输出（含 markdown 字段）")
    args = ap.parse_args(argv)

    try:
        now = _now(args.now)
    except ValueError as e:
        print("错误: %s" % e, file=sys.stderr)
        return 2
    if args.days < 1:
        print("错误: --days 至少为 1", file=sys.stderr)
        return 2

    try:
        crm_store, err = customer_tracker._load_or_migrate(args.crm)
        if err:
            print("错误: %s" % err, file=sys.stderr)
            return 2
        cal_store = sales_calendar.load_store(args.calendar)
    except ValueError as e:
        print("错误: %s" % e, file=sys.stderr)
        return 2

    payload = build_review(crm_store, cal_store, now, args.days)
    markdown = format_markdown(payload)

    if args.out:
        target = os.path.abspath(args.out)
        parent = os.path.dirname(target)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(target, "w", encoding="utf-8") as f:
            f.write(markdown + "\n")

    if args.json:
        out = dict(payload)
        out["markdown"] = markdown
        out["output_path"] = os.path.abspath(args.out) if args.out else None
        print(json.dumps(out, ensure_ascii=False, indent=2))
    elif args.out:
        print(_format_console(payload))
        print("\n已写入周报: %s" % os.path.abspath(args.out))
    else:
        print(markdown)
    return 0


if __name__ == "__main__":
    sys.exit(main())
