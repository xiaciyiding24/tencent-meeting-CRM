#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ai_insight_engine.py — CRM 销售洞察引擎（v5.1）

把本技能"由 agent 完成的智能分析"沉淀为可复用的提示词模板，并可选调用
DeepSeek API 直接产出结果：

  hint-card           Phase B    对话转录/拜访速记 → 完整会中提示卡
  objection-response  Phase B    客户异议原话 → 合规应答话术（多条备选）
  minutes             Phase C    转录/速记 → 结构化会议纪要（线上/线下两版）
  profile-synthesis   CRM        客户档案+时间线 → 状态研判（分级/风险/下一步）
  week-review         Phase C/D  本周日历事件+跟进记录 → 销售周复盘
  lost-review         Phase C/D  丢单/停滞材料 → 根因归因与可挽回性评估
  expansion-plan      CRM        老客户档案+交付记录 → 增购与转介绍计划

两种工作模式：
  默认（不 --run）：输出渲染好的 system+user 提示词，交给当前对话的 agent 使用；
  --run          ：调用 DeepSeek API 生成结果。凭证全部来自环境变量，
                  无 DEEPSEEK_API_KEY 或调用失败时静默降级为"输出提示词"模式，
                  不中断流程（降级信息写 stderr，stdout 仍是干净输出）。

安全底线：模板内嵌合规红线（references/compliance.md），生成的话术建议不得
含保本承诺/虚假稀缺/贬低竞品等表述；无 key 时数据不出本机。

环境变量：
  DEEPSEEK_API_KEY   （必填才启用 --run；缺失自动降级）
  DEEPSEEK_BASE_URL  （可选，默认 https://api.deepseek.com）
  DEEPSEEK_MODEL     （可选，默认 deepseek-chat）

用法：
  python ai_insight_engine.py --list-templates
  python ai_insight_engine.py --template hint-card --input transcript.txt
  python ai_insight_engine.py --template objection-response --text "客户说：太贵了" --json
  python ai_insight_engine.py --template minutes --input live.txt --context "线下拜访李姐" --run --output minutes.md

依赖：仅标准库（urllib）。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

try:  # Windows 控制台兼容:避免中文输出 UnicodeEncodeError/乱码
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

DEFAULT_BASE_URL = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-chat"
MAX_INPUT_CHARS = 48000  # 超长输入截断保护（DeepSeek 64k 上下文留余量）

_COMMON_RULES = (
    "你是'CRM 销售支持与客户管理系统'技能包中的专业销售助理。要求：\n"
    "- 只依据用户提供的材料作答，不得编造材料中不存在的事实、人名、价格或承诺。\n"
    "- 材料中缺失但格式要求必填的字段，写'待确认'而不是猜测。\n"
    "- 输出使用简体中文、条理清晰，直接给出结果不要客套话。\n"
    "- 合规红线（任何建议话术都不得触碰）：收益/保本承诺、虚假稀缺（无依据的'最后名额'）、\n"
    "  伪造资质、贬低竞品、夸大功效；不确定是否合规的表述标注'需合规复核'。"
)

TEMPLATES = {
    "hint-card": {
        "title": "会中实时提示卡",
        "phase": "Phase B",
        "description": "把会议转录或拜访速记按人性推测四层模型整理为应答提示卡"
                       "（画像/阶段/异议/信号/下一步/合规告警）。",
        "input_hint": "transcript.txt（销售：/客户： 交替 或 [HH:MM:SS] 说话人: 内容）",
        "system": _COMMON_RULES
            + "\n\n任务：依据人性推测四层模型分析对话材料，输出提示卡（Markdown，固定小节）：\n"
            "## 客户画像（DISC 主型+依据词摘录；混合型注明；给出沟通策略与禁忌）\n"
            "## 购买阶段（认知/兴趣/比较/决策/行动 五选一 + 判定依据原话）\n"
            "## 异议与应答（每条异议：类型、客户原话摘录、2 条应答话术——"
            "先认同后转化、用客户自己的标准算账；话术必须合规）\n"
            "## 成交信号 / 流失信号（各列原话摘录，无则写'未检测到'）\n"
            "## 下一步动作（本场会议唯一目标 + 建议的推进话术）\n"
            "## 合规告警（仅当销售方发言出现红线倾向时列出原句并给替代说法；无则写'无'）",
        "user": "场景背景（行业/平台/产品）：{context}\n\n对话材料：\n{input}",
    },
    "objection-response": {
        "title": "异议应答生成",
        "phase": "Phase B",
        "description": "针对客户的一句异议原话，生成多条合规应答话术备选与追问建议。",
        "input_hint": "客户原话（可附前因对话）",
        "system": _COMMON_RULES
            + "\n\n任务：针对客户异议生成应答方案，输出 Markdown：\n"
            "## 异议定性（价格/效果/信任/拖延/竞品对比 等，一句话说明背后真实顾虑）\n"
            "## 应答话术（3 条备选，风格各异：数据型/共情型/反问澄清型；"
            "每条后面用括号注明使用的技巧，如'备选成交''顾虑显性化''社会认同'）\n"
            "## 追问建议（1-2 个开放式问题，挖出异议背后的决策标准）\n"
            "## 禁忌提醒（本次应答最容易踩的红线一句话提醒）\n"
            "话术中不得出现未提供的价格、案例、数据；需要具体数字处用'（按报价单填写）'占位。",
        "user": "产品/客户背景：{context}\n\n客户异议：\n{input}",
    },
    "minutes": {
        "title": "会议纪要提炼",
        "phase": "Phase C",
        "description": "把转录或速记提炼为纪要：结论/需求点/行动项/客户承诺，"
                       "线下拜访自动追加【现场观察】小节。",
        "input_hint": "转录文本或拜访速记",
        "system": _COMMON_RULES
            + "\n\n任务：提炼会议纪要，输出 Markdown：\n"
            "## 一、基本信息（日期/参会人/主题，缺失写'待确认'）\n"
            "## 二、客户需求和痛点（逐条，附客户原话摘录）\n"
            "## 三、我方承诺与交付（编号：事项 | 时限；材料没写时限的标'时限待确认'）\n"
            "## 四、客户承诺与信号（同意了什么、提到预算/时间表的原文）\n"
            "## 五、行动项（表格：事项 | 责任人 | 截止日 | 检验标准）\n"
            "若场景为线下拜访（context 注明'拜访'），追加：\n"
            "## 六、现场观察（环境/决策链线索/氛围，只写材料中可佐证的事实，"
            "推测必须标注'推测'）\n"
            "结尾给一行【建议分级】A/B/C/D 与一句话依据。",
        "user": "会议/拜访场景说明：{context}\n\n原始记录：\n{input}",
    },
    "profile-synthesis": {
        "title": "客户档案研判",
        "phase": "CRM",
        "description": "输入客户档案与沟通时间线（customer_tracker show --json 输出），"
                       "输出状态研判：分级复核、流失风险、跟进策略。",
        "input_hint": "customer_tracker.py show --name X --json 的输出",
        "system": _COMMON_RULES
            + "\n\n任务：基于客户档案 JSON 做经营研判，输出 Markdown：\n"
            "## 状态速览（一段话：现在处于什么阶段、离成交还差什么）\n"
            "## 分级复核（现有分级是否合理；给出建议分级与依据，"
            "依据只能来自时间线事实：互动频率/异议消解/客户承诺兑现情况）\n"
            "## 流失风险（列风险信号与对应原文日期；超期未跟进要点名天数）\n"
            "## 下一步策略（2-3 条具体动作，含建议渠道与时限；符合跟进 playbook 节奏）\n"
            "不要新增档案中不存在的历史事件。",
        "user": "研判目的（如：本周例会过客户）：{context}\n\n客户档案 JSON：\n{input}",
    },
    "week-review": {
        "title": "销售周复盘",
        "phase": "Phase C/D",
        "description": "把本周日历事件、超期清单、评分结果汇总为周复盘报告"
                       "（漏斗变化/亮点/问题/下周聚焦）。",
        "input_hint": "sales_calendar list --json 输出 + 超期检查 + 客户列表拼接",
        "system": _COMMON_RULES
            + "\n\n任务：写销售周复盘，输出 Markdown：\n"
            "## 本周漏斗变化（各阶段客户数量变化：认知/兴趣/比较/决策/行动，"
            "只统计材料中出现的；无数据写'缺记录'）\n"
            "## 已完成动作（按日期列日历中 done 的事件）\n"
            "## 超期与失约（点名超期客户与天数，按 A/B/C/D 排序）\n"
            "## 本周亮点（成单/关键推进，一句话一条）\n"
            "## 问题与改进（每个问题配一条可执行改进，不空喊口号）\n"
            "## 下周聚焦（最多 3 个客户/事项，各写清目标动作）\n"
            "数据缺失就写缺记录，严禁编造数字。",
        "user": "复盘周期/团队情况：{context}\n\n本周数据：\n{input}",
    },
    "lost-review": {
        "title": "丢单与停滞复盘",
        "phase": "Phase C/D",
        "description": "输入丢单/长期停滞客户的档案与沟通记录，输出根因归因、"
                       "可挽回性评估、教训与同画像客户的预防清单。",
        "input_hint": "customer_tracker show --json 输出 + 丢单原因/最后几次沟通记录",
        "system": _COMMON_RULES
            + "\n\n任务：做丢单/停滞复盘，输出 Markdown：\n"
            "## 一、事实时间线（客户/阶段/金额/关键节点，仅写材料中出现的内容）\n"
            "## 二、根因归因（价格/需求不匹配/竞争/信任/时机/我方执行，"
            "按证据强度排序；每条附原话或日期证据，没有证据的写'推测'）\n"
            "## 三、可挽回性（高/中/低 + 判断依据 + 可尝试的触发条件与窗口期；"
            "不可挽回则明确写'建议归档'）\n"
            "## 四、关键教训（最多 3 条，每条对应一个可改动作和责任人角色）\n"
            "## 五、同画像客户预防清单（3 条可执行检查项）\n"
            "不得把责任简单归给'价格'或'客户不感兴趣'，必须落到可验证的行为证据。",
        "user": "丢单/停滞背景（客户画像、竞品、最后阶段）：{context}\n\n档案与记录：\n{input}",
    },
    "expansion-plan": {
        "title": "老客户增购与转介绍计划",
        "phase": "CRM",
        "description": "基于老客户档案、交付与使用情况，识别增购/转介绍信号，"
                       "产出带依据的机会清单、切入话术与风险边界。",
        "input_hint": "客户档案 JSON + 交付/使用/续约记录 + 近期沟通摘要",
        "system": _COMMON_RULES
            + "\n\n任务：为老客户制定增购与转介绍计划，输出 Markdown：\n"
            "## 一、客户资产盘点（已交付价值/使用情况/关系强度/决策链，只写材料事实）\n"
            "## 二、机会信号（增购/交叉销售/转介绍/续约，逐条附证据；无信号写'未检测到'）\n"
            "## 三、机会清单（表格：机会 | 依据 | 预估金额 | 最佳时机 | 成功概率；"
            "材料没给的金额/概率写'待确认'，不得编造）\n"
            "## 四、切入话术（2 条，先创造价值再谈扩单；不虚构案例、优惠或客户名单）\n"
            "## 五、风险与边界（交付能力/预算周期/决策人变动/合规，各一句）\n"
            "推荐转介绍时必须说明'由客户自愿提供，不得施压或交换利益'。",
        "user": "增购目标与背景（续约时间、产品线、客户满意度）：{context}\n\n客户数据：\n{input}",
    },
}


def list_templates():
    """返回全部模板的摘要列表（供 --list-templates 与 MCP 工具使用）。"""
    return [
        {
            "id": tid,
            "title": t["title"],
            "phase": t["phase"],
            "description": t["description"],
            "input_hint": t["input_hint"],
        }
        for tid, t in TEMPLATES.items()
    ]


def build_prompt(template_id, input_text, context="无（未提供背景）"):
    """渲染提示词。返回 {template, title, system, user}；模板不存在抛 KeyError。"""
    if template_id not in TEMPLATES:
        raise KeyError(
            "未知模板: %s（可用: %s）" % (template_id, ", ".join(TEMPLATES))
        )
    t = TEMPLATES[template_id]
    text = (input_text or "").strip()
    if not text:
        raise ValueError("输入内容为空，无法渲染提示词")
    if len(text) > MAX_INPUT_CHARS:
        text = text[:MAX_INPUT_CHARS] + "\n……（内容超长，已截断至 %d 字符）" % MAX_INPUT_CHARS
    ctx = (context or "").strip() or "无（未提供背景）"
    return {
        "template": template_id,
        "title": t["title"],
        "system": t["system"],
        "user": t["user"].format(context=ctx, input=text),
    }


def api_available():
    return bool(os.environ.get("DEEPSEEK_API_KEY", "").strip())


def call_deepseek(prompt, api_key=None, timeout=90):
    """调用 DeepSeek chat 接口。

    返回 {"ok": bool, "content": str|None, "error": str|None}，不抛异常。
    """
    key = (api_key if api_key is not None
           else os.environ.get("DEEPSEEK_API_KEY", "")).strip()
    if not key:
        return {"ok": False, "content": None,
                "error": "缺少 DEEPSEEK_API_KEY 环境变量，已降级为提示词模式"}
    base = os.environ.get("DEEPSEEK_BASE_URL", DEFAULT_BASE_URL).rstrip("/")
    model = os.environ.get("DEEPSEEK_MODEL", DEFAULT_MODEL)
    body = json.dumps({
        "model": model,
        "messages": [
            {"role": "system", "content": prompt["system"]},
            {"role": "user", "content": prompt["user"]},
        ],
        "stream": False,
    }).encode("utf-8")
    req = urllib.request.Request(
        base + "/chat/completions",
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + key,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode("utf-8", "replace")[:300]
        except Exception:
            pass
        return {"ok": False, "content": None,
                "error": "API HTTP %s %s" % (e.code, detail)}
    except Exception as e:  # URLError/超时/JSON 解析失败等，一律降级
        return {"ok": False, "content": None, "error": "API 调用失败: %s" % e}
    try:
        content = payload["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        return {"ok": False, "content": None,
                "error": "API 返回结构异常: %s" % json.dumps(payload, ensure_ascii=False)[:300]}
    return {"ok": True, "content": content, "error": None}


def read_input(args):
    """按 --input 文件路径或 --text 内联文本读取输入。"""
    if args.input:
        p = Path(args.input)
        if not p.exists():
            raise SystemExit("输入文件不存在: %s" % p)
        return p.read_text(encoding="utf-8", errors="replace")
    if args.text:
        return args.text
    raise SystemExit("请用 --input <文件> 或 --text <内容> 提供输入")


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="CRM 销售洞察引擎：7 类画像/异议/纪要/研判/复盘/丢单/增购模板，"
                    "可选 DeepSeek 生成")
    ap.add_argument("--template", help="模板 id（见 --list-templates）")
    ap.add_argument("--input", help="输入文件路径（utf-8 文本）")
    ap.add_argument("--text", help="直接内联输入内容（与 --input 二选一）")
    ap.add_argument("--context", default="", help="场景背景/研判目的等补充信息")
    ap.add_argument("--run", action="store_true",
                    help="调用 DeepSeek API 生成结果（无 key 自动降级为提示词输出）")
    ap.add_argument("--list-templates", action="store_true", help="列出全部模板")
    ap.add_argument("--json", action="store_true", help="JSON 输出")
    ap.add_argument("--output", help="结果落盘路径（配合 --run 使用）")
    ap.add_argument("--version", action="version", version="ai_insight_engine.py v5.1.0")
    args = ap.parse_args(argv)

    if args.list_templates:
        data = list_templates()
        if args.json:
            print(json.dumps(data, ensure_ascii=False, indent=2))
        else:
            for t in data:
                print("%-22s [%s] %s\n    %s\n    输入: %s"
                      % (t["id"], t["phase"], t["title"], t["description"], t["input_hint"]))
        return 0

    if not args.template:
        ap.print_help(sys.stderr)
        return 2

    try:
        prompt = build_prompt(args.template, read_input(args), args.context)
    except KeyError as e:
        print(str(e), file=sys.stderr)
        return 2
    except ValueError as e:  # 空输入
        print(str(e), file=sys.stderr)
        return 2

    result = {"template": args.template, "degraded": False,
              "content": None, "error": None, "prompt": prompt}
    if args.run:
        resp = call_deepseek(prompt)
        if resp["ok"]:
            result["content"] = resp["content"]
        else:
            result["degraded"] = True
            result["error"] = resp["error"]
            print("降级为提示词输出: %s" % resp["error"], file=sys.stderr)

    if args.output:
        text = result["content"] if result["content"] is not None else \
            "【system】\n%s\n\n【user】\n%s" % (prompt["system"], prompt["user"])
        try:
            Path(args.output).parent.mkdir(parents=True, exist_ok=True)
            Path(args.output).write_text(text, encoding="utf-8")
            print("已写入: %s" % args.output, file=sys.stderr)
        except OSError as e:
            print("写入失败: %s" % e, file=sys.stderr)
            return 2

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif result["content"] is not None:
        print(result["content"])
    else:
        print("【system】\n%s\n\n【user】\n%s" % (prompt["system"], prompt["user"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
