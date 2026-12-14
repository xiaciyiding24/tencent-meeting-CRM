#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""quota_board.py — 业绩目标与达成看板（v5.3 新增，纯标准库）

回答一个问题：**这个月目标多少、现在到哪了、还差多少、还能不能达成**。

数据来源（除 `set` 写目标外全部只读）：
- 目标：`crm/quota.json`（`{"targets": {"2026-12": 500000}}`），或 `--target` 临时试算
- 已成交：客户库中 `status=won` 的客户，按 `won_date` 落到目标月
  （`won_date` 缺失时退回 `updated_at`，并在明细里标注为「近似」）
- 待落地：`status=active` 且 `expected_close` 落在目标月的客户，按加权概率计入

口径（必须如实转述，不要粉饰）：
- 达成率 = 已成交 / 目标；预计达成率 =（已成交 + 本月加权）/ 目标
- 加权概率与 forecast 完全一致（阶段优先、分级兜底）
- 已成交是事实，加权是概率，两者不可混为一谈

用法：
    python scripts/quota_board.py set --month 2026-12 --target 500000
    python scripts/quota_board.py                        # 看本月
    python scripts/quota_board.py --month 2026-12 --json
    python scripts/quota_board.py --target 300000        # 临时试算，不写配置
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
from atomic_json import save_json_atomic  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

DEFAULT_QUOTA = os.path.join("crm", "quota.json")
QUOTA_SCHEMA = 1
MONEY = customer_tracker.format_money
STATUS_LABEL = {"no_target": "未设目标", "achieved": "已达成",
                "on_track": "达成在望", "at_risk": "有风险", "behind": "明显落后"}


# ── 目标配置 ─────────────────────────────────────────────────────────────────

def load_quota(path):
    """加载目标配置；文件不存在返回空配置，损坏抛 ValueError。"""
    empty = {"schema_version": QUOTA_SCHEMA, "targets": {}}
    if not os.path.exists(path):
        return empty
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except json.JSONDecodeError as e:
        raise ValueError("目标配置不是合法 JSON: %s" % e)
    if not isinstance(data, dict):
        raise ValueError("目标配置应为 {targets: {'YYYY-MM': 金额}}")
    targets = data.get("targets")
    clean = {}
    if isinstance(targets, dict):
        for month, value in targets.items():
            try:
                _parse_month(str(month))
                clean[str(month)] = max(0.0, round(float(value), 2))
            except (ValueError, TypeError):
                continue  # 坏记录跳过，不让整个看板报废
    data["targets"] = clean
    data.setdefault("schema_version", QUOTA_SCHEMA)
    return data


def save_quota(path, data):
    save_json_atomic(path, data)


def set_target(path, month, target):
    """写入某月目标（覆盖），返回写入后的配置。"""
    value = _normalize_target(target)
    data = load_quota(path)
    data.setdefault("targets", {})
    data["targets"][_parse_month(month).strftime("%Y-%m")] = value
    data["updated_at"] = datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    save_quota(path, data)
    return data


# ── 日期 / 金额工具 ──────────────────────────────────────────────────────────

def _parse_month(text):
    return datetime.datetime.strptime(str(text).strip(), "%Y-%m").date()


def _normalize_target(value):
    try:
        amount = float(value)
    except (TypeError, ValueError):
        raise ValueError("目标金额必须是数字，收到 %r" % value)
    if amount < 0:
        raise ValueError("目标金额不能为负数，收到 %r" % value)
    return round(amount, 2)


def month_range(month):
    """返回目标月的 (首日, 末日)。"""
    first = _parse_month(month)
    nxt = (first.replace(day=28) + datetime.timedelta(days=4)).replace(day=1)
    return first, nxt - datetime.timedelta(days=1)


def _date_of(text):
    try:
        return datetime.datetime.strptime(str(text or "").strip()[:10], "%Y-%m-%d").date()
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
    raise ValueError("无法解析时间 %r（建议 YYYY-MM-DD）" % text)


# ── 看板计算 ─────────────────────────────────────────────────────────────────

def build_board(store, quota, now=None, month=None, target_override=None):
    """聚合目标达成看板（只读、纯函数）。"""
    now = now or datetime.datetime.now()
    today = now.date()
    month = str(month or today.strftime("%Y-%m")).strip()
    first, last = month_range(month)
    targets = (quota or {}).get("targets") or {}
    target = (float(target_override) if target_override is not None
              else float(targets.get(month) or 0))
    customers = [c for c in store.get("customers", []) if isinstance(c, dict)]

    deals, approximate = [], 0
    for c in customers:
        if c.get("status") != "won":
            continue
        day = _date_of(customer_tracker._deal_date(c, "won_date"))
        source = "won_date"
        if day is None:  # 兼容 v5.2 及以前只改 status 的旧数据
            day = _date_of(c.get("updated_at"))
            source = "updated_at"
            if day is not None:
                approximate += 1
        if day is None or not (first <= day <= last):
            continue
        deals.append({"name": c.get("name", ""), "grade": c.get("grade", ""),
                      "amount": customer_tracker._won_amount_of(c),
                      "date": day.isoformat(), "date_source": source})
    deals.sort(key=lambda x: (-x["amount"], x["date"]))
    achieved = round(sum(d["amount"] for d in deals), 2)

    pipeline, unscheduled = [], 0
    for c in customers:
        if c.get("status", "active") != "active":
            continue
        if not str(c.get("expected_close") or "").strip():
            unscheduled += 1
            continue
        if customer_tracker._forecast_month(c) != month:
            continue
        amount = customer_tracker._amount_of(c)
        probability = customer_tracker.win_probability(c)
        pipeline.append({"name": c.get("name", ""), "grade": c.get("grade", ""),
                         "stage": c.get("stage", ""), "deal_amount": amount,
                         "probability": probability,
                         "weighted": round(amount * probability / 100.0, 2),
                         "expected_close": c.get("expected_close", "")})
    pipeline.sort(key=lambda x: (-x["weighted"], -x["deal_amount"], x["name"]))
    weighted = round(sum(p["weighted"] for p in pipeline), 2)
    pipeline_amount = round(sum(p["deal_amount"] for p in pipeline), 2)

    lost = []
    for c in customers:
        if c.get("status") != "lost":
            continue
        day = (_date_of(customer_tracker._deal_date(c, "lost_date"))
               or _date_of(c.get("updated_at")))
        if day is None or not (first <= day <= last):
            continue
        lost.append({"name": c.get("name", ""), "reason": c.get("lost_reason", ""),
                     "amount": customer_tracker._amount_of(c),
                     "date": day.isoformat()})
    lost.sort(key=lambda x: (-x["amount"], x["name"]))

    gap = round(max(0.0, target - achieved), 2)
    if today < first:
        days_left = (last - first).days + 1
    elif today > last:
        days_left = 0
    else:
        days_left = (last - today).days + 1
    daily_needed = round(gap / days_left, 2) if days_left > 0 and gap > 0 else 0.0
    attainment = round(achieved / target, 4) if target > 0 else 0.0
    projected = round(achieved + weighted, 2)
    projected_rate = round(projected / target, 4) if target > 0 else 0.0
    win_count = len(deals)
    closed = win_count + len(lost)
    avg_price = round(achieved / win_count, 2) if win_count else 0.0

    if target <= 0:
        status = "no_target"
    elif attainment >= 1:
        status = "achieved"
    elif projected_rate >= 1:
        status = "on_track"
    elif projected_rate >= 0.7:
        status = "at_risk"
    else:
        status = "behind"

    return {
        "generated_at": now.strftime("%Y-%m-%dT%H:%M:%S"),
        "currency": "CNY",
        "month": month,
        "period": {"start": first.isoformat(), "end": last.isoformat(),
                   "days_left": days_left, "is_current": first <= today <= last},
        "target": round(target, 2),
        "achieved": achieved,
        "attainment": attainment,
        "gap": gap,
        "daily_needed": daily_needed,
        "pipeline_amount": pipeline_amount,
        "weighted": weighted,
        "projected": projected,
        "projected_rate": projected_rate,
        "status": status,
        "status_label": STATUS_LABEL.get(status, status),
        "win_count": win_count,
        "avg_deal_size": avg_price,
        "win_rate": round(win_count / closed, 4) if closed else 0.0,
        "lost_count": len(lost),
        "lost_amount": round(sum(x["amount"] for x in lost), 2),
        "approximate_deals": approximate,
        "deals": deals,
        "pipeline": pipeline[:10],
        "lost": lost,
        "unscheduled_active": unscheduled,
        "suggestions": _suggestions(status, target, gap, days_left, projected_rate,
                                    pipeline, unscheduled, approximate, win_count,
                                    lost, month),
        "method": "已成交按 won_date 归属（缺失退回 updated_at 并标注近似）；"
                  "加权=金额×概率（阶段优先、分级兜底），与 forecast 同口径",
    }


def _suggestions(status, target, gap, days_left, projected_rate, pipeline,
                 unscheduled, approximate, win_count, lost, month):
    out = []
    if status == "no_target":
        out.append("还没设 %s 目标：先 quota_board.py set --month %s --target <金额>，"
                   "否则看板无法判断达成情况" % (month, month))
        return out
    if status == "behind":
        out.append("预计达成仅 %.0f%%：本月加权机会全成交也难达标，现在要补在谈新机会，"
                   "而不是只催现有客户" % (projected_rate * 100))
    elif status == "at_risk":
        out.append("预计达成 %.0f%%，处于临界：优先推加权金额最高的 2-3 个机会，"
                   "把「比较」推到「决策」" % (projected_rate * 100))
    if gap > 0 and days_left > 0:
        out.append("剩 %d 天，缺口 %s，日均需进账 %s"
                   % (days_left, MONEY(gap), MONEY(max(0.0, gap) / days_left)))
    elif gap == 0 and target > 0:
        out.append("目标已达成：把精力转向续费 / 转介绍与下月管道储备")
    if unscheduled:
        out.append("%d 位在跟客户没填预计成交日，没进本月看板：补齐 expected_close"
                   % unscheduled)
    if approximate:
        out.append("%d 笔成交缺 won_date（按 updated_at 近似归属）：用 close --date 补登，"
                   "否则周报与月度业绩会漂移" % approximate)
    if lost:
        out.append("本月流失 %d 单，最大一单 %s：用 AI 洞察的 lost-review 模板做丢单复盘"
                   % (len(lost), MONEY(max(x["amount"] for x in lost))))
    if not pipeline and not win_count:
        out.append("本月既无成交也无预计成交机会：先用 forecast 看管道，"
                   "再清退长期无进展的客户")
    return out[:5]


def format_board(payload):
    p = payload["period"]
    lines = ["════════ 业绩看板 %s ════════" % payload["month"],
             "目标 %s｜已成交 %s（%.1f%%）｜缺口 %s" % (
                 MONEY(payload["target"]), MONEY(payload["achieved"]),
                 payload["attainment"] * 100, MONEY(payload["gap"])),
             "本月加权机会 %s → 预计可达 %s（%.1f%%）｜状态：%s" % (
                 MONEY(payload["weighted"]), MONEY(payload["projected"]),
                 payload["projected_rate"] * 100, payload["status_label"]),
             "成交 %d 单｜均价 %s｜成交率 %.1f%%｜流失 %d 单 %s｜剩余 %d 天" % (
                 payload["win_count"], MONEY(payload["avg_deal_size"]),
                 payload["win_rate"] * 100, payload["lost_count"],
                 MONEY(payload["lost_amount"]), p["days_left"])]
    if payload["deals"]:
        lines.append("")
        lines.append("成交明细：")
        for d in payload["deals"]:
            mark = "" if d["date_source"] == "won_date" else "（按更新时间近似）"
            lines.append("  - %s  %s  %s%s" % (
                d["date"], d["name"], MONEY(d["amount"]), mark))
    if payload["pipeline"]:
        lines.append("")
        lines.append("本月待落地机会 Top %d（加权口径）：" % len(payload["pipeline"]))
        for o in payload["pipeline"]:
            lines.append("  - %s（%s/%s）%s × %d%% = %s  预计 %s" % (
                o["name"], o["grade"] or "未分级", o["stage"] or "未判定",
                MONEY(o["deal_amount"]), o["probability"], MONEY(o["weighted"]),
                o["expected_close"] or "未填"))
    if payload["suggestions"]:
        lines.append("")
        lines.append("建议动作：")
        for idx, text in enumerate(payload["suggestions"], 1):
            lines.append("  %d. %s" % (idx, text))
    lines.append("")
    lines.append("口径：%s。目标与预测是管理参考，不是对客户的承诺。" % payload["method"])
    return "\n".join(lines)


def main(argv=None):
    # 共享参数一律 default=SUPPRESS：避免子命令默认值覆盖主 parser 已解析的值
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--crm", default=argparse.SUPPRESS,
                        help="客户库路径（默认 crm/customers.json）")
    common.add_argument("--quota", default=argparse.SUPPRESS,
                        help="目标配置路径（默认 crm/quota.json）")
    common.add_argument("--month", default=argparse.SUPPRESS,
                        help="目标月份 YYYY-MM（默认本月）")
    common.add_argument("--now", default=argparse.SUPPRESS,
                        help="模拟当前时间 YYYY-MM-DD [HH:MM]（测试用）")
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS,
                        help="机读 JSON 输出")

    parser = argparse.ArgumentParser(
        parents=[common],
        description="业绩目标与达成看板：目标/已成交/缺口/预计达成/日均需求（v5.3）")
    sub = parser.add_subparsers(dest="command")
    p_show = sub.add_parser("show", parents=[common], help="查看看板（默认子命令）")
    p_show.add_argument("--target", help="临时目标金额（不写入配置，仅试算）")
    p_set = sub.add_parser("set", parents=[common], help="写入某月业绩目标")
    p_set.add_argument("--target", required=True, help="目标金额（元，非负）")
    args = parser.parse_args(argv)

    crm_path = getattr(args, "crm", customer_tracker.DEFAULT_CRM)
    quota_path = getattr(args, "quota", DEFAULT_QUOTA)
    now_arg = getattr(args, "now", None)
    try:
        now = _now(now_arg)
    except ValueError as e:
        print("错误: %s" % e, file=sys.stderr)
        return 2
    month = str(getattr(args, "month", None) or now.date().strftime("%Y-%m")).strip()
    try:
        _parse_month(month)
    except ValueError:
        print("错误: --month 应为 YYYY-MM，收到 %r" % month, file=sys.stderr)
        return 2

    if args.command == "set":
        try:
            set_target(quota_path, month, args.target)
        except ValueError as e:
            print("错误: %s" % e, file=sys.stderr)
            return 2
        print("已设置 %s 目标 %s → %s"
              % (month, MONEY(float(args.target)), os.path.abspath(quota_path)))
        return 0

    try:
        store, err = customer_tracker._load_or_migrate(crm_path)
        if err:
            print("错误: %s" % err, file=sys.stderr)
            return 2
        quota = load_quota(quota_path)
        raw_target = getattr(args, "target", None)
        override = None if raw_target in (None, "") else _normalize_target(raw_target)
    except ValueError as e:
        print("错误: %s" % e, file=sys.stderr)
        return 2

    payload = build_board(store, quota, now, month, override)
    if getattr(args, "json", False):
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(format_board(payload))
    return 0


if __name__ == "__main__":
    sys.exit(main())
