# -*- coding: utf-8 -*-
"""统一销售日历脚本（sales_calendar.py）v3.0

覆盖线上会议（腾讯会议/Zoom/Teams 等）与线下见面拜访两类场景的统一销售活动日历：
会前邀约、会议/拜访安排、会后跟进触达节点、待办提醒。
数据为本地 JSON（sales-calendar/calendar.json），零第三方依赖。

用法（子命令）：
  python sales_calendar.py add --type meeting_offline --customer 王总 --title 上门拜访 \
      --date 2026-09-12 --time 14:00 --duration 60 --location 客户公司
  python sales_calendar.py list --customer 王总 --from 2026-09-01 --to 2026-09-30
  python sales_calendar.py ics --customer 王总 --output plan.ics
  python sales_calendar.py done --id evt-xxxx
  python sales_calendar.py check                 # 超期未完成提醒
  python sales_calendar.py import-followup --grade A --name 王总 --date 2026-09-10
  python sales_calendar.py --demo

设计说明（详见 references/sales-calendar.md）：
- 单一事实源：calendar.json 为源，ICS 仅导出不回读（避免实现 ICS 解析器）
- 冲突检测：同日定时事件时间区间重叠视为冲突；默认警告后保存，--strict 时拒绝
"""
import argparse
import datetime
import json
import os
import shutil
import sys
import uuid

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

# 复用 followup_plan 的节奏表与 ICS 工具（单向依赖：sales_calendar → followup_plan）
from followup_plan import PLAYBOOK, touchpoint_date, _ics_escape, _ics_fold, _safe_filename
from atomic_json import save_json_atomic

DEFAULT_DB = os.path.join("sales-calendar", "calendar.json")
CURRENT_SCHEMA = 1

# 事件类型（场景中立，线上线下统一枚举）
EVENT_TYPES = {
    "pre_invite": "会前邀约",
    "meeting_online": "线上会议",
    "meeting_offline": "线下拜访",
    "followup": "跟进触达",
    "todo": "待办提醒",
}
TYPE_LABEL = dict(EVENT_TYPES)
TYPE_LABEL.update({v: k for k, v in EVENT_TYPES.items()})  # 中文别名反查

STATUS_LABEL = {"open": "未完成", "done": "已完成", "cancelled": "已取消"}


# ── 存储层（load / migrate / save） ──────────────────────────────────────────

def load_store(path):
    """加载日历库；文件不存在返回空库。坏文件抛 ValueError 由调用方处理。"""
    if not os.path.exists(path):
        return {"schema_version": CURRENT_SCHEMA, "events": []}
    try:
        with open(path, "r", encoding="utf-8") as f:
            store = json.load(f)
    except json.JSONDecodeError as e:
        raise ValueError("日历文件不是合法 JSON: %s" % e)
    if not isinstance(store, dict) or not isinstance(store.get("events", []), list):
        raise ValueError("日历文件结构错误：应为 {schema_version, events:[...]}")
    try:
        store["schema_version"] = int(store.get("schema_version", CURRENT_SCHEMA))
    except (TypeError, ValueError):
        store["schema_version"] = 0
    store.setdefault("events", [])
    return store


def save_store(path, store):
    """原子落盘（tmp → fsync → .bak → replace），崩溃不损坏库文件。"""
    save_json_atomic(path, store)


def _repair_event(ev):
    """为单条事件补齐缺失字段（半损坏记录不再引发 KeyError）。"""
    ev.setdefault("id", "evt-%s" % uuid.uuid4().hex[:8])
    ev.setdefault("type", "todo")
    ev.setdefault("title", "")
    ev.setdefault("customer", "")
    ev.setdefault("date", "")
    ev.setdefault("time", "")
    ev.setdefault("duration", 30)
    ev.setdefault("location", "")
    ev.setdefault("channel", "")
    ev.setdefault("stage", "")
    ev.setdefault("note", "")
    ev.setdefault("status", "open")
    ev.setdefault("created_at", _now_iso())
    ev.setdefault("done_at", None)


def migrate(store):
    """版本迁移钩子：v(n) → v(n+1) 依次应用 _MIGRATIONS[n]。当前仅有占位链。"""
    changed = False
    while store["schema_version"] < CURRENT_SCHEMA:
        func = _MIGRATIONS.get(store["schema_version"])
        if func is None:
            break
        func(store)
        store["schema_version"] += 1
        changed = True
    return changed


_MIGRATIONS = {}  # 例：{1: _migrate_1_to_2}


# ── 事件构造与查询 ───────────────────────────────────────────────────────────

def _now_iso():
    return datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def _parse_date(s):
    return datetime.datetime.strptime(s, "%Y-%m-%d").date()


def _parse_time(s):
    return datetime.datetime.strptime(s, "%H:%M").time()


def _event_end_minutes(ev):
    """事件结束时刻（分钟数），全天/坏时间记录返回 None。"""
    start = _event_start_minutes(ev)
    if start is None:
        return None
    try:
        return start + int(ev.get("duration", 30))
    except (TypeError, ValueError):
        return start + 30


def _event_start_minutes(ev):
    if not ev.get("time"):
        return None
    try:
        h, m = str(ev["time"]).split(":")[:2]
        return int(h) * 60 + int(m)
    except (ValueError, IndexError):
        return None


def new_event(event_type, title, date, customer="", time_str=None, duration=30,
              location="", channel="", stage="", note="", event_id=None):
    ev = {
        "id": event_id or ("evt-%s" % uuid.uuid4().hex[:8]),
        "type": event_type,
        "title": title,
        "customer": customer,
        "date": date,
        "time": time_str or "",
        "duration": int(duration),
        "location": location or "",
        "channel": channel or "",
        "stage": stage or "",
        "note": note or "",
        "status": "open",
        "created_at": _now_iso(),
        "done_at": None,
    }
    return ev


def add_event(store, ev, strict=False):
    """追加事件并做冲突检测。返回 (saved, conflicts, warnings)。

    conflicts：同日定时事件时间区间重叠（拒绝条件）
    warnings：同日已有其他安排（提示级别，不拒绝）
    strict=True 时存在冲突则不保存。
    """
    conflicts, warnings = [], []
    for other in store["events"]:
        if other.get("date") != ev["date"] or other.get("status") == "cancelled":
            continue
        s1, e1 = _event_start_minutes(ev), _event_end_minutes(ev)
        s2, e2 = _event_start_minutes(other), _event_end_minutes(other)
        if s1 is not None and s2 is not None:
            if s1 < e2 and s2 < e1:  # 区间重叠
                conflicts.append(other)
        else:
            warnings.append(other)
    if conflicts and strict:
        return False, conflicts, warnings
    store["events"].append(ev)
    store["events"].sort(key=lambda e: (e["date"], e.get("time") or "99:99"))
    return True, conflicts, warnings


def filter_events(events, customer=None, event_type=None, date_from=None,
                  date_to=None, status=None):
    result = []
    for ev in events:
        if customer and ev.get("customer") != customer:
            continue
        if event_type and ev.get("type") != event_type:
            continue
        if date_from and ev["date"] < date_from:
            continue
        if date_to and ev["date"] > date_to:
            continue
        if status and ev.get("status", "open") != status:
            continue
        result.append(ev)
    return sorted(result, key=lambda e: (e["date"], e.get("time") or "99:99"))


def overdue_events(store, now):
    """已超期未完成：date < today，或 date == today 且结束时刻已过。"""
    today = now.date()
    now_min = now.hour * 60 + now.minute
    result = []
    for ev in store["events"]:
        if ev.get("status", "open") != "open":
            continue
        try:
            d = _parse_date(ev["date"])
        except (ValueError, TypeError, KeyError):
            continue  # 坏日期记录跳过，不阻断整体检查
        if d < today:
            result.append(ev)
        elif d == today and ev.get("time"):
            if _event_end_minutes(ev) <= now_min:
                result.append(ev)
    return result


def followup_events(grade, meeting_date, name, product, skip_weekends=True):
    """按 followup_plan 节奏表生成跟进触点事件（import-followup / --calendar 复用）。"""
    grade = str(grade or "").strip().upper()
    if grade not in PLAYBOOK:
        raise ValueError("未知客户分级 %r（可选: %s）" % (grade, "/".join(PLAYBOOK)))
    info = PLAYBOOK[grade]
    events = []
    for code, offset, goal, script, criteria in info["touchpoints"]:
        if offset is None:
            date = touchpoint_date(meeting_date, 30, skip_weekends)
            note = "目标: %s | 话术: %s | 达标: %s（每月循环，此处生成首个）" % (goal, script, criteria)
        else:
            date = touchpoint_date(meeting_date, offset, skip_weekends)
            note = "目标: %s | 话术: %s | 达标: %s" % (goal, script, criteria)
        events.append(new_event(
            "followup",
            "[%s] %s - %s" % (code, name, goal),
            date.isoformat(),
            customer=name,
            note=note,
        ))
    return events


# ── ICS 导出（calendar.json → 单向导出，不回读） ────────────────────────────

def build_ics(events, alarm_minutes=60):
    from datetime import timezone as _tz
    dtstamp = datetime.datetime.now(_tz.utc).strftime("%Y%m%dT%H%M%SZ")
    out = ["BEGIN:VCALENDAR", "VERSION:2.0",
           "PRODID:-//tencent-meeting-OCR//sales_calendar//CN", "CALSCALE:GREGORIAN",
           "METHOD:PUBLISH"]
    for ev in events:
        out.append(_ics_fold("BEGIN:VEVENT"))
        out.append(_ics_fold("UID:%s@tencent-meeting-ocr" % ev["id"]))
        out.append(_ics_fold("DTSTAMP:%s" % dtstamp))
        if ev.get("time"):
            start = "%sT%s00" % (ev["date"].replace("-", ""), ev["time"].replace(":", ""))
            end_dt = (datetime.datetime.strptime("%s %s" % (ev["date"], ev["time"]),
                                                 "%Y-%m-%d %H:%M")
                      + datetime.timedelta(minutes=int(ev.get("duration", 30))))
            end = end_dt.strftime("%Y%m%dT%H%M00")
            out.append(_ics_fold("DTSTART:%s" % start))
            out.append(_ics_fold("DTEND:%s" % end))
        else:
            start_d = _parse_date(ev["date"])
            out.append(_ics_fold("DTSTART;VALUE=DATE:%s" % start_d.strftime("%Y%m%d")))
            out.append(_ics_fold("DTEND;VALUE=DATE:%s"
                                 % (start_d + datetime.timedelta(days=1)).strftime("%Y%m%d")))
        summary = "[%s] %s" % (TYPE_LABEL.get(ev["type"], ev["type"]), ev["title"])
        out.append(_ics_fold("SUMMARY:%s" % _ics_escape(summary)))
        desc_parts = ["客户: %s" % ev.get("customer", "—")]
        if ev.get("location"):
            desc_parts.append("地点: %s" % ev["location"])
        if ev.get("channel"):
            desc_parts.append("渠道: %s" % ev["channel"])
        if ev.get("stage"):
            desc_parts.append("阶段: %s" % ev["stage"])
        if ev.get("note"):
            desc_parts.append("备注: %s" % ev["note"])
        out.append(_ics_fold("DESCRIPTION:%s" % _ics_escape(" | ".join(desc_parts))))
        if ev.get("location"):
            out.append(_ics_fold("LOCATION:%s" % _ics_escape(ev["location"])))
        out.append(_ics_fold("BEGIN:VALARM"))
        out.append(_ics_fold("ACTION:DISPLAY"))
        out.append(_ics_fold("TRIGGER:-PT%dM" % int(alarm_minutes)))
        out.append(_ics_fold("DESCRIPTION:%s" % _ics_escape("销售日历提醒: %s" % ev["title"])))
        out.append(_ics_fold("END:VALARM"))
        out.append(_ics_fold("END:VEVENT"))
    out.append(_ics_fold("END:VCALENDAR"))
    return "\r\n".join(out) + "\r\n"


# ── 输出格式化 ───────────────────────────────────────────────────────────────

def format_event_line(ev):
    if ev.get("time"):
        time_str = "%s+%dm" % (ev["time"], ev.get("duration", 30))
    else:
        time_str = "全天"
    loc = (" @%s" % ev["location"]) if ev.get("location") else ""
    cust = ev.get("customer") or "—"
    return "%s  %s  [%s] %s  客户:%s  %s%s" % (
        ev["date"], time_str,
        TYPE_LABEL.get(ev["type"], ev["type"]), ev["title"], cust,
        STATUS_LABEL.get(ev.get("status", "open"), ev.get("status")), loc)


def format_event_list(events):
    if not events:
        return "（无匹配事件）"
    lines = []
    cur_date = None
    for ev in events:
        if ev["date"] != cur_date:
            cur_date = ev["date"]
            lines.append("── %s ──" % cur_date)
        lines.append("  %s  (#%s)" % (format_event_line(ev), ev["id"]))
    return "\n".join(lines)


def format_overdue(events):
    if not events:
        return "✓ 无超期未完成的销售活动"
    lines = ["⚠ 发现 %d 条超期未完成活动：" % len(events)]
    by_customer = {}
    for ev in events:
        by_customer.setdefault(ev.get("customer") or "未关联客户", []).append(ev)
    for cust, evs in by_customer.items():
        lines.append("  【%s】" % cust)
        for ev in evs:
            lines.append("    - %s  %s（%s）" % (
                ev["date"], ev["title"], TYPE_LABEL.get(ev["type"], ev["type"])))
    lines.append("建议：优先补做 A/B 级客户超期触点；连续两次未执行按 playbook 降级。")
    return "\n".join(lines)


# ── 子命令实现 ───────────────────────────────────────────────────────────────

def _load_or_fail(path):
    try:
        store = load_store(path)
    except ValueError as e:
        print("错误: %s" % e, file=sys.stderr)
        return None
    for ev in store["events"]:
        _repair_event(ev)  # 每次加载补齐缺失字段，防半损坏记录 KeyError
    if migrate(store):
        # 备份与原子替换由 save_store（atomic_json）统一保证（迁移写也留 .bak）
        print("已备份旧版本数据到: %s.bak" % path, file=sys.stderr)
        save_store(path, store)
        print("日历数据已迁移到 schema v%d" % CURRENT_SCHEMA, file=sys.stderr)
    return store


def cmd_add(args, path):
    # 先按英文枚举直查，未命中再反查中文别名（TYPE_LABEL 为双向映射，
    # 直接 .get 会把英文键误映射成中文标签）
    ev_type = args.type if args.type in EVENT_TYPES else TYPE_LABEL.get(args.type)
    if ev_type not in EVENT_TYPES:
        print("错误: 未知事件类型 %s（可选: %s）" % (args.type, "/".join(EVENT_TYPES)),
              file=sys.stderr)
        return 2
    try:
        _parse_date(args.date)
        if args.time:
            _parse_time(args.time)
    except ValueError as e:
        print("错误: 日期/时间格式不合法（YYYY-MM-DD / HH:MM）: %s" % e, file=sys.stderr)
        return 2
    store = _load_or_fail(path)
    if store is None:
        return 2
    ev = new_event(ev_type, args.title, args.date, customer=args.customer,
                   time_str=args.time, duration=args.duration,
                   location=args.location, channel=args.channel,
                   stage=args.stage, note=args.note)
    saved, conflicts, warnings = add_event(store, ev, strict=args.strict)
    if not saved:
        print("冲突：同日同时段已有安排，--strict 模式拒绝保存：", file=sys.stderr)
        for c in conflicts:
            print("  - %s" % format_event_line(c), file=sys.stderr)
        return 2
    for c in conflicts:
        print("⚠ 时间冲突（已保存，可用 --strict 拒绝）: %s" % format_event_line(c),
              file=sys.stderr)
    for w in warnings:
        print("提示: 同日已有安排 %s" % format_event_line(w), file=sys.stderr)
    save_store(path, store)
    print("已添加: %s (#%s)" % (format_event_line(ev), ev["id"]))
    print("日历库: %s（共 %d 条）" % (path, len(store["events"])))
    return 0


def cmd_list(args, path):
    store = _load_or_fail(path)
    if store is None:
        return 2
    date_from = date_to = None
    try:
        if args.from_date:
            date_from = _parse_date(args.from_date).isoformat()
        if args.to_date:
            date_to = _parse_date(args.to_date).isoformat()
    except ValueError:
        print("错误: --from/--to 应为 YYYY-MM-DD", file=sys.stderr)
        return 2
    ev_type = TYPE_LABEL.get(args.type, args.type) if args.type else None
    events = filter_events(store["events"], customer=args.customer,
                           event_type=ev_type, date_from=date_from, date_to=date_to,
                           status=args.status)
    if args.json:
        print(json.dumps({"count": len(events), "events": events},
                         ensure_ascii=False, indent=2))
    else:
        print("销售日历（%d 条）" % len(events))
        print(format_event_list(events))
    return 0


def cmd_ics(args, path):
    store = _load_or_fail(path)
    if store is None:
        return 2
    date_from = date_to = None
    try:
        if args.from_date:
            date_from = _parse_date(args.from_date).isoformat()
        if args.to_date:
            date_to = _parse_date(args.to_date).isoformat()
    except ValueError:
        print("错误: --from/--to 应为 YYYY-MM-DD", file=sys.stderr)
        return 2
    events = filter_events(store["events"], customer=args.customer,
                           date_from=date_from, date_to=date_to,
                           status=args.status)
    if not events:
        print("无匹配事件，未生成 ICS", file=sys.stderr)
        return 2
    content = build_ics(events, alarm_minutes=args.alarm_minutes)
    out_path = args.output or os.path.join(
        "sales-calendar", "%s.ics" % _safe_filename(args.customer or "全部日程"))
    try:
        os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
        with open(out_path, "w", encoding="utf-8", newline="") as f:
            f.write(content)
    except OSError as e:
        print("写入 ICS 失败: %s" % e, file=sys.stderr)
        return 2
    print("ICS 已导出: %s（%d 个事件）" % (out_path, len(events)))
    return 0


def cmd_done(args, path):
    store = _load_or_fail(path)
    if store is None:
        return 2
    for ev in store["events"]:
        if ev["id"] == args.id:
            if ev.get("status") == "done":
                print("事件 #%s 已是完成状态" % args.id)
                return 0
            ev["status"] = "done"
            ev["done_at"] = _now_iso()
            save_store(path, store)
            print("已完成: %s" % format_event_line(ev))
            return 0
    print("错误: 找不到事件 #%s（用 list 查看全部 id）" % args.id, file=sys.stderr)
    return 2


def cmd_check(args, path):
    store = _load_or_fail(path)
    if store is None:
        return 2
    now = _parse_now(args.now)
    if now is None:
        print("错误: --now 格式应为 'YYYY-MM-DD HH:MM' 或 'YYYY-MM-DD'", file=sys.stderr)
        return 2
    events = overdue_events(store, now)
    if args.json:
        print(json.dumps({"now": now.strftime("%Y-%m-%d %H:%M"), "count": len(events),
                          "events": events}, ensure_ascii=False, indent=2))
    else:
        print("超期检查 @ %s" % now.strftime("%Y-%m-%d %H:%M"))
        print(format_overdue(events))
    return 0


def _parse_now(now_str):
    """解析 --now 注入时间；缺省用当前时间；非法格式返回 None（由调用方报错）。"""
    if not now_str:
        return datetime.datetime.now()
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.datetime.strptime(now_str, fmt)
        except ValueError:
            continue
    return None


def cmd_import_followup(args, path):
    try:
        meeting_date = _parse_date(args.date)
    except ValueError:
        print("错误: --date 应为 YYYY-MM-DD", file=sys.stderr)
        return 2
    store = _load_or_fail(path)
    if store is None:
        return 2
    events = followup_events(args.grade, meeting_date, args.name, args.product,
                             skip_weekends=not args.no_skip_weekends)
    added = 0
    for ev in events:
        add_event(store, ev)
        added += 1
    save_store(path, store)
    print("已导入 %d 个跟进触点到日历（%s / %s / %s 级节奏）" % (
        added, args.name, args.product, args.grade))
    for ev in events:
        print("  %s" % format_event_line(ev))
    print("日历库: %s（共 %d 条）" % (path, len(store["events"])))
    return 0


# ── CLI ──────────────────────────────────────────────────────────────────────

def main(argv=None):
    # --db 同时支持「子命令前」与「子命令后」两种写法：主/子 parser 共享 common，
    # default=SUPPRESS 避免子 parser 默认值覆盖主 parser 已解析的值。
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--db", default=argparse.SUPPRESS,
                        help="日历库路径（默认 sales-calendar/calendar.json）")
    parser = argparse.ArgumentParser(
        parents=[common],
        description="统一销售日历：线上会议 + 线下拜访 + 跟进触达 + 待办（本地 JSON，零依赖）")
    sub = parser.add_subparsers(dest="command")

    p_add = sub.add_parser("add", parents=[common], help="添加日程（自动冲突检测）")
    p_add.add_argument("--type", required=True,
                       help="事件类型: pre_invite/meeting_online/meeting_offline/followup/todo")
    p_add.add_argument("--title", required=True, help="标题，如「与王总线上演示方案」")
    p_add.add_argument("--date", required=True, help="日期 YYYY-MM-DD")
    p_add.add_argument("--customer", default="", help="关联客户名")
    p_add.add_argument("--time", help="开始时间 HH:MM（缺省为全天事件）")
    p_add.add_argument("--duration", type=int, default=30, help="时长分钟（默认 30）")
    p_add.add_argument("--location", default="", help="地点/会议入口（会议号/链接/地址）")
    p_add.add_argument("--channel", default="", help="渠道: tencent-meeting/zoom/…/offline")
    p_add.add_argument("--stage", default="", help="购买阶段: 认知/兴趣/比较/决策/行动")
    p_add.add_argument("--note", default="", help="备注")
    p_add.add_argument("--strict", action="store_true", help="时间冲突时拒绝保存（默认仅警告）")

    p_list = sub.add_parser("list", parents=[common], help="查询日程（按客户/类型/时间段/状态）")
    p_list.add_argument("--customer", help="按客户过滤")
    p_list.add_argument("--type", help="按事件类型过滤")
    p_list.add_argument("--from", dest="from_date", help="起始日期 YYYY-MM-DD（含）")
    p_list.add_argument("--to", dest="to_date", help="截止日期 YYYY-MM-DD（含）")
    p_list.add_argument("--status", choices=["open", "done", "cancelled"], help="按状态过滤")
    p_list.add_argument("--json", action="store_true", help="机读 JSON 输出")

    p_ics = sub.add_parser("ics", parents=[common], help="导出 ICS 日历文件（可按客户/时间段过滤）")
    p_ics.add_argument("--customer", help="按客户过滤")
    p_ics.add_argument("--from", dest="from_date", help="起始日期 YYYY-MM-DD")
    p_ics.add_argument("--to", dest="to_date", help="截止日期 YYYY-MM-DD")
    p_ics.add_argument("--status", help="按状态过滤（默认全部）")
    p_ics.add_argument("--alarm-minutes", type=int, default=60, help="提醒提前分钟（默认 60）")
    p_ics.add_argument("--output", help="输出路径（默认 sales-calendar/<客户名>.ics）")

    p_done = sub.add_parser("done", parents=[common], help="标记事件完成")
    p_done.add_argument("--id", required=True, help="事件 id（evt-xxxx）")

    p_check = sub.add_parser("check", parents=[common], help="超期未完成检查与提醒")
    p_check.add_argument("--now", help="模拟当前时间（测试用）: YYYY-MM-DD [HH:MM]")
    p_check.add_argument("--json", action="store_true", help="机读 JSON 输出")

    p_imp = sub.add_parser("import-followup", parents=[common],
                           help="按 followup_plan 节奏表批量导入跟进触点")
    p_imp.add_argument("--grade", choices=["A", "B", "C", "D"], required=True, help="客户分级")
    p_imp.add_argument("--name", required=True, help="客户名")
    p_imp.add_argument("--date", required=True, help="会议日期 YYYY-MM-DD")
    p_imp.add_argument("--product", default="未指定产品", help="产品名")
    p_imp.add_argument("--no-skip-weekends", action="store_true", help="不跳过周末")

    parser.add_argument("--demo", action="store_true", help="内置样例演示（不落盘）")

    args = parser.parse_args(argv)

    if args.demo:
        _demo()
        return 0
    if not args.command:
        parser.print_help()
        return 0
    path = getattr(args, "db", DEFAULT_DB)
    handlers = {"add": cmd_add, "list": cmd_list, "ics": cmd_ics,
                "done": cmd_done, "check": cmd_check, "import-followup": cmd_import_followup}
    return handlers[args.command](args, path)


def _demo():
    meeting = new_event("meeting_online", "与王总线上演示方案", "2026-09-12",
                        customer="王总", time_str="14:00", duration=45,
                        location="腾讯会议 123-456-789", channel="tencent-meeting",
                        stage="决策")
    visit = new_event("meeting_offline", "上门拜访李姐（签约面谈）", "2026-09-13",
                      customer="李姐", time_str="10:00", duration=90,
                      location="客户公司·国贸中心 32F", channel="offline", stage="行动")
    events = [meeting, visit] + followup_events(
        "A", datetime.date(2026, 9, 12), "王总", "智能客户管理系统")
    print("════════ 销售日历演示（不落盘） ════════")
    print(format_event_list(events))
    print("")
    print("提示：add 添加 / list 查询 / ics 导出 / done 完成 / check 超期检查 / import-followup 导入跟进节奏")


if __name__ == "__main__":
    sys.exit(main())
