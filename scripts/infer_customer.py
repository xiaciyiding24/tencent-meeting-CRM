# -*- coding: utf-8 -*-
"""会中实时人性推测脚本（infer_customer.py）

严格按 references/human-nature-model.md 实现：
从客户发言推断 DISC 人格 → 购买阶段 → 异议 → 应答提示卡；
检测销售方发言的合规红线词。
用法：
  python infer_customer.py transcript.txt [--window 30] [--json] [--lexicon my.json]
  python infer_customer.py < live.txt        # 支持 stdin
  python infer_customer.py --demo
"""
import argparse
import json
import os
import re
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

# ── 第一层：DISC 人格词库（词表以 human-nature-model.md 第 1 节为准） ──
DISC = {
    "D": {
        "name": "支配型",
        "keywords": ["直接", "结果", "效果", "多少钱", "别说废话", "重点", "效率",
                     "多久见效", "行不行", "拍板", "定", "干货", "简单点", "我就问"],
        "strategy": "先结论后解释，给 2-3 个选项让他拍板，别绕弯子",
        "taboo": "长篇铺垫、过度寒暄、含糊其辞",
    },
    "I": {
        "name": "影响型",
        "keywords": ["有意思", "感觉", "朋友都说", "挺喜欢", "聊聊", "好玩", "氛围",
                     "体验", "靠谱吗", "你们服务怎么样", "认不认识"],
        "strategy": "多赞美多互动，讲故事和案例，营造兴奋感，趁热打铁约下一步",
        "taboo": "冷冰冰的数据轰炸、打断他的故事",
    },
    "S": {
        "name": "稳健型",
        "keywords": ["稳定吗", "安全吗", "风险", "保障", "家里人", "商量一下", "慢慢来",
                     "不着急", "售后", "出问题怎么办", "靠谱", "长期"],
        "strategy": "降风险给保障，强调售后/退改/服务承诺（真实政策），给充分时间，别施压",
        "taboo": "制造紧迫感逼单、否定他的顾虑",
    },
    "C": {
        "name": "谨慎型",
        "keywords": ["数据", "对比", "区别", "条款", "细节", "依据", "怎么算的",
                     "有没有报告", "参数", "证明", "合同里写了吗", "为什么"],
        "strategy": "给数据给对比给条款，准备充分，承认不确定并承诺查证",
        "taboo": "夸大宣传、含糊其辞、情绪化推销",
    },
}

# ── 第二层：购买阶段信号词（第 2 节表格） ──
STAGES = {
    "认知": {"signals": ["这是什么", "做什么的", "没听过", "介绍一下", "干嘛的"],
             "action": "一句话价值定位 + 一个痛点场景"},
    "兴趣": {"signals": ["多少钱", "怎么收费", "有什么功能", "适合我吗", "怎么做"],
             "action": "挖需求 → 讲匹配点，不急着报价"},
    "比较": {"signals": ["和 XX 比", "别家", "有什么区别", "哪家更好", "我看人家"],
             "action": "客观对比表，突出差异优势，不贬竞品"},
    "决策": {"signals": ["能优惠吗", "什么时候生效", "怎么付款", "合同", "发票", "能不能退"],
             "action": "直接推进成交：备选成交法/行动确认"},
    "行动": {"signals": ["怎么开通", "下一步", "账号", "资料发我", "约时间"],
             "action": "立即给路径，当场锁定下一步时间"},
}
STAGE_ORDER = ["认知", "兴趣", "比较", "决策", "行动"]
STAGE_LABEL = {"认知": "认知期", "兴趣": "兴趣期", "比较": "比较期", "决策": "决策期", "行动": "行动期"}

# 流失风险信号（优先级最高，命中即提示）
CHURN_SIGNALS = ["我再想想", "太贵了", "不需要", "没预算", "以后再说", "先这样吧", "没必要", "不考虑"]

# ── 第三层：异议分类与应答话术（第 3 节表格，每类 2 条建议） ──
OBJECTIONS = {
    "价格异议": {
        "signals": ["太贵", "便宜点", "优惠", "预算不够", "打折", "值吗"],
        "suggestions": [
            "「理解，价格确实要掂量。我们拆到每天/每人看是 XX 元，换来的是 XX（量化价值）」",
            "「您主要和什么比觉得贵？我帮您算笔对比账」",
        ],
    },
    "信任异议": {
        "signals": ["靠谱吗", "骗人的吧", "没听过你们", "真的假的", "有保障吗"],
        "suggestions": [
            "「谨慎是对的。这是我们的资质/XX 客户案例，他们用了 XX 的效果」",
            "「您可以先小额/试用验证，觉得好再扩大」",
        ],
    },
    "需求异议": {
        "signals": ["不需要", "用不上", "现在没这个需求", "已经有别的了"],
        "suggestions": [
            "「明白。方便说说现在这块是怎么解决的吗？（挖痛点）」",
            "「很多客户一开始也这么说，后来发现 XX 场景正好用上（案例）」",
        ],
    },
    "时间异议": {
        "signals": ["没时间", "以后再说", "过段时间", "最近太忙"],
        "suggestions": [
            "「理解您忙。正因为忙，XX 能帮您省 XX 时间」",
            "「我们先约个 15 分钟把最关键的定下来，您看周四还是下周一？」",
        ],
    },
    "权力异议": {
        "signals": ["商量一下", "问下领导", "问下爱人", "问下合伙人", "我做不了主"],
        "suggestions": [
            "「应该的。需要我准备一份给您领导/家人看的简明材料吗？」",
            "「下次方便请 XX 一起上线吗？我一次讲清，省得您转述」",
        ],
    },
    "竞争异议": {
        "signals": ["在用别家", "更便宜", "朋友推荐别的"],
        "suggestions": [
            "「XX 确实不错。我们的差异在 XX，这也是为什么 XX 客户选我们」",
            "「您最看重哪一点？我就着这一点给您对比」",
        ],
    },
}

# ── 合规红线词库（第 5 节，检测销售方发言） ──
REDLINE_WORDS = [
    "保本", "稳赚不赔", "稳赚", "保证收益", "保本保息", "刚性兑付", "无风险",
    "零风险", "100%", "绝对赚钱", "最后一天", "内部消息", "guaranteed",
    "必涨", "包过", "包赚", "国家级", "最高级", "第一",
]
REDLINE_WARNING = "该话术可能违反广告法/金融监管要求，立即停止并更正"

# 说话人角色：前缀含「销售/顾问/客服」→ 销售方；「我」→ 销售方；其余 → 客户方
SALES_PREFIX_HINTS = ("销售", "顾问", "客服")

DEMO_DIALOGUE = """销售：李总您好，感谢准时上线，今天大概占用您 30 分钟。
客户：你好，你们这个产品具体是做什么的？
销售：我们是面向中小企业的客户管理系统，帮您把销售线索管起来。
客户：有什么功能？怎么收费的？
销售：按账号收费，我先了解一下您团队现在怎么跟进客户？
客户：我们现在用表格记，你们和别家有什么区别？
销售：区别主要在自动化和报表，我给您看一份对比材料。
客户：太贵了吧，能不能便宜点？
销售：理解，我帮您拆到每个账号每天算一笔账。
客户：这个产品保本吗？你们销售上次说稳赚不赔。
销售：对，买我们产品保本，您放心就行。
客户：这个我做不了主，得回去跟领导商量一下。
客户：如果定的话，怎么付款？什么时候能开通？"""

_PREFIX_RE = re.compile(r"^([^：:]{1,15})[：:]\s*(.*)$")


def split_role(line):
    """按说话人前缀拆分角色，返回 (role, content)。无法识别默认客户方。"""
    m = _PREFIX_RE.match(line.strip())
    if not m:
        return "customer", line.strip()
    prefix, content = m.group(1).strip(), m.group(2).strip()
    if any(h in prefix for h in SALES_PREFIX_HINTS) or prefix == "我":
        return "sales", content
    return "customer", content


def count_disc(text, counts):
    """对一句客户发言做 DISC 关键词命中计数（每个词每句最多计 1 次）。"""
    for letter, info in DISC.items():
        for kw in info["keywords"]:
            if kw in text:
                counts[letter] += 1


def find_hits(text, words):
    return [w for w in words if w in text]


def analyze(lines, window):
    """核心分析：DISC 用全文累积；阶段/异议/信号用最近 window 行；红线检测全部销售发言。"""
    entries = []
    for raw in lines:
        line = raw.strip()
        if line:
            role, content = split_role(line)
            if content:
                entries.append((role, content))

    disc_counts = {k: 0 for k in DISC}
    redline_hits = []
    for role, content in entries:
        if role == "customer":
            count_disc(content, disc_counts)
        else:
            for word in find_hits(content, REDLINE_WORDS):
                redline_hits.append({"word": word, "sentence": content})

    recent = [e for e in entries][-window:] if window > 0 else entries
    customer_recent = [c for r, c in recent if r == "customer"]

    # 购买阶段：最近一条命中信号的客户发言决定当前阶段
    current_stage, stage_signals = None, []
    for content in customer_recent:
        for stage in STAGE_ORDER:
            hits = find_hits(content, STAGES[stage]["signals"])
            if hits:
                current_stage = stage
                stage_signals.extend(h for h in hits if h not in stage_signals)

    # 异议检测（保留首次出现顺序）
    objections = []
    for content in customer_recent:
        for name, info in OBJECTIONS.items():
            if find_hits(content, info["signals"]):
                existing = next((o for o in objections if o["type"] == name), None)
                if existing is None:
                    objections.append({
                        "type": name,
                        "example": content,
                        "suggestions": list(info["suggestions"]),
                    })

    # 购买信号（决策+行动阶段信号词）与流失信号
    buying_words = STAGES["决策"]["signals"] + STAGES["行动"]["signals"]
    buying_signals, churn_signals = [], []
    for content in customer_recent:
        for w in find_hits(content, buying_words):
            if w not in buying_signals:
                buying_signals.append(w)
        for w in find_hits(content, CHURN_SIGNALS):
            if w not in churn_signals:
                churn_signals.append(w)

    # DISC 主型/次型；前两名差距 <20% 判混合型
    total_hits = sum(disc_counts.values())
    ranked = sorted(disc_counts.items(), key=lambda kv: kv[1], reverse=True)
    disc_info = {"counts": disc_counts, "total_hits": total_hits,
                 "main": None, "secondary": None, "mixed": False, "percentages": {}}
    if total_hits > 0:
        disc_info["percentages"] = {k: round(v / total_hits * 100) for k, v in disc_counts.items()}
        (m_letter, m_hits), (s_letter, s_hits) = ranked[0], ranked[1]
        disc_info["main"], disc_info["secondary"] = m_letter, s_letter
        disc_info["mixed"] = s_hits > 0 and (m_hits - s_hits) / m_hits < 0.20

    # 下一步建议：按当前阶段取销售动作；有异议前置「先解决异议再推进」
    if current_stage:
        next_action = STAGES[current_stage]["action"]
    else:
        next_action = "继续用开放式提问明确客户所处阶段"
    if objections:
        next_action = "先解决异议再推进：" + next_action
    if churn_signals:
        next_action += "（注意：客户出现流失信号，优先挽留）"

    return {
        "disc": disc_info,
        "stage": {"current": current_stage, "matched_signals": stage_signals},
        "objections": objections,
        "buying_signals": buying_signals,
        "churn_signals": churn_signals,
        "redline_hits": redline_hits,
        "next_action": next_action,
        "line_count": len(entries),
    }


def format_card(res):
    lines = ["══════ 会中实时提示卡 ══════"]
    disc = res["disc"]
    if disc["main"] is None:
        lines.append("【客户画像】客户发言关键词不足，继续收集（可引导客户多表达）")
    else:
        m, s = disc["main"], disc["secondary"]
        pct = disc["percentages"]
        profile = "主型: %s %s(%d%%) | 次型: %s(%d%%)" % (
            m, DISC[m]["name"], pct.get(m, 0), s, pct.get(s, 0))
        if disc["mixed"]:
            profile += " → 混合型 %s+%s" % (m, s)
        strategy = DISC[m]["strategy"]
        if disc["mixed"]:
            strategy += "；辅以 %s 型思路：%s" % (s, DISC[s]["strategy"])
        lines.append("【客户画像】%s" % profile)
        lines.append("  → 策略: %s" % strategy)
        lines.append("  → 禁忌: %s" % DISC[m]["taboo"])

    stage = res["stage"]["current"]
    if stage:
        tag = " —— 推进成交窗口！" if stage in ("决策", "行动") else ""
        lines.append("【购买阶段】%s%s" % (STAGE_LABEL[stage], tag))
    else:
        lines.append("【购买阶段】未检测到明确阶段信号")

    if res["objections"]:
        lines.append("【检测到异议】")
        for i, obj in enumerate(res["objections"], 1):
            example = obj["example"]
            if len(example) > 30:
                example = example[:30] + "…"
            lines.append("  %d. %s:「%s」" % (i, obj["type"], example))
            sugs = obj.get("suggestions") or []
            if isinstance(sugs, str):
                sugs = [sugs]
            for j, sug in enumerate(sugs, 1):
                lines.append("     → 建议%s %s" % ("①②③④⑤"[j - 1] if j <= 5 else j, sug))

    if res["buying_signals"]:
        lines.append("【购买信号】%s" % "、".join(res["buying_signals"]))
    if res["churn_signals"]:
        lines.append("【风险信号】%s —— 流失风险，优先挽留" % "、".join(res["churn_signals"]))
    if res["redline_hits"]:
        words = {}
        for hit in res["redline_hits"]:
            words[hit["word"]] = words.get(hit["word"], 0) + 1
        summary = "、".join("「%s」(%d 次)" % (w, c) for w, c in words.items())
        lines.append("【合规告警】销售发言命中红线: %s —— 立即更正" % summary)
        lines.append("  %s" % REDLINE_WARNING)
        for hit in res["redline_hits"]:
            lines.append("  - 命中句: %s" % hit["sentence"])
    lines.append("【下一步建议】%s" % res["next_action"])
    return "\n".join(lines)


def load_lexicon(path):
    """加载用户词库并浅合并：dict 类目按子键 update（覆盖该类目该子键），redline 列表追加去重。"""
    global DISC, STAGES, OBJECTIONS, REDLINE_WORDS
    with open(path, "r", encoding="utf-8") as f:
        user = json.load(f)
    if not isinstance(user, dict):
        raise ValueError("词库文件必须是 JSON 对象")
    merged = []
    if isinstance(user.get("disc"), dict):
        for letter, words in user["disc"].items():
            if letter in DISC and isinstance(words, list):
                DISC[letter]["keywords"] = list(words)
                merged.append("disc.%s" % letter)
    if isinstance(user.get("stage"), dict):
        for stage, value in user["stage"].items():
            if stage in STAGES and isinstance(value, list):
                STAGES[stage]["signals"] = list(value)
                merged.append("stage.%s" % stage)
    if isinstance(user.get("objection"), dict):
        for name, value in user["objection"].items():
            if name in OBJECTIONS and isinstance(value, dict):
                OBJECTIONS[name].update(value)
                merged.append("objection.%s" % name)
    if isinstance(user.get("redline"), list):
        for w in user["redline"]:
            if w not in REDLINE_WORDS:
                REDLINE_WORDS.append(w)
        merged.append("redline(+%d)" % len(user["redline"]))
    return merged


def _save_to_crm(args, res):
    """把画像/阶段/异议/红线结果沉淀到客户档案（延迟 import，线下拜访同样适用）。"""
    try:
        import customer_tracker
    except ImportError:
        print("错误: 找不到 customer_tracker 模块（应与本脚本同目录）", file=sys.stderr)
        return 2
    disc = res["disc"]
    parts = []
    patch = {}
    if disc["main"]:
        patch["disc"] = {"main": disc["main"],
                          "secondary": disc["secondary"] or "",
                          "mixed": disc["mixed"]}
        parts.append("DISC %s(%d%%)" % (disc["main"], disc["percentages"].get(disc["main"], 0)))
    if res["stage"]["current"]:
        patch["stage"] = res["stage"]["current"]
        parts.append("阶段 %s" % res["stage"]["current"])
    if res["objections"]:
        parts.append("异议: %s" % "、".join(o["type"] for o in res["objections"]))
    if res["churn_signals"]:
        parts.append("流失信号: %s" % "、".join(res["churn_signals"][:3]))
    if res["redline_hits"]:
        parts.append("红线告警 %d 处" % len(res["redline_hits"]))
    _, err = customer_tracker.upsert_event(
        args.crm, args.save_customer,
        {"type": "analysis",
         "summary": "画像分析: " + ("；".join(parts) if parts else "信号不足，继续收集")},
        patch=patch)
    if err:
        print("写入客户档案失败: %s" % err, file=sys.stderr)
        return 2
    print("已沉淀到客户档案: %s" % args.save_customer, file=sys.stderr)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="会中实时人性推测：DISC 人格 + 购买阶段 + 异议识别 + 合规红线检测"
    )
    parser.add_argument("transcript", nargs="?", help="转写文本文件；缺省或 - 表示从 stdin 读取")
    parser.add_argument("--window", type=int, default=30,
                        help="只用最近 N 行做阶段与异议判定（默认 30，DISC 用全文累积）")
    parser.add_argument("--json", action="store_true", help="机读 JSON 输出")
    parser.add_argument("--lexicon", help="自定义词库 JSON，浅合并追加/覆盖内置词库")
    parser.add_argument("--save-customer", dest="save_customer",
                        help="沉淀分析结果到客户档案（crm/customers.json，自动建档）")
    parser.add_argument("--crm", default=os.path.join("crm", "customers.json"),
                        help="客户库路径（默认 crm/customers.json）")
    parser.add_argument("--demo", action="store_true", help="内置模拟对话演示，无需输入文件")
    args = parser.parse_args(argv)

    if args.lexicon:
        try:
            merged = load_lexicon(args.lexicon)
            print("词库已合并: %s" % ("、".join(merged) if merged else "无有效键"), file=sys.stderr)
        except (OSError, ValueError, json.JSONDecodeError) as e:
            print("词库文件错误: %s" % e, file=sys.stderr)
            return 2

    if args.demo:
        text = DEMO_DIALOGUE
    elif args.transcript and args.transcript != "-":
        try:
            with open(args.transcript, "r", encoding="utf-8") as f:
                text = f.read()
        except OSError as e:
            print("读取转写文件失败: %s" % e, file=sys.stderr)
            return 2
    else:
        text = sys.stdin.read()

    res = analyze(text.splitlines(), args.window)
    if args.json:
        out = dict(res)
        out["disc"] = dict(res["disc"])
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        print(format_card(res))
    if args.save_customer:
        if args.demo:
            print("提示: 演示模式不写入客户档案", file=sys.stderr)
            return 0
        rc = _save_to_crm(args, res)
        if rc:
            return rc
    return 0


if __name__ == "__main__":
    sys.exit(main())
