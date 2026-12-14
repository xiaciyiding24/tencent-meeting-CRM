# -*- coding: utf-8 -*-
"""轻量级客户档案跟踪脚本（customer_tracker.py）v5.3

本地 JSON 持久化（crm/customers.json），零第三方依赖。记录：
客户基本信息、DISC 画像、购买阶段、A/B/C/D 分级、预计金额与成交日、
成交/流失结果、历史沟通时间线、下次跟进时间。
与 Phase A→E 工作流打通：infer_customer / score_meeting / generate_materials /
followup_plan 的 --save-customer 均通过本模块 upsert_event() 自动沉淀。

用法（子命令）：
  python customer_tracker.py add --name 王总 [--company] [--grade A] [--amount 120000]
  python customer_tracker.py show --name 王总
  python customer_tracker.py list [--grade A] [--status active] [--overdue --now 2026-09-10]
  python customer_tracker.py update --name 王总 --grade B --next-followup 2026-09-20
  python customer_tracker.py log --name 王总 --type visit --summary "现场签约面谈"
  python customer_tracker.py close --name 王总 [--amount 180000] [--date 2026-12-01]  # 成交登记
  python customer_tracker.py lose --name 李姐 --reason "预算冻结" [--date 2026-12-01]   # 流失登记
  python customer_tracker.py merge --primary 王总 --secondary 王总(公司)
  python customer_tracker.py check-overdue [--now 2026-09-10]
  python customer_tracker.py forecast [--json]          # 销售预测（加权管道）
  python customer_tracker.py audit [--now ... --json]   # 数据质量审计
  python customer_tracker.py import-meeting --meeting-id 王总-2026-08-09
  python customer_tracker.py delete --name 王总 --yes
  python customer_tracker.py --demo

设计说明（详见 references/customer-tracking.md / pipeline-forecast.md）：
- 数据版本：schema_version + 迁移链，加载时自动迁移并备份 .bak 文本副本
- 预测口径：只统计 active；概率优先取购买阶段，其次取分级，金额缺失不参与加权
- 成交口径（v5.3）：close/lose 是唯一的状态流转入口，落 won_amount/won_date 后
  业绩统计与周报才能按真实成交日归属（不再依赖 updated_at 近似）
- 隐私：全本地存储；delete 子命令支持客户数据删除请求；敏感字段（phone）不强制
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

from atomic_json import save_json_atomic

DEFAULT_CRM = os.path.join("crm", "customers.json")
CURRENT_SCHEMA = 3

GRADES = ("A", "B", "C", "D")
STAGES = ("认知", "兴趣", "比较", "决策", "行动")
DISC_LETTERS = ("D", "I", "S", "C")
STATUSES = ("active", "won", "lost", "archived")
STATUS_LABEL = {"active": "跟进中", "won": "已成交", "lost": "已流失", "archived": "已归档"}

# 销售预测概率口径（详见 references/pipeline-forecast.md）
# 有购买阶段时以阶段为准；只有分级时按分级兜底；两者都缺失按 10% 保守估计。
STAGE_PROBABILITY = {"认知": 10, "兴趣": 25, "比较": 50, "决策": 75, "行动": 90}
GRADE_PROBABILITY = {"A": 70, "B": 40, "C": 20, "D": 5}
DEFAULT_PROBABILITY = 10

# 时间线事件类型（手动 + 工作流自动沉淀统一枚举）
TIMELINE_TYPES = (
    "visit",            # 线下拜访（手动记录）
    "call",             # 电话/语音
    "message",          # 微信/邮件等消息触达
    "meeting_online",   # 线上会议（自动沉淀）
    "meeting_offline",  # 线下会议（自动沉淀）
    "analysis",         # 会中人性推测结果（infer_customer --save-customer）
    "scoring",          # 会议考核评分（score_meeting --save-customer）
    "materials",        # 客户材料生成（generate_materials --save-customer）
    "followup_plan",    # 跟进计划（followup_plan --save-customer）
    "note",             # 自由备注
    "deal_won",         # 成交登记（v5.3 close）
    "deal_lost",        # 流失登记（v5.3 lose）
)
TIMELINE_LABEL = {
    "visit": "线下拜访", "call": "电话", "message": "消息", "note": "备注",
    "meeting_online": "线上会议", "meeting_offline": "线下会议",
    "analysis": "画像分析", "scoring": "考核评分", "materials": "材料生成",
    "followup_plan": "跟进计划", "deal_won": "成交", "deal_lost": "流失",
}
TIMELINE_LABEL.update({v: k for k, v in list(TIMELINE_LABEL.items())
                       if k in TIMELINE_TYPES})  # 中文别名反查


# ── 存储层 ───────────────────────────────────────────────────────────────────

def load_store(path):
    """加载客户库；文件不存在返回空库；坏文件抛 ValueError。"""
    if not os.path.exists(path):
        return {"schema_version": CURRENT_SCHEMA, "customers": []}
    try:
        with open(path, "r", encoding="utf-8") as f:
            store = json.load(f)
    except json.JSONDecodeError as e:
        raise ValueError("客户库文件不是合法 JSON: %s" % e)
    # v0 旧格式：顶层数组 [customer, ...] → 包成 v1 结构
    if isinstance(store, list):
        store = {"schema_version": 0, "customers": store}
    if not isinstance(store, dict) or not isinstance(store.get("customers", []), list):
        raise ValueError("客户库结构错误：应为 {schema_version, customers:[...]}")
    try:
        store["schema_version"] = int(store.get("schema_version", 0))
    except (TypeError, ValueError):
        store["schema_version"] = 0
    store.setdefault("customers", [])
    return store


def save_store(path, store):
    """原子落盘（tmp → fsync → .bak → replace），崩溃不损坏库文件。"""
    save_json_atomic(path, store)


def _migrate_0_to_1(store):
    """v0（无版本号/顶层数组）→ v1：补齐每条档案缺失的默认字段。"""
    for c in store["customers"]:
        c.setdefault("id", "cus-%s" % uuid.uuid4().hex[:8])
        c.setdefault("name", "未命名客户")
        c.setdefault("company", "")
        c.setdefault("phone", "")
        c.setdefault("channel", "")
        c.setdefault("source", "")
        c.setdefault("disc", {})
        c.setdefault("stage", "")
        c.setdefault("grade", "")
        c.setdefault("status", "active")
        c.setdefault("next_followup_date", "")
        c.setdefault("notes", "")
        c.setdefault("timeline", [])
        c.setdefault("deal_amount", 0.0)
        c.setdefault("expected_close", "")
        c.setdefault("created_at", _now_iso())
        c.setdefault("updated_at", _now_iso())
        c.setdefault("won_amount", 0.0)
        c.setdefault("won_date", "")
        c.setdefault("lost_reason", "")
        c.setdefault("lost_date", "")


def _migrate_1_to_2(store):
    """v1 → v2：补齐销售预测字段（可选填，缺失不阻塞预测）。"""
    for c in store["customers"]:
        c.setdefault("deal_amount", 0.0)
        c.setdefault("expected_close", "")


def _migrate_2_to_3(store):
    """v2 → v3（v5.3）：补齐成交/流失登记字段，业绩统计口径依赖它们。"""
    for c in store["customers"]:
        c.setdefault("won_amount", 0.0)
        c.setdefault("won_date", "")
        c.setdefault("lost_reason", "")
        c.setdefault("lost_date", "")


_MIGRATIONS = {0: _migrate_0_to_1, 1: _migrate_1_to_2, 2: _migrate_2_to_3}


def migrate(store):
    """版本迁移链：v(n) → v(n+1) 依次应用 _MIGRATIONS[n]。返回是否有变更。"""
    changed = False
    while store["schema_version"] < CURRENT_SCHEMA:
        func = _MIGRATIONS.get(store["schema_version"])
        if func is None:
            break
        func(store)
        store["schema_version"] += 1
        changed = True
    return changed


def _load_or_migrate(path):
    """加载 + 修复缺失字段 + 自动迁移（迁移前备份原文件）。

    结构错误返回 (None, 错误信息)。每次加载都跑一遍默认字段补齐
    （_migrate_0_to_1 为幂等 setdefault），防止半损坏记录在后续 c["name"]
    等处抛 KeyError。信息输出走 stderr，不污染 --json 的 stdout。
    """
    try:
        store = load_store(path)
    except ValueError as e:
        return None, str(e)
    _migrate_0_to_1(store)  # 无条件修复：为缺字段的记录补默认值
    if migrate(store):
        try:
            if os.path.exists(path):
                backup = "%s.bak.%s" % (
                    path, datetime.datetime.now().strftime("%Y%m%d%H%M%S"))
                shutil.copyfile(path, backup)
                print("已备份旧版本数据到: %s" % backup, file=sys.stderr)
        except OSError:
            pass
        save_store(path, store)
        print("客户库已迁移到 schema v%d" % CURRENT_SCHEMA, file=sys.stderr)
    return store, None


# ── 档案操作 ─────────────────────────────────────────────────────────────────

def _now_iso():
    return datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def _today():
    return datetime.date.today().isoformat()


def _parse_date(s):
    return datetime.datetime.strptime(s, "%Y-%m-%d").date()


def _normalize_amount(value):
    """金额统一为非负 float；空值视为 0（未填写）。非法值抛 ValueError。"""
    if value in (None, ""):
        return 0.0
    try:
        amount = float(value)
    except (TypeError, ValueError):
        raise ValueError("金额必须是数字，收到 %r" % value)
    if amount < 0:
        raise ValueError("金额不能为负数，收到 %r" % value)
    return round(amount, 2)


def _normalize_expected_close(value):
    """预计成交日统一为 YYYY-MM-DD；空值允许。非法日期抛 ValueError。"""
    text = str(value or "").strip()
    if not text:
        return ""
    _parse_date(text)
    return text


def new_customer(name, company="", phone="", channel="", source="",
                 grade="", stage="", disc_main="", notes="",
                 deal_amount=0.0, expected_close=""):
    return {
        "id": "cus-%s" % uuid.uuid4().hex[:8],
        "name": name,
        "company": company,
        "phone": phone,
        "channel": channel,
        "source": source,
        "disc": {"main": disc_main, "secondary": "", "mixed": False} if disc_main else {},
        "stage": stage,
        "grade": grade,
        "status": "active",
        "next_followup_date": "",
        "notes": notes,
        "deal_amount": _normalize_amount(deal_amount),
        "expected_close": _normalize_expected_close(expected_close),
        "won_amount": 0.0,
        "won_date": "",
        "lost_reason": "",
        "lost_date": "",
        "timeline": [],
        "created_at": _now_iso(),
        "updated_at": _now_iso(),
    }


def find_customer(store, name):
    """按名字精确查找（客户名在本库内唯一，add 时去重保证）。"""
    for c in store["customers"]:
        if c["name"] == name:
            return c
    return None


def _touch(customer):
    customer["updated_at"] = _now_iso()


def append_event(store, customer_name, event, patch=None):
    """追加时间线事件（客户不存在则自动建档）。返回客户 dict。

    event: {"date": "YYYY-MM-DD", "type": ..., "summary": ..., 可选 "details": {...}}
    patch: 需同步覆盖的字段，如 {"grade": "A", "stage": "决策", "disc": {...},
            "next_followup_date": "2026-09-12", "status": "won", ...}
    """
    customer = find_customer(store, customer_name)
    if customer is None:
        customer = new_customer(customer_name)
        store["customers"].append(customer)
        print("客户档案不存在，已自动建档: %s (#%s)" % (customer_name, customer["id"]),
              file=sys.stderr)
    ev = {
        "date": event.get("date") or _today(),
        "type": event.get("type", "note"),
        "summary": str(event.get("summary", ""))[:500],
    }
    if event.get("details"):
        ev["details"] = event["details"]
    customer["timeline"].append(ev)
    customer["timeline"].sort(key=lambda e: e.get("date", ""))
    if patch:
        apply_patch(customer, patch)
    _touch(customer)
    return customer


# patch 允许覆盖的字段白名单（防止误写任意键）
PATCHABLE = ("company", "phone", "channel", "source", "grade", "stage",
             "disc", "next_followup_date", "status", "notes",
             "deal_amount", "expected_close")


def apply_patch(customer, patch):
    """按白名单应用字段更新。disc 允许部分更新（main/secondary/mixed）。"""
    for key in PATCHABLE:
        if key not in patch:
            continue
        value = patch[key]
        if key == "disc" and isinstance(value, dict):
            customer["disc"].update(value)
            customer["disc"] = {k: v for k, v in customer["disc"].items() if v not in ("", None)}
        elif key == "deal_amount":
            customer[key] = _normalize_amount(value)
        elif key == "expected_close":
            customer[key] = _normalize_expected_close(value)
        elif isinstance(value, str) or isinstance(value, bool) or value is None:
            customer[key] = value
        else:
            customer[key] = value
    _touch(customer)


def upsert_event(crm_path, customer_name, event, patch=None):
    """供其他脚本延迟 import 调用的统一入口：加载→追加→保存。

    返回 (customer, error)；error 非 None 时 customer 为 None。
    """
    store, err = _load_or_migrate(crm_path)
    if err:
        return None, err
    customer = append_event(store, customer_name, event, patch)
    try:
        save_store(crm_path, store)
    except OSError as e:
        return None, "写入客户库失败: %s" % e
    return customer, None


def close_deal(store, name, amount=None, date=None, note="", stage=None):
    """登记成交（v5.3）：status → won，落 won_amount/won_date，追加 deal_won 事件。

    amount 缺省取档案里的 deal_amount；两者都为空则报错（不接受"0 元成交"污染业绩）。
    幂等：同客户已是 won 且金额与日期一致时不再重复追加时间线。
    返回 (customer, error)。
    """
    customer = find_customer(store, name)
    if customer is None:
        return None, "找不到客户「%s」，请先用 add 建档" % name
    if amount in (None, ""):
        amount = _amount_of(customer)
    try:
        won_amount = _normalize_amount(amount)
        day = _normalize_expected_close(date) or _today()
    except ValueError as e:
        return None, str(e)
    if won_amount <= 0:
        return None, ("成交金额必须大于 0：请指定实际签约金额"
                      "（档案里没有预计金额可复用）")
    if stage is not None and stage not in STAGES:
        return None, "--stage 应为 %s 之一" % "/".join(STAGES)
    if (customer.get("status") == "won" and _won_amount_of(customer) == won_amount
            and _deal_date(customer, "won_date") == day and not note):
        return customer, None
    if _amount_of(customer) <= 0:
        customer["deal_amount"] = won_amount  # 未填预计金额时用实际成交额补齐，便于复盘
    summary = "成交登记：%s" % format_money(won_amount)
    if note:
        summary += "（%s）" % str(note)[:200]
    append_event(store, name, {"date": day, "type": "deal_won", "summary": summary,
                               "details": {"amount": won_amount, "note": str(note or "")}})
    customer["status"] = "won"
    customer["won_amount"] = won_amount
    customer["won_date"] = day
    customer["lost_reason"] = ""
    customer["lost_date"] = ""
    customer["next_followup_date"] = ""  # 成交后不再进跟进/超期清单；续费另排期
    if stage:
        customer["stage"] = stage
    _touch(customer)
    return customer, None


def lose_deal(store, name, reason="", date=None):
    """登记流失（v5.3）：status → lost，落 lost_reason/lost_date，追加 deal_lost 事件。

    原因必填——丢单复盘的第一手依据；登记后清空下次跟进（不再进超期清单）。
    幂等：原因与日期一致时不重复追加时间线。返回 (customer, error)。
    """
    customer = find_customer(store, name)
    if customer is None:
        return None, "找不到客户「%s」，请先用 add 建档" % name
    reason = str(reason or "").strip()
    if not reason:
        return None, "流失原因必填（如「预算冻结」「选了竞品」「需求取消」），是丢单复盘的依据"
    try:
        day = _normalize_expected_close(date) or _today()
    except ValueError as e:
        return None, str(e)
    if (customer.get("status") == "lost"
            and str(customer.get("lost_reason") or "") == reason
            and _deal_date(customer, "lost_date") == day):
        return customer, None
    append_event(store, name, {
        "date": day, "type": "deal_lost",
        "summary": "流失登记：%s" % reason[:200],
        "details": {"reason": reason}})
    customer["status"] = "lost"
    customer["lost_reason"] = reason[:200]
    customer["lost_date"] = day
    customer["won_amount"] = 0.0
    customer["won_date"] = ""
    customer["next_followup_date"] = ""
    _touch(customer)
    return customer, None


def merge_customers(store, primary_name, secondary_name):
    """合并去重：secondary 的时间线并入 primary，字段留 primary 非空值。

    返回 (merged, error)。
    """
    primary = find_customer(store, primary_name)
    secondary = find_customer(store, secondary_name)
    if primary is None:
        return None, "主档案不存在: %s" % primary_name
    if secondary is None:
        return None, "待合并档案不存在: %s" % secondary_name
    if primary["id"] == secondary["id"]:
        return None, "两个名字指向同一档案，无需合并"
    for key in ("company", "phone", "channel", "source", "grade", "stage",
                "status", "notes", "next_followup_date"):
        if not primary.get(key) and secondary.get(key):
            primary[key] = secondary[key]
    if _amount_of(primary) <= 0 and _amount_of(secondary) > 0:
        primary["deal_amount"] = _amount_of(secondary)
    if not primary.get("expected_close") and secondary.get("expected_close"):
        primary["expected_close"] = secondary["expected_close"]
    if not primary.get("disc") and secondary.get("disc"):
        primary["disc"] = secondary["disc"]
    primary["timeline"].extend(secondary["timeline"])
    primary["timeline"].sort(key=lambda e: e.get("date", ""))
    # 下次跟进取两者较早（非空）
    dates = [d for d in (primary.get("next_followup_date"),
                         secondary.get("next_followup_date")) if d]
    if dates:
        primary["next_followup_date"] = min(dates)
    store["customers"].remove(secondary)
    _touch(primary)
    return primary, None


def overdue_customers(store, now):
    """active 且 next_followup_date 早于 now.date() 的客户。"""
    today = now.date()
    result = []
    for c in store["customers"]:
        if c.get("status") != "active" or not c.get("next_followup_date"):
            continue
        try:
            d = _parse_date(c["next_followup_date"])
        except (ValueError, TypeError):
            continue
        if d < today:
            result.append((c, (today - d).days))
    return result


# ── 销售预测 ─────────────────────────────────────────────────────────────────

def _amount_of(customer):
    try:
        return max(0.0, float(customer.get("deal_amount") or 0))
    except (TypeError, ValueError):
        return 0.0


def _won_amount_of(customer):
    """实际成交金额：优先 won_amount（close 落档），否则退回预计金额。"""
    try:
        won = max(0.0, float(customer.get("won_amount") or 0))
    except (TypeError, ValueError):
        won = 0.0
    if won > 0:
        return won
    return _amount_of(customer) if customer.get("status") == "won" else 0.0


def _deal_date(customer, key):
    """取成交/流失日期（YYYY-MM-DD）；缺失或非法返回空串。"""
    text = str(customer.get(key) or "").strip()
    if not text:
        return ""
    try:
        _parse_date(text)
    except (ValueError, TypeError):
        return ""
    return text


def win_probability(customer):
    """成交概率（0-100）：阶段优先、分级兜底；已成交 100，流失/归档 0。"""
    status = customer.get("status", "active")
    if status == "won":
        return 100
    if status in ("lost", "archived"):
        return 0
    stage = customer.get("stage")
    if stage in STAGE_PROBABILITY:
        return STAGE_PROBABILITY[stage]
    return GRADE_PROBABILITY.get(customer.get("grade"), DEFAULT_PROBABILITY)


def format_money(amount):
    value = float(amount or 0)
    if value == int(value):
        return "¥%s" % format(int(value), ",")
    return "¥%s" % format(value, ",.2f")


def _forecast_month(customer):
    text = str(customer.get("expected_close") or "").strip()
    if not text:
        return "未填"
    try:
        return _parse_date(text).strftime("%Y-%m")
    except (ValueError, TypeError):
        return "日期异常"


def forecast(store, now=None):
    """加权销售预测。只统计 active；金额缺失的客户列入 unforecasted。"""
    now = now or datetime.datetime.now()
    active = [c for c in store.get("customers", [])
              if c.get("status", "active") == "active"]
    by_stage = {key: {"stage": key, "count": 0, "amount": 0.0, "weighted": 0.0}
                for key in list(STAGES) + ["未判定"]}
    by_grade = {key: {"grade": key, "count": 0, "amount": 0.0, "weighted": 0.0}
                for key in list(GRADES) + ["未分级"]}
    by_month = {}
    top = []
    unforecasted = []
    pipeline_amount = 0.0
    weighted_amount = 0.0
    pipeline_count = 0

    for c in active:
        amount = _amount_of(c)
        probability = win_probability(c)
        stage_key = c.get("stage") if c.get("stage") in STAGES else "未判定"
        grade_key = c.get("grade") if c.get("grade") in GRADES else "未分级"
        if amount <= 0:
            unforecasted.append({"name": c.get("name", ""), "grade": grade_key,
                                 "stage": stage_key})
            continue
        weighted = round(amount * probability / 100.0, 2)
        pipeline_count += 1
        pipeline_amount += amount
        weighted_amount += weighted
        for bucket, key in ((by_stage, stage_key), (by_grade, grade_key)):
            bucket[key]["count"] += 1
            bucket[key]["amount"] = round(bucket[key]["amount"] + amount, 2)
            bucket[key]["weighted"] = round(bucket[key]["weighted"] + weighted, 2)
        month = _forecast_month(c)
        slot = by_month.setdefault(month, {"month": month, "count": 0,
                                           "amount": 0.0, "weighted": 0.0})
        slot["count"] += 1
        slot["amount"] = round(slot["amount"] + amount, 2)
        slot["weighted"] = round(slot["weighted"] + weighted, 2)
        top.append({
            "name": c.get("name", ""), "grade": grade_key, "stage": stage_key,
            "deal_amount": round(amount, 2), "probability": probability,
            "weighted": weighted, "expected_close": c.get("expected_close") or "",
        })

    top.sort(key=lambda x: (-x["weighted"], -x["deal_amount"], x["name"]))
    months = sorted((m for m in by_month if m not in ("未填", "日期异常")))
    months += [m for m in ("未填", "日期异常") if m in by_month]
    won_list = [c for c in store.get("customers", []) if c.get("status") == "won"]
    lost_list = [c for c in store.get("customers", []) if c.get("status") == "lost"]
    won_amount = round(sum(_won_amount_of(c) for c in won_list), 2)
    lost_amount = round(sum(_amount_of(c) for c in lost_list), 2)
    coverage = round(pipeline_count * 100.0 / len(active), 1) if active else 0.0
    return {
        "generated_at": now.strftime("%Y-%m-%dT%H:%M:%S"),
        "currency": "CNY",
        "active_customers": len(active),
        "pipeline_customers": pipeline_count,
        "coverage": coverage,
        "pipeline_amount": round(pipeline_amount, 2),
        "weighted_amount": round(weighted_amount, 2),
        "won_amount": won_amount,
        "won_count": len(won_list),
        "lost_amount": lost_amount,
        "lost_count": len(lost_list),
        "by_stage": [by_stage[k] for k in list(STAGES) + ["未判定"]],
        "by_grade": [by_grade[k] for k in list(GRADES) + ["未分级"]],
        "by_month": [by_month[m] for m in months],
        "top_customers": top[:10],
        "unforecasted": sorted(unforecasted, key=lambda x: (x["grade"], x["name"])),
        "method": "阶段概率优先（认知10/兴趣25/比较50/决策75/行动90），"
                  "无阶段按分级（A70/B40/C20/D5），均缺省10%",
    }


def format_forecast(payload):
    lines = ["销售预测 @ %s（%s）" % (payload["generated_at"][:10], payload["currency"]),
             "在跟客户 %d 位｜有金额 %d 位（覆盖率 %.1f%%）" % (
                 payload["active_customers"], payload["pipeline_customers"],
                 payload["coverage"]),
             "管道金额 %s｜加权预测 %s｜已成交 %s｜已流失 %s" % (
                 format_money(payload["pipeline_amount"]),
                 format_money(payload["weighted_amount"]),
                 format_money(payload["won_amount"]),
                 format_money(payload["lost_amount"]))]
    stage_lines = ["  %-4s %2d 位  %12s  %12s" % (
        s["stage"], s["count"], format_money(s["amount"]),
        format_money(s["weighted"])) for s in payload["by_stage"] if s["count"]]
    if stage_lines:
        lines.append("按购买阶段（金额 / 加权）：")
        lines.extend(stage_lines)
    month_lines = ["  %-8s %2d 位  %12s  %12s" % (
        m["month"], m["count"], format_money(m["amount"]),
        format_money(m["weighted"])) for m in payload["by_month"]]
    if month_lines:
        lines.append("按预计成交月：")
        lines.extend(month_lines)
    if payload["top_customers"]:
        lines.append("重点机会 Top %d：" % len(payload["top_customers"]))
        for c in payload["top_customers"]:
            lines.append("  - %s（%s/%s）%s × %d%% = %s  预计 %s" % (
                c["name"], c["grade"], c["stage"], format_money(c["deal_amount"]),
                c["probability"], format_money(c["weighted"]),
                c["expected_close"] or "未填"))
    if payload["unforecasted"]:
        names = "、".join("%s(%s)" % (c["name"], c["grade"])
                         for c in payload["unforecasted"][:10])
        more = " 等" if len(payload["unforecasted"]) > 10 else ""
        lines.append("未填金额：%s%s（补齐后可纳入加权）" % (names, more))
    lines.append("口径：%s。预测不是承诺，请随阶段推进更新金额与成交日。" % payload["method"])
    return "\n".join(lines)


# ── 数据质量审计 ─────────────────────────────────────────────────────────────

def _norm_name(name):
    return "".join(ch for ch in str(name or "").lower() if ch.isalnum())


def _norm_phone(phone):
    return "".join(ch for ch in str(phone or "") if ch.isdigit())


def _last_touch_date(customer):
    dates = []
    for ev in customer.get("timeline", []) or []:
        try:
            dates.append(_parse_date(ev.get("date", "")))
        except (ValueError, TypeError):
            continue
    if dates:
        return max(dates)
    try:
        return _parse_date(str(customer.get("created_at", ""))[:10])
    except (ValueError, TypeError):
        return None


def audit_customers(store, now=None, stale_days=30):
    """客户数据质量审计：缺失字段/超期/静默/金额缺失/重复候选。"""
    now = now or datetime.datetime.now()
    today = now.date()
    stale_days = max(1, int(stale_days))
    issues = []
    active = [c for c in store.get("customers", [])
              if c.get("status", "active") == "active"]

    def add(code, severity, customer, detail, grade=""):
        issues.append({"code": code, "severity": severity,
                       "customer": customer.get("name", "") if isinstance(customer, dict)
                       else str(customer),
                       "grade": grade or (customer.get("grade", "")
                                          if isinstance(customer, dict) else ""),
                       "detail": detail})

    for c in active:
        name = c.get("name", "")
        grade = c.get("grade", "")
        hot = grade in ("A", "B")
        if not grade:
            add("missing_grade", "medium", c, "未设置 A/B/C/D 分级")
        if not str(c.get("phone") or "").strip() and not str(c.get("channel") or "").strip():
            add("missing_contact", "medium", c, "电话与联系渠道均为空")
        next_date = c.get("next_followup_date")
        if not next_date:
            add("missing_next_followup", "high" if hot else "medium", c,
                "未安排下次跟进")
        else:
            try:
                d = _parse_date(next_date)
                if d < today:
                    add("overdue_followup", "high" if hot else "medium", c,
                        "下次跟进已超期 %d 天（%s）" % ((today - d).days, next_date))
            except (ValueError, TypeError):
                add("invalid_next_followup", "high", c,
                    "下次跟进日期非法：%r" % next_date)
        if c.get("expected_close"):
            try:
                _parse_date(c["expected_close"])
            except (ValueError, TypeError):
                add("invalid_expected_close", "medium", c,
                    "预计成交日非法：%r" % c["expected_close"])
        if hot and _amount_of(c) <= 0:
            add("missing_amount", "low", c, "A/B 级客户未填预计金额，无法进入加权预测")
        last = _last_touch_date(c)
        if last is not None and (today - last).days > stale_days:
            add("stale_contact", "high" if hot else "medium", c,
                "已 %d 天无沟通记录（阈值 %d 天）" % ((today - last).days, stale_days))

    # v5.3：成交客户缺金额/日期 → 业绩与周报会漏记或归属不清
    for c in store.get("customers", []):
        if c.get("status") != "won":
            continue
        if _won_amount_of(c) <= 0:
            add("won_missing_amount", "low", c, "已成交但未记录成交金额，业绩统计会漏记")
        if not _deal_date(c, "won_date"):
            add("won_missing_date", "low", c, "已成交但未记录成交日期（用 close --date 补登）")

    duplicates = []
    for i, a in enumerate(active):
        for b in active[i + 1:]:
            reasons = []
            na, nb = _norm_name(a.get("name")), _norm_name(b.get("name"))
            if na and na == nb:
                reasons.append("名称相同")
            elif len(na) >= 2 and len(nb) >= 2 and (na in nb or nb in na):
                reasons.append("名称包含")
            pa, pb = _norm_phone(a.get("phone")), _norm_phone(b.get("phone"))
            if len(pa) >= 7 and pa == pb:
                reasons.append("电话相同")
            if reasons:
                duplicates.append({"primary": a.get("name", ""),
                                   "secondary": b.get("name", ""),
                                   "reasons": reasons,
                                   "suggested": "customer_tracker.py merge --primary %s --secondary %s"
                                                % (a.get("name", ""), b.get("name", ""))})
                add("duplicate_candidate", "high", a,
                    "与「%s」疑似重复（%s）" % (b.get("name", ""), "、".join(reasons)))

    order = {"high": 0, "medium": 1, "low": 2}
    issues.sort(key=lambda x: (order.get(x["severity"], 9), x["code"], x["customer"]))
    by_severity = {k: sum(1 for x in issues if x["severity"] == k)
                   for k in ("high", "medium", "low")}
    by_code = {}
    for x in issues:
        by_code[x["code"]] = by_code.get(x["code"], 0) + 1
    health = max(0, 100 - by_severity["high"] * 8
                 - by_severity["medium"] * 4 - by_severity["low"] * 1)
    return {
        "generated_at": now.strftime("%Y-%m-%dT%H:%M:%S"),
        "customers_total": len(store.get("customers", [])),
        "active_customers": len(active),
        "stale_days": stale_days,
        "health_score": health,
        "issue_count": len(issues),
        "by_severity": by_severity,
        "by_code": by_code,
        "duplicate_candidates": duplicates,
        "issues": issues,
    }


def format_audit(payload):
    lines = ["客户数据审计 @ %s｜健康分 %d/100" % (
        payload["generated_at"][:10], payload["health_score"]),
        "客户 %d 位（在跟 %d）｜问题 %d 条：高 %d / 中 %d / 低 %d" % (
            payload["customers_total"], payload["active_customers"],
            payload["issue_count"], payload["by_severity"]["high"],
            payload["by_severity"]["medium"], payload["by_severity"]["low"])]
    if not payload["issues"]:
        lines.append("✓ 未发现结构性问题")
        return "\n".join(lines)
    labels = {"high": "高", "medium": "中", "low": "低"}
    for severity in ("high", "medium", "low"):
        group = [x for x in payload["issues"] if x["severity"] == severity]
        if not group:
            continue
        lines.append("【%s优先级】%d 条" % (labels[severity], len(group)))
        for x in group:
            lines.append("  - %s（%s）：%s" % (x["customer"], x["code"], x["detail"]))
    if payload["duplicate_candidates"]:
        lines.append("合并建议：")
        for d in payload["duplicate_candidates"]:
            lines.append("  - %s ← %s（%s）" % (
                d["primary"], d["secondary"], "、".join(d["reasons"])))
    lines.append("说明：审计只做提示，不自动修改或删除客户数据。")
    return "\n".join(lines)


# ── 输出格式化 ───────────────────────────────────────────────────────────────

def format_customer_row(c):
    disc = c.get("disc", {})
    disc_str = disc.get("main", "—") if isinstance(disc, dict) else "—"
    return "%-12s  等级:%-1s  阶段:%-2s  DISC:%-1s  状态:%s  下次跟进:%s  (#%s)" % (
        c["name"], c.get("grade") or "—", c.get("stage") or "—",
        disc_str, STATUS_LABEL.get(c.get("status"), c.get("status")),
        c.get("next_followup_date") or "未排", c["id"])


def format_customer_detail(c):
    lines = ["══════ 客户档案: %s ══════" % c["name"]]
    lines.append("ID: %s | 状态: %s | 分级: %s | 阶段: %s" % (
        c["id"], STATUS_LABEL.get(c.get("status"), c.get("status")),
        c.get("grade") or "未分级", c.get("stage") or "未判定"))
    disc = c.get("disc", {})
    if isinstance(disc, dict) and disc.get("main"):
        mixed = "（混合 %s+%s）" % (disc["main"], disc.get("secondary")) if disc.get("mixed") else ""
        lines.append("DISC 画像: 主型 %s%s" % (disc["main"], mixed))
    for label, key in (("公司", "company"), ("联系方式", "channel"), ("电话", "phone"),
                       ("来源", "source")):
        if c.get(key):
            lines.append("%s: %s" % (label, c[key]))
    if c.get("notes"):
        lines.append("备注: %s" % c["notes"])
    lines.append("下次跟进: %s" % (c.get("next_followup_date") or "未排"))
    if _amount_of(c) > 0 or c.get("expected_close"):
        lines.append("销售预测: 金额 %s | 预计成交 %s | 概率 %d%%" % (
            format_money(_amount_of(c)) if _amount_of(c) > 0 else "未填",
            c.get("expected_close") or "未填", win_probability(c)))
    if c.get("status") == "won":
        lines.append("成交记录: %s | 成交日 %s" % (
            format_money(_won_amount_of(c)) if _won_amount_of(c) > 0 else "金额未记录",
            _deal_date(c, "won_date") or "日期未记录"))
    elif c.get("status") == "lost":
        lines.append("流失记录: %s | 流失日 %s" % (
            c.get("lost_reason") or "原因未记录",
            _deal_date(c, "lost_date") or "日期未记录"))
    lines.append("建档: %s | 最近更新: %s" % (c.get("created_at", "—"), c.get("updated_at", "—")))
    lines.append("沟通时间线（%d 条）:" % len(c.get("timeline", [])))
    if not c.get("timeline"):
        lines.append("  （空）")
    for ev in c.get("timeline", []):
        label = TIMELINE_LABEL.get(ev.get("type"), ev.get("type"))
        lines.append("  %s  [%s] %s" % (ev.get("date", "?"), label, ev.get("summary", "")))
    return "\n".join(lines)


def format_overdue(items):
    if not items:
        return "✓ 无超期未跟进客户"
    lines = ["⚠ %d 位客户超期未跟进：" % len(items)]
    for c, days in items:
        lines.append("  - %s（超期 %d 天，约定 %s，等级 %s）" % (
            c["name"], days, c["next_followup_date"], c.get("grade") or "未分级"))
    lines.append("建议：A/B 级超期当天补救；C/D 级连续超期两次按 playbook 降级或归档。")
    return "\n".join(lines)


# ── 子命令实现 ───────────────────────────────────────────────────────────────

def _validate_choice(value, choices, label):
    if value and value not in choices:
        print("错误: %s 应为 %s 之一，收到 %s" % (label, "/".join(choices), value),
              file=sys.stderr)
        return False
    return True


def cmd_add(args, path):
    for value, choices, label in ((args.grade, GRADES, "--grade"),
                                  (args.stage, STAGES, "--stage"),
                                  (args.disc, DISC_LETTERS, "--disc"),
                                  (args.status, STATUSES, "--status")):
        if not _validate_choice(value, choices, label):
            return 2
    try:
        amount = _normalize_amount(args.amount)
        expected_close = _normalize_expected_close(args.expected_close)
    except ValueError as e:
        print("错误: %s" % e, file=sys.stderr)
        return 2
    store, err = _load_or_migrate(path)
    if err:
        print("错误: %s" % err, file=sys.stderr)
        return 2
    if find_customer(store, args.name) is not None:
        print("错误: 客户「%s」已存在（本库客户名唯一）。如为同一人请用 merge 合并；"
              "如需区分请在名字中加后缀（如 王总-ABC公司）" % args.name, file=sys.stderr)
        return 2
    c = new_customer(args.name, company=args.company, phone=args.phone,
                     channel=args.channel, source=args.source, grade=args.grade,
                     stage=args.stage, disc_main=args.disc, notes=args.notes,
                     deal_amount=amount, expected_close=expected_close)
    if args.next_followup:
        try:
            _parse_date(args.next_followup)
        except ValueError:
            print("错误: --next-followup 应为 YYYY-MM-DD", file=sys.stderr)
            return 2
        c["next_followup_date"] = args.next_followup
    if args.status:
        c["status"] = args.status
    store["customers"].append(c)
    save_store(path, store)
    print("已建档: %s" % format_customer_row(c))
    print("客户库: %s（共 %d 位）" % (path, len(store["customers"])))
    return 0


def cmd_show(args, path):
    store, err = _load_or_migrate(path)
    if err:
        print("错误: %s" % err, file=sys.stderr)
        return 2
    c = find_customer(store, args.name)
    if c is None:
        print("错误: 找不到客户「%s」（用 list 查看全部）" % args.name, file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(c, ensure_ascii=False, indent=2))
    else:
        print(format_customer_detail(c))
    return 0


def cmd_list(args, path):
    store, err = _load_or_migrate(path)
    if err:
        print("错误: %s" % err, file=sys.stderr)
        return 2
    customers = store["customers"]
    if args.grade:
        customers = [c for c in customers if c.get("grade") == args.grade]
    if args.status:
        customers = [c for c in customers if c.get("status") == args.status]
    if args.overdue:
        now = _parse_now_arg(args.now)
        if now is None:
            print("错误: --now 应为 YYYY-MM-DD [HH:MM]", file=sys.stderr)
            return 2
        customers = [c for c, _ in overdue_customers(store, now)]
    if args.json:
        print(json.dumps({"count": len(customers), "customers": customers},
                         ensure_ascii=False, indent=2))
    else:
        print("客户列表（%d 位）" % len(customers))
        for c in customers:
            print("  %s" % format_customer_row(c))
    return 0


def cmd_update(args, path):
    for value, choices, label in ((args.grade, GRADES, "--grade"),
                                  (args.stage, STAGES, "--stage"),
                                  (args.disc, DISC_LETTERS, "--disc"),
                                  (args.status, STATUSES, "--status")):
        if not _validate_choice(value, choices, label):
            return 2
    if args.next_followup:
        try:
            _parse_date(args.next_followup)
        except ValueError:
            print("错误: --next-followup 应为 YYYY-MM-DD", file=sys.stderr)
            return 2
    try:
        amount = None if args.amount is None else _normalize_amount(args.amount)
        expected_close = (None if args.expected_close is None
                          else _normalize_expected_close(args.expected_close))
    except ValueError as e:
        print("错误: %s" % e, file=sys.stderr)
        return 2
    store, err = _load_or_migrate(path)
    if err:
        print("错误: %s" % err, file=sys.stderr)
        return 2
    c = find_customer(store, args.name)
    if c is None:
        print("错误: 找不到客户「%s」" % args.name, file=sys.stderr)
        return 2
    patch = {k: v for k, v in (
        ("company", args.company), ("phone", args.phone), ("channel", args.channel),
        ("grade", args.grade), ("stage", args.stage), ("status", args.status),
        ("next_followup_date", args.next_followup), ("notes", args.notes)) if v}
    if amount is not None:
        patch["deal_amount"] = amount
    if expected_close is not None:
        patch["expected_close"] = expected_close
    if args.disc:
        patch["disc"] = {"main": args.disc}
    if not patch:
        print("错误: 未提供任何要更新的字段", file=sys.stderr)
        return 2
    apply_patch(c, patch)
    save_store(path, store)
    print("已更新: %s" % format_customer_row(c))
    return 0


def cmd_log(args, path):
    # 先按英文枚举直查，未命中再反查中文别名（TIMELINE_LABEL 为双向映射）
    ev_type = (args.type if args.type in TIMELINE_TYPES
               else TIMELINE_LABEL.get(args.type))
    if ev_type not in TIMELINE_TYPES:
        print("错误: --type 应为 %s 之一" % "/".join(TIMELINE_TYPES), file=sys.stderr)
        return 2
    if args.date:
        try:
            _parse_date(args.date)
        except ValueError:
            print("错误: --date 应为 YYYY-MM-DD", file=sys.stderr)
            return 2
    store, err = _load_or_migrate(path)
    if err:
        print("错误: %s" % err, file=sys.stderr)
        return 2
    append_event(store, args.name,
                 {"date": args.date or _today(), "type": ev_type, "summary": args.summary},
                 patch={"next_followup_date": args.next_followup} if args.next_followup else None)
    save_store(path, store)
    c = find_customer(store, args.name)
    print("已记录: [%s] %s" % (TIMELINE_LABEL.get(ev_type, ev_type), args.summary))
    print("最新档案: %s" % format_customer_row(c))
    return 0


def _result_payload(customer, action):
    return {"action": action, "status": customer.get("status"),
            "customer": customer.get("name", ""),
            "won_amount": _won_amount_of(customer),
            "won_date": _deal_date(customer, "won_date"),
            "lost_reason": customer.get("lost_reason", ""),
            "lost_date": _deal_date(customer, "lost_date"),
            "timeline_len": len(customer.get("timeline", []))}


def cmd_close(args, path):
    store, err = _load_or_migrate(path)
    if err:
        print("错误: %s" % err, file=sys.stderr)
        return 2
    customer, err = close_deal(store, args.name, amount=args.amount,
                               date=args.date, note=args.note, stage=args.stage)
    if err:
        print("错误: %s" % err, file=sys.stderr)
        return 2
    save_store(path, store)
    if args.json:
        print(json.dumps(_result_payload(customer, "close"), ensure_ascii=False, indent=2))
    else:
        print("已登记成交: %s  %s @ %s" % (
            customer["name"], format_money(_won_amount_of(customer)),
            _deal_date(customer, "won_date") or "未记录"))
        print(format_customer_row(customer))
    return 0


def cmd_lose(args, path):
    store, err = _load_or_migrate(path)
    if err:
        print("错误: %s" % err, file=sys.stderr)
        return 2
    customer, err = lose_deal(store, args.name, args.reason, args.date)
    if err:
        print("错误: %s" % err, file=sys.stderr)
        return 2
    save_store(path, store)
    if args.json:
        print(json.dumps(_result_payload(customer, "lose"), ensure_ascii=False, indent=2))
    else:
        print("已登记流失: %s  原因: %s @ %s" % (
            customer["name"], customer.get("lost_reason", ""),
            _deal_date(customer, "lost_date") or "未记录"))
        print(format_customer_row(customer))
    return 0


def cmd_merge(args, path):
    store, err = _load_or_migrate(path)
    if err:
        print("错误: %s" % err, file=sys.stderr)
        return 2
    merged, err = merge_customers(store, args.primary, args.secondary)
    if err:
        print("合并失败: %s" % err, file=sys.stderr)
        return 2
    save_store(path, store)
    print("已合并 %s ← %s" % (args.primary, args.secondary))
    print(format_customer_detail(merged))
    return 0


def cmd_check_overdue(args, path):
    store, err = _load_or_migrate(path)
    if err:
        print("错误: %s" % err, file=sys.stderr)
        return 2
    now = _parse_now_arg(args.now)
    if now is None:
        print("错误: --now 应为 YYYY-MM-DD [HH:MM]", file=sys.stderr)
        return 2
    items = overdue_customers(store, now)
    if args.json:
        payload = [{"name": c["name"], "grade": c.get("grade", ""),
                    "next_followup_date": c.get("next_followup_date", ""),
                    "overdue_days": d} for c, d in items]
        print(json.dumps({"now": now.strftime("%Y-%m-%d"), "count": len(items),
                          "customers": payload}, ensure_ascii=False, indent=2))
    else:
        print("超期未跟进检查 @ %s" % now.strftime("%Y-%m-%d"))
        print(format_overdue(items))
    return 0


def cmd_forecast(args, path):
    store, err = _load_or_migrate(path)
    if err:
        print("错误: %s" % err, file=sys.stderr)
        return 2
    now = _parse_now_arg(args.now)
    if now is None:
        print("错误: --now 应为 YYYY-MM-DD [HH:MM]", file=sys.stderr)
        return 2
    payload = forecast(store, now)
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(format_forecast(payload))
    return 0


def cmd_audit(args, path):
    store, err = _load_or_migrate(path)
    if err:
        print("错误: %s" % err, file=sys.stderr)
        return 2
    now = _parse_now_arg(args.now)
    if now is None:
        print("错误: --now 应为 YYYY-MM-DD [HH:MM]", file=sys.stderr)
        return 2
    try:
        payload = audit_customers(store, now, stale_days=args.stale_days)
    except (TypeError, ValueError):
        print("错误: --stale-days 应为正整数", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(format_audit(payload))
    return 0


def cmd_import_meeting(args, path):
    """从 sales-meetings/<meeting-id>/state.json 沉淀档案（打通 Phase A→E）。"""
    state_path = os.path.join(args.sales_meetings_dir, args.meeting_id, "state.json")
    if not os.path.exists(state_path):
        print("错误: 找不到 %s" % state_path, file=sys.stderr)
        return 2
    try:
        with open(state_path, "r", encoding="utf-8") as f:
            state = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        print("读取 state.json 失败: %s" % e, file=sys.stderr)
        return 2
    name = state.get("customer_name") or args.meeting_id
    scene = state.get("profile_platform", "generic")
    ev_type = "meeting_offline" if scene == "offline-visit" else "meeting_online"
    parts = []
    phase_b = state.get("phase_b") or {}
    phase_c = state.get("phase_c") or {}
    phase_d = state.get("phase_d") or {}
    patch = {}
    if phase_b.get("disc_main"):
        patch["disc"] = {"main": phase_b["disc_main"]}
        parts.append("DISC %s" % phase_b["disc_main"])
    if phase_b.get("stage"):
        patch["stage"] = phase_b["stage"]
        parts.append("阶段 %s" % phase_b["stage"])
    if phase_c.get("grade"):
        patch["grade"] = phase_c["grade"]
        parts.append("分级 %s" % phase_c["grade"])
    if phase_d.get("score") is not None:
        try:
            parts.append("考核 %.1f/%s" % (
                float(phase_d["score"]), phase_d.get("grade", "?")))
        except (TypeError, ValueError):
            parts.append("考核 %s/%s" % (phase_d.get("score"), phase_d.get("grade", "?")))
    summary = "会议沉淀: %s（%s）%s" % (
        state.get("meeting_id", args.meeting_id), state.get("meeting_date", "?"),
        "；".join(parts) if parts else "无阶段结论")
    customer, err = upsert_event(path, name, {
        "date": state.get("meeting_date") or _today(),
        "type": ev_type,
        "summary": summary,
    }, patch=patch)
    if err:
        print("错误: %s" % err, file=sys.stderr)
        return 2
    print("已从 %s 沉淀到客户档案: %s" % (state_path, name))
    print(format_customer_row(customer))
    return 0


def cmd_delete(args, path):
    store, err = _load_or_migrate(path)
    if err:
        print("错误: %s" % err, file=sys.stderr)
        return 2
    c = find_customer(store, args.name)
    if c is None:
        print("错误: 找不到客户「%s」" % args.name, file=sys.stderr)
        return 2
    if not args.yes:
        print("将删除客户「%s」的全部档案与 %d 条时间线记录。"
              "确认请加 --yes（客户行使删除权时使用，见 references/compliance.md）"
              % (args.name, len(c.get("timeline", []))), file=sys.stderr)
        return 2
    store["customers"].remove(c)
    save_store(path, store)
    print("已删除客户档案: %s（合规：客户数据删除请求）" % args.name)
    return 0


def _parse_now_arg(now_str):
    if not now_str:
        return datetime.datetime.now()
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.datetime.strptime(now_str, fmt)
        except ValueError:
            continue
    return None


# ── CLI ──────────────────────────────────────────────────────────────────────

def main(argv=None):
    # --crm 同时支持「子命令前」与「子命令后」两种写法：主/子 parser 共享 common，
    # default=SUPPRESS 避免子 parser 默认值覆盖主 parser 已解析的值。
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--crm", default=argparse.SUPPRESS,
                        help="客户库路径（默认 crm/customers.json）")
    parser = argparse.ArgumentParser(
        parents=[common],
        description="轻量级客户档案跟踪：DISC 画像 / 购买阶段 / A-D 分级 / 沟通时间线 / 下次跟进（本地 JSON，零依赖）")
    sub = parser.add_subparsers(dest="command")

    p_add = sub.add_parser("add", parents=[common], help="新建客户档案（同名拒绝，用 merge 合并）")
    p_add.add_argument("--name", required=True, help="客户名（库内唯一）")
    p_add.add_argument("--company", default="", help="公司/单位")
    p_add.add_argument("--phone", default="", help="电话（可选，注意最小化收集）")
    p_add.add_argument("--channel", default="", help="主要联系渠道（微信/邮箱…）")
    p_add.add_argument("--source", default="", help="客户来源")
    p_add.add_argument("--grade", help="初始分级 A/B/C/D")
    p_add.add_argument("--stage", help="购买阶段: 认知/兴趣/比较/决策/行动")
    p_add.add_argument("--disc", help="DISC 主型 D/I/S/C")
    p_add.add_argument("--next-followup", help="下次跟进日期 YYYY-MM-DD")
    p_add.add_argument("--amount", help="预计成交金额（元，非负数字）")
    p_add.add_argument("--expected-close", help="预计成交日 YYYY-MM-DD")
    p_add.add_argument("--status", help="状态: active/won/lost/archived")
    p_add.add_argument("--notes", default="", help="备注")

    p_show = sub.add_parser("show", parents=[common], help="查看客户档案详情（含完整时间线）")
    p_show.add_argument("--name", required=True, help="客户名")
    p_show.add_argument("--json", action="store_true", help="机读 JSON 输出")

    p_list = sub.add_parser("list", parents=[common], help="客户列表（可按分级/状态/超期过滤）")
    p_list.add_argument("--grade", choices=list(GRADES), help="按分级过滤")
    p_list.add_argument("--status", choices=list(STATUSES), help="按状态过滤")
    p_list.add_argument("--overdue", action="store_true", help="只看超期未跟进")
    p_list.add_argument("--now", help="模拟当前日期（配合 --overdue，测试用）")
    p_list.add_argument("--json", action="store_true", help="机读 JSON 输出")

    p_upd = sub.add_parser("update", parents=[common], help="更新档案字段")
    p_upd.add_argument("--name", required=True, help="客户名")
    p_upd.add_argument("--grade", help="分级 A/B/C/D")
    p_upd.add_argument("--stage", help="购买阶段")
    p_upd.add_argument("--disc", help="DISC 主型 D/I/S/C")
    p_upd.add_argument("--next-followup", help="下次跟进日期 YYYY-MM-DD")
    p_upd.add_argument("--amount", help="预计成交金额（元；传 0 可清空）")
    p_upd.add_argument("--expected-close", help="预计成交日 YYYY-MM-DD（传空串可清空）")
    p_upd.add_argument("--status", help="状态: active/won/lost/archived")
    p_upd.add_argument("--company", help="公司/单位")
    p_upd.add_argument("--phone", help="电话")
    p_upd.add_argument("--channel", help="联系渠道")
    p_upd.add_argument("--notes", help="备注（覆盖）")

    p_log = sub.add_parser("log", parents=[common], help="手动记录一次沟通到时间线")
    p_log.add_argument("--name", required=True, help="客户名（不存在自动建档）")
    p_log.add_argument("--type", required=True,
                       help="类型: visit/call/message/note 等（见 TIMELINE_TYPES）")
    p_log.add_argument("--summary", required=True, help="摘要（做了什么/客户反馈）")
    p_log.add_argument("--date", help="日期 YYYY-MM-DD（默认今天）")
    p_log.add_argument("--next-followup", help="顺带更新下次跟进日期")

    p_close = sub.add_parser("close", parents=[common],
                             help="成交登记：状态改 won 并记录成交金额/日期（业绩口径来源）")
    p_close.add_argument("--name", required=True, help="客户名")
    p_close.add_argument("--amount", help="实际成交金额（元）；缺省复用档案预计金额")
    p_close.add_argument("--date", help="成交日期 YYYY-MM-DD（默认今天）")
    p_close.add_argument("--stage", help="顺带更新购买阶段（认知/兴趣/比较/决策/行动）")
    p_close.add_argument("--note", default="", help="备注（签约主体/折扣/回款约定等）")
    p_close.add_argument("--json", action="store_true", help="机读 JSON 输出")

    p_lose = sub.add_parser("lose", parents=[common],
                            help="流失登记：状态改 lost 并记录流失原因/日期（丢单复盘依据）")
    p_lose.add_argument("--name", required=True, help="客户名")
    p_lose.add_argument("--reason", required=True, help="流失原因（必填，如 预算冻结/选竞品/需求取消）")
    p_lose.add_argument("--date", help="流失日期 YYYY-MM-DD（默认今天）")
    p_lose.add_argument("--json", action="store_true", help="机读 JSON 输出")

    p_mrg = sub.add_parser("merge", parents=[common], help="合并重复客户档案（secondary 并入 primary）")
    p_mrg.add_argument("--primary", required=True, help="保留的主档案客户名")
    p_mrg.add_argument("--secondary", required=True, help="被并入的重复档案客户名")

    p_chk = sub.add_parser("check-overdue", parents=[common], help="超期未跟进告警")
    p_chk.add_argument("--now", help="模拟当前日期（测试用）")
    p_chk.add_argument("--json", action="store_true", help="机读 JSON 输出")

    p_fc = sub.add_parser("forecast", parents=[common],
                          help="加权销售预测（管道金额/加权金额/分阶段/分月）")
    p_fc.add_argument("--now", help="模拟当前日期（测试用）")
    p_fc.add_argument("--json", action="store_true", help="机读 JSON 输出")

    p_audit = sub.add_parser("audit", parents=[common],
                             help="客户数据质量审计（缺字段/超期/静默/重复）")
    p_audit.add_argument("--now", help="模拟当前日期（测试用）")
    p_audit.add_argument("--stale-days", type=int, default=30,
                         help="静默天数阈值（默认 30）")
    p_audit.add_argument("--json", action="store_true", help="机读 JSON 输出")

    p_imp = sub.add_parser("import-meeting", parents=[common],
                           help="从 sales-meetings/<id>/state.json 沉淀档案")
    p_imp.add_argument("--meeting-id", required=True, help="会议 ID（目录名）")
    p_imp.add_argument("--sales-meetings-dir", default="sales-meetings",
                       help="sales-meetings 根目录（默认 ./sales-meetings）")

    p_del = sub.add_parser("delete", parents=[common], help="删除客户档案（合规：客户数据删除请求）")
    p_del.add_argument("--name", required=True, help="客户名")
    p_del.add_argument("--yes", action="store_true", help="确认删除")

    parser.add_argument("--demo", action="store_true", help="内置样例演示（不落盘）")

    args = parser.parse_args(argv)

    if args.demo:
        _demo()
        return 0
    if not args.command:
        parser.print_help()
        return 0
    handlers = {"add": cmd_add, "show": cmd_show, "list": cmd_list,
                "update": cmd_update, "log": cmd_log, "merge": cmd_merge,
                "close": cmd_close, "lose": cmd_lose,
                "check-overdue": cmd_check_overdue, "forecast": cmd_forecast,
                "audit": cmd_audit, "import-meeting": cmd_import_meeting,
                "delete": cmd_delete}
    return handlers[args.command](args, getattr(args, "crm", DEFAULT_CRM))


def _demo():
    store = {"schema_version": CURRENT_SCHEMA, "customers": []}
    wang = append_event(store, "王总", {
        "date": "2026-09-08", "type": "meeting_online",
        "summary": "腾讯会议首次沟通：智能客户管理系统需求"}, )
    apply_patch(wang, {"grade": "A", "stage": "决策", "disc": {"main": "D", "mixed": False},
                       "next_followup_date": "2026-09-12",
                       "deal_amount": 180000, "expected_close": "2026-09-30"})
    append_event(store, "王总", {
        "date": "2026-09-10", "type": "analysis",
        "summary": "DISC 主型 D（60%）| 阶段 决策 | 异议: 价格 1 项 | 红线 0"})
    li = append_event(store, "李姐", {
        "date": "2026-09-05", "type": "visit",
        "summary": "上门拜访：现场签约面谈，看了演示环境"})
    apply_patch(li, {"grade": "A", "stage": "行动", "disc": {"main": "S"},
                     "next_followup_date": "2026-09-06",
                     "deal_amount": 96000, "expected_close": "2026-09-15"})
    close_deal(store, "李姐", amount=96000, date="2026-09-09", note="现场签约，首年")
    zhao = append_event(store, "赵经理", {
        "date": "2026-09-02", "type": "message",
        "summary": "微信沟通：今年预算已锁定，暂不启动"})
    apply_patch(zhao, {"grade": "C", "stage": "兴趣", "next_followup_date": "2026-09-20",
                       "deal_amount": 40000, "expected_close": "2026-10-30"})
    lose_deal(store, "赵经理", "预算冻结，推迟到明年", "2026-09-10")
    print("════════ 客户档案演示（不落盘） ════════")
    for c in store["customers"]:
        print(format_customer_detail(c))
        print("")
    now = datetime.datetime(2026, 9, 10)
    print("超期检查 @ 2026-09-10")
    items = overdue_customers(store, now)
    print(format_overdue(items))
    print("")
    print(format_forecast(forecast(store, now)))
    print("")
    print(format_audit(audit_customers(store, now)))


if __name__ == "__main__":
    sys.exit(main())
