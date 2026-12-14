#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""followup_sync.py — 客户档案"下次跟进" → 销售日历 followup 事件（v5.2 新增）

解决的问题：客户档案里 `next_followup_date` 只是一个字段，不会出现在日历、
不会被 `calendar check` 提醒、也不会导出 ICS。本脚本把它幂等地物化为日历事件：

    customer_tracker（next_followup_date）
              ↓  只读
    followup_sync（本脚本：窗口过滤 + 去重 + 冲突检测）
              ↓  写入
    sales_calendar（followup 事件 → 超期提醒 / ICS 导出 / 每日简报）

设计要点：
- **幂等**：同一客户 + 同一日期已存在未完成 followup 事件时跳过，重复执行不重复建。
- **只加不删**：客户改期后旧事件不会被自动删除（避免误删人工安排），
  需要清理时用 `sales_calendar.py done` 或手工取消。
- **可预演**：`--dry-run` 只输出计划，不写文件，便于先给用户确认。
- **不动客户库**：本脚本只读客户档案，不修改 `next_followup_date`。

用法：
    python scripts/followup_sync.py                      # 同步未来 7 天
    python scripts/followup_sync.py --days 14            # 未来 14 天
    python scripts/followup_sync.py --only-overdue       # 只补已超期的
    python scripts/followup_sync.py --dry-run --json     # 预演 + 机读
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

SYNC_NOTE = "[自动同步] 来自客户档案 next_followup_date"
STATUS_ORDER = {"create": 0, "exists": 1, "invalid_date": 2, "out_of_window": 3}


def _parse_date(text):
    return datetime.datetime.strptime(str(text).strip(), "%Y-%m-%d").date()


def _now(text=None):
    if not text:
        return datetime.datetime.now()
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.datetime.strptime(str(text).strip(), fmt)
        except ValueError:
            continue
    raise ValueError("无法解析时间 %r（建议 YYYY-MM-DD 或 ISO）" % text)


def _existing_followups(cal_store):
    """已占用的跟进：返回 (客户, 日期) 与 (客户, 备注) 两组键。

    日期键用于普通同步去重；备注键用于超期补跟进去重（补跟进日期是"今天"，
    不能按日期判断，否则每天都会重复建一条）。
    """
    by_date, by_note = set(), set()
    for ev in cal_store.get("events", []):
        if not isinstance(ev, dict):
            continue
        if ev.get("status", "open") != "open" or ev.get("type") != "followup":
            continue
        customer = str(ev.get("customer") or "").strip()
        day = str(ev.get("date") or "").strip()
        note = str(ev.get("note") or "").strip()
        if customer and day:
            by_date.add((customer, day))
        if customer and note:
            by_note.add((customer, note))
    return by_date, by_note


def _overdue_note(due, overdue_days):
    return "[自动同步] 原定 %s，已超期 %d 天" % (due.isoformat(), overdue_days)


def build_plan(crm_store, cal_store, now=None, days=7, only_overdue=False):
    """生成同步计划（纯函数，不写文件）。返回可 JSON 序列化的 dict。"""
    now = now or datetime.datetime.now()
    today = now.date()
    days = max(0, int(days))
    horizon = today + datetime.timedelta(days=days)
    occupied_dates, occupied_notes = _existing_followups(cal_store)

    customers = [c for c in crm_store.get("customers", []) if isinstance(c, dict)]
    active = [c for c in customers if c.get("status", "active") == "active"]

    items = []
    for c in active:
        name = str(c.get("name") or "").strip()
        raw = str(c.get("next_followup_date") or "").strip()
        if not name or not raw:
            continue
        grade = str(c.get("grade") or "")
        stage = str(c.get("stage") or "")
        try:
            due = _parse_date(raw)
        except ValueError:
            items.append({
                "customer": name, "grade": grade, "stage": stage, "date": raw,
                "status": "invalid_date",
                "reason": "下次跟进日期非法（应为 YYYY-MM-DD）",
            })
            continue

        if only_overdue:
            in_window = due < today
            window_hint = "早于今天"
        else:
            in_window = today <= due <= horizon
            window_hint = "不在今天~%s 窗口内" % horizon.isoformat()
        if not in_window:
            items.append({
                "customer": name, "grade": grade, "stage": stage,
                "date": due.isoformat(), "status": "out_of_window",
                "reason": window_hint,
            })
            continue

        overdue_days = (today - due).days if due < today else 0
        if overdue_days > 0:
            # 超期跟进不能排到过去：落到今天补做，备注里保留原定日期便于追溯
            event_date = today
            title = "补跟进 %s" % name
            note = _overdue_note(due, overdue_days)
        else:
            event_date = due
            title = "跟进 %s" % name
            note = SYNC_NOTE

        duplicate = ((name, note) in occupied_notes if overdue_days > 0
                     else (name, event_date.isoformat()) in occupied_dates)
        if duplicate:
            items.append({
                "customer": name, "grade": grade, "stage": stage,
                "date": event_date.isoformat(), "due_date": due.isoformat(),
                "status": "exists",
                "reason": ("已存在同源补跟进" if overdue_days > 0
                           else "同日已有未完成 followup 事件"),
            })
            continue

        items.append({
            "customer": name, "grade": grade, "stage": stage,
            "date": event_date.isoformat(), "due_date": due.isoformat(),
            "status": "create", "overdue_days": overdue_days,
            "title": title, "note": note,
        })

    items.sort(key=lambda x: (x["date"], STATUS_ORDER.get(x["status"], 9), x["customer"]))
    counts = {}
    for item in items:
        counts[item["status"]] = counts.get(item["status"], 0) + 1

    return {
        "generated_at": now.strftime("%Y-%m-%dT%H:%M:%S"),
        "window": {
            "mode": "overdue" if only_overdue else "future",
            "start": today.isoformat(),
            "end": (today if only_overdue else horizon).isoformat(),
            "days": days,
        },
        "summary": {
            "active_customers": len(active),
            "with_next_followup": sum(1 for c in active
                                      if str(c.get("next_followup_date") or "").strip()),
            "create": counts.get("create", 0),
            "exists": counts.get("exists", 0),
            "out_of_window": counts.get("out_of_window", 0),
            "invalid_date": counts.get("invalid_date", 0),
        },
        "items": items,
        "notes": "只读客户档案；create 项会在 apply 阶段写入销售日历，重复执行不会重复创建。",
    }


def apply_plan(plan, cal_store, strict=False):
    """把计划中的 create 项写入日历（内存），返回 (created, skipped)。"""
    created, skipped = [], []
    for item in plan.get("items", []):
        if item.get("status") != "create":
            continue
        ev = sales_calendar.new_event(
            "followup", item["title"], item["date"],
            customer=item["customer"], stage=item.get("stage", ""),
            note=item.get("note", SYNC_NOTE))
        saved, conflicts, warnings = sales_calendar.add_event(
            cal_store, ev, strict=strict)
        if saved:
            created.append({"customer": item["customer"], "date": item["date"],
                            "event_id": ev["id"],
                            "conflict_warnings": len(warnings)})
        else:
            skipped.append({"customer": item["customer"], "date": item["date"],
                            "reason": "时间冲突未写入", "conflicts": conflicts})
    return created, skipped


def format_plan(payload, created=None, skipped=None):
    s = payload["summary"]
    window = payload["window"]
    head = ("未来 %d 天" % window["days"]) if window["mode"] == "future" else "仅已超期"
    lines = [
        "════════ 跟进同步计划 @ %s（%s，%s ~ %s） ════════"
        % (payload["generated_at"][:16].replace("T", " "), head,
           window["start"], window["end"]),
        "在跟客户 %d 位｜有下次跟进 %d 位｜待创建 %d｜已存在 %d｜超窗 %d｜日期非法 %d"
        % (s["active_customers"], s["with_next_followup"], s["create"],
           s["exists"], s["out_of_window"], s["invalid_date"]),
    ]
    sign = {"create": "+", "exists": "=", "invalid_date": "!", "out_of_window": "·"}
    for item in payload["items"][:30]:
        extra = ""
        if item["status"] == "create" and item.get("overdue_days"):
            extra = "（原定 %s，超期 %d 天，改到今天补做）" % (
                item.get("due_date", "?"), item["overdue_days"])
        if item["status"] in ("invalid_date", "out_of_window"):
            extra = "（%s）" % item["reason"]
        lines.append("  %s %s %s%s%s" % (
            sign.get(item["status"], "?"), item["date"], item["customer"],
            ("（%s/%s）" % (item["grade"], item["stage"])
             if item.get("grade") or item.get("stage") else ""), extra))
    if len(payload["items"]) > 30:
        lines.append("  … 其余 %d 条见 --json" % (len(payload["items"]) - 30))

    if created is not None:
        lines.append("写入结果：新建 %d 条｜跳过 %d 条" % (len(created), len(skipped)))
        for item in skipped[:5]:
            lines.append("  跳过 %s %s：%s" % (item["date"], item["customer"], item["reason"]))
    else:
        lines.append("（预演模式，未写入任何文件；去掉 --dry-run 才会落盘）")
    lines.append(payload["notes"])
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="把客户档案的下次跟进日期同步为销售日历 followup 事件（幂等，v5.2）")
    ap.add_argument("--crm", default=customer_tracker.DEFAULT_CRM, help="客户库路径")
    ap.add_argument("--calendar", default=sales_calendar.DEFAULT_DB, help="销售日历路径")
    ap.add_argument("--now", help="模拟当前时间 YYYY-MM-DD [HH:MM]（测试用）")
    ap.add_argument("--days", type=int, default=7, help="未来窗口天数（默认 7，0 表示仅今天）")
    ap.add_argument("--only-overdue", action="store_true", help="只同步已超期的跟进日期")
    ap.add_argument("--strict", action="store_true", help="日历时间冲突时跳过该条（默认警告并写入）")
    ap.add_argument("--dry-run", action="store_true", help="只预演，不写日历")
    ap.add_argument("--json", action="store_true", help="机读 JSON 输出")
    args = ap.parse_args(argv)

    try:
        now = _now(args.now)
    except ValueError as e:
        print("错误: %s" % e, file=sys.stderr)
        return 2
    if args.days < 0:
        print("错误: --days 不能为负数", file=sys.stderr)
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

    plan = build_plan(crm_store, cal_store, now, args.days, args.only_overdue)

    created, skipped = [], []
    if not args.dry_run and plan["summary"]["create"]:
        created, skipped = apply_plan(plan, cal_store, strict=args.strict)
        if created:
            try:
                sales_calendar.save_store(args.calendar, cal_store)
            except OSError as e:
                print("错误: 写入日历失败: %s" % e, file=sys.stderr)
                return 2

    if args.json:
        payload = dict(plan)
        payload["applied"] = not args.dry_run
        payload["result"] = {"created": created, "skipped": skipped}
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(format_plan(plan, None if args.dry_run else created,
                          None if args.dry_run else skipped))
    return 0


if __name__ == "__main__":
    sys.exit(main())
