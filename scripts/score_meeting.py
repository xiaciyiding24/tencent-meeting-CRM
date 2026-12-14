# -*- coding: utf-8 -*-
"""销售会议考核打分脚本（score_meeting.py）

严格按 references/assessment-rubric.md 实现：
  总分 = 会前×20% + 会中×40% + 会后×30% + 结果×10% − 红线扣分
用法：
  python score_meeting.py --metrics m.json [--weights w.json] [--json]
  python score_meeting.py --team metrics_dir/
  python score_meeting.py --demo
"""
import argparse
import datetime
import glob
import json
import os
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

DEFAULT_WEIGHTS = {"pre": 0.20, "during": 0.40, "post": 0.30, "result": 0.10}
DIM_LABELS = {"pre": "会前准备", "during": "会中表现", "post": "会后跟进", "result": "结果产出"}
DIM_SHORT = {"pre": "会前", "during": "会中", "post": "会后", "result": "结果"}

SUGGESTIONS = {
    "pre": "会前至少提前 24h 发正式会议通知（时间+议题+腾讯会议入口+所需准备）；会前 1 天与客户再确认参会；资料清单：方案/报价/案例/演示环境。",
    "during": "多用开放式提问挖需求（目标 ≥5 个）；控制单向宣讲，让客户发言占比保持在 30%–50%；异议用 LSCPA 公式当场回应；开启摄像头保持职业形象；会中参考人性推测提示卡匹配客户类型。",
    "post": "会后 2 小时内发感谢+纪要；按客户分级执行跟进节奏；当天把客户画像与会议结论录入 CRM。",
    "result": "复盘未推进原因：需求匹配度/决策人是否到场/异议是否残留；下次会议带明确成交目标与备选方案。",
}

# 4.4 结果产出：归一化匹配，按顺序先命中先得
OUTCOME_RULES = [
    (("下单", "成交", "签约"), 100),
    (("强意向",), 80),
    (("复聊", "试用", "演示"), 60),
    (("保持", "加微", "入群"), 40),
    (("无意向",), 20),
    (("流失", "拒绝", "失联"), 0),
]

DEMO_METRICS = {
    "salesperson": "张三",
    "meeting_date": "2026-07-20",
    "product": "智能客户管理系统",
    "pre": {"notice_lead_hours": 12, "materials_ready": True, "customer_warmup": True},
    "during": {
        "on_time": True, "planned_minutes": 45, "actual_minutes": 60,
        "open_questions": 4, "objections_raised": 3, "objections_resolved": 2,
        "customer_talk_ratio": 0.55, "camera_ok": True, "hint_card_used": True,
    },
    "post": {"minutes_sent_hours": 5, "followups_planned": 4, "followups_done": 3, "crm_complete": True},
    "result": {"outcome": "预约复聊", "order_amount": 0},
    "redline_violations": 0,
}


def _num(value, default=0.0):
    """缺省字段处理：数值默认 0；非数值回退 default。"""
    if isinstance(value, bool):
        return default
    if isinstance(value, (int, float)):
        return float(value)
    return default


def _half_up(x):
    """四舍五入（rubric 要求，不用银行家舍入）。

    对负数采用"远离零"方向：-0.5 → -1，-1.5 → -2。
    原实现 `int(x + 0.5)` 在负数上退化为"截向零"（-0.5 → 0），不符合
    中文语境"四舍五入"的约定。
    """
    if x >= 0:
        return int(x + 0.5)
    return -int(-x + 0.5)


def score_pre(pre):
    pre = pre if isinstance(pre, dict) else {}
    lead = _num(pre.get("notice_lead_hours", -1), -1)
    if lead >= 24:
        notice = 40
    elif lead >= 12:
        notice = 30
    elif lead >= 2:
        notice = 20
    elif lead >= 0:
        notice = 10
    else:  # -1 未通知
        notice = 0
    materials = 35 if bool(pre.get("materials_ready", False)) else 0
    warmup = 25 if bool(pre.get("customer_warmup", False)) else 0
    return notice + materials + warmup


def score_during(d):
    d = d if isinstance(d, dict) else {}
    on_time = 10 if bool(d.get("on_time", False)) else 0
    planned = _num(d.get("planned_minutes", 0))
    actual = _num(d.get("actual_minutes", 0))
    if planned <= 0:
        duration = 5
    else:
        ratio = actual / planned
        if 0.8 <= ratio <= 1.2:
            duration = 10
        elif 0.5 <= ratio < 0.8 or 1.2 < ratio <= 1.5:
            duration = 5
        else:
            duration = 0
    oq = _num(d.get("open_questions", 0))
    if oq >= 5:
        questions = 20
    elif oq >= 3:
        questions = 15
    elif oq >= 1:
        questions = 8
    else:
        questions = 0
    raised = _num(d.get("objections_raised", 0))
    resolved = _num(d.get("objections_resolved", 0))
    if raised == 0:
        objections = 12
    else:
        objections = min(_half_up(resolved / raised * 20), 20)
    talk = _num(d.get("customer_talk_ratio", 0))
    if 0.30 <= talk <= 0.50:
        interaction = 20
    elif 0.20 <= talk < 0.30 or 0.50 < talk <= 0.65:
        interaction = 12
    else:
        interaction = 4
    camera = 10 if bool(d.get("camera_ok", False)) else 0
    hint = 10 if bool(d.get("hint_card_used", False)) else 0
    return on_time + duration + questions + objections + interaction + camera + hint


def score_post(p):
    p = p if isinstance(p, dict) else {}
    hours = _num(p.get("minutes_sent_hours", -1), -1)
    if hours < 0:
        minutes = 5
    elif hours <= 2:
        minutes = 35
    elif hours <= 24:
        minutes = 25
    elif hours <= 48:
        minutes = 15
    else:
        minutes = 5
    planned = _num(p.get("followups_planned", 0))
    done = _num(p.get("followups_done", 0))
    if planned == 0:
        followups = 20
    else:
        followups = min(_half_up(done / planned * 40), 40)
    crm = 25 if bool(p.get("crm_complete", False)) else 0
    return minutes + followups + crm


def score_result(r):
    """返回 (分数, 备注或 None)。"""
    r = r if isinstance(r, dict) else {}
    outcome = str(r.get("outcome", "") or "")
    normalized = "".join(outcome.split()).lower()
    for keywords, score in OUTCOME_RULES:
        if any(k in normalized for k in keywords):
            return score, None
    return 40, "结果未识别，按保持联系计"


def grade_of(total):
    if total >= 90:
        return "S"
    if total >= 80:
        return "A"
    if total >= 70:
        return "B"
    if total >= 60:
        return "C"
    return "D"


def load_weights(path):
    """加载自定义权重并归一化；缺键用默认值补齐。"""
    weights = dict(DEFAULT_WEIGHTS)
    if not path:
        return weights
    with open(path, "r", encoding="utf-8") as f:
        user = json.load(f)
    if not isinstance(user, dict):
        raise ValueError("权重文件必须是 JSON 对象，键为 pre/during/post/result")
    for key in weights:
        if key in user:
            value = _num(user[key], -1)
            if value < 0:
                raise ValueError("权重不能为负：%s" % key)
            weights[key] = value
    total = sum(weights.values())
    if total <= 0:
        raise ValueError("权重之和必须大于 0")
    return {k: v / total for k, v in weights.items()}


def evaluate(metrics, weights):
    """按 rubric 公式计算总分与各维度子分，返回结果字典。"""
    if not isinstance(metrics, dict):
        raise ValueError("指标文件必须是 JSON 对象")
    subs = {
        "pre": score_pre(metrics.get("pre")),
        "during": score_during(metrics.get("during")),
        "post": score_post(metrics.get("post")),
    }
    result_score, result_note = score_result(metrics.get("result"))
    subs["result"] = result_score
    weighted = sum(subs[k] * weights[k] for k in subs)
    violations = int(_num(metrics.get("redline_violations", 0)))
    deduction = min(violations * 5, 20)
    total = max(0.0, min(100.0, weighted - deduction))
    suggestions = [k for k in ("pre", "during", "post", "result") if subs[k] < 70]
    # 输入异常检测
    warnings = _detect_anomalies(metrics)
    return {
        "salesperson": str(metrics.get("salesperson", "未命名")),
        "meeting_date": str(metrics.get("meeting_date", "未知")),
        "product": str(metrics.get("product", "未填写")),
        "total": round(total, 1),
        "grade": grade_of(total),
        "redline_violations": violations,
        "redline_deduction": deduction,
        "dimensions": {k: {"score": float(subs[k]), "weight": weights[k]} for k in subs},
        "outcome_note": result_note,
        "suggestions": suggestions,
        "compliance_training": violations >= 3,
        "order_amount": _num((metrics.get("result") or {}).get("order_amount", 0))
        if isinstance(metrics.get("result"), dict) else 0,
        "anomalies": warnings,
    }


def _detect_anomalies(metrics):
    """检测明显异常的输入值，返回警告列表。"""
    warnings = []
    pre = metrics.get("pre", {}) or {}
    dur = metrics.get("during", {}) or {}
    post = metrics.get("post", {}) or {}
    lead = _num(pre.get("notice_lead_hours", -1), -1)
    if lead > 720:  # >30 天
        warnings.append("notice_lead_hours=%d 超过 30 天，可能是数据错误" % int(lead))
    actual = _num(dur.get("actual_minutes", 0))
    if actual > 480:  # >8 小时
        warnings.append("actual_minutes=%d 超过 8 小时，请确认" % int(actual))
    planned = _num(dur.get("planned_minutes", 0))
    if planned > 240:  # >4 小时
        warnings.append("planned_minutes=%d 超过 4 小时，请确认" % int(planned))
    ratio = _num(dur.get("customer_talk_ratio", 0))
    if ratio > 1.0:
        warnings.append("customer_talk_ratio=%.2f 超过 1.0，应为 0-1 之间" % ratio)
    if ratio == 0.0 and actual > 0:
        warnings.append("customer_talk_ratio=0，但实际开会 %d 分钟，请检查" % int(actual))
    hours = _num(post.get("minutes_sent_hours", -1), -1)
    if hours > 720:
        warnings.append("minutes_sent_hours=%d 超过 30 天，可能是数据错误" % int(hours))
    return warnings


def progress_bar(score):
    """20 格进度条：按子分/100 填充 █，其余 ░。"""
    filled = max(0, min(20, _half_up(score / 100 * 20)))
    return "█" * filled + "░" * (20 - filled)


def format_report(res):
    lines = []
    lines.append("════════ 销售会议考核报告 ════════")
    lines.append("销售: %s | 日期: %s | 产品: %s" % (res["salesperson"], res["meeting_date"], res["product"]))
    lines.append("总分: %.1f / 100   等级: %s" % (res["total"], res["grade"]))
    lines.append("红线违规: %d 次（扣分 %d）" % (res["redline_violations"], res["redline_deduction"]))
    if res["order_amount"]:
        lines.append("成交金额: %.2f（仅展示不计分）" % res["order_amount"])
    lines.append("维度明细:")
    for key in ("pre", "during", "post", "result"):
        dim = res["dimensions"][key]
        lines.append(
            "  %s  %.1f/100 (权重%d%%)  %s"
            % (DIM_LABELS[key], dim["score"], _half_up(dim["weight"] * 100), progress_bar(dim["score"]))
        )
    if res["outcome_note"]:
        lines.append("备注: %s" % res["outcome_note"])
    if res["suggestions"]:
        lines.append("改进建议:")
        for key in res["suggestions"]:
            lines.append("  [%s] %s" % (DIM_SHORT[key], SUGGESTIONS[key]))
    if res["compliance_training"]:
        lines.append("提示: 红线违规 ≥3 次，建议安排合规培训")
    if res.get("anomalies"):
        lines.append("数据异常提示:")
        for w in res["anomalies"]:
            lines.append("  ⚠ %s" % w)
    return "\n".join(lines)


def format_team(results):
    if not results:
        return "（无可排名数据）"
    results = sorted(results, key=lambda r: r["total"], reverse=True)
    lines = ["════════ 团队考核排名 ════════"]
    lines.append("排名  姓名      总分    等级  会前  会中  会后  结果  红线")
    for i, res in enumerate(results, 1):
        d = res["dimensions"]
        lines.append(
            "%-4d  %-8s  %-6.1f  %-4s  %-4.0f  %-4.0f  %-4.0f  %-4.0f  %d"
            % (
                i, res["salesperson"], res["total"], res["grade"],
                d["pre"]["score"], d["during"]["score"], d["post"]["score"],
                d["result"]["score"], res["redline_violations"],
            )
        )
    n = len(results)
    avg = lambda f: sum(f(r) for r in results) / n
    lines.append(
        "团队均值: 总分 %.1f | 会前 %.0f | 会中 %.0f | 会后 %.0f | 结果 %.0f"
        % (
            avg(lambda r: r["total"]),
            avg(lambda r: r["dimensions"]["pre"]["score"]),
            avg(lambda r: r["dimensions"]["during"]["score"]),
            avg(lambda r: r["dimensions"]["post"]["score"]),
            avg(lambda r: r["dimensions"]["result"]["score"]),
        )
    )
    weak = [r for r in results if r["total"] < 60]
    if weak:
        lines.append("待辅导(<60): " + ", ".join("%s(%.1f)" % (r["salesperson"], r["total"]) for r in weak))
    else:
        lines.append("待辅导(<60): 无")
    return "\n".join(lines)


def _save_to_crm(crm_path, customer_name, res):
    """把考核评分结果沉淀到客户档案时间线（延迟 import；不覆盖客户分级 A-D）。"""
    try:
        import customer_tracker
    except ImportError:
        print("错误: 找不到 customer_tracker 模块（应与本脚本同目录）", file=sys.stderr)
        return 2
    date = res.get("meeting_date", "")
    try:
        datetime.datetime.strptime(str(date), "%Y-%m-%d")
    except (ValueError, TypeError):
        date = datetime.date.today().isoformat()
    _, err = customer_tracker.upsert_event(
        crm_path, customer_name,
        {"date": str(date), "type": "scoring",
         "summary": "考核评分: %.1f/%s（产品: %s）" % (
             res["total"], res["grade"], res["product"])})
    if err:
        print("写入客户档案失败: %s" % err, file=sys.stderr)
        return 2
    print("已沉淀到客户档案: %s" % customer_name, file=sys.stderr)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="销售会议考核打分（按 references/assessment-rubric.md 公式实现）"
    )
    parser.add_argument("--metrics", help="单人指标 JSON 文件路径")
    parser.add_argument("--team", help="团队模式：指标 JSON 所在目录，逐个评分并排名")
    parser.add_argument("--weights", help="自定义权重 JSON（键 pre/during/post/result，自动归一化）")
    parser.add_argument("--json", action="store_true", help="机读 JSON 输出（单人模式）")
    parser.add_argument("--save-customer", dest="save_customer",
                        help="把评分结果沉淀到客户档案时间线（crm/customers.json）")
    parser.add_argument("--crm", default=os.path.join("crm", "customers.json"),
                        help="客户库路径（默认 crm/customers.json）")
    parser.add_argument("--demo", action="store_true", help="内置样例自测，无需输入文件")
    args = parser.parse_args(argv)

    try:
        weights = load_weights(args.weights)
    except (OSError, ValueError, json.JSONDecodeError) as e:
        print("权重文件错误: %s" % e, file=sys.stderr)
        return 2

    if args.team:
        files = sorted(glob.glob(os.path.join(args.team, "*.json")))
        if not files:
            print("目录下没有找到 .json 指标文件: %s" % args.team, file=sys.stderr)
            return 2
        results = []
        for path in files:
            try:
                with open(path, "r", encoding="utf-8") as f:
                    results.append(evaluate(json.load(f), weights))
            except (OSError, ValueError, json.JSONDecodeError) as e:
                print("跳过无法评分的文件 %s: %s" % (path, e), file=sys.stderr)
        if not results:
            print("没有可评分的指标文件", file=sys.stderr)
            return 2
        print(format_team(results))
        return 0

    if args.demo:
        metrics = DEMO_METRICS
    elif args.metrics:
        try:
            with open(args.metrics, "r", encoding="utf-8") as f:
                metrics = json.load(f)
        except (OSError, json.JSONDecodeError) as e:
            print("指标文件错误: %s" % e, file=sys.stderr)
            return 2
    else:
        parser.print_help()
        return 0

    try:
        res = evaluate(metrics, weights)
    except ValueError as e:
        print("评分失败: %s" % e, file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(format_report(res))
    if args.save_customer:
        if args.demo:
            print("提示: 演示模式不写入客户档案", file=sys.stderr)
            return 0
        rc = _save_to_crm(args.crm, args.save_customer, res)
        if rc:
            return rc
    return 0


if __name__ == "__main__":
    sys.exit(main())
