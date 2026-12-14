#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""mcp_server.py — CRM 销售支持技能 MCP stdio 服务（v5.3）

把技能包脚本能力封装为 MCP（Model Context Protocol）stdio 工具，
供任何 MCP 客户端（Qoder/Claude/其他 IDE）直接调用，无需记忆 CLI 参数。

协议：JSON-RPC 2.0 over stdio，Content-Length 帧（LSP 风格）。
启动：python mcp_server.py [--crm crm/customers.json --calendar sales-calendar/calendar.json]
     （由 MCP 客户端以 stdio 方式拉起；不建议手工运行）

工具清单（35 个）：
  环境     check_environment
  客户库   crm_list / crm_show / crm_add / crm_log / crm_update /
          crm_merge / crm_overdue / crm_delete
  成交     crm_close / crm_lose（v5.3 状态流转唯一入口）
  经营     crm_forecast / crm_audit / daily_brief / weekly_review / quota_board
  日历     calendar_add / calendar_list / calendar_done / calendar_check /
          calendar_import_followup / calendar_export_ics / followup_sync
  分析     infer_customer / score_meeting / followup_plan
  材料     generate_materials / export_report
  AI 洞察  ai_list_templates / ai_build_prompt / ai_generate（无 key 自动降级）
  索引     index_rebuild / index_query / index_stats
  数据安全 crm_backup（create / list / restore）

设计约束：
  - handler 一律在 _silent 上下文里执行：脚本内部 print/日志不会污染
    stdout 协议帧；响应只经 sys.stdout.buffer 单点写出。
  - 所有工具返回 JSON 文本（ensure_ascii=False），异常统一转 isError 结果。
  - 删除类动作（crm_delete）默认拒绝，需显式 confirm=true。
"""
from __future__ import annotations

import io
import json
import os
import sys
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import ai_insight_engine          # noqa: E402
import crm_backup                 # noqa: E402
import customer_tracker           # noqa: E402
import daily_brief                # noqa: E402
import data_index                 # noqa: E402
import export_reports             # noqa: E402
import followup_plan              # noqa: E402
import followup_sync              # noqa: E402
import generate_materials         # noqa: E402
import infer_customer             # noqa: E402
import quota_board                # noqa: E402
import sales_calendar             # noqa: E402
import score_meeting              # noqa: E402
import weekly_review              # noqa: E402

try:
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

PROTOCOL_FALLBACK = "2024-11-05"
KNOWN_PROTOCOLS = {"2024-11-05", "2025-03-26", "2025-06-18"}
SERVER_INFO = {"name": "crm-sales-support", "version": "5.3.0"}

_cli_crm = customer_tracker.DEFAULT_CRM
_cli_calendar = sales_calendar.DEFAULT_DB
_cli_index_db = data_index.DEFAULT_INDEX_DB


def _crm_path(args):
    return args.get("crm_path") or _cli_crm


def _cal_path(args):
    return args.get("calendar_path") or _cli_calendar


def _index_path(args):
    return args.get("index_db") or _cli_index_db


def _today_str():
    return date.today().isoformat()


def _parse_date(s):
    return datetime.strptime(s, "%Y-%m-%d").date()


def _now(args):
    s = args.get("now")
    if s:
        for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
            try:
                return datetime.strptime(s, fmt)
            except ValueError:
                continue
        raise ValueError("无法解析时间 %r（建议 YYYY-MM-DD 或 ISO 格式）" % s)
    return datetime.now()


@contextmanager
def _silent():
    """吞掉 handler 内一切 stdout 输出，保护协议帧不被污染。"""
    buf = io.StringIO()
    old = sys.stdout
    sys.stdout = buf
    try:
        yield buf
    finally:
        sys.stdout = old


def _err(msg):
    return {"isError": True,
            "content": [{"type": "text", "text": str(msg)}]}


def _ok(payload):
    text = payload if isinstance(payload, str) \
        else json.dumps(payload, ensure_ascii=False, indent=2)
    return {"content": [{"type": "text", "text": text}]}


def _read_text(path):
    p = Path(path)
    if not p.exists():
        raise ValueError("文件不存在: %s" % p)
    return p.read_text(encoding="utf-8", errors="replace")


def _load_crm(args):
    store, err = customer_tracker._load_or_migrate(_crm_path(args))
    if store is None:
        raise ValueError(err)
    return store


def _load_cal(args):
    store = sales_calendar._load_or_fail(_cal_path(args))
    if store is None:
        raise ValueError("日历库加载失败（结构错误或坏文件）: %s" % _cal_path(args))
    return store


# ============================================================ 环境

def h_check_environment(args):
    deps = {}
    for mod, label in (("docx", "python-docx"), ("reportlab", "reportlab"),
                       ("openpyxl", "openpyxl"), ("pptx", "python-pptx"),
                       ("PIL", "Pillow"), ("PyPDF2", "PyPDF2"),
                       ("rapidocr_onnxruntime", "rapidocr-onnxruntime"),
                       ("paddleocr", "paddleocr"), ("pytesseract", "pytesseract")):
        try:
            __import__(mod)
            deps[label] = True
        except Exception:
            deps[label] = False
    ai = {"ready": ai_insight_engine.api_available(),
          "detail": "DEEPSEEK_API_KEY 就绪" if ai_insight_engine.api_available()
          else "缺少 DEEPSEEK_API_KEY，AI 模板降级为提示词模式"}
    return {"optional_deps": deps,
            "data_files": {
                "crm": {"path": _crm_path(args),
                        "exists": os.path.exists(_crm_path(args))},
                "calendar": {"path": _cal_path(args),
                             "exists": os.path.exists(_cal_path(args))}},
            "ai_insight": ai,
            "grades": list(customer_tracker.GRADES),
            "stages": list(customer_tracker.STAGES),
            "event_types": dict(sales_calendar.EVENT_TYPES)}


# ============================================================ 客户库

def h_crm_list(args):
    store = _load_crm(args)
    customers = store["customers"]
    for key in ("grade", "stage", "status"):
        if args.get(key):
            customers = [c for c in customers
                         if str(c.get(key, "")) == args[key]]
    if args.get("keyword"):
        kw = args["keyword"].lower()
        customers = [c for c in customers
                     if kw in json.dumps(c, ensure_ascii=False).lower()]
    if args.get("format", "json") == "text":
        return "\n".join(customer_tracker.format_customer_row(c) for c in customers) \
            or "（无匹配客户）"
    return {"count": len(customers), "customers": customers}


def h_crm_show(args):
    store = _load_crm(args)
    c = customer_tracker.find_customer(store, args["name"])
    if c is None:
        return _err("客户不存在: %s" % args["name"])
    if args.get("format", "json") == "text":
        return customer_tracker.format_customer_detail(c)
    return c


def h_crm_add(args):
    path = _crm_path(args)
    store = _load_crm(args)
    if customer_tracker.find_customer(store, args["name"]):
        return _err("客户已存在: %s（改期请用 crm_update / crm_log）" % args["name"])
    c = customer_tracker.new_customer(
        args["name"], company=args.get("company", ""),
        phone=args.get("phone", ""), channel=args.get("channel", ""),
        source=args.get("source", ""), grade=args.get("grade", ""),
        stage=args.get("stage", ""), disc_main=args.get("disc_main", ""),
        notes=args.get("notes", ""),
        deal_amount=args.get("deal_amount", 0),
        expected_close=args.get("expected_close", ""))
    store["customers"].append(c)
    customer_tracker.save_store(path, store)
    return c


def h_crm_log(args):
    path = _crm_path(args)
    store = _load_crm(args)
    event = {"date": args.get("date") or _today_str(),
             "type": args.get("type", "note"),
             "summary": args.get("summary", ""),
             "details": args.get("details")}
    c = customer_tracker.append_event(store, args["name"], event,
                                      patch=args.get("patch"))
    customer_tracker.save_store(path, store)
    return {"customer": c["name"], "timeline_len": len(c["timeline"]),
            "event": c["timeline"][-1]}


def h_crm_update(args):
    path = _crm_path(args)
    store = _load_crm(args)
    c = customer_tracker.find_customer(store, args["name"])
    if c is None:
        return _err("客户不存在: %s" % args["name"])
    patch = args.get("patch") or {}
    if not isinstance(patch, dict) or not patch:
        return _err("patch 需为包含待更新字段的非空对象（可更新: %s）"
                    % "/".join(customer_tracker.PATCHABLE))
    customer_tracker.apply_patch(c, patch)
    customer_tracker._touch(c)
    customer_tracker.save_store(path, store)
    return c


def h_crm_merge(args):
    path = _crm_path(args)
    store = _load_crm(args)
    merged, err = customer_tracker.merge_customers(
        store, args["primary_name"], args["secondary_name"])
    if err:
        return _err(err)
    customer_tracker.save_store(path, store)
    return {"merged": merged["name"], "timeline_len": len(merged["timeline"]),
            "secondary_removed": args["secondary_name"]}


def h_crm_overdue(args):
    store = _load_crm(args)
    items = customer_tracker.overdue_customers(store, _now(args))
    if args.get("format", "json") == "text":
        return customer_tracker.format_overdue(items)
    return {"count": len(items),
            "items": [{"name": c["name"], "grade": c.get("grade", ""),
                       "next_followup_date": c.get("next_followup_date", ""),
                       "status": c.get("status", "")} for c, _ in items]}


def _deal_payload(customer, action):
    return {"action": action, "customer": customer.get("name", ""),
            "status": customer.get("status", ""),
            "won_amount": customer.get("won_amount", 0),
            "won_date": customer.get("won_date", ""),
            "lost_reason": customer.get("lost_reason", ""),
            "lost_date": customer.get("lost_date", ""),
            "timeline_len": len(customer.get("timeline", []))}


def h_crm_close(args):
    path = _crm_path(args)
    store = _load_crm(args)
    customer, err = customer_tracker.close_deal(
        store, args["name"],
        amount=args.get("amount", args.get("deal_amount")),
        date=args.get("date"), note=args.get("note", ""),
        stage=args.get("stage"))
    if err:
        return _err(err)
    customer_tracker.save_store(path, store)
    return _deal_payload(customer, "close")


def h_crm_lose(args):
    path = _crm_path(args)
    store = _load_crm(args)
    customer, err = customer_tracker.lose_deal(
        store, args["name"], args.get("reason", ""), args.get("date"))
    if err:
        return _err(err)
    customer_tracker.save_store(path, store)
    return _deal_payload(customer, "lose")


def h_quota_board(args):
    quota_path = args.get("quota_path") or quota_board.DEFAULT_QUOTA
    now = _now(args)
    month = args.get("month") or now.date().strftime("%Y-%m")
    action = args.get("action", "show")
    try:
        if action == "set":
            if args.get("target") is None:
                return _err("set 需要 target（该月目标金额）")
            quota_board.set_target(quota_path, month, args.get("target"))
            return {"action": "set", "month": month,
                    "target": float(args.get("target")),
                    "quota_path": os.path.abspath(quota_path)}
        quota = quota_board.load_quota(quota_path)
        override = args.get("target")
        payload = quota_board.build_board(
            _load_crm(args), quota, now, month,
            None if override is None else float(override))
    except ValueError as e:
        return _err(str(e))
    if args.get("format", "json") == "text":
        return quota_board.format_board(payload)
    return payload


def h_crm_forecast(args):
    payload = customer_tracker.forecast(_load_crm(args), _now(args))
    if args.get("format", "json") == "text":
        return customer_tracker.format_forecast(payload)
    return payload


def h_crm_audit(args):
    try:
        stale_days = int(args.get("stale_days", 30))
    except (TypeError, ValueError):
        return _err("stale_days 需为整数天数")
    payload = customer_tracker.audit_customers(
        _load_crm(args), _now(args), stale_days=stale_days)
    if args.get("format", "json") == "text":
        return customer_tracker.format_audit(payload)
    return payload


def h_daily_brief(args):
    try:
        days = int(args.get("days", 3))
    except (TypeError, ValueError):
        return _err("days 需为整数天数")
    payload = daily_brief.build_brief(
        _load_crm(args), _load_cal(args), _now(args), days)
    if args.get("format", "json") == "text":
        return daily_brief.format_brief(payload)
    return payload


def h_followup_sync(args):
    try:
        days = int(args.get("days", 7))
    except (TypeError, ValueError):
        return _err("days 需为整数天数")
    if days < 0:
        return _err("days 不能为负数")
    cal = _load_cal(args)
    plan = followup_sync.build_plan(
        _load_crm(args), cal, _now(args), days, bool(args.get("only_overdue")))
    created, skipped = [], []
    if not args.get("dry_run") and plan["summary"]["create"]:
        created, skipped = followup_sync.apply_plan(
            plan, cal, bool(args.get("strict")))
        if created:
            sales_calendar.save_store(_cal_path(args), cal)
    if args.get("format", "json") == "text":
        return followup_sync.format_plan(
            plan, None if args.get("dry_run") else created,
            None if args.get("dry_run") else skipped)
    payload = dict(plan)
    payload["applied"] = not args.get("dry_run")
    payload["result"] = {"created": created, "skipped": skipped}
    return payload


def h_weekly_review(args):
    try:
        days = int(args.get("days", 7))
    except (TypeError, ValueError):
        return _err("days 需为整数天数")
    if days < 1:
        return _err("days 至少为 1")
    payload = weekly_review.build_review(
        _load_crm(args), _load_cal(args), _now(args), days)
    if args.get("format", "json") == "text":
        return weekly_review.format_markdown(payload)
    return payload


def h_crm_backup(args):
    action = args.get("action", "create")
    out_dir = args.get("out_dir") or "backups"
    if action == "create":
        return crm_backup.create_backup(
            out_dir=out_dir, crm_path=_crm_path(args),
            calendar_path=_cal_path(args),
            include_index=bool(args.get("include_index")),
            include_meetings=bool(args.get("include_meetings")))
    if action == "list":
        return {"backups": crm_backup.list_backups(out_dir)}
    if action == "restore":
        if not args.get("file"):
            return _err("restore 需提供 file（备份 zip 路径）")
        if not args.get("confirm") and not args.get("dry_run"):
            return _err("恢复是覆盖性操作，需显式 confirm=true（可先 dry_run 预演）")
        return crm_backup.restore_backup(
            args["file"], yes=bool(args.get("confirm")),
            dry_run=bool(args.get("dry_run")),
            crm_path=_crm_path(args), calendar_path=_cal_path(args))
    return _err("未知 action %r（可选 create/list/restore）" % action)


def h_crm_delete(args):
    path = _crm_path(args)
    if not args.get("confirm"):
        return _err("删除客户档案是破坏性操作，需显式传 confirm=true")
    store = _load_crm(args)
    before = len(store["customers"])
    store["customers"] = [c for c in store["customers"]
                          if c["name"] != args["name"]]
    if len(store["customers"]) == before:
        return _err("客户不存在: %s" % args["name"])
    customer_tracker.save_store(path, store)
    return {"deleted": args["name"], "remaining": len(store["customers"])}


# ============================================================ 销售日历

def h_calendar_add(args):
    path = _cal_path(args)
    store = _load_cal(args)
    ev_type = args.get("type", "todo")
    if ev_type not in sales_calendar.EVENT_TYPES and \
            ev_type not in sales_calendar.TYPE_LABEL:
        return _err("未知事件类型 %r（可选: %s）"
                    % (ev_type, "/".join(sales_calendar.EVENT_TYPES)))
    ev = sales_calendar.new_event(
        sales_calendar.TYPE_LABEL.get(ev_type, ev_type),
        args["title"], args["date"], customer=args.get("customer", ""),
        time_str=args.get("time"), duration=args.get("duration", 30),
        location=args.get("location", ""), channel=args.get("channel", ""),
        stage=args.get("stage", ""), note=args.get("note", ""))
    saved, conflicts, warnings = sales_calendar.add_event(
        store, ev, strict=bool(args.get("strict")))
    if saved:
        sales_calendar.save_store(path, store)
    return {"saved": saved, "event": ev if saved else None,
            "conflicts": conflicts, "warnings": warnings,
            "note": ("时间冲突未保存（可改期或 strict=false 强制）"
                     if not saved else None)}


def h_calendar_list(args):
    store = _load_cal(args)
    events = sales_calendar.filter_events(
        store["events"], customer=args.get("customer"),
        event_type=sales_calendar.TYPE_LABEL.get(
            args["type"], args.get("type")) if args.get("type") else None,
        date_from=args.get("date_from"), date_to=args.get("date_to"),
        status=args.get("status"))
    if args.get("format", "json") == "text":
        return sales_calendar.format_event_list(events)
    return {"count": len(events), "events": events}


def h_calendar_done(args):
    path = _cal_path(args)
    store = _load_cal(args)
    target = args.get("id") or args.get("title")
    if not target:
        return _err("需提供 id 或 title 定位事件")
    hit = None
    for ev in store["events"]:
        if (args.get("id") and ev.get("id") == args["id"]) or \
           (not args.get("id") and ev.get("title") == target):
            hit = ev
            break
    if hit is None:
        return _err("未找到事件: %s" % target)
    hit["status"] = "done"
    hit["done_at"] = customer_tracker._now_iso()
    sales_calendar.save_store(path, store)
    return hit


def h_calendar_check(args):
    store = _load_cal(args)
    events = sales_calendar.overdue_events(store, _now(args))
    if args.get("format", "json") == "text":
        return sales_calendar.format_overdue(events)
    return {"count": len(events), "events": events}


def h_calendar_import_followup(args):
    path = _cal_path(args)
    store = _load_cal(args)
    events = sales_calendar.followup_events(
        args["grade"], _parse_date(args["meeting_date"]), args["name"],
        args.get("product", ""), skip_weekends=args.get("skip_weekends", True))
    added, skipped = [], []
    for ev in events:
        saved, conflicts, _ = sales_calendar.add_event(store, ev, strict=True)
        (added if saved else skipped).append(ev)
    if added:
        sales_calendar.save_store(path, store)
    return {"added": len(added), "skipped_conflict": len(skipped),
            "events": added}


def h_calendar_export_ics(args):
    store = _load_cal(args)
    events = sales_calendar.filter_events(
        store["events"], customer=args.get("customer"),
        date_from=args.get("date_from"), date_to=args.get("date_to"),
        status=args.get("status", "open"))
    ics = sales_calendar.build_ics(events,
                                   alarm_minutes=args.get("alarm_minutes", 60))
    out = args.get("output_path")
    if out:
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        Path(out).write_text(ics, encoding="utf-8")
    return {"events": len(events), "output_path": out,
            "ics": None if out else ics}


# ============================================================ 分析三件套

def h_infer_customer(args):
    if args.get("transcript_path"):
        text = _read_text(args["transcript_path"])
    elif args.get("transcript_text"):
        text = args["transcript_text"]
    else:
        return _err("需提供 transcript_text 或 transcript_path")
    res = infer_customer.analyze(text.splitlines(), args.get("window", 30))
    if args.get("format", "json") == "card":
        return infer_customer.format_card(res)
    return res


def h_score_meeting(args):
    if args.get("metrics"):
        metrics = args["metrics"]
    elif args.get("input_path"):
        metrics = json.loads(_read_text(args["input_path"]))
    else:
        return _err("需提供 metrics（JSON 对象）或 input_path")
    weights = score_meeting.load_weights(args["weights_path"]) \
        if args.get("weights_path") else score_meeting.DEFAULT_WEIGHTS
    res = score_meeting.evaluate(metrics, weights)
    if args.get("format", "json") == "report":
        return score_meeting.format_report(res)
    return res


def h_followup_plan(args):
    meeting_date = _parse_date(args["meeting_date"])
    plan_text = followup_plan.build_plan(
        args["grade"].strip().upper(), meeting_date, args["name"],
        args.get("product", ""), skip_weekends=args.get("skip_weekends", True))
    out = {"plan": plan_text}
    if args.get("with_ics"):
        out["ics"] = followup_plan.build_ics(
            args["grade"].strip().upper(), meeting_date, args["name"],
            args.get("product", ""), skip_weekends=args.get("skip_weekends", True))
    return out


# ============================================================ 材料与导出

def h_generate_materials(args):
    mtype = args["type"]
    if mtype not in generate_materials.DEMO_DATA_FUNCS:
        return _err("未知材料类型 %r（可选: %s）"
                    % (mtype, "/".join(generate_materials.DEMO_DATA_FUNCS)))
    if args.get("data"):
        data = args["data"]
    elif args.get("input_path"):
        data = json.loads(_read_text(args["input_path"]))
    elif args.get("use_demo"):
        data = generate_materials.DEMO_DATA_FUNCS[mtype]()
    else:
        return _err("需提供 data（JSON 对象）、input_path，或显式 use_demo=true")
    result = generate_materials.generate(
        mtype, data, args.get("output_dir", "exports"),
        name_prefix=args.get("name_prefix"))
    if args.get("save_customer") and isinstance(data, dict):
        err = generate_materials._save_to_crm(
            _crm_path(args), data.get("customer_name", "未命名"), mtype, result)
        result["crm_saved"] = (err == 0)
    return result


_EXPORT_FNS = {
    ("hint", "docx"): export_reports.export_hint_to_word,
    ("hint", "pdf"): export_reports.export_hint_to_pdf,
    ("hint", "pptx"): export_reports.export_hint_to_ppt,
    ("score", "docx"): export_reports.export_score_to_word,
    ("score", "pdf"): export_reports.export_score_to_pdf,
    ("followup", "docx"): export_reports.export_followup_to_word,
    ("followup", "pdf"): export_reports.export_followup_to_pdf,
}


def h_export_report(args):
    kind, fmt = args["type"], args["format"]
    fn = _EXPORT_FNS.get((kind, fmt))
    if not fn:
        return _err("不支持的组合 type=%s format=%s（可用: %s）"
                    % (kind, fmt, ", ".join("%s/%s" % k for k in _EXPORT_FNS)))
    if args.get("text"):
        text = args["text"]
    elif args.get("input_path"):
        text = _read_text(args["input_path"])
    else:
        return _err("需提供 text 或 input_path（要导出的文稿文本）")
    out = args.get("output_path") or "exports/%s_报告.%s" % (kind, fmt)
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    kwargs = {}
    if args.get("title"):
        kwargs["title"] = args["title"]
    if kind == "score" and args.get("metrics"):
        kwargs["metrics"] = args["metrics"]
    r = fn(text, out, **kwargs)
    return r


# ============================================================ AI 洞察

def h_ai_list_templates(args):
    return {"templates": ai_insight_engine.list_templates()}


def _ai_input(args):
    if args.get("input_path"):
        return _read_text(args["input_path"])
    if args.get("input_text"):
        return args["input_text"]
    raise ValueError("需提供 input_text 或 input_path 之一")


def h_ai_build_prompt(args):
    try:
        return ai_insight_engine.build_prompt(
            args["template"], _ai_input(args), args.get("context", ""))
    except (KeyError, ValueError) as e:
        return _err(e)


def h_ai_generate(args):
    try:
        prompt = ai_insight_engine.build_prompt(
            args["template"], _ai_input(args), args.get("context", ""))
    except (KeyError, ValueError) as e:
        return _err(e)
    resp = ai_insight_engine.call_deepseek(prompt)
    if resp["ok"]:
        return {"degraded": False, "content": resp["content"]}
    return {"degraded": True, "error": resp["error"], "prompt": prompt}


# ============================================================ SQLite 索引

def h_index_rebuild(args):
    db = _index_path(args)
    meta = data_index.build_index(db, _crm_path(args), _cal_path(args))
    return {"index_db": db, "rebuilt": True, **meta}


def h_index_query(args):
    db = _index_path(args)
    _, rebuilt = data_index.ensure_index(db, _crm_path(args), _cal_path(args))
    res = data_index.run_query(db, args["sql"], limit=args.get("limit", 500))
    return {"rebuilt": rebuilt, **res}


def h_index_stats(args):
    db = _index_path(args)
    _, rebuilt = data_index.ensure_index(db, _crm_path(args), _cal_path(args))
    return {"rebuilt": rebuilt, **data_index.stats(db, _now(args))}


# ============================================================ 工具元数据

def _schema(props, required=None):
    s = {"type": "object", "properties": props}
    if required:
        s["required"] = required
    return s


_S = {"type": "string"}
_B = {"type": "boolean"}
_N = {"type": "number"}
_PATH = {"type": "string", "description": "本地路径（建议绝对路径）"}
_FORMAT_JSON_TEXT = {"type": "string", "enum": ["json", "text"],
                     "description": "输出形式，默认 json"}

TOOL_SPECS = [
    {"name": "check_environment", "description":
        "运行环境检测：可选依赖/AI 引擎状态/数据文件存在性/枚举参考",
     "inputSchema": _schema({"crm_path": _PATH, "calendar_path": _PATH})},
    {"name": "crm_list", "description":
        "列出客户档案，可按 grade/stage/status/keyword 过滤",
     "inputSchema": _schema({"crm_path": _PATH, "grade": _S, "stage": _S,
                             "status": _S, "keyword": _S,
                             "format": _FORMAT_JSON_TEXT})},
    {"name": "crm_show", "description": "查看单个客户完整档案（含时间线）",
     "inputSchema": _schema({"crm_path": _PATH, "name": _S,
                             "format": _FORMAT_JSON_TEXT}, ["name"])},
    {"name": "crm_add", "description": "新建客户档案（重名拒绝）",
     "inputSchema": _schema({
         "crm_path": _PATH, "name": _S, "company": _S, "phone": _S,
         "channel": _S, "source": _S, "grade": {"type": "string", "enum": list(customer_tracker.GRADES)},
         "stage": {"type": "string", "enum": list(customer_tracker.STAGES)},
         "disc_main": {"type": "string", "enum": list(customer_tracker.DISC_LETTERS)},
         "deal_amount": {"type": "number", "description": "预计成交金额（元，非负）"},
         "expected_close": {"type": "string", "description": "预计成交日 YYYY-MM-DD"},
         "notes": _S}, ["name"])},
    {"name": "crm_log", "description":
        "给客户追加时间线事件（可带 patch 同步更新字段；客户不存在自动建档）",
     "inputSchema": _schema({
         "crm_path": _PATH, "name": _S,
         "type": {"type": "string", "enum": list(customer_tracker.TIMELINE_TYPES)},
         "summary": _S, "date": {"type": "string", "description": "YYYY-MM-DD，默认今天"},
         "details": {"type": "object"},
         "patch": {"type": "object",
                   "description": "同步覆盖字段（grade/stage/status/next_followup_date/...）"}},
         ["name", "summary"])},
    {"name": "crm_update", "description":
        "按白名单更新客户字段（company/phone/channel/source/grade/stage/disc/"
        "next_followup_date/status/notes/deal_amount/expected_close）",
     "inputSchema": _schema({"crm_path": _PATH, "name": _S,
                             "patch": {"type": "object"}}, ["name", "patch"])},
    {"name": "crm_merge", "description": "合并重复客户档案（secondary 并入 primary）",
     "inputSchema": _schema({"crm_path": _PATH, "primary_name": _S,
                             "secondary_name": _S}, ["primary_name", "secondary_name"])},
    {"name": "crm_overdue", "description": "按 next_followup_date 检查超期未跟进客户",
     "inputSchema": _schema({"crm_path": _PATH, "now": _S,
                             "format": _FORMAT_JSON_TEXT})},
    {"name": "crm_close", "description":
        "成交登记（v5.3）：status→won，落 won_amount/won_date 并追加 deal_won 时间线；"
        "金额缺省复用档案预计金额，二者皆空则报错；重复登记同金额同日期不重复记账",
     "inputSchema": _schema({
         "crm_path": _PATH, "name": _S,
         "amount": {"type": "number", "description": "实际成交金额（元，非负）"},
         "date": {"type": "string", "description": "成交日期 YYYY-MM-DD，默认今天"},
         "stage": {"type": "string", "enum": list(customer_tracker.STAGES)},
         "note": _S}, ["name"])},
    {"name": "crm_lose", "description":
        "流失登记（v5.3）：status→lost，落 lost_reason/lost_date 并追加 deal_lost 时间线；"
        "原因必填（丢单复盘依据），登记后清空下次跟进",
     "inputSchema": _schema({
         "crm_path": _PATH, "name": _S,
         "reason": {"type": "string", "description": "流失原因（必填）"},
         "date": {"type": "string", "description": "流失日期 YYYY-MM-DD，默认今天"}},
         ["name", "reason"])},
    {"name": "quota_board", "description":
        "业绩目标看板（v5.3）：目标/已成交/缺口/日均需求/本月加权机会/预计达成率/"
        "成交明细与建议动作；action=set 写入某月目标（需 target）",
     "inputSchema": _schema({
         "crm_path": _PATH, "quota_path": _PATH,
         "action": {"type": "string", "enum": ["show", "set"],
                    "description": "默认 show"},
         "month": {"type": "string", "description": "YYYY-MM，默认本月"},
         "target": {"type": "number", "description": "set 时为目标金额；show 时为临时试算"},
         "now": _S, "format": _FORMAT_JSON_TEXT})},
    {"name": "crm_forecast", "description":
        "加权销售预测：管道金额、加权金额、覆盖率、分阶段/分级/预计成交月、"
        "重点机会 Top10；概率=购买阶段优先（认知10/兴趣25/比较50/决策75/行动90），"
        "无阶段按分级（A70/B40/C20/D5）",
     "inputSchema": _schema({"crm_path": _PATH, "now": _S,
                             "format": _FORMAT_JSON_TEXT})},
    {"name": "crm_audit", "description":
        "客户数据质量审计：缺失字段/超期跟进/静默客户/缺金额/重复候选，"
        "输出健康分与分级问题清单（只提示，不改数据）",
     "inputSchema": _schema({"crm_path": _PATH, "now": _S,
                             "stale_days": _N, "format": _FORMAT_JSON_TEXT})},
    {"name": "daily_brief", "description":
        "每日作战简报：合并客户库与销售日历，按优先级输出今日跟进、超期事项、"
        "日历安排、未来窗口触点、管道概览与风险（只读聚合）",
     "inputSchema": _schema({"crm_path": _PATH, "calendar_path": _PATH,
                             "now": _S, "days": _N,
                             "format": _FORMAT_JSON_TEXT})},
    {"name": "crm_delete", "description":
        "删除客户档案。破坏性操作，必须显式 confirm=true",
     "inputSchema": _schema({"crm_path": _PATH, "name": _S, "confirm": _B},
                            ["name"])},
    {"name": "calendar_add", "description":
        "向销售日历添加事件（自动冲突检测：定时重叠拒绝，全天安排提示）",
     "inputSchema": _schema({
         "calendar_path": _PATH,
         "type": {"type": "string",
                  "enum": list(sales_calendar.EVENT_TYPES) + list(sales_calendar.TYPE_LABEL.values())},
         "title": _S, "date": {"type": "string", "description": "YYYY-MM-DD"},
         "customer": _S, "time": {"type": "string", "description": "HH:MM，留空为全天"},
         "duration": _N, "location": _S, "channel": _S, "stage": _S, "note": _S,
         "strict": _B}, ["title", "date"])},
    {"name": "calendar_list", "description": "按客户/类型/日期区间/状态过滤日历事件",
     "inputSchema": _schema({
         "calendar_path": _PATH, "customer": _S, "type": _S,
         "date_from": _S, "date_to": _S, "status": _S,
         "format": _FORMAT_JSON_TEXT})},
    {"name": "calendar_done", "description": "把日历事件标记完成（按 id 或 title 定位）",
     "inputSchema": _schema({"calendar_path": _PATH, "id": _S, "title": _S})},
    {"name": "calendar_check", "description": "检查超期未完成事件",
     "inputSchema": _schema({"calendar_path": _PATH, "now": _S,
                             "format": _FORMAT_JSON_TEXT})},
    {"name": "calendar_import_followup", "description":
        "按跟进节奏表（PLAYBOOK）为客户批量生成触点事件并入日历",
     "inputSchema": _schema({
         "calendar_path": _PATH, "grade": {"type": "string"},
         "meeting_date": {"type": "string", "description": "YYYY-MM-DD"},
         "name": _S, "product": _S}, ["grade", "meeting_date", "name"])},
    {"name": "calendar_export_ics", "description":
        "导出日历事件为 ICS 文本或写入 output_path",
     "inputSchema": _schema({
         "calendar_path": _PATH, "customer": _S, "date_from": _S, "date_to": _S,
         "status": _S, "output_path": _PATH,
         "alarm_minutes": _N})},
    {"name": "infer_customer", "description":
        "会中人性推测：DISC 画像/决策阶段/异议/信号/合规红线（四层模型）",
     "inputSchema": _schema({
         "transcript_text": _S, "transcript_path": _PATH, "window": _N,
         "format": {"type": "string", "enum": ["json", "card"]}})},
    {"name": "score_meeting", "description":
        "销售会议四维考核（会前20/会中40/会后30/结果10 + 红线扣分）",
     "inputSchema": _schema({
         "metrics": {"type": "object", "description": "考核指标 JSON（同 score_meeting 输入格式）"},
         "input_path": _PATH, "weights_path": _PATH,
         "format": {"type": "string", "enum": ["json", "report"]}})},
    {"name": "followup_plan", "description":
        "按客户分级生成节奏化跟进计划（Markdown 表格，可选附 ICS）",
     "inputSchema": _schema({
         "grade": {"type": "string", "enum": list(followup_plan.PLAYBOOK)},
         "meeting_date": {"type": "string", "description": "YYYY-MM-DD"},
         "name": _S, "product": _S, "skip_weekends": _B, "with_ics": _B},
         ["grade", "meeting_date", "name"])},
    {"name": "generate_materials", "description":
        "生成客户材料（proposal/quotation/brochure/case_study/followup_pack，"
        "多格式输出）。需显式 data/input_path 或 use_demo=true",
     "inputSchema": _schema({
         "type": {"type": "string", "enum": list(generate_materials.DEMO_DATA_FUNCS)},
         "data": {"type": "object"}, "input_path": _PATH, "use_demo": _B,
         "output_dir": _PATH, "name_prefix": _S, "save_customer": _B}, ["type"])},
    {"name": "export_report", "description":
        "把文稿导出为 Word/PDF/PPT（hint 提示卡/score 考核报告/followup 跟进计划）",
     "inputSchema": _schema({
         "type": {"type": "string", "enum": ["hint", "score", "followup"]},
         "format": {"type": "string", "enum": ["docx", "pdf", "pptx"]},
         "text": _S, "input_path": _PATH, "output_path": _PATH, "title": _S,
         "metrics": {"type": "object"}}, ["type", "format"])},
    {"name": "ai_list_templates", "description": "列出 AI 洞察引擎的全部提示词模板",
     "inputSchema": _schema({})},
    {"name": "ai_build_prompt", "description":
        "渲染指定模板的 system+user 提示词（不调 API，交给 agent 使用）",
     "inputSchema": _schema({
         "template": {"type": "string", "enum": list(ai_insight_engine.TEMPLATES)},
         "input_text": _S, "input_path": _PATH, "context": _S}, ["template"])},
    {"name": "ai_generate", "description":
        "调用 DeepSeek 按模板生成结果；无 DEEPSEEK_API_KEY 自动降级返回提示词",
     "inputSchema": _schema({
         "template": {"type": "string", "enum": list(ai_insight_engine.TEMPLATES)},
         "input_text": _S, "input_path": _PATH, "context": _S}, ["template"])},
    {"name": "index_rebuild", "description":
        "从 JSON 数据源全量重建 SQLite 派生索引（索引可丢弃，JSON 仍是唯一事实源）",
     "inputSchema": _schema({"index_db": _PATH, "crm_path": _PATH,
                             "calendar_path": _PATH})},
    {"name": "index_query", "description":
        "对 SQLite 派生索引运行只读 SQL（仅 SELECT/WITH，单条语句；表: "
        "customers/timeline_events/calendar_events）。数据源更新时自动重建",
     "inputSchema": _schema({"index_db": _PATH, "crm_path": _PATH,
                             "calendar_path": _PATH, "sql": _S,
                             "limit": _N}, ["sql"])},
    {"name": "index_stats", "description":
        "经营快照统计：分级/阶段分布、超期客户、近 7 天日历与时间线活动、"
        "触达最密集客户",
     "inputSchema": _schema({"index_db": _PATH, "crm_path": _PATH,
                             "calendar_path": _PATH, "now": _S})},
    {"name": "followup_sync", "description":
        "把客户档案 next_followup_date 幂等同步为销售日历 followup 事件；"
        "超期项改到今天补做并保留原定日期；dry_run 可预演",
     "inputSchema": _schema({"crm_path": _PATH, "calendar_path": _PATH,
                             "now": _S, "days": _N, "only_overdue": _B,
                             "dry_run": _B, "strict": _B,
                             "format": _FORMAT_JSON_TEXT})},
    {"name": "weekly_review", "description":
        "销售周报：本周概览/触达/会议/成单流失/风险/下周计划/建议动作，"
        "输出结构化 JSON 或 Markdown（只读聚合）",
     "inputSchema": _schema({"crm_path": _PATH, "calendar_path": _PATH,
                             "now": _S, "days": _N,
                             "format": _FORMAT_JSON_TEXT})},
    {"name": "crm_backup", "description":
        "客户数据备份：create 打包并生成 SHA256 清单；list 列出备份；"
        "restore 校验后覆盖恢复（需 confirm=true，可先 dry_run）",
     "inputSchema": _schema({
         "action": {"type": "string", "enum": ["create", "list", "restore"]},
         "crm_path": _PATH, "calendar_path": _PATH, "out_dir": _PATH,
         "file": _PATH, "include_index": _B, "include_meetings": _B,
         "dry_run": _B, "confirm": _B}, ["action"])},
]

HANDLERS = {
    "check_environment": h_check_environment,
    "crm_list": h_crm_list, "crm_show": h_crm_show, "crm_add": h_crm_add,
    "crm_log": h_crm_log, "crm_update": h_crm_update, "crm_merge": h_crm_merge,
    "crm_overdue": h_crm_overdue, "crm_delete": h_crm_delete,
    "crm_close": h_crm_close, "crm_lose": h_crm_lose,
    "crm_forecast": h_crm_forecast, "crm_audit": h_crm_audit,
    "daily_brief": h_daily_brief, "quota_board": h_quota_board,
    "calendar_add": h_calendar_add, "calendar_list": h_calendar_list,
    "calendar_done": h_calendar_done, "calendar_check": h_calendar_check,
    "calendar_import_followup": h_calendar_import_followup,
    "calendar_export_ics": h_calendar_export_ics,
    "infer_customer": h_infer_customer, "score_meeting": h_score_meeting,
    "followup_plan": h_followup_plan,
    "generate_materials": h_generate_materials, "export_report": h_export_report,
    "ai_list_templates": h_ai_list_templates,
    "ai_build_prompt": h_ai_build_prompt, "ai_generate": h_ai_generate,
    "index_rebuild": h_index_rebuild, "index_query": h_index_query,
    "index_stats": h_index_stats,
    "followup_sync": h_followup_sync, "weekly_review": h_weekly_review,
    "crm_backup": h_crm_backup,
}


# ============================================================ JSON-RPC 帧处理

def handle_request(request, protocol_hint=None):
    """处理一条 JSON-RPC 消息；通知类返回 None（不应有回包）。"""
    if not isinstance(request, dict) or "method" not in request:
        return {"jsonrpc": "2.0", "id": request.get("id") if isinstance(request, dict) else None,
                "error": {"code": -32600, "message": "Invalid Request"}}
    method = request["method"]
    req_id = request.get("id")
    params = request.get("params") or {}

    if method == "initialize":
        ver = params.get("protocolVersion")
        return {"jsonrpc": "2.0", "id": req_id, "result": {
            "protocolVersion": ver if ver in KNOWN_PROTOCOLS else PROTOCOL_FALLBACK,
            "capabilities": {"tools": {}},
            "serverInfo": SERVER_INFO}}
    if method in ("notifications/initialized", "initialized"):
        return None
    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id,
                "result": {"tools": TOOL_SPECS}}
    if method == "tools/call":
        name = params.get("name")
        handler = HANDLERS.get(name)
        if not handler:
            return {"jsonrpc": "2.0", "id": req_id, "result": _err("未知工具: %s" % name)}
        try:
            with _silent():
                payload = handler(params.get("arguments") or {})
        except Exception as e:  # noqa: BLE001 —— 工具失败必须以结果返回，不能打断服务
            return {"jsonrpc": "2.0", "id": req_id, "result": _err(
                "%s: %s" % (type(e).__name__, e))}
        result = payload if (isinstance(payload, dict) and
                             ("isError" in payload or "content" in payload)) \
            else _ok(payload)
        return {"jsonrpc": "2.0", "id": req_id, "result": result}
    if req_id is None:  # 其他通知
        return None
    return {"jsonrpc": "2.0", "id": req_id,
            "error": {"code": -32601, "message": "Method not found: %s" % method}}


def _send(message):
    body = json.dumps(message, ensure_ascii=False).encode("utf-8")
    out = sys.stdout.buffer
    out.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)
    out.flush()


def _read_message(stream):
    """读一条帧；返回 dict（解析后的消息）或 None（EOF/无法解析）。"""
    headers = {}
    while True:
        line = stream.readline()
        if not line:
            return None
        line = line.strip()
        if not line:
            break
        try:
            key, val = line.decode("latin-1").split(":", 1)
            headers[key.strip().lower()] = val.strip()
        except ValueError:
            continue
    length = headers.get("content-length")
    if not length:
        return {}
    try:
        n = int(length)
    except ValueError:
        return {}
    data = b""
    while len(data) < n:
        chunk = stream.read(n - len(data))
        if not chunk:
            return None
        data += chunk
    try:
        return json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {}


def serve_stdin():
    stdin = sys.stdin.buffer
    while True:
        msg = _read_message(stdin)
        if msg is None:
            break
        if not isinstance(msg, dict):
            continue
        resp = handle_request(msg)
        if resp is not None:
            _send(resp)


def main(argv=None):
    import argparse
    global _cli_crm, _cli_calendar, _cli_index_db
    ap = argparse.ArgumentParser(description="MCP stdio 服务（由客户端拉起）")
    ap.add_argument("--crm", default=_cli_crm, help="客户库 JSON 默认路径")
    ap.add_argument("--calendar", default=_cli_calendar, help="销售日历 JSON 默认路径")
    ap.add_argument("--index-db", dest="index_db", default=_cli_index_db,
                    help="SQLite 派生索引默认路径")
    ap.add_argument("--check", action="store_true",
                    help="自检：输出工具清单 JSON 后退出（供安装验证）")
    ap.add_argument("--version", action="version", version="mcp_server.py v5.2.0")
    args = ap.parse_args(argv)
    _cli_crm, _cli_calendar, _cli_index_db = args.crm, args.calendar, args.index_db
    if args.check:
        print(json.dumps({"server": SERVER_INFO,
                          "tools": [t["name"] for t in TOOL_SPECS]},
                         ensure_ascii=False, indent=2))
        return 0
    print("crm-sales-support MCP server (stdio) 就绪，工具 %d 个"
          % len(TOOL_SPECS), file=sys.stderr)
    serve_stdin()
    return 0


if __name__ == "__main__":
    sys.exit(main())
