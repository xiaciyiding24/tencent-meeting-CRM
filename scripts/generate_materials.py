# -*- coding: utf-8 -*-
"""客户材料生成器（generate_materials.py，v2.0 新增）

把零散的销售内容（客户名/产品名/痛点/方案要点/案例/报价/条款）一键渲染为 5 大客户材料：
  - proposal    方案书（Word + PPT 双格式）
  - quotation   报价单（Word + PDF + Excel 三格式）
  - brochure    产品介绍（PPT）
  - case_study  案例分享（PPT + PDF）
  - followup_pack  跟进材料包（Word + PDF 合并：纪要+方案摘要+下一步）

设计要点：
- 字体双设置（ASCII + EastAsia），表格斑马纹，进度条可视化
- 缺失依赖时返回 {"error": "..."}，不抛异常
- CLI：python generate_materials.py --type proposal --demo --output exports/王总-方案
- 也可作为 Python 模块：from generate_materials import generate; generate("proposal", data, output_dir)
"""
import argparse
import json
import os
import sys
from datetime import datetime, date
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass


# ── 字体常量（与 export_reports.py 保持一致） ──
CN_TITLE_FONT = "Microsoft YaHei"   # 标题用雅黑
CN_BODY_FONT = "宋体"                # 正文用宋体
EN_FONT = "Arial"


# ── 缺失依赖提示 ──
MISSING_DOCX = "需要安装 python-docx: pip install python-docx"
MISSING_PPTX = "需要安装 python-pptx: pip install python-pptx"
MISSING_PDF = "需要安装 reportlab: pip install reportlab"
MISSING_XLSX = "需要安装 openpyxl: pip install openpyxl"


# ============================================================================
# 通用辅助函数（与 export_reports.py 对齐，保证样式统一）
# ============================================================================


def _safe_filename(name):
    """Windows 文件名清洗（与 followup_plan._safe_filename 行为一致）"""
    if not name:
        return "未命名"
    cleaned = name.strip().strip(".")
    illegal = '<>:"|?*\\/' + "".join(chr(c) for c in range(32))
    for ch in illegal:
        cleaned = cleaned.replace(ch, "_")
    return cleaned or "未命名"


def _pdf_escape(text):
    """reportlab Paragraph 特殊字符转义"""
    return (str(text)
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;"))


def _set_run_font(run, size_pt=None, bold=None, color_rgb=None):
    """Word run 字体双设置（ASCII + EastAsia）"""
    try:
        from docx.oxml.ns import qn
        from docx.oxml import OxmlElement
    except ImportError:
        return
    if size_pt is not None:
        from docx.shared import Pt
        run.font.size = Pt(size_pt)
    if bold is not None:
        run.font.bold = bold
    if color_rgb is not None:
        run.font.color.rgb = color_rgb
    run.font.name = EN_FONT
    try:
        rpr = run._element.get_or_add_rPr()
        for ea in rpr.findall(qn("w:rFonts")):
            rpr.remove(ea)
        rfonts = OxmlElement("w:rFonts")
        rfonts.set(qn("w:ascii"), EN_FONT)
        rfonts.set(qn("w:hAnsi"), EN_FONT)
        rfonts.set(qn("w:eastAsia"), CN_BODY_FONT)
        rpr.append(rfonts)
    except Exception:
        pass


def _set_doc_default_font(doc):
    """Word 文档默认字体（与 export_reports.py 一致）"""
    try:
        from docx.oxml.ns import qn
        from docx.oxml import OxmlElement
        from docx.shared import Pt, RGBColor
    except ImportError:
        return
    style = doc.styles["Normal"]
    style.font.name = EN_FONT
    style.font.size = Pt(11)
    try:
        rpr = style.element.get_or_add_rPr()
        for ea in rpr.findall(qn("w:rFonts")):
            rpr.remove(ea)
        rfonts = OxmlElement("w:rFonts")
        rfonts.set(qn("w:ascii"), EN_FONT)
        rfonts.set(qn("w:hAnsi"), EN_FONT)
        rfonts.set(qn("w:eastAsia"), CN_BODY_FONT)
        rfonts.set(qn("w:cs"), EN_FONT)
        rpr.append(rfonts)
    except Exception:
        pass

    for h_idx, h_size, h_color in [(1, 18, (0, 51, 102)), (2, 14, (0, 51, 102)),
                                     (3, 12, (51, 51, 51))]:
        try:
            heading_style = doc.styles[f"Heading {h_idx}"]
            heading_style.font.name = EN_FONT
            heading_style.font.size = Pt(h_size)
            heading_style.font.bold = True
            heading_style.font.color.rgb = RGBColor(*h_color)
            rpr = heading_style.element.get_or_add_rPr()
            for ea in rpr.findall(qn("w:rFonts")):
                rpr.remove(ea)
            rfonts = OxmlElement("w:rFonts")
            rfonts.set(qn("w:ascii"), EN_FONT)
            rfonts.set(qn("w:hAnsi"), EN_FONT)
            rfonts.set(qn("w:eastAsia"), CN_TITLE_FONT)
            rfonts.set(qn("w:cs"), EN_FONT)
            rpr.append(rfonts)
        except KeyError:
            pass


def _add_word_table(doc, rows, header_color="003366"):
    """Word 真表格（双字体 + 斑马纹）"""
    try:
        from docx.oxml.ns import qn
        from docx.oxml import OxmlElement
        from docx.shared import Pt, RGBColor
    except ImportError:
        return
    if not rows:
        return
    n_cols = max(len(r) for r in rows)
    rows = [r + [""] * (n_cols - len(r)) for r in rows]

    table = doc.add_table(rows=len(rows), cols=n_cols)
    table.style = "Light Grid Accent 1"

    for ri, row in enumerate(rows):
        for ci, val in enumerate(row):
            cell = table.cell(ri, ci)
            cell.text = ""
            p = cell.paragraphs[0]
            run = p.add_run(val)
            run.font.size = Pt(10)
            _set_run_font(run)
            if ri == 0:
                run.bold = True
                run.font.color.rgb = RGBColor(255, 255, 255)
                tcPr = cell._tc.get_or_add_tcPr()
                shd = OxmlElement("w:shd")
                shd.set(qn("w:val"), "clear")
                shd.set(qn("w:color"), "auto")
                shd.set(qn("w:fill"), header_color)
                tcPr.append(shd)
            elif ri % 2 == 0:
                tcPr = cell._tc.get_or_add_tcPr()
                shd = OxmlElement("w:shd")
                shd.set(qn("w:val"), "clear")
                shd.set(qn("w:color"), "auto")
                shd.set(qn("w:fill"), "F0F4FA")
                tcPr.append(shd)


def _ppt_set_font(run, cn_font, size_pt, bold=None, color_rgb=None):
    """PPT run 双字体"""
    try:
        from pptx.util import Pt
        from pptx.oxml.ns import qn
    except ImportError:
        return
    run.font.size = Pt(size_pt)
    if bold is not None:
        run.font.bold = bold
    if color_rgb is not None:
        run.font.color.rgb = color_rgb
    run.font.name = EN_FONT
    try:
        rPr = run._r.get_or_add_rPr()
        for ea in rPr.findall(qn("a:ea")):
            rPr.remove(ea)
        ea = rPr.makeelement(qn("a:ea"), {"typeface": cn_font})
        rPr.append(ea)
        for hint in rPr.findall(qn("a:hint")):
            rPr.remove(hint)
        hint = rPr.makeelement(qn("a:hint"), {"val": "eastAsia"})
        rPr.append(hint)
    except Exception:
        pass


def _pdf_register_cn_font():
    """注册 reportlab 中文字体"""
    try:
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.cidfonts import UnicodeCIDFont
        pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
        return "STSong-Light"
    except ImportError:
        return "Helvetica"
    except Exception:
        return "Helvetica"


# ============================================================================
# 1. 方案书 (Proposal) — Word + PPT
# ============================================================================


def _data_proposal_demo():
    return {
        "customer_name": "王总",
        "product_name": "智能客户管理系统",
        "industry": "电商零售",
        "company_name": "示例科技有限公司",
        "version": "v2.0",
        "date": "2026-08-09",
        "pain_points": [
            "客户线索分散在微信、邮件、表格中，无法统一跟进",
            "销售过程不透明，管理者难以实时掌握进度",
            "重复沟通、撞单问题频发，客户体验差",
            "数据沉淀难，复盘/考核缺乏依据",
        ],
        "solution": [
            {"name": "线索池统一", "desc": "对接微信/广告/表单，全渠道线索自动归集",
             "value": "减少人工录入 80%"},
            {"name": "客户画像", "desc": "自动聚合沟通记录、行为标签、画像视图",
             "value": "成单率提升 25%"},
            {"name": "销售流程 SOP", "desc": "从线索到成交全流程节点化，过程可控",
             "value": "新人产出周期缩短 40%"},
            {"name": "数据看板", "desc": "管理者实时查看团队/个人/客户维度",
             "value": "管理效率提升 50%"},
        ],
        "implementation": [
            {"phase": "第 1 周", "task": "账号开通 + 团队培训"},
            {"phase": "第 2-3 周", "task": "数据迁移 + 流程配置"},
            {"phase": "第 4 周", "task": "试运行 + 调优"},
            {"phase": "第 5 周起", "task": "全量上线 + 持续服务"},
        ],
        "pricing": [
            {"plan": "标准版", "seats": "10 席", "price": "¥3,800 / 年", "support": "在线客服"},
            {"plan": "企业版", "seats": "30 席", "price": "¥9,800 / 年", "support": "专属顾问"},
            {"plan": "旗舰版", "seats": "不限", "price": "面议", "support": "驻场支持"},
        ],
    }


def _build_proposal_docx(data, output_path):
    """生成方案书 Word 文档"""
    try:
        from docx import Document
        from docx.shared import RGBColor
    except ImportError:
        return {"error": MISSING_DOCX}

    doc = Document()
    _set_doc_default_font(doc)

    # 封面
    p = doc.add_paragraph()
    p.alignment = 1
    run = p.add_run("方案书")
    _set_run_font(run, bold=True, size_pt=36, color_rgb=RGBColor(0, 51, 102))

    p = doc.add_paragraph()
    p.alignment = 1
    run = p.add_run(f"—— {data.get('product_name', '产品方案')}")
    _set_run_font(run, size_pt=18)

    p = doc.add_paragraph()
    p.alignment = 1
    run = p.add_run(
        f"为 {data.get('customer_name', '客户')} 定制\n"
        f"公司：{data.get('company_name', 'XX 科技有限公司')}    "
        f"版本：{data.get('version', 'v1.0')}    "
        f"日期：{data.get('date', datetime.now().strftime('%Y-%m-%d'))}"
    )
    _set_run_font(run, size_pt=11, color_rgb=RGBColor(128, 128, 128))

    doc.add_page_break()

    # 一、需求理解
    doc.add_heading("一、客户需求理解", level=1)
    doc.add_paragraph(
        f"在与 {data.get('customer_name', '客户')} 的沟通中，我们识别到以下核心痛点："
    )
    for i, pain in enumerate(data.get("pain_points", []), 1):
        doc.add_paragraph(f"{i}. {pain}", style="List Number")

    # 二、方案设计
    doc.add_heading("二、方案设计", level=1)
    doc.add_paragraph(f"围绕 {data.get('industry', '贵行业')} 场景，提出以下能力模块：")
    rows = [["能力模块", "功能描述", "业务价值"]]
    for sol in data.get("solution", []):
        rows.append([sol["name"], sol["desc"], sol["value"]])
    _add_word_table(doc, rows)

    # 三、实施计划
    doc.add_heading("三、实施计划", level=1)
    rows = [["阶段", "任务"]]
    for impl in data.get("implementation", []):
        rows.append([impl["phase"], impl["task"]])
    _add_word_table(doc, rows)

    # 四、报价方案
    doc.add_heading("四、报价方案", level=1)
    rows = [["套餐", "席位", "价格", "服务"]]
    for price in data.get("pricing", []):
        rows.append([price["plan"], price["seats"], price["price"], price["support"]])
    _add_word_table(doc, rows)

    # 五、为什么选我们
    doc.add_heading("五、为什么选择我们", level=1)
    reasons = [
        "深耕销售管理场景 6 年，服务 5000+ 企业客户",
        "支持私有化部署，数据安全可控",
        "7×12 小时专属顾问服务，关键响应 30 分钟内",
        "已通过等保三级、ISO 27001 认证",
    ]
    for reason in reasons:
        doc.add_paragraph(f"✓ {reason}", style="List Bullet")

    # 签名页
    doc.add_page_break()
    p = doc.add_paragraph()
    p.alignment = 1
    run = p.add_run("期待与您合作")
    _set_run_font(run, bold=True, size_pt=20, color_rgb=RGBColor(0, 51, 102))
    p = doc.add_paragraph()
    p.alignment = 1
    run = p.add_run(
        f"联系方式：{data.get('company_name', 'XX 科技有限公司')}  "
        f"电话/微信：XXX-XXXX-XXXX"
    )
    _set_run_font(run, size_pt=11, color_rgb=RGBColor(128, 128, 128))

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(output_path))
    return {"file": str(output_path), "format": "docx", "type": "proposal"}


def _build_proposal_pptx(data, output_path):
    """生成方案书 PPT"""
    try:
        from pptx import Presentation
        from pptx.util import Inches
        from pptx.dml.color import RGBColor
        from pptx.enum.text import PP_ALIGN
    except ImportError:
        return {"error": MISSING_PPTX}

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)

    # 封面
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    bg = slide.background
    bg.fill.solid()
    bg.fill.fore_color.rgb = RGBColor(0, 51, 102)

    tb = slide.shapes.add_textbox(Inches(1), Inches(2.3), Inches(11.3), Inches(2.5))
    tf = tb.text_frame
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    run = p.add_run()
    run.text = "方案书"
    _ppt_set_font(run, CN_TITLE_FONT, 48, bold=True, color_rgb=RGBColor(255, 255, 255))

    p = tf.add_paragraph()
    p.alignment = PP_ALIGN.CENTER
    run = p.add_run()
    run.text = f"—— {data.get('product_name', '产品方案')}"
    _ppt_set_font(run, CN_BODY_FONT, 24, color_rgb=RGBColor(220, 220, 220))

    p = tf.add_paragraph()
    p.alignment = PP_ALIGN.CENTER
    run = p.add_run()
    run.text = (f"为 {data.get('customer_name', '客户')} 定制  |  "
                f"{data.get('company_name', '')}  |  "
                f"{data.get('date', '')}")
    _ppt_set_font(run, CN_BODY_FONT, 16, color_rgb=RGBColor(200, 200, 200))

    # 痛点页
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    tb = slide.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(12.3), Inches(0.9))
    tf = tb.text_frame
    run = tf.paragraphs[0].add_run()
    run.text = "一、客户核心痛点"
    _ppt_set_font(run, CN_TITLE_FONT, 28, bold=True, color_rgb=RGBColor(0, 51, 102))

    tb = slide.shapes.add_textbox(Inches(0.8), Inches(1.5), Inches(11.7), Inches(5.5))
    tf = tb.text_frame
    tf.word_wrap = True
    for i, pain in enumerate(data.get("pain_points", []), 1):
        p = tf.paragraphs[0] if i == 1 else tf.add_paragraph()
        run = p.add_run()
        run.text = f"❖ {pain}"
        _ppt_set_font(run, CN_BODY_FONT, 20, color_rgb=RGBColor(60, 60, 60))
        p.space_after = Inches(0.4)

    # 方案页（每模块一页）
    for sol in data.get("solution", []):
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        tb = slide.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(12.3), Inches(0.9))
        run = tb.text_frame.paragraphs[0].add_run()
        run.text = sol["name"]
        _ppt_set_font(run, CN_TITLE_FONT, 32, bold=True, color_rgb=RGBColor(0, 51, 102))

        tb = slide.shapes.add_textbox(Inches(0.8), Inches(2), Inches(11.7), Inches(1.5))
        run = tb.text_frame.paragraphs[0].add_run()
        run.text = sol["desc"]
        _ppt_set_font(run, CN_BODY_FONT, 22, color_rgb=RGBColor(80, 80, 80))

        tb = slide.shapes.add_textbox(Inches(0.8), Inches(4), Inches(11.7), Inches(1.5))
        tf = tb.text_frame
        p = tf.paragraphs[0]
        run = p.add_run()
        run.text = "💎 业务价值"
        _ppt_set_font(run, CN_TITLE_FONT, 16, bold=True, color_rgb=RGBColor(192, 0, 0))
        p2 = tf.add_paragraph()
        run2 = p2.add_run()
        run2.text = sol["value"]
        _ppt_set_font(run2, CN_BODY_FONT, 28, bold=True, color_rgb=RGBColor(0, 102, 0))

    # 报价页
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    tb = slide.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(12.3), Inches(0.9))
    run = tb.text_frame.paragraphs[0].add_run()
    run.text = "二、报价方案"
    _ppt_set_font(run, CN_TITLE_FONT, 28, bold=True, color_rgb=RGBColor(0, 51, 102))

    tb = slide.shapes.add_textbox(Inches(0.8), Inches(1.5), Inches(11.7), Inches(5.5))
    tf = tb.text_frame
    tf.word_wrap = True
    for i, price in enumerate(data.get("pricing", []), 1):
        p = tf.paragraphs[0] if i == 1 else tf.add_paragraph()
        run = p.add_run()
        run.text = f"【{price['plan']}】{price['seats']} - {price['price']} - {price['support']}"
        _ppt_set_font(run, CN_BODY_FONT, 18, color_rgb=RGBColor(40, 40, 40))
        p.space_after = Inches(0.4)

    # 结束页
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    bg = slide.background
    bg.fill.solid()
    bg.fill.fore_color.rgb = RGBColor(0, 51, 102)
    tb = slide.shapes.add_textbox(Inches(1), Inches(3), Inches(11.3), Inches(2))
    tf = tb.text_frame
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    run = p.add_run()
    run.text = "期待合作"
    _ppt_set_font(run, CN_TITLE_FONT, 60, bold=True, color_rgb=RGBColor(255, 255, 255))
    p2 = tf.add_paragraph()
    p2.alignment = PP_ALIGN.CENTER
    run2 = p2.add_run()
    run2.text = f"{data.get('company_name', '')}  |  {data.get('date', '')}"
    _ppt_set_font(run2, CN_BODY_FONT, 18, color_rgb=RGBColor(220, 220, 220))

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(output_path))
    return {"file": str(output_path), "format": "pptx", "type": "proposal", "slides": len(prs.slides)}


# ============================================================================
# 2. 报价单 (Quotation) — Word + PDF + Excel
# ============================================================================


def _data_quotation_demo():
    return {
        "quote_no": "Q2026-0809-001",
        "customer_name": "王总",
        "company_name": "示例商贸有限公司",
        "customer_address": "北京市朝阳区 XX 大厦 18 层",
        "product_name": "智能客户管理系统",
        "date": "2026-08-09",
        "valid_until": "2026-09-09",
        "items": [
            {"name": "标准版年费", "spec": "10 个席位", "qty": 1, "unit_price": 3800, "amount": 3800},
            {"name": "实施服务费", "spec": "首次部署 + 培训", "qty": 1, "unit_price": 1500, "amount": 1500},
            {"name": "增值服务包", "spec": "数据迁移 + API 对接", "qty": 1, "unit_price": 800, "amount": 800},
        ],
        "tax_rate": 0.06,
        "notes": "本报价 30 日内有效，最终以双方签订的合同为准。",
    }


def _quotation_calc(items, tax_rate):
    subtotal = sum(item["amount"] for item in items)
    tax = round(subtotal * tax_rate, 2)
    total = round(subtotal + tax, 2)
    return subtotal, tax, total


def _build_quotation_docx(data, output_path):
    """生成报价单 Word"""
    try:
        from docx import Document
        from docx.shared import RGBColor
    except ImportError:
        return {"error": MISSING_DOCX}

    items = data.get("items", [])
    subtotal, tax, total = _quotation_calc(items, data.get("tax_rate", 0.06))

    doc = Document()
    _set_doc_default_font(doc)

    p = doc.add_paragraph()
    p.alignment = 1
    run = p.add_run("报 价 单")
    _set_run_font(run, bold=True, size_pt=28, color_rgb=RGBColor(0, 51, 102))

    # 元信息表
    info_rows = [
        ("报价单号", data.get("quote_no", "")),
        ("客户名称", data.get("customer_name", "")),
        ("客户单位", data.get("company_name", "")),
        ("客户地址", data.get("customer_address", "")),
        ("报价日期", data.get("date", "")),
        ("有效期至", data.get("valid_until", "")),
    ]
    info_table = doc.add_table(rows=len(info_rows), cols=2)
    info_table.style = "Light Grid Accent 1"
    for i, (k, v) in enumerate(info_rows):
        info_table.cell(i, 0).text = k
        info_table.cell(i, 1).text = v

    doc.add_paragraph("")

    # 报价明细表
    doc.add_heading("报价明细", level=2)
    rows = [["序号", "项目名称", "规格", "数量", "单价(元)", "金额(元)"]]
    for i, item in enumerate(items, 1):
        rows.append([
            str(i), item["name"], item["spec"],
            str(item["qty"]), f"{item['unit_price']:.2f}", f"{item['amount']:.2f}",
        ])
    _add_word_table(doc, rows)

    # 合计
    p = doc.add_paragraph()
    run = p.add_run(f"小计：¥{subtotal:,.2f}")
    _set_run_font(run, bold=True, size_pt=12)
    p = doc.add_paragraph()
    run = p.add_run(f"税额（{int(data.get('tax_rate', 0.06) * 100)}%）：¥{tax:,.2f}")
    _set_run_font(run, bold=True, size_pt=12)
    p = doc.add_paragraph()
    run = p.add_run(f"合计：¥{total:,.2f}")
    _set_run_font(run, bold=True, size_pt=14, color_rgb=RGBColor(192, 0, 0))

    # 备注
    if data.get("notes"):
        doc.add_paragraph("")
        doc.add_heading("备注", level=2)
        doc.add_paragraph(data["notes"])

    # 签字栏
    doc.add_paragraph("")
    rows = [["供方", "需方"],
            [data.get("company_name", "XX 科技有限公司"),
             data.get("company_name", "")],
            ["签字：________", "签字：________"],
            ["日期：________", "日期：________"]]
    _add_word_table(doc, rows)

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(output_path))
    return {"file": str(output_path), "format": "docx", "type": "quotation"}


def _build_quotation_pdf(data, output_path):
    """生成报价单 PDF"""
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.lib.units import cm
        from reportlab.lib.colors import HexColor
        from reportlab.platypus import (
            SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
        )
    except ImportError:
        return {"error": MISSING_PDF}

    cn_font = _pdf_register_cn_font()
    items = data.get("items", [])
    subtotal, tax, total = _quotation_calc(items, data.get("tax_rate", 0.06))

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    doc = SimpleDocTemplate(
        str(output_path), pagesize=A4,
        leftMargin=2 * cm, rightMargin=2 * cm,
        topMargin=2 * cm, bottomMargin=2 * cm,
    )

    title_style = ParagraphStyle("Title", fontName=cn_font, fontSize=24, leading=30,
                                  textColor=HexColor("#003366"), alignment=1, spaceAfter=12)
    h2_style = ParagraphStyle("H2", fontName=cn_font, fontSize=14, leading=20,
                               textColor=HexColor("#003366"), spaceBefore=8, spaceAfter=4)
    body_style = ParagraphStyle("Body", fontName=cn_font, fontSize=10, leading=14,
                                 textColor=HexColor("#222222"), spaceAfter=4)
    cell_style = ParagraphStyle("Cell", fontName=cn_font, fontSize=9, leading=12, spaceAfter=0)
    header_style = ParagraphStyle("CellHeader", fontName=cn_font, fontSize=9.5, leading=12,
                                   textColor=HexColor("#FFFFFF"), spaceAfter=0)

    story = []
    story.append(Paragraph("报 价 单", title_style))

    # 元信息
    info_rows = [
        ["报价单号", data.get("quote_no", "")],
        ["客户名称", data.get("customer_name", "")],
        ["客户单位", data.get("company_name", "")],
        ["客户地址", data.get("customer_address", "")],
        ["报价日期", data.get("date", "")],
        ["有效期至", data.get("valid_until", "")],
    ]
    info_data = [[Paragraph(_pdf_escape(k), cell_style), Paragraph(_pdf_escape(v), cell_style)]
                 for k, v in info_rows]
    info_table = Table(info_data, colWidths=[3 * cm, 13 * cm])
    info_table.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), cn_font),
        ("FONTSIZE", (0, 0), (-1, -1), 10),
        ("BACKGROUND", (0, 0), (0, -1), HexColor("#E6EEF5")),
        ("GRID", (0, 0), (-1, -1), 0.4, HexColor("#CCCCCC")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(info_table)
    story.append(Spacer(1, 12))

    # 明细表
    story.append(Paragraph("报价明细", h2_style))
    rows = [["序号", "项目名称", "规格", "数量", "单价(元)", "金额(元)"]]
    for i, item in enumerate(items, 1):
        rows.append([
            str(i), item["name"], item["spec"],
            str(item["qty"]), f"{item['unit_price']:.2f}", f"{item['amount']:.2f}",
        ])

    data_rows = []
    for ri, row in enumerate(rows):
        new_row = []
        for c in row:
            style = header_style if ri == 0 else cell_style
            new_row.append(Paragraph(_pdf_escape(c) or " ", style))
        data_rows.append(new_row)

    detail_table = Table(data_rows, colWidths=[1.2 * cm, 4 * cm, 3.5 * cm, 1.5 * cm, 3 * cm, 3 * cm])
    detail_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), HexColor("#003366")),
        ("TEXTCOLOR", (0, 0), (-1, 0), HexColor("#FFFFFF")),
        ("FONTNAME", (0, 0), (-1, -1), cn_font),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("GRID", (0, 0), (-1, -1), 0.4, HexColor("#CCCCCC")),
        *[("BACKGROUND", (0, r), (-1, r), HexColor("#F0F4FA"))
          for r in range(2, len(rows), 2)],
    ]))
    story.append(detail_table)
    story.append(Spacer(1, 8))

    # 合计
    story.append(Paragraph(f"<b>小计：</b>¥{subtotal:,.2f}", body_style))
    story.append(Paragraph(
        f"<b>税额（{int(data.get('tax_rate', 0.06) * 100)}%）：</b>¥{tax:,.2f}", body_style))
    story.append(Paragraph(
        f"<b><font color='#C00000'>合计：¥{total:,.2f}</font></b>", body_style))

    if data.get("notes"):
        story.append(Spacer(1, 12))
        story.append(Paragraph("备注", h2_style))
        story.append(Paragraph(_pdf_escape(data["notes"]), body_style))

    try:
        doc.build(story)
    except Exception as e:
        return {"error": f"PDF 生成失败: {e}"}
    return {"file": str(output_path), "format": "pdf", "type": "quotation"}


def _build_quotation_xlsx(data, output_path):
    """生成报价单 Excel（便于客户编辑/对比）"""
    try:
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
        from openpyxl.utils import get_column_letter
    except ImportError:
        return {"error": MISSING_XLSX}

    items = data.get("items", [])
    subtotal, tax, total = _quotation_calc(items, data.get("tax_rate", 0.06))

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "报价单"

    # 标题
    ws.cell(1, 1, "报 价 单")
    ws.cell(1, 1).font = Font(name=EN_FONT, size=20, bold=True, color="003366")
    ws.merge_cells("A1:F1")
    ws.cell(1, 1).alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 36

    # 元信息
    info_rows = [
        ("报价单号", data.get("quote_no", "")),
        ("客户名称", data.get("customer_name", "")),
        ("客户单位", data.get("company_name", "")),
        ("客户地址", data.get("customer_address", "")),
        ("报价日期", data.get("date", "")),
        ("有效期至", data.get("valid_until", "")),
    ]
    for i, (k, v) in enumerate(info_rows, start=2):
        ws.cell(i, 1, k).font = Font(name=EN_FONT, size=11, bold=True, color="FFFFFF")
        ws.cell(i, 1).fill = PatternFill("solid", fgColor="003366")
        ws.cell(i, 2, v).font = Font(name=EN_FONT, size=11)
        ws.merge_cells(start_row=i, start_column=2, end_row=i, end_column=6)

    start_row = 2 + len(info_rows) + 1

    # 表头
    headers = ["序号", "项目名称", "规格", "数量", "单价(元)", "金额(元)"]
    for ci, h in enumerate(headers, start=1):
        cell = ws.cell(start_row, ci, h)
        cell.font = Font(name=EN_FONT, size=11, bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="003366")
        cell.alignment = Alignment(horizontal="center", vertical="center")

    # 数据
    for ri, item in enumerate(items, start=start_row + 1):
        ws.cell(ri, 1, ri - start_row)
        ws.cell(ri, 2, item["name"])
        ws.cell(ri, 3, item["spec"])
        ws.cell(ri, 4, item["qty"])
        ws.cell(ri, 5, item["unit_price"])
        ws.cell(ri, 6, item["amount"])
        for ci in range(1, 7):
            cell = ws.cell(ri, ci)
            cell.font = Font(name=EN_FONT, size=10)
            cell.alignment = Alignment(
                horizontal="center" if ci in (1, 4) else "left",
                vertical="center", wrap_text=True,
            )
            if ri % 2 == 0:
                cell.fill = PatternFill("solid", fgColor="F0F4FA")

    # 合计
    summary_row = start_row + 1 + len(items)
    ws.cell(summary_row, 5, "小计").font = Font(name=EN_FONT, size=11, bold=True)
    ws.cell(summary_row, 6, subtotal).font = Font(name=EN_FONT, size=11)
    ws.cell(summary_row + 1, 5, f"税额（{int(data.get('tax_rate', 0.06) * 100)}%）").font = Font(name=EN_FONT, size=11, bold=True)
    ws.cell(summary_row + 1, 6, tax).font = Font(name=EN_FONT, size=11)
    ws.cell(summary_row + 2, 5, "合计").font = Font(name=EN_FONT, size=12, bold=True, color="C00000")
    ws.cell(summary_row + 2, 6, total).font = Font(name=EN_FONT, size=12, bold=True, color="C00000")

    # 列宽
    col_widths = [6, 24, 20, 8, 12, 14]
    for ci, w in enumerate(col_widths, start=1):
        ws.column_dimensions[get_column_letter(ci)].width = w

    # 边框
    side = Side(border_style="thin", color="CCCCCC")
    border = Border(left=side, right=side, top=side, bottom=side)
    for row in ws.iter_rows(min_row=start_row, max_row=summary_row + 2,
                            min_col=1, max_col=6):
        for cell in row:
            cell.border = border

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(output_path))
    return {"file": str(output_path), "format": "xlsx", "type": "quotation"}


# ============================================================================
# 3. 产品介绍 (Brochure) — PPT
# ============================================================================


def _data_brochure_demo():
    return {
        "product_name": "智能客户管理系统",
        "company_name": "示例科技有限公司",
        "tagline": "让每一次客户跟进都更聪明",
        "version": "v2.0",
        "date": "2026-08-09",
        "highlights": [
            {"icon": "🚀", "title": "效率提升 80%",
             "desc": "全渠道线索自动归集，告别手动录入"},
            {"icon": "🎯", "title": "成单率 +25%",
             "desc": "智能客户画像 + 跟进提醒，不漏掉任何一个意向"},
            {"icon": "📊", "title": "管理一目了然",
             "desc": "实时数据看板，团队/个人进度全掌控"},
            {"icon": "🔒", "title": "数据安全可控",
             "desc": "等保三级 + ISO 27001，支持私有化部署"},
        ],
        "features": [
            {"title": "线索池", "items": ["全渠道接入", "自动去重", "智能分配"]},
            {"title": "客户管理", "items": ["360° 画像", "跟进记录", "标签分类"]},
            {"title": "销售流程", "items": ["SOP 配置", "节点提醒", "撞单防护"]},
            {"title": "数据看板", "items": ["实时统计", "多维分析", "自定义报表"]},
            {"title": "团队协作", "items": ["@提醒", "评论批注", "权限分级"]},
            {"title": "系统集成", "items": ["微信/企微", "邮件/短信", "API 开放"]},
        ],
        "customers": ["XX 集团", "YY 科技", "ZZ 金融", "AA 教育", "BB 医疗", "CC 零售"],
    }


def _build_brochure_pptx(data, output_path):
    """生成产品介绍 PPT"""
    try:
        from pptx import Presentation
        from pptx.util import Inches
        from pptx.dml.color import RGBColor
        from pptx.enum.text import PP_ALIGN
    except ImportError:
        return {"error": MISSING_PPTX}

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)

    # 封面
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    bg = slide.background
    bg.fill.solid()
    bg.fill.fore_color.rgb = RGBColor(0, 51, 102)

    tb = slide.shapes.add_textbox(Inches(1), Inches(1.8), Inches(11.3), Inches(1.5))
    tf = tb.text_frame
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    run = p.add_run()
    run.text = data.get("product_name", "产品介绍")
    _ppt_set_font(run, CN_TITLE_FONT, 54, bold=True, color_rgb=RGBColor(255, 255, 255))

    p = tf.add_paragraph()
    p.alignment = PP_ALIGN.CENTER
    run = p.add_run()
    run.text = data.get("tagline", "")
    _ppt_set_font(run, CN_BODY_FONT, 24, color_rgb=RGBColor(220, 220, 220))

    p = tf.add_paragraph()
    p.alignment = PP_ALIGN.CENTER
    run = p.add_run()
    run.text = f"{data.get('company_name', '')}  |  {data.get('version', '')}  |  {data.get('date', '')}"
    _ppt_set_font(run, CN_BODY_FONT, 16, color_rgb=RGBColor(180, 180, 180))

    # 核心亮点（2x2 卡片）
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    tb = slide.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(12.3), Inches(0.9))
    run = tb.text_frame.paragraphs[0].add_run()
    run.text = "核心亮点"
    _ppt_set_font(run, CN_TITLE_FONT, 32, bold=True, color_rgb=RGBColor(0, 51, 102))

    highlights = data.get("highlights", [])
    positions = [(0.5, 1.8), (6.8, 1.8), (0.5, 4.5), (6.8, 4.5)]
    for (x, y), hl in zip(positions, highlights):
        tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(6), Inches(2.5))
        tf = tb.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        run = p.add_run()
        run.text = f"{hl['icon']} {hl['title']}"
        _ppt_set_font(run, CN_TITLE_FONT, 24, bold=True, color_rgb=RGBColor(0, 51, 102))
        p2 = tf.add_paragraph()
        run2 = p2.add_run()
        run2.text = hl["desc"]
        _ppt_set_font(run2, CN_BODY_FONT, 18, color_rgb=RGBColor(80, 80, 80))

    # 功能模块（六宫格）
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    tb = slide.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(12.3), Inches(0.9))
    run = tb.text_frame.paragraphs[0].add_run()
    run.text = "六大功能模块"
    _ppt_set_font(run, CN_TITLE_FONT, 32, bold=True, color_rgb=RGBColor(0, 51, 102))

    features = data.get("features", [])
    positions = [(0.5, 1.5), (4.7, 1.5), (8.9, 1.5),
                  (0.5, 4.3), (4.7, 4.3), (8.9, 4.3)]
    for (x, y), feat in zip(positions, features):
        tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(4), Inches(2.5))
        tf = tb.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        run = p.add_run()
        run.text = f"▎ {feat['title']}"
        _ppt_set_font(run, CN_TITLE_FONT, 20, bold=True, color_rgb=RGBColor(0, 51, 102))
        for item in feat.get("items", []):
            p2 = tf.add_paragraph()
            run2 = p2.add_run()
            run2.text = f"• {item}"
            _ppt_set_font(run2, CN_BODY_FONT, 16, color_rgb=RGBColor(80, 80, 80))

    # 客户案例
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    tb = slide.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(12.3), Inches(0.9))
    run = tb.text_frame.paragraphs[0].add_run()
    run.text = "服务客户"
    _ppt_set_font(run, CN_TITLE_FONT, 32, bold=True, color_rgb=RGBColor(0, 51, 102))

    tb = slide.shapes.add_textbox(Inches(0.8), Inches(2.5), Inches(11.7), Inches(3))
    tf = tb.text_frame
    tf.word_wrap = True
    customers = data.get("customers", [])
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    text = "  |  ".join(customers)
    run = p.add_run()
    run.text = text
    _ppt_set_font(run, CN_BODY_FONT, 28, bold=True, color_rgb=RGBColor(60, 60, 60))

    # 结束页
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    bg = slide.background
    bg.fill.solid()
    bg.fill.fore_color.rgb = RGBColor(0, 51, 102)
    tb = slide.shapes.add_textbox(Inches(1), Inches(2.8), Inches(11.3), Inches(2))
    tf = tb.text_frame
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    run = p.add_run()
    run.text = "联系我们"
    _ppt_set_font(run, CN_TITLE_FONT, 54, bold=True, color_rgb=RGBColor(255, 255, 255))
    p2 = tf.add_paragraph()
    p2.alignment = PP_ALIGN.CENTER
    run2 = p2.add_run()
    run2.text = f"{data.get('company_name', '')}  |  XXX-XXXX-XXXX  |  xxx@example.com"
    _ppt_set_font(run2, CN_BODY_FONT, 20, color_rgb=RGBColor(220, 220, 220))

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(output_path))
    return {"file": str(output_path), "format": "pptx", "type": "brochure", "slides": len(prs.slides)}


# ============================================================================
# 4. 案例分享 (Case Study) — PPT + PDF
# ============================================================================


def _data_case_study_demo():
    return {
        "customer_name": "XX 集团",
        "industry": "零售连锁",
        "title": "XX 集团：客户管理数字化升级实践",
        "summary": "上线 6 个月，线索转化率提升 35%，销售周期缩短 40%。",
        "background": "门店扩张到 200+ 后，线索分散在各门店店长手中，无法统一跟进，客户体验不一致。",
        "challenges": [
            "线索分散在微信、邮件、表格中，无法统一跟进",
            "门店之间撞单频发，客户体验受损",
            "管理者无法实时掌握销售团队进度",
            "新人入职上手慢，平均 3 个月才能独立产出",
        ],
        "solution": [
            {"name": "线索池统一", "desc": "对接门店微信/广告/表单，全渠道线索自动归集"},
            {"name": "智能分配", "desc": "按区域/门店/销售能力智能分配线索"},
            {"name": "客户画像", "desc": "自动聚合沟通记录、消费偏好、跟进历史"},
            {"name": "数据看板", "desc": "管理者实时查看门店/团队/个人进度"},
        ],
        "results": [
            {"metric": "线索转化率", "before": "12%", "after": "16.2%", "change": "+35%"},
            {"metric": "销售周期", "before": "30 天", "after": "18 天", "change": "-40%"},
            {"metric": "销售人效", "before": "8 万/月", "after": "12 万/月", "change": "+50%"},
            {"metric": "客户满意度", "before": "82 分", "after": "91 分", "change": "+11%"},
        ],
        "testimonial": "上线 6 个月后，我们的销售团队真正做到了'有迹可循、有据可查'。管理者能随时看清每个门店的进度，客户体验也明显提升。",
        "testimonial_by": "XX 集团 销售总监 张总",
        "date": "2026-08-09",
    }


def _build_case_study_pptx(data, output_path):
    """生成案例分享 PPT"""
    try:
        from pptx import Presentation
        from pptx.util import Inches
        from pptx.dml.color import RGBColor
        from pptx.enum.text import PP_ALIGN
    except ImportError:
        return {"error": MISSING_PPTX}

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)

    # 封面
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    bg = slide.background
    bg.fill.solid()
    bg.fill.fore_color.rgb = RGBColor(0, 51, 102)
    tb = slide.shapes.add_textbox(Inches(1), Inches(2.3), Inches(11.3), Inches(2.5))
    tf = tb.text_frame
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    run = p.add_run()
    run.text = data.get("title", "客户案例")
    _ppt_set_font(run, CN_TITLE_FONT, 40, bold=True, color_rgb=RGBColor(255, 255, 255))
    p = tf.add_paragraph()
    p.alignment = PP_ALIGN.CENTER
    run = p.add_run()
    run.text = f"行业：{data.get('industry', '')} | {data.get('date', '')}"
    _ppt_set_font(run, CN_BODY_FONT, 18, color_rgb=RGBColor(220, 220, 220))

    # 摘要页
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    tb = slide.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(12.3), Inches(0.9))
    run = tb.text_frame.paragraphs[0].add_run()
    run.text = "案例摘要"
    _ppt_set_font(run, CN_TITLE_FONT, 32, bold=True, color_rgb=RGBColor(0, 51, 102))
    tb = slide.shapes.add_textbox(Inches(0.8), Inches(2), Inches(11.7), Inches(4))
    tf = tb.text_frame
    tf.word_wrap = True
    run = tf.paragraphs[0].add_run()
    run.text = data.get("summary", "")
    _ppt_set_font(run, CN_TITLE_FONT, 28, bold=True, color_rgb=RGBColor(192, 0, 0))

    # 背景与挑战
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    tb = slide.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(12.3), Inches(0.9))
    run = tb.text_frame.paragraphs[0].add_run()
    run.text = "客户背景与挑战"
    _ppt_set_font(run, CN_TITLE_FONT, 28, bold=True, color_rgb=RGBColor(0, 51, 102))

    tb = slide.shapes.add_textbox(Inches(0.8), Inches(1.5), Inches(11.7), Inches(1.5))
    tf = tb.text_frame
    tf.word_wrap = True
    run = tf.paragraphs[0].add_run()
    run.text = "【背景】" + data.get("background", "")
    _ppt_set_font(run, CN_BODY_FONT, 16, color_rgb=RGBColor(80, 80, 80))

    tb = slide.shapes.add_textbox(Inches(0.8), Inches(3.5), Inches(11.7), Inches(3.5))
    tf = tb.text_frame
    tf.word_wrap = True
    for i, ch in enumerate(data.get("challenges", []), 1):
        p = tf.paragraphs[0] if i == 1 else tf.add_paragraph()
        run = p.add_run()
        run.text = f"❖ {ch}"
        _ppt_set_font(run, CN_BODY_FONT, 16, color_rgb=RGBColor(60, 60, 60))
        p.space_after = Inches(0.25)

    # 方案
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    tb = slide.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(12.3), Inches(0.9))
    run = tb.text_frame.paragraphs[0].add_run()
    run.text = "解决方案"
    _ppt_set_font(run, CN_TITLE_FONT, 28, bold=True, color_rgb=RGBColor(0, 51, 102))

    tb = slide.shapes.add_textbox(Inches(0.8), Inches(1.5), Inches(11.7), Inches(5.5))
    tf = tb.text_frame
    tf.word_wrap = True
    for i, sol in enumerate(data.get("solution", []), 1):
        p = tf.paragraphs[0] if i == 1 else tf.add_paragraph()
        run = p.add_run()
        run.text = f"【{sol['name']}】 {sol['desc']}"
        _ppt_set_font(run, CN_BODY_FONT, 18, color_rgb=RGBColor(60, 60, 60))
        p.space_after = Inches(0.3)

    # 数据成效
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    tb = slide.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(12.3), Inches(0.9))
    run = tb.text_frame.paragraphs[0].add_run()
    run.text = "数据成效"
    _ppt_set_font(run, CN_TITLE_FONT, 28, bold=True, color_rgb=RGBColor(0, 51, 102))

    tb = slide.shapes.add_textbox(Inches(0.5), Inches(1.5), Inches(12.3), Inches(5))
    tf = tb.text_frame
    tf.word_wrap = True
    for i, r in enumerate(data.get("results", []), 1):
        p = tf.paragraphs[0] if i == 1 else tf.add_paragraph()
        run = p.add_run()
        run.text = f"▎ {r['metric']}：{r['before']} → {r['after']}  "
        _ppt_set_font(run, CN_BODY_FONT, 22, color_rgb=RGBColor(80, 80, 80))
        run2 = p.add_run()
        run2.text = f"({r['change']})"
        _ppt_set_font(run2, CN_TITLE_FONT, 22, bold=True, color_rgb=RGBColor(0, 102, 0))
        p.space_after = Inches(0.4)

    # 客户证言
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    bg = slide.background
    bg.fill.solid()
    bg.fill.fore_color.rgb = RGBColor(240, 244, 250)
    tb = slide.shapes.add_textbox(Inches(1), Inches(2), Inches(11.3), Inches(4))
    tf = tb.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    run = p.add_run()
    run.text = "「" + data.get("testimonial", "") + "」"
    _ppt_set_font(run, CN_TITLE_FONT, 22, color_rgb=RGBColor(40, 40, 40))
    p2 = tf.add_paragraph()
    p2.alignment = PP_ALIGN.CENTER
    run2 = p2.add_run()
    run2.text = "—— " + data.get("testimonial_by", "")
    _ppt_set_font(run2, CN_BODY_FONT, 18, color_rgb=RGBColor(128, 128, 128))

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(output_path))
    return {"file": str(output_path), "format": "pptx", "type": "case_study", "slides": len(prs.slides)}


def _build_case_study_pdf(data, output_path):
    """生成案例分享 PDF"""
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.lib.units import cm
        from reportlab.lib.colors import HexColor
        from reportlab.platypus import (
            SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
        )
    except ImportError:
        return {"error": MISSING_PDF}

    cn_font = _pdf_register_cn_font()
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    doc = SimpleDocTemplate(
        str(output_path), pagesize=A4,
        leftMargin=2 * cm, rightMargin=2 * cm,
        topMargin=2 * cm, bottomMargin=2 * cm,
    )

    title_style = ParagraphStyle("Title", fontName=cn_font, fontSize=22, leading=28,
                                  textColor=HexColor("#003366"), alignment=1, spaceAfter=12)
    h2_style = ParagraphStyle("H2", fontName=cn_font, fontSize=14, leading=20,
                               textColor=HexColor("#003366"), spaceBefore=10, spaceAfter=4)
    body_style = ParagraphStyle("Body", fontName=cn_font, fontSize=10.5, leading=16,
                                 textColor=HexColor("#222222"), spaceAfter=4)
    quote_style = ParagraphStyle("Quote", fontName=cn_font, fontSize=12, leading=20,
                                  textColor=HexColor("#444444"), leftIndent=20,
                                  rightIndent=20, spaceAfter=6)

    story = []
    story.append(Paragraph(_pdf_escape(data.get("title", "客户案例")), title_style))
    story.append(Paragraph(
        f"<b>行业：</b>{_pdf_escape(data.get('industry', ''))}&nbsp;&nbsp;"
        f"<b>日期：</b>{_pdf_escape(data.get('date', ''))}",
        body_style,
    ))
    story.append(Spacer(1, 8))

    story.append(Paragraph("案例摘要", h2_style))
    story.append(Paragraph(
        f"<b><font color='#C00000'>{_pdf_escape(data.get('summary', ''))}</font></b>",
        body_style,
    ))

    story.append(Paragraph("客户背景", h2_style))
    story.append(Paragraph(_pdf_escape(data.get("background", "")), body_style))

    story.append(Paragraph("核心挑战", h2_style))
    for ch in data.get("challenges", []):
        story.append(Paragraph(f"❖ {_pdf_escape(ch)}", body_style))

    story.append(Paragraph("解决方案", h2_style))
    for sol in data.get("solution", []):
        story.append(Paragraph(
            f"<b>【{_pdf_escape(sol['name'])}】</b> {_pdf_escape(sol['desc'])}",
            body_style,
        ))

    story.append(Paragraph("数据成效", h2_style))
    rows = [["指标", "上线前", "上线后", "变化"]]
    for r in data.get("results", []):
        rows.append([r["metric"], r["before"], r["after"], r["change"]])

    tbl = Table(rows, colWidths=[5 * cm, 3 * cm, 3 * cm, 4 * cm])
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), HexColor("#003366")),
        ("TEXTCOLOR", (0, 0), (-1, 0), HexColor("#FFFFFF")),
        ("FONTNAME", (0, 0), (-1, -1), cn_font),
        ("FONTSIZE", (0, 0), (-1, -1), 10),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("GRID", (0, 0), (-1, -1), 0.4, HexColor("#CCCCCC")),
        *[("BACKGROUND", (0, r), (-1, r), HexColor("#F0F4FA"))
          for r in range(2, len(rows), 2)],
    ]))
    story.append(tbl)
    story.append(Spacer(1, 12))

    story.append(Paragraph("客户证言", h2_style))
    story.append(Paragraph(_pdf_escape("「" + data.get("testimonial", "") + "」"), quote_style))
    story.append(Paragraph(f"<font color='#888888'>—— {_pdf_escape(data.get('testimonial_by', ''))}</font>", body_style))

    try:
        doc.build(story)
    except Exception as e:
        return {"error": f"PDF 生成失败: {e}"}
    return {"file": str(output_path), "format": "pdf", "type": "case_study"}


# ============================================================================
# 5. 跟进材料包 (Followup Pack) — Word + PDF
# ============================================================================


def _data_followup_pack_demo():
    return {
        "customer_name": "王总",
        "grade": "A",
        "product_name": "智能客户管理系统",
        "meeting_date": "2026-08-09",
        "meeting_summary": "沟通了客户当前的客户管理痛点，确认需求：线索统一管理、客户画像、销售流程 SOP。客户认可方案价值，决策人在线。",
        "action_items": [
            {"item": "发送方案 + 客户案例", "owner": "我方", "deadline": "2026-08-10",
             "criteria": "客户已读/回复"},
            {"item": "内部评估预算", "owner": "客户", "deadline": "2026-08-11",
             "criteria": "明确答复"},
            {"item": "签约推进", "owner": "我方", "deadline": "2026-08-12",
             "criteria": "完成签约"},
        ],
        "pain_points": ["线索分散", "跟进混乱", "新人上手慢"],
        "solution_highlights": [
            "全渠道线索自动归集，效率提升 80%",
            "360° 客户画像 + 跟进提醒",
            "销售流程 SOP 配置，新人上手缩短 50%",
        ],
        "next_steps": "T+1 发送完整方案，T+2 电话推进签约决策。",
    }


def _build_followup_pack_docx(data, output_path):
    """生成跟进材料包 Word"""
    try:
        from docx import Document
        from docx.shared import RGBColor
    except ImportError:
        return {"error": MISSING_DOCX}

    doc = Document()
    _set_doc_default_font(doc)

    p = doc.add_paragraph()
    p.alignment = 1
    run = p.add_run("跟 进 材 料 包")
    _set_run_font(run, bold=True, size_pt=24, color_rgb=RGBColor(0, 51, 102))

    # 元信息
    info_table = doc.add_table(rows=4, cols=2)
    info_table.style = "Light Grid Accent 1"
    info_rows = [
        ("客户名", data.get("customer_name", "")),
        ("客户分级", f"{data.get('grade', 'A')} 级"),
        ("产品", data.get("product_name", "")),
        ("会议日期", data.get("meeting_date", "")),
    ]
    for i, (k, v) in enumerate(info_rows):
        info_table.cell(i, 0).text = k
        info_table.cell(i, 1).text = v

    doc.add_paragraph("")

    # 会议要点
    doc.add_heading("一、会议要点回顾", level=2)
    doc.add_paragraph(data.get("meeting_summary", ""))

    if data.get("pain_points"):
        doc.add_paragraph("客户痛点：")
        for p in data["pain_points"]:
            doc.add_paragraph(f"• {p}", style="List Bullet")

    if data.get("solution_highlights"):
        doc.add_paragraph("方案要点：")
        for h in data["solution_highlights"]:
            doc.add_paragraph(f"✓ {h}", style="List Bullet")

    # 行动项
    doc.add_heading("二、行动项", level=2)
    rows = [["事项", "责任人", "截止", "达标标准"]]
    for a in data.get("action_items", []):
        rows.append([a["item"], a["owner"], a["deadline"], a["criteria"]])
    _add_word_table(doc, rows)

    # 下一步
    doc.add_heading("三、下一步", level=2)
    p = doc.add_paragraph()
    run = p.add_run(data.get("next_steps", ""))
    _set_run_font(run, bold=True, size_pt=12, color_rgb=RGBColor(0, 51, 102))

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(output_path))
    return {"file": str(output_path), "format": "docx", "type": "followup_pack"}


def _build_followup_pack_pdf(data, output_path):
    """生成跟进材料包 PDF"""
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.lib.units import cm
        from reportlab.lib.colors import HexColor
        from reportlab.platypus import (
            SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
        )
    except ImportError:
        return {"error": MISSING_PDF}

    cn_font = _pdf_register_cn_font()
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    doc = SimpleDocTemplate(
        str(output_path), pagesize=A4,
        leftMargin=2 * cm, rightMargin=2 * cm,
        topMargin=2 * cm, bottomMargin=2 * cm,
    )

    title_style = ParagraphStyle("Title", fontName=cn_font, fontSize=22, leading=28,
                                  textColor=HexColor("#003366"), alignment=1, spaceAfter=12)
    h2_style = ParagraphStyle("H2", fontName=cn_font, fontSize=14, leading=20,
                               textColor=HexColor("#003366"), spaceBefore=10, spaceAfter=4)
    body_style = ParagraphStyle("Body", fontName=cn_font, fontSize=10, leading=15,
                                 textColor=HexColor("#222222"), spaceAfter=4)
    cell_style = ParagraphStyle("Cell", fontName=cn_font, fontSize=9, leading=12, spaceAfter=0)
    header_style = ParagraphStyle("CellHeader", fontName=cn_font, fontSize=9.5, leading=12,
                                   textColor=HexColor("#FFFFFF"), spaceAfter=0)

    story = []
    story.append(Paragraph("跟进材料包", title_style))

    # 元信息
    info_rows = [
        ["客户名", data.get("customer_name", "")],
        ["客户分级", f"{data.get('grade', 'A')} 级"],
        ["产品", data.get("product_name", "")],
        ["会议日期", data.get("meeting_date", "")],
    ]
    info_data = [[Paragraph(_pdf_escape(k), cell_style), Paragraph(_pdf_escape(v), cell_style)]
                 for k, v in info_rows]
    info_table = Table(info_data, colWidths=[3 * cm, 13 * cm])
    info_table.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), cn_font),
        ("FONTSIZE", (0, 0), (-1, -1), 10),
        ("BACKGROUND", (0, 0), (0, -1), HexColor("#E6EEF5")),
        ("GRID", (0, 0), (-1, -1), 0.4, HexColor("#CCCCCC")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    story.append(info_table)
    story.append(Spacer(1, 12))

    # 会议要点
    story.append(Paragraph("一、会议要点回顾", h2_style))
    story.append(Paragraph(_pdf_escape(data.get("meeting_summary", "")), body_style))
    if data.get("pain_points"):
        story.append(Paragraph("<b>客户痛点：</b>", body_style))
        for p in data["pain_points"]:
            story.append(Paragraph(f"• {_pdf_escape(p)}", body_style))
    if data.get("solution_highlights"):
        story.append(Paragraph("<b>方案要点：</b>", body_style))
        for h in data["solution_highlights"]:
            story.append(Paragraph(f"✓ {_pdf_escape(h)}", body_style))

    # 行动项
    story.append(Paragraph("二、行动项", h2_style))
    rows = [["事项", "责任人", "截止", "达标标准"]]
    for a in data.get("action_items", []):
        rows.append([a["item"], a["owner"], a["deadline"], a["criteria"]])
    data_rows = []
    for ri, row in enumerate(rows):
        new_row = []
        for c in row:
            style = header_style if ri == 0 else cell_style
            new_row.append(Paragraph(_pdf_escape(c) or " ", style))
        data_rows.append(new_row)
    tbl = Table(data_rows, colWidths=[6 * cm, 2.5 * cm, 3 * cm, 4.5 * cm])
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), HexColor("#003366")),
        ("TEXTCOLOR", (0, 0), (-1, 0), HexColor("#FFFFFF")),
        ("FONTNAME", (0, 0), (-1, -1), cn_font),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("GRID", (0, 0), (-1, -1), 0.4, HexColor("#CCCCCC")),
        *[("BACKGROUND", (0, r), (-1, r), HexColor("#F0F4FA"))
          for r in range(2, len(rows), 2)],
    ]))
    story.append(tbl)
    story.append(Spacer(1, 12))

    story.append(Paragraph("三、下一步", h2_style))
    story.append(Paragraph(
        f"<b><font color='#003366'>{_pdf_escape(data.get('next_steps', ''))}</font></b>",
        body_style,
    ))

    try:
        doc.build(story)
    except Exception as e:
        return {"error": f"PDF 生成失败: {e}"}
    return {"file": str(output_path), "format": "pdf", "type": "followup_pack"}


# ============================================================================
# 统一入口：generate()
# ============================================================================


def _safe_build(fn, data, out_path):
    """把「输入数据缺字段」类异常转为 error 结果（v5.0：兑现不抛异常契约）。

    构建阶段抛错时文档尚未落盘，不会残留半成品文件。
    """
    try:
        return fn(data, out_path)
    except (KeyError, TypeError, IndexError, ValueError) as e:
        return {"error": "输入数据缺少必要字段或格式错误: %s: %s" % (type(e).__name__, e)}
    except OSError as e:
        return {"error": "写入输出文件失败: %s" % e}


def generate(material_type, data, output_dir, name_prefix=None):
    """统一材料生成入口。

    material_type: "proposal" | "quotation" | "brochure" | "case_study" | "followup_pack"
    data: dict 客户/产品/会议信息
    output_dir: 输出目录
    name_prefix: 文件名前缀（默认用 customer_name）
    """
    if not isinstance(data, dict):
        return {"error": "data 必须是 JSON 对象（dict），收到 %s" % type(data).__name__}
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    prefix = name_prefix or _safe_filename(data.get("customer_name", "未命名"))
    results = []

    if material_type == "proposal":
        results.append(_safe_build(_build_proposal_docx, data,
                                   output_dir / f"{prefix}-方案书.docx"))
        results.append(_safe_build(_build_proposal_pptx, data,
                                   output_dir / f"{prefix}-方案书.pptx"))
    elif material_type == "quotation":
        results.append(_safe_build(_build_quotation_docx, data,
                                   output_dir / f"{prefix}-报价单.docx"))
        results.append(_safe_build(_build_quotation_pdf, data,
                                   output_dir / f"{prefix}-报价单.pdf"))
        results.append(_safe_build(_build_quotation_xlsx, data,
                                   output_dir / f"{prefix}-报价单.xlsx"))
    elif material_type == "brochure":
        results.append(_safe_build(_build_brochure_pptx, data,
                                   output_dir / f"{prefix}-产品介绍.pptx"))
    elif material_type == "case_study":
        results.append(_safe_build(_build_case_study_pptx, data,
                                   output_dir / f"{prefix}-案例分享.pptx"))
        results.append(_safe_build(_build_case_study_pdf, data,
                                   output_dir / f"{prefix}-案例分享.pdf"))
    elif material_type == "followup_pack":
        results.append(_safe_build(_build_followup_pack_docx, data,
                                   output_dir / f"{prefix}-跟进材料包.docx"))
        results.append(_safe_build(_build_followup_pack_pdf, data,
                                   output_dir / f"{prefix}-跟进材料包.pdf"))
    else:
        return {"error": f"未知材料类型: {material_type}"}

    return {"results": results, "count": len(results)}


# ============================================================================
# CLI
# ============================================================================


DEMO_DATA_FUNCS = {
    "proposal": _data_proposal_demo,
    "quotation": _data_quotation_demo,
    "brochure": _data_brochure_demo,
    "case_study": _data_case_study_demo,
    "followup_pack": _data_followup_pack_demo,
}


def _save_to_crm(crm_path, customer_name, material_type, result):
    """把材料生成记录沉淀到客户档案时间线（延迟 import）。"""
    try:
        import customer_tracker
    except ImportError:
        print("错误: 找不到 customer_tracker 模块（应与本脚本同目录）", file=sys.stderr)
        return 2
    ok_files = [r.get("file", "?") for r in result.get("results", []) if "error" not in r]
    _, err = customer_tracker.upsert_event(
        crm_path, customer_name,
        {"type": "materials",
         "summary": "材料生成[%s]: %d 个文件" % (material_type, len(ok_files)),
         "details": {"files": ok_files, "material_type": material_type}})
    if err:
        print("写入客户档案失败: %s" % err, file=sys.stderr)
        return 2
    print(f"已沉淀到客户档案: {customer_name}", file=sys.stderr)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="客户材料生成器（v2.0）：方案书/报价单/产品介绍/案例分享/跟进材料包",
    )
    parser.add_argument("--type", choices=list(DEMO_DATA_FUNCS.keys()), required=True,
                        help="材料类型")
    parser.add_argument("--input", help="输入数据 JSON 文件（缺省用 demo）")
    parser.add_argument("--output", "-o", help="输出目录", default="exports")
    parser.add_argument("--name", help="文件名前缀（缺省用数据中的 customer_name）")
    parser.add_argument("--demo", action="store_true", help="使用内置示例数据")
    parser.add_argument("--save-customer", dest="save_customer",
                        help="把生成记录沉淀到客户档案时间线（crm/customers.json）")
    parser.add_argument("--crm", default=os.path.join("crm", "customers.json"),
                        help="客户库路径（默认 crm/customers.json）")
    args = parser.parse_args(argv)

    if args.input:
        try:
            with open(args.input, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, json.JSONDecodeError) as e:
            print(f"输入文件错误: {e}", file=sys.stderr)
            return 2
    elif args.demo:
        data = DEMO_DATA_FUNCS[args.type]()
    else:
        print("错误: 必须提供 --input 或 --demo", file=sys.stderr)
        return 2

    result = generate(args.type, data, args.output, name_prefix=args.name)
    if "error" in result:
        print(f"❌ {result['error']}", file=sys.stderr)
        return 2

    for r in result["results"]:
        if "error" in r:
            print(f"❌ {r['error']}")
        else:
            fmt = r.get("format", "?").upper()
            file_path = r.get("file", "?")
            extra = ""
            if "slides" in r:
                extra = f" ({r['slides']} 张幻灯片)"
            print(f"✅ {fmt}: {file_path}{extra}")
    if args.save_customer:
        if args.demo:
            print("提示: 演示模式不写入客户档案", file=sys.stderr)
            return 0
        rc = _save_to_crm(args.crm, args.save_customer, args.type, result)
        if rc:
            return rc
    return 0


if __name__ == "__main__":
    sys.exit(main())