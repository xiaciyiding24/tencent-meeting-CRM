# -*- coding: utf-8 -*-
"""多格式报告导出模块（export_reports.py，v1.0）

把 infer_customer / score_meeting / followup_plan 的输出渲染为：
  - Word (.docx)  会议纪要 / 客户画像 / 跟进计划 / 考核报告（真表格 + 双字体 + 斑马纹）
  - PDF  (.pdf)   基于 reportlab，支持中文字体
  - Excel (.xlsx) 考核分数表 / 团队排名表（列宽自适应 + 斑马纹 + 冻结表头）
  - PPT  (.pptx)  销售复盘（4 维评分 + 雷达图 + 改进建议）

设计要点：
- 所有格式的中文都用双字体（ASCII + EastAsia），避免显示为方块
- 所有表格都用真表格 API（非文本拼接）
- 字体优先级：Microsoft YaHei / SimHei（中文标题）+ 宋体（中文正文）
- 缺失依赖时返回 {"error": "..."}，不抛异常
"""
import argparse
import json
import os
import re
import sys
from datetime import datetime as _dt
from pathlib import Path


# 兼容旧代码中的 datetime.now() 调用
datetime = _dt
datetime_now = _dt.now


try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass


# ── 字体常量 ──
CN_TITLE_FONT = "Microsoft YaHei"   # 标题用雅黑
CN_BODY_FONT = "宋体"                # 正文用宋体
EN_FONT = "Arial"                    # 英文/数字用 Arial


# ============= Word 导出 =============

def export_hint_to_word(card_text, output_path, title="会中实时提示卡"):
    """把 infer_customer.py 输出的提示卡导出为 Word 文档"""
    try:
        from docx import Document
        from docx.shared import Pt, RGBColor
        from docx.oxml.ns import qn
        from docx.oxml import OxmlElement
    except ImportError:
        return {"error": "需要安装 python-docx: pip install python-docx"}

    doc = Document()
    _set_doc_default_font(doc)

    # 标题
    p = doc.add_heading(title, level=1)
    _add_para_spacing(p, before=0, after=12)

    # 时间戳
    p = doc.add_paragraph(f"生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}")
    p.alignment = 1  # 居中
    p_run = p.runs[0]
    _set_run_font(p_run, size_pt=9, color_rgb=RGBColor(128, 128, 128))

    # 解析提示卡文本
    sections = _parse_hint_card(card_text)
    for section in sections:
        if section["type"] == "heading":
            p = doc.add_heading(section["text"], level=2)
            _add_para_spacing(p, before=8, after=4)
        elif section["type"] == "sub":
            p = doc.add_paragraph()
            run = p.add_run(section["text"])
            _set_run_font(run, bold=True, size_pt=11, color_rgb=RGBColor(0, 51, 102))
        elif section["type"] == "bullet":
            p = doc.add_paragraph(section["text"], style="List Bullet")
            _add_para_spacing(p, before=0, after=2)
        elif section["type"] == "text":
            p = doc.add_paragraph(section["text"])
            _add_para_spacing(p, before=0, after=2)
        elif section["type"] == "warning":
            # 警告框（红色 + 浅红底）
            p = doc.add_paragraph(section["text"])
            _add_para_spacing(p, before=4, after=4)
            for run in p.runs:
                _set_run_font(run, bold=True, size_pt=11, color_rgb=RGBColor(192, 0, 0))

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(output_path))
    return {"file": str(output_path), "format": "docx", "type": "hint"}


def export_score_to_word(report_text, output_path, title="销售会议考核报告", metrics=None):
    """把 score_meeting.py 的报告导出为 Word"""
    try:
        from docx import Document
        from docx.shared import Pt, RGBColor
        from docx.oxml.ns import qn
        from docx.oxml import OxmlElement
    except ImportError:
        return {"error": "需要安装 python-docx: pip install python-docx"}

    doc = Document()
    _set_doc_default_font(doc)

    p = doc.add_heading(title, level=1)
    _add_para_spacing(p, before=0, after=8)

    p = doc.add_paragraph(f"生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}")
    p.alignment = 1
    p_run = p.runs[0]
    _set_run_font(p_run, size_pt=9, color_rgb=RGBColor(128, 128, 128))

    # 优先用结构化 metrics 渲染（更准确）
    if metrics:
        _render_score_in_word(doc, metrics)
    else:
        # Fallback: 解析文本
        sections = _parse_score_report(report_text)
        for section in sections:
            if section["type"] == "heading":
                doc.add_heading(section["text"], level=2)
            elif section["type"] == "text":
                doc.add_paragraph(section["text"])
            elif section["type"] == "bullet":
                doc.add_paragraph(section["text"], style="List Bullet")

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(output_path))
    return {"file": str(output_path), "format": "docx", "type": "score"}


def export_followup_to_word(plan_text, output_path, title="客户跟进计划",
                              grade="A", name="", product="", meeting_date=None):
    """把 followup_plan.py 的计划导出为 Word"""
    try:
        from docx import Document
        from docx.shared import Pt, RGBColor
        from docx.oxml.ns import qn
        from docx.oxml import OxmlElement
    except ImportError:
        return {"error": "需要安装 python-docx: pip install python-docx"}

    doc = Document()
    _set_doc_default_font(doc)

    p = doc.add_heading(title, level=1)
    _add_para_spacing(p, before=0, after=8)

    # 元信息
    info_table = doc.add_table(rows=4, cols=2)
    info_table.style = "Light Grid Accent 1"
    rows = [
        ("客户名", name or "未指定"),
        ("客户分级", f"{grade} 级"),
        ("产品", product or "未指定"),
        ("会议日期", str(meeting_date) if meeting_date else datetime.now().strftime("%Y-%m-%d")),
    ]
    for i, (k, v) in enumerate(rows):
        cell_k = info_table.cell(i, 0)
        cell_k.text = k
        _set_cell_bold(cell_k, color=RGBColor(0, 51, 102))
        cell_v = info_table.cell(i, 1)
        cell_v.text = v

    doc.add_paragraph("")  # 空行

    # 解析计划文本中的表格
    sections = _parse_followup_plan(plan_text)
    for section in sections:
        if section["type"] == "table":
            _add_word_table(doc, section["rows"], header_color="003366")
        elif section["type"] == "text":
            doc.add_paragraph(section["text"])

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(output_path))
    return {"file": str(output_path), "format": "docx", "type": "followup"}


# ============= PDF 导出 =============

def export_hint_to_pdf(card_text, output_path, title="会中实时提示卡"):
    """把提示卡导出为 PDF"""
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.lib.units import cm
        from reportlab.lib.colors import HexColor
        from reportlab.platypus import (
            SimpleDocTemplate, Paragraph, Spacer
        )
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    except ImportError:
        return {"error": "需要安装 reportlab: pip install reportlab"}

    # 注册中文字体
    try:
        pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
        cn_font = "STSong-Light"
    except Exception:
        cn_font = "Helvetica"

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    doc = SimpleDocTemplate(
        str(output_path), pagesize=A4,
        leftMargin=2*cm, rightMargin=2*cm,
        topMargin=2*cm, bottomMargin=2*cm,
    )

    styles = {
        "title": ParagraphStyle("Title", fontName=cn_font, fontSize=18, leading=24,
                                 textColor=HexColor("#003366"), spaceAfter=12, alignment=1),
        "h2": ParagraphStyle("H2", fontName=cn_font, fontSize=13, leading=18,
                              textColor=HexColor("#003366"), spaceBefore=10, spaceAfter=4),
        "body": ParagraphStyle("Body", fontName=cn_font, fontSize=10.5, leading=15,
                                textColor=HexColor("#222222"), spaceAfter=2),
        "warning": ParagraphStyle("Warning", fontName=cn_font, fontSize=10.5, leading=15,
                                   textColor=HexColor("#C00000"), spaceAfter=4),
        "meta": ParagraphStyle("Meta", fontName=cn_font, fontSize=9, leading=12,
                                textColor=HexColor("#888888"), alignment=1, spaceAfter=12),
    }

    story = []
    story.append(Paragraph(_pdf_escape(title), styles["title"]))
    story.append(Paragraph(f"生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}", styles["meta"]))

    sections = _parse_hint_card(card_text)
    for section in sections:
        if section["type"] == "heading":
            story.append(Paragraph(_pdf_escape(section["text"]), styles["h2"]))
        elif section["type"] in ("sub", "text", "warning"):
            style = styles["warning"] if section["type"] == "warning" else styles["body"]
            story.append(Paragraph(_pdf_escape(section["text"]), style))
        elif section["type"] == "bullet":
            story.append(Paragraph("• " + _pdf_escape(section["text"]), styles["body"]))

    try:
        doc.build(story)
    except Exception as e:
        return {"error": f"PDF 生成失败: {e}"}

    return {"file": str(output_path), "format": "pdf", "type": "hint"}


def export_score_to_pdf(report_text, output_path, title="销售会议考核报告", metrics=None):
    """把考核报告导出为 PDF"""
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.lib.units import cm
        from reportlab.lib.colors import HexColor
        from reportlab.platypus import (
            SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
        )
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    except ImportError:
        return {"error": "需要安装 reportlab: pip install reportlab"}

    try:
        pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
        cn_font = "STSong-Light"
    except Exception:
        cn_font = "Helvetica"

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    doc = SimpleDocTemplate(
        str(output_path), pagesize=A4,
        leftMargin=2*cm, rightMargin=2*cm,
        topMargin=2*cm, bottomMargin=2*cm,
    )

    title_style = ParagraphStyle("Title", fontName=cn_font, fontSize=18, leading=24,
                                  textColor=HexColor("#003366"), alignment=1, spaceAfter=12)
    h2_style = ParagraphStyle("H2", fontName=cn_font, fontSize=13, leading=18,
                               textColor=HexColor("#003366"), spaceBefore=10, spaceAfter=4)
    body_style = ParagraphStyle("Body", fontName=cn_font, fontSize=10, leading=15,
                                 textColor=HexColor("#222222"), spaceAfter=2)
    meta_style = ParagraphStyle("Meta", fontName=cn_font, fontSize=9, leading=12,
                                 textColor=HexColor("#888888"), alignment=1, spaceAfter=12)

    story = []
    story.append(Paragraph(_pdf_escape(title), title_style))
    story.append(Paragraph(f"生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}", meta_style))

    if metrics:
        story.extend(_build_score_pdf_story(metrics, cn_font, h2_style, body_style))
    else:
        sections = _parse_score_report(report_text)
        for section in sections:
            if section["type"] == "heading":
                story.append(Paragraph(_pdf_escape(section["text"]), h2_style))
            elif section["type"] == "text":
                story.append(Paragraph(_pdf_escape(section["text"]), body_style))
            elif section["type"] == "bullet":
                story.append(Paragraph("• " + _pdf_escape(section["text"]), body_style))

    try:
        doc.build(story)
    except Exception as e:
        return {"error": f"PDF 生成失败: {e}"}

    return {"file": str(output_path), "format": "pdf", "type": "score"}


def export_followup_to_pdf(plan_text, output_path, title="客户跟进计划", **kwargs):
    """把跟进计划导出为 PDF"""
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.lib.units import cm
        from reportlab.lib.colors import HexColor
        from reportlab.platypus import (
            SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
        )
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    except ImportError:
        return {"error": "需要安装 reportlab: pip install reportlab"}

    try:
        pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
        cn_font = "STSong-Light"
    except Exception:
        cn_font = "Helvetica"

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    doc = SimpleDocTemplate(
        str(output_path), pagesize=A4,
        leftMargin=2*cm, rightMargin=2*cm,
        topMargin=2*cm, bottomMargin=2*cm,
    )

    title_style = ParagraphStyle("Title", fontName=cn_font, fontSize=18, leading=24,
                                  textColor=HexColor("#003366"), alignment=1, spaceAfter=12)
    h2_style = ParagraphStyle("H2", fontName=cn_font, fontSize=13, leading=18,
                               textColor=HexColor("#003366"), spaceBefore=10, spaceAfter=4)
    body_style = ParagraphStyle("Body", fontName=cn_font, fontSize=10, leading=15,
                                 textColor=HexColor("#222222"), spaceAfter=2)
    cell_style = ParagraphStyle("Cell", fontName=cn_font, fontSize=9, leading=12, spaceAfter=0)
    header_style = ParagraphStyle("CellHeader", fontName=cn_font, fontSize=9.5, leading=12,
                                   textColor=HexColor("#FFFFFF"), spaceAfter=0)

    story = []
    story.append(Paragraph(_pdf_escape(title), title_style))

    sections = _parse_followup_plan(plan_text)
    for section in sections:
        if section["type"] == "table":
            story.append(_build_pdf_table(section["rows"], cn_font, cell_style, header_style))
            story.append(Spacer(1, 8))
        elif section["type"] == "text":
            story.append(Paragraph(_pdf_escape(section["text"]), body_style))

    try:
        doc.build(story)
    except Exception as e:
        return {"error": f"PDF 生成失败: {e}"}

    return {"file": str(output_path), "format": "pdf", "type": "followup"}


# ============= Excel 导出 =============

def export_score_to_excel(metrics_list, output_path):
    """把考核结果导出为 Excel（单人或团队）

    metrics_list: list[dict] 每个 dict 是 score_meeting.evaluate() 的输出
    """
    try:
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    except ImportError:
        return {"error": "需要安装 openpyxl: pip install openpyxl"}

    if isinstance(metrics_list, dict):
        metrics_list = [metrics_list]

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "考核结果"

    headers = ["销售", "日期", "产品", "总分", "等级", "会前", "会中", "会后", "结果",
               "红线违规", "扣分", "改进项", "成交金额"]
    for col_idx, h in enumerate(headers, start=1):
        cell = ws.cell(1, col_idx, h)
        cell.font = Font(name=EN_FONT, size=11, bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="003366")
        cell.alignment = Alignment(horizontal="center", vertical="center")

    # 等级颜色
    grade_color = {
        "S": "FFD700", "A": "4CAF50", "B": "8BC34A",
        "C": "FFC107", "D": "F44336",
    }

    for ri, m in enumerate(metrics_list, start=2):
        dims = m.get("dimensions", {})
        row_data = [
            m.get("salesperson", ""),
            m.get("meeting_date", ""),
            m.get("product", ""),
            m.get("total", 0),
            m.get("grade", ""),
            dims.get("pre", {}).get("score", 0),
            dims.get("during", {}).get("score", 0),
            dims.get("post", {}).get("score", 0),
            dims.get("result", {}).get("score", 0),
            m.get("redline_violations", 0),
            m.get("redline_deduction", 0),
            "、".join(m.get("suggestions", [])) or "—",
            m.get("order_amount", 0),
        ]
        for ci, v in enumerate(row_data, start=1):
            cell = ws.cell(ri, ci, v)
            cell.font = Font(name=EN_FONT, size=10)
            cell.alignment = Alignment(horizontal="center" if ci not in (3, 12) else "left",
                                        vertical="center", wrap_text=True)
            # 等级列染色
            if ci == 5 and v in grade_color:
                cell.fill = PatternFill("solid", fgColor=grade_color[v])
                cell.font = Font(name=EN_FONT, size=10, bold=True, color="FFFFFF")
            # 斑马纹
            elif ri % 2 == 0:
                cell.fill = PatternFill("solid", fgColor="F0F4FA")

    # 列宽
    col_widths = [10, 12, 18, 8, 8, 8, 8, 8, 8, 10, 8, 20, 12]
    from openpyxl.utils import get_column_letter
    for ci, w in enumerate(col_widths, start=1):
        ws.column_dimensions[get_column_letter(ci)].width = w

    # 冻结表头
    ws.freeze_panes = "A2"
    ws.row_dimensions[1].height = 26
    for r in range(2, len(metrics_list) + 2):
        ws.row_dimensions[r].height = 24

    # 边框
    side = Side(border_style="thin", color="CCCCCC")
    border = Border(left=side, right=side, top=side, bottom=side)
    for row in ws.iter_rows(min_row=1, max_row=len(metrics_list)+1, min_col=1, max_col=len(headers)):
        for cell in row:
            cell.border = border

    # 团队排名（如果有多个）
    if len(metrics_list) > 1:
        _add_team_ranking_sheet(wb, metrics_list)

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(output_path))
    return {"file": str(output_path), "format": "xlsx", "rows": len(metrics_list)}


def export_followup_to_excel(plan_data, output_path):
    """把跟进计划导出为 Excel（按客户/触点分 sheet）"""
    try:
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
        from openpyxl.utils import get_column_letter
    except ImportError:
        return {"error": "需要安装 openpyxl: pip install openpyxl"}

    if isinstance(plan_data, dict):
        plan_data = [plan_data]

    wb = openpyxl.Workbook()
    # 删除默认 sheet
    wb.remove(wb.active)

    side = Side(border_style="thin", color="CCCCCC")
    border = Border(left=side, right=side, top=side, bottom=side)

    for plan in plan_data:
        name = plan.get("name", "未命名")
        grade = plan.get("grade", "")
        product = plan.get("product", "")
        meeting_date = plan.get("meeting_date", "")
        touchpoints = plan.get("touchpoints", [])

        # sheet 名最长 31 字符
        sheet_name = re.sub(r'[\\/*?:\[\]]', '_', name)[:31]
        ws = wb.create_sheet(sheet_name)

        # 元信息
        ws.cell(1, 1, "客户")
        ws.cell(1, 2, name)
        ws.cell(2, 1, "分级")
        ws.cell(2, 2, f"{grade} 级")
        ws.cell(3, 1, "产品")
        ws.cell(3, 2, product)
        ws.cell(4, 1, "会议日期")
        ws.cell(4, 2, meeting_date)
        for r in range(1, 5):
            ws.cell(r, 1).font = Font(name=EN_FONT, size=11, bold=True, color="FFFFFF")
            ws.cell(r, 1).fill = PatternFill("solid", fgColor="003366")
            ws.cell(r, 1).alignment = Alignment(horizontal="center", vertical="center")
            ws.cell(r, 2).font = Font(name=EN_FONT, size=11)
            ws.cell(r, 2).alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)

        # 表头（触点表）
        start_row = 6
        headers = ["触点", "日期", "目标", "话术要点", "达标标准"]
        for ci, h in enumerate(headers, start=1):
            cell = ws.cell(start_row, ci, h)
            cell.font = Font(name=EN_FONT, size=11, bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="003366")
            cell.alignment = Alignment(horizontal="center", vertical="center")

        # 数据
        for ri, tp in enumerate(touchpoints, start=start_row + 1):
            for ci, key in enumerate(["code", "date_str", "goal", "script", "criteria"], start=1):
                cell = ws.cell(ri, ci, tp.get(key, ""))
                cell.font = Font(name=EN_FONT, size=10)
                cell.alignment = Alignment(
                    horizontal="left" if ci in (4,) else "center",
                    vertical="center", wrap_text=True
                )
                if ri % 2 == 0:
                    cell.fill = PatternFill("solid", fgColor="F0F4FA")

        # 列宽
        col_widths = [8, 14, 16, 40, 16]
        for ci, w in enumerate(col_widths, start=1):
            ws.column_dimensions[get_column_letter(ci)].width = w

        # 冻结
        ws.freeze_panes = f"A{start_row + 1}"
        ws.row_dimensions[start_row].height = 24
        for r in range(start_row + 1, start_row + 1 + len(touchpoints)):
            ws.row_dimensions[r].height = 32

        # 边框
        for row in ws.iter_rows(min_row=start_row,
                                  max_row=start_row + len(touchpoints),
                                  min_col=1, max_col=len(headers)):
            for cell in row:
                cell.border = border

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(output_path))
    return {"file": str(output_path), "format": "xlsx", "sheets": len(plan_data)}


# ============= PPT 导出 =============

def export_score_to_ppt(metrics, output_path, title="销售会议复盘"):
    """把考核结果导出为 PPT（4 维评分 + 改进建议）"""
    try:
        from pptx import Presentation
        from pptx.util import Inches, Pt
        from pptx.dml.color import RGBColor
        from pptx.enum.text import PP_ALIGN
        from pptx.chart.data import CategoryChartData
        from pptx.enum.chart import XL_CHART_TYPE
    except ImportError:
        return {"error": "需要安装 python-pptx: pip install python-pptx"}

    if isinstance(metrics, list):
        if not metrics:
            # 修复 BUG-001：空列表直接报错而非崩溃
            return {"error": "metrics 列表为空，无法导出 PPT"}
        if len(metrics) == 1:
            metrics = metrics[0]
        else:
            # 团队模式：取平均
            avg_metrics = _average_metrics(metrics)
            metrics = avg_metrics

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)

    # 1. 封面
    _ppt_cover(prs, title,
               f"销售：{metrics.get('salesperson', '未命名')} | 日期：{metrics.get('meeting_date', '未知')}",
               tmpl=PPT_BUSINESS)

    # 2. 总分 + 等级
    _ppt_score_slide(prs, metrics, tmpl=PPT_BUSINESS)

    # 3. 4 维评分（柱状图）
    _ppt_dimensions_slide(prs, metrics, tmpl=PPT_BUSINESS)

    # 4. 改进建议
    _ppt_suggestions_slide(prs, metrics, tmpl=PPT_BUSINESS)

    # 5. 结束页
    _ppt_ending(prs, metrics.get("salesperson", "销售复盘"), tmpl=PPT_BUSINESS)

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(output_path))
    return {"file": str(output_path), "format": "pptx", "slides": len(prs.slides)}


def export_hint_to_ppt(card_text, output_path, title="会中实时提示卡"):
    """把提示卡导出为 PPT（多张幻灯片）"""
    try:
        from pptx import Presentation
        from pptx.util import Inches, Pt
        from pptx.dml.color import RGBColor
        from pptx.enum.text import PP_ALIGN
    except ImportError:
        return {"error": "需要安装 python-pptx: pip install python-pptx"}

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)

    _ppt_cover(prs, title, f"生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}",
               tmpl=PPT_BUSINESS)

    sections = _parse_hint_card(card_text)
    current_slide = prs.slides.add_slide(prs.slide_layouts[6])
    _ppt_add_title(current_slide, "客户分析", tmpl=PPT_BUSINESS)

    items = []
    for section in sections:
        if section["type"] == "heading":
            if items:
                _ppt_add_bullets(current_slide, items, tmpl=PPT_BUSINESS)
                items = []
            current_slide = prs.slides.add_slide(prs.slide_layouts[6])
            _ppt_add_title(current_slide, section["text"], tmpl=PPT_BUSINESS)
        else:
            items.append(section["text"])

    if items:
        _ppt_add_bullets(current_slide, items, tmpl=PPT_BUSINESS)

    _ppt_ending(prs, "CRM 销售支持", tmpl=PPT_BUSINESS)

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(output_path))
    return {"file": str(output_path), "format": "pptx", "slides": len(prs.slides)}


# ============= 内部辅助 =============

# PPT 模板
PPT_BUSINESS = {
    "title_size": 32, "body_size": 16,
    "accent_rgb": (0, 51, 102), "secondary_rgb": (240, 244, 250),
    "title_font": CN_TITLE_FONT, "body_font": CN_BODY_FONT,
}


def _set_doc_default_font(doc):
    """为 Word 文档设置默认中文字体"""
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement
    from docx.shared import Pt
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

    # 标题样式
    for h_idx, h_size, h_color in [(1, 18, (0, 51, 102)), (2, 14, (0, 51, 102)),
                                     (3, 12, (51, 51, 51))]:
        try:
            heading_style = doc.styles[f"Heading {h_idx}"]
            from docx.shared import RGBColor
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


def _set_run_font(run, size_pt=None, bold=None, color_rgb=None):
    """为 run 设置完整字体（ASCII + EastAsia 双字体）"""
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement
    from docx.shared import Pt
    if size_pt is not None:
        run.font.size = Pt(size_pt)
    if bold is not None:
        run.font.bold = bold
    if color_rgb is not None:
        run.font.color.rgb = color_rgb
    run.font.name = EN_FONT
    # 东亚字体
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


def _add_para_spacing(paragraph, before=0, after=0):
    """设置段落间距（pt）"""
    from docx.shared import Pt
    pf = paragraph.paragraph_format
    if before:
        pf.space_before = Pt(before)
    if after:
        pf.space_after = Pt(after)


def _set_cell_bold(cell, color=None):
    """设置单元格加粗 + 颜色"""
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement
    for p in cell.paragraphs:
        for run in p.runs:
            run.bold = True
            if color is not None:
                run.font.color.rgb = color
            _set_run_font(run, color_rgb=color)


def _set_cell_bg(cell, hex_color):
    """设置单元格底色"""
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement
    try:
        tcPr = cell._tc.get_or_add_tcPr()
        for sh in tcPr.findall(qn("w:shd")):
            tcPr.remove(sh)
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:color"), "auto")
        shd.set(qn("w:fill"), hex_color)
        tcPr.append(shd)
    except Exception:
        pass


def _add_word_table(doc, rows, header_color="003366"):
    """添加 Word 真表格（v1.0 双字体 + 斑马纹）"""
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement
    from docx.shared import Pt, RGBColor
    if not rows:
        return
    n_cols = max(len(r) for r in rows)
    rows = [r + [""] * (n_cols - len(r)) for r in rows]
    n_rows = len(rows)

    table = doc.add_table(rows=n_rows, cols=n_cols)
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
                _set_cell_bg(cell, header_color)
            elif ri % 2 == 0:
                _set_cell_bg(cell, "F0F4FA")


def _render_score_in_word(doc, metrics):
    """把 metrics 渲染到 Word"""
    from docx.shared import RGBColor

    p = doc.add_paragraph()
    run = p.add_run(f"销售：{metrics.get('salesperson', '未命名')}")
    _set_run_font(run, bold=True, size_pt=12)
    p.add_run(f"   日期：{metrics.get('meeting_date', '未知')}   产品：{metrics.get('product', '未填写')}")

    # 总分
    total = metrics.get("total", 0)
    grade = metrics.get("grade", "")
    p = doc.add_paragraph()
    run = p.add_run(f"总分：{total}  ")
    _set_run_font(run, bold=True, size_pt=14, color_rgb=RGBColor(0, 51, 102))
    run2 = p.add_run(f"等级：{grade}")
    _set_run_font(run2, bold=True, size_pt=14,
                   color_rgb=RGBColor(0, 102, 0) if grade in ("S", "A") else
                            RGBColor(192, 0, 0) if grade in ("C", "D") else
                            RGBColor(255, 153, 0))

    # 红线
    violations = metrics.get("redline_violations", 0)
    deduction = metrics.get("redline_deduction", 0)
    if violations > 0:
        p = doc.add_paragraph()
        run = p.add_run(f"⚠ 红线违规 {violations} 次（扣分 {deduction}）")
        _set_run_font(run, bold=True, color_rgb=RGBColor(192, 0, 0))

    # 维度表格
    doc.add_heading("维度明细", level=2)
    dim_labels = {"pre": "会前准备", "during": "会中表现",
                  "post": "会后跟进", "result": "结果产出"}
    rows = [["维度", "子分", "权重", "进度"]]
    dims = metrics.get("dimensions", {})
    for key, label in dim_labels.items():
        if key in dims:
            d = dims[key]
            score = d.get("score", 0)
            weight = d.get("weight", 0)
            bar_filled = int(score / 100 * 20)
            bar = "█" * bar_filled + "░" * (20 - bar_filled)
            rows.append([label, f"{score:.1f}", f"{int(weight*100)}%", bar])

    _add_word_table(doc, rows)

    # 改进建议
    suggestions = metrics.get("suggestions", [])
    if suggestions:
        doc.add_heading("改进建议", level=2)
        for key in suggestions:
            p = doc.add_paragraph(f"[{key}] {_SUGGESTION_TEXT.get(key, '')}",
                                   style="List Bullet")

    if metrics.get("compliance_training"):
        p = doc.add_paragraph()
        run = p.add_run("提示：红线违规 ≥3 次，建议安排合规培训")
        _set_run_font(run, bold=True, color_rgb=RGBColor(192, 0, 0))


_SUGGESTION_TEXT = {
    "pre": "提前 24h 发正式会议通知，资料齐全，提前 1 天再确认",
    "during": "多用开放式提问挖需求（目标 ≥5 个），让客户发言占比保持 30-50%",
    "post": "会后 2h 内发感谢+纪要，按客户分级执行跟进节奏",
    "result": "复盘未推进原因，下次带明确成交目标",
}


def _add_team_ranking_sheet(wb, metrics_list):
    """在同一个 wb 添加团队排名 sheet"""
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter

    sorted_m = sorted(metrics_list, key=lambda m: m.get("total", 0), reverse=True)
    ws = wb.create_sheet("团队排名")

    headers = ["排名", "销售", "总分", "等级", "会前", "会中", "会后", "结果", "红线"]
    for col_idx, h in enumerate(headers, start=1):
        cell = ws.cell(1, col_idx, h)
        cell.font = Font(name=EN_FONT, size=11, bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="003366")
        cell.alignment = Alignment(horizontal="center", vertical="center")

    grade_color = {"S": "FFD700", "A": "4CAF50", "B": "8BC34A",
                   "C": "FFC107", "D": "F44336"}
    for ri, m in enumerate(sorted_m, start=2):
        rank = ri - 1
        dims = m.get("dimensions", {})
        row_data = [
            rank, m.get("salesperson", ""), m.get("total", 0), m.get("grade", ""),
            dims.get("pre", {}).get("score", 0),
            dims.get("during", {}).get("score", 0),
            dims.get("post", {}).get("score", 0),
            dims.get("result", {}).get("score", 0),
            m.get("redline_violations", 0),
        ]
        for ci, v in enumerate(row_data, start=1):
            cell = ws.cell(ri, ci, v)
            cell.font = Font(name=EN_FONT, size=10,
                             bold=(ci == 1 or ci == 4),
                             color="FFFFFF" if ci == 4 and v in grade_color else "000000")
            cell.alignment = Alignment(horizontal="center", vertical="center")
            if ci == 4 and v in grade_color:
                cell.fill = PatternFill("solid", fgColor=grade_color[v])
            elif ri % 2 == 0:
                cell.fill = PatternFill("solid", fgColor="F0F4FA")
        # Top 3 特殊标识
        if rank == 1:
            ws.cell(ri, 1).fill = PatternFill("solid", fgColor="FFD700")
            ws.cell(ri, 1).font = Font(name=EN_FONT, size=11, bold=True)
        elif rank == 2:
            ws.cell(ri, 1).fill = PatternFill("solid", fgColor="C0C0C0")
        elif rank == 3:
            ws.cell(ri, 1).fill = PatternFill("solid", fgColor="CD7F32")

    col_widths = [8, 12, 8, 8, 8, 8, 8, 8, 8]
    for ci, w in enumerate(col_widths, start=1):
        ws.column_dimensions[get_column_letter(ci)].width = w
    ws.freeze_panes = "A2"
    ws.row_dimensions[1].height = 24
    for r in range(2, len(sorted_m) + 2):
        ws.row_dimensions[r].height = 22

    from openpyxl.styles import Border, Side
    side = Side(border_style="thin", color="CCCCCC")
    border = Border(left=side, right=side, top=side, bottom=side)
    for row in ws.iter_rows(min_row=1, max_row=len(sorted_m)+1, min_col=1, max_col=len(headers)):
        for cell in row:
            cell.border = border


def _average_metrics(metrics_list):
    """团队模式：取所有 metrics 的平均"""
    if not metrics_list:
        return {}
    n = len(metrics_list)
    result = {
        "salesperson": f"团队（{n} 人）",
        "meeting_date": "—",
        "product": "—",
        "total": round(sum(m.get("total", 0) for m in metrics_list) / n, 1),
        "grade": "",
        "redline_violations": sum(m.get("redline_violations", 0) for m in metrics_list),
        "redline_deduction": sum(m.get("redline_deduction", 0) for m in metrics_list),
        "dimensions": {},
        "suggestions": [],
        "compliance_training": any(m.get("compliance_training") for m in metrics_list),
    }
    # 等级取众数
    grades = [m.get("grade", "") for m in metrics_list]
    if grades:
        from collections import Counter
        result["grade"] = Counter(grades).most_common(1)[0][0]
    # 维度平均
    for key in ("pre", "during", "post", "result"):
        scores = [m.get("dimensions", {}).get(key, {}).get("score", 0)
                  for m in metrics_list]
        weights = [m.get("dimensions", {}).get(key, {}).get("weight", 0)
                   for m in metrics_list]
        if scores:
            result["dimensions"][key] = {
                "score": round(sum(scores) / n, 1),
                "weight": sum(weights) / n if weights else 0,
            }
    # 改进建议
    all_sugg = set()
    for m in metrics_list:
        all_sugg.update(m.get("suggestions", []))
    result["suggestions"] = list(all_sugg)
    return result


# ============= 文本解析 =============

def _parse_hint_card(text):
    """解析 infer_customer.py 的提示卡文本"""
    sections = []
    for line in text.split("\n"):
        line = line.strip()
        if not line or "═══" in line:
            continue
        if line.startswith("【") and "】" in line:
            # 标题
            sections.append({"type": "heading", "text": line})
        elif line.startswith("→"):
            sections.append({"type": "sub", "text": line})
        elif "命中红线" in line or "风险信号" in line or "合规告警" in line:
            sections.append({"type": "warning", "text": line})
        elif line.startswith("-") or line.startswith("•"):
            sections.append({"type": "bullet", "text": line.lstrip("-• ").strip()})
        else:
            sections.append({"type": "text", "text": line})
    return sections


def _parse_score_report(text):
    """解析 score_meeting.py 的报告文本"""
    sections = []
    for line in text.split("\n"):
        line = line.strip()
        if not line or "═══" in line:
            continue
        if line.endswith(":"):
            sections.append({"type": "heading", "text": line})
        elif line.startswith("-"):
            sections.append({"type": "bullet", "text": line.lstrip("- ").strip()})
        else:
            sections.append({"type": "text", "text": line})
    return sections


def _parse_followup_plan(text):
    """解析 followup_plan.py 的计划文本（提取表格）"""
    sections = []
    lines = text.split("\n")
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        # 表格块
        if line.startswith("|"):
            tbl_rows = []
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                raw = lines[i].strip()
                if not raw:
                    break
                cells = [c.strip() for c in raw.strip("|").split("|")]
                tbl_rows.append(cells)
                i += 1
            clean = [r for r in tbl_rows if not all(set(c) <= set("-: ") for c in r)]
            if clean:
                sections.append({"type": "table", "rows": clean})
            continue
        if line:
            sections.append({"type": "text", "text": line})
        i += 1
    return sections


# ============= PPT 辅助 =============

def _ppt_cover(prs, title, subtitle, tmpl):
    from pptx.util import Inches, Pt
    from pptx.dml.color import RGBColor
    from pptx.enum.text import PP_ALIGN

    slide = prs.slides.add_slide(prs.slide_layouts[6])
    bg = slide.background
    bg.fill.solid()
    bg.fill.fore_color.rgb = RGBColor(*tmpl["accent_rgb"])

    tb = slide.shapes.add_textbox(Inches(1), Inches(2.3), Inches(11.3), Inches(2))
    tf = tb.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    run = p.add_run()
    run.text = title
    _ppt_set_font(run, tmpl["title_font"], tmpl["title_size"], bold=True,
                  color_rgb=RGBColor(255, 255, 255))

    p2 = tf.add_paragraph()
    p2.alignment = PP_ALIGN.CENTER
    run2 = p2.add_run()
    run2.text = subtitle
    _ppt_set_font(run2, tmpl["body_font"], 18, color_rgb=RGBColor(220, 220, 220))


def _ppt_score_slide(prs, metrics, tmpl):
    from pptx.util import Inches, Pt
    from pptx.dml.color import RGBColor
    from pptx.enum.text import PP_ALIGN

    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _ppt_add_title(slide, "总分与等级", tmpl)

    total = metrics.get("total", 0)
    grade = metrics.get("grade", "")
    violations = metrics.get("redline_violations", 0)

    tb = slide.shapes.add_textbox(Inches(2), Inches(2), Inches(9.3), Inches(3))
    tf = tb.text_frame
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    run = p.add_run()
    run.text = f"{total}"
    _ppt_set_font(run, tmpl["title_font"], 96, bold=True,
                  color_rgb=RGBColor(*tmpl["accent_rgb"]))

    p2 = tf.add_paragraph()
    p2.alignment = PP_ALIGN.CENTER
    run2 = p2.add_run()
    run2.text = f"等级：{grade}"
    _ppt_set_font(run2, tmpl["title_font"], 36, bold=True,
                  color_rgb=RGBColor(60, 60, 60))

    if violations > 0:
        p3 = tf.add_paragraph()
        p3.alignment = PP_ALIGN.CENTER
        run3 = p3.add_run()
        run3.text = f"⚠ 红线违规 {violations} 次"
        _ppt_set_font(run3, tmpl["body_font"], 20, bold=True,
                      color_rgb=RGBColor(192, 0, 0))


def _ppt_dimensions_slide(prs, metrics, tmpl):
    """4 维评分图表页（柱状图 + 数据）"""
    from pptx.util import Inches, Pt
    from pptx.dml.color import RGBColor
    from pptx.enum.text import PP_ALIGN
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE

    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _ppt_add_title(slide, "维度评分", tmpl)

    dim_labels = {"pre": "会前准备", "during": "会中表现",
                  "post": "会后跟进", "result": "结果产出"}
    dims = metrics.get("dimensions", {})

    labels = []
    values = []
    for key, label in dim_labels.items():
        if key in dims:
            labels.append(label)
            values.append(dims[key].get("score", 0))

    data = CategoryChartData()
    data.categories = labels
    data.add_series("评分", values)

    chart_shape = slide.shapes.add_chart(
        XL_CHART_TYPE.COLUMN_CLUSTERED,
        Inches(2), Inches(1.8), Inches(9.3), Inches(5),
        data,
    )
    chart = chart_shape.chart
    chart.has_title = False
    try:
        chart.has_legend = False
    except Exception:
        pass
    _ppt_apply_chart_fonts(chart, tmpl)

    # 进度条卡片
    tb = slide.shapes.add_textbox(Inches(0.5), Inches(6.8), Inches(12.3), Inches(0.5))
    tf = tb.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    run = p.add_run()
    bar_text = "  ".join(f"{label}：{int(values[i])}/100" for i, label in enumerate(labels))
    run.text = bar_text
    _ppt_set_font(run, tmpl["body_font"], 14, color_rgb=RGBColor(60, 60, 60))


def _ppt_suggestions_slide(prs, metrics, tmpl):
    from pptx.util import Inches, Pt
    from pptx.dml.color import RGBColor

    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _ppt_add_title(slide, "改进建议", tmpl)

    suggestions = metrics.get("suggestions", [])
    tb = slide.shapes.add_textbox(Inches(0.8), Inches(1.6), Inches(11.7), Inches(5.5))
    tf = tb.text_frame
    tf.word_wrap = True

    if not suggestions:
        p = tf.paragraphs[0]
        run = p.add_run()
        run.text = "🎉 各维度表现良好，继续保持！"
        _ppt_set_font(run, tmpl["body_font"], 22, bold=True,
                      color_rgb=RGBColor(0, 102, 0))
        return

    for i, key in enumerate(suggestions):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        run = p.add_run()
        run.text = f"▸ [{key}] {_SUGGESTION_TEXT.get(key, '')}"
        _ppt_set_font(run, tmpl["body_font"], tmpl["body_size"] + 2,
                      color_rgb=RGBColor(40, 40, 40))
        p.space_after = Pt(12)


def _ppt_ending(prs, signature, tmpl):
    from pptx.util import Inches, Pt
    from pptx.dml.color import RGBColor
    from pptx.enum.text import PP_ALIGN

    slide = prs.slides.add_slide(prs.slide_layouts[6])
    bg = slide.background
    bg.fill.solid()
    bg.fill.fore_color.rgb = RGBColor(*tmpl["accent_rgb"])

    tb = slide.shapes.add_textbox(Inches(1), Inches(3), Inches(11.3), Inches(2))
    tf = tb.text_frame
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    run = p.add_run()
    run.text = "谢谢"
    _ppt_set_font(run, tmpl["title_font"], 60, bold=True,
                  color_rgb=RGBColor(255, 255, 255))
    p2 = tf.add_paragraph()
    p2.alignment = PP_ALIGN.CENTER
    run2 = p2.add_run()
    run2.text = signature
    _ppt_set_font(run2, tmpl["body_font"], 16, color_rgb=RGBColor(220, 220, 220))


def _ppt_add_title(slide, text, tmpl):
    from pptx.util import Inches, Pt
    from pptx.dml.color import RGBColor
    tb = slide.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(12.3), Inches(0.9))
    tf = tb.text_frame
    p = tf.paragraphs[0]
    run = p.add_run()
    run.text = text
    _ppt_set_font(run, tmpl["title_font"], 26, bold=True,
                  color_rgb=RGBColor(*tmpl["accent_rgb"]))


def _ppt_add_bullets(slide, items, tmpl):
    from pptx.util import Inches, Pt
    from pptx.dml.color import RGBColor
    tb = slide.shapes.add_textbox(Inches(0.8), Inches(1.6), Inches(11.7), Inches(5.5))
    tf = tb.text_frame
    tf.word_wrap = True
    for i, item in enumerate(items):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        run = p.add_run()
        run.text = f"• {item}"
        _ppt_set_font(run, tmpl["body_font"], tmpl["body_size"],
                      color_rgb=RGBColor(40, 40, 40))
        p.space_after = Pt(8)


def _ppt_set_font(run, cn_font, size_pt, bold=None, color_rgb=None):
    """设置 PPT run 的双字体（ASCII + EastAsia）"""
    from pptx.util import Pt
    from pptx.oxml.ns import qn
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


def _ppt_apply_chart_fonts(chart, tmpl):
    """递归给 chart 文本设置中文字体（包括 c:txPr 容器）"""
    from pptx.oxml.ns import qn
    from copy import deepcopy
    try:
        cn_font = tmpl["title_font"]
        en_font = EN_FONT
        chart_xml = chart._chartSpace

        # 1) 先注入或更新 chart 级的 c:txPr（包含字体声明）
        txPr = chart_xml.find(qn("c:txPr"))
        if txPr is None:
            txPr = chart_xml.makeelement(qn("c:txPr"), {})
            # 插在 chart 内合适位置（最末尾即可）
            chart_xml.append(txPr)
        # 构造字体声明
        for child_tag in ("a:bodyPr", "a:lstStyle", "a:p"):
            child = txPr.find(qn(child_tag))
            if child is None:
                child = txPr.makeelement(qn(child_tag), {})
                txPr.append(child)
        # 在 a:p 内插入 a:pPr/defRPr
        p_elem = txPr.find(qn("a:p"))
        for tag in ("a:pPr", "a:defRPr", "a:endParaRPr"):
            el = p_elem.find(qn(tag))
            if el is not None:
                p_elem.remove(el)
        pPr = p_elem.makeelement(qn("a:pPr"), {})
        defRPr = pPr.makeelement(qn("a:defRPr"), {"sz": "1800"})
        # 注入 latin + ea + hint
        for tag in ("a:latin", "a:ea", "a:hint"):
            for el in defRPr.findall(qn(tag)):
                defRPr.remove(el)
        latin = defRPr.makeelement(qn("a:latin"), {"typeface": en_font})
        defRPr.append(latin)
        ea = defRPr.makeelement(qn("a:ea"), {"typeface": cn_font})
        defRPr.append(ea)
        hint = defRPr.makeelement(qn("a:hint"), {"val": "eastAsia"})
        defRPr.append(hint)
        pPr.append(defRPr)
        p_elem.insert(0, pPr)
        endParaRPr = p_elem.makeelement(qn("a:endParaRPr"), {"lang": "en-US"})
        # 同样的字体声明
        for tag in ("a:latin", "a:ea", "a:hint"):
            for el in endParaRPr.findall(qn(tag)):
                endParaRPr.remove(el)
        endParaRPr.append(endParaRPr.makeelement(qn("a:latin"), {"typeface": en_font}))
        endParaRPr.append(endParaRPr.makeelement(qn("a:ea"), {"typeface": cn_font}))
        endParaRPr.append(endParaRPr.makeelement(qn("a:hint"), {"val": "eastAsia"}))
        p_elem.append(endParaRPr)

        # 2) 同步给所有 a:rPr / a:defRPr 加字体声明
        for rPr in chart_xml.iter(qn("a:rPr")):
            for tag in ("a:latin", "a:ea"):
                for el in rPr.findall(qn(tag)):
                    rPr.remove(el)
            latin = rPr.makeelement(qn("a:latin"), {"typeface": en_font})
            rPr.append(latin)
            ea = rPr.makeelement(qn("a:ea"), {"typeface": cn_font})
            rPr.append(ea)
            for hint in rPr.findall(qn("a:hint")):
                rPr.remove(hint)
            hint = rPr.makeelement(qn("a:hint"), {"val": "eastAsia"})
            rPr.append(hint)
    except Exception as e:
        pass


def _build_score_pdf_story(metrics, cn_font, h2_style, body_style):
    """构造 PDF 用的考核报告 story"""
    from reportlab.platypus import Paragraph, Spacer, Table, TableStyle
    from reportlab.lib.units import cm
    from reportlab.lib.colors import HexColor

    story = []
    story.append(Paragraph(
        f"<b>销售：</b>{_pdf_escape(metrics.get('salesperson', '未命名'))} "
        f"&nbsp;&nbsp;<b>日期：</b>{_pdf_escape(str(metrics.get('meeting_date', '')))} "
        f"&nbsp;&nbsp;<b>产品：</b>{_pdf_escape(metrics.get('product', '未填写'))}",
        body_style,
    ))
    total = metrics.get("total", 0)
    grade = metrics.get("grade", "")
    story.append(Paragraph(
        f"<b>总分：</b><font size='16' color='#003366'>{total}</font> "
        f"&nbsp;&nbsp;<b>等级：</b><font size='16' color='#006600'>{grade}</font>",
        body_style,
    ))

    violations = metrics.get("redline_violations", 0)
    deduction = metrics.get("redline_deduction", 0)
    if violations > 0:
        story.append(Paragraph(
            f"<font color='#C00000'>⚠ 红线违规 {violations} 次（扣分 {deduction}）</font>",
            body_style,
        ))

    story.append(Paragraph("维度明细", h2_style))
    dim_labels = {"pre": "会前准备", "during": "会中表现",
                  "post": "会后跟进", "result": "结果产出"}
    rows = []
    rows.append(["维度", "子分", "权重", "进度"])
    for key, label in dim_labels.items():
        d = metrics.get("dimensions", {}).get(key, {})
        score = d.get("score", 0)
        weight = d.get("weight", 0)
        bar_filled = int(score / 100 * 20)
        bar = "█" * bar_filled + "░" * (20 - bar_filled)
        rows.append([label, f"{score:.1f}", f"{int(weight*100)}%", bar])

    table = Table(rows, colWidths=[4*cm, 2*cm, 2*cm, 8*cm])
    table.setStyle(TableStyle([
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
    story.append(table)
    story.append(Spacer(1, 12))

    suggestions = metrics.get("suggestions", [])
    if suggestions:
        story.append(Paragraph("改进建议", h2_style))
        for key in suggestions:
            story.append(Paragraph(
                f"▸ <b>[{key}]</b> {_SUGGESTION_TEXT.get(key, '')}",
                body_style,
            ))

    if metrics.get("compliance_training"):
        story.append(Paragraph(
            "<font color='#C00000'>提示：红线违规 ≥3 次，建议安排合规培训</font>",
            body_style,
        ))

    return story


def _build_pdf_table(rows, cn_font, cell_style, header_style):
    """构造 PDF 表格"""
    from reportlab.platypus import Table, TableStyle, Paragraph
    from reportlab.lib.units import cm
    from reportlab.lib.colors import HexColor
    if not rows:
        return None
    n_cols = max(len(r) for r in rows)
    rows = [r + [""] * (n_cols - len(r)) for r in rows]

    data = []
    for ri, row in enumerate(rows):
        new_row = []
        for c in row:
            style = header_style if ri == 0 else cell_style
            new_row.append(Paragraph(_pdf_escape(c) or " ", style))
        data.append(new_row)

    # 计算列宽（中文字符 2 倍宽）
    page_width = 17 * cm  # 留 1cm 余量
    col_widths = []
    for ci in range(n_cols):
        max_w = 0
        for row in rows:
            if ci < len(row):
                w = sum(2 if ord(ch) > 127 else 1 for ch in row[ci])
                max_w = max(max_w, w)
        col_widths.append(max(1.5, max_w * 0.4) * cm)

    # 缩放以适应页面（修复 BUG-002：min(1cm) 约束在二次缩放时被破坏）
    total = sum(col_widths)
    if total > page_width:
        scale = page_width / total
        col_widths = [max(1.0 * cm, w * scale) for w in col_widths]
        # 二次缩放：仍超出时按比例缩；缩后补一次最小宽度保护
        total2 = sum(col_widths)
        if total2 > page_width:
            scale2 = page_width / total2
            col_widths = [w * scale2 for w in col_widths]
            # 缩放后部分列可能 < 1cm，补一次 max
            col_widths = [max(1.0 * cm, w) for w in col_widths]

    tbl = Table(data, colWidths=col_widths, repeatRows=1)
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), HexColor("#003366")),
        ("TEXTCOLOR", (0, 0), (-1, 0), HexColor("#FFFFFF")),
        ("FONTNAME", (0, 0), (-1, -1), cn_font),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("ALIGN", (0, 0), (-1, -1), "LEFT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("GRID", (0, 0), (-1, -1), 0.4, HexColor("#CCCCCC")),
        *[("BACKGROUND", (0, r), (-1, r), HexColor("#F0F4FA"))
          for r in range(2, len(rows), 2)],
    ]))
    return tbl


def _pdf_escape(text):
    """reportlab Paragraph 特殊字符转义"""
    return (str(text)
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;"))


# ============= CLI =============

def main(argv=None):
    parser = argparse.ArgumentParser(
        description="CRM 销售支持/考核结果导出为 Word/PDF/Excel/PPT",
    )
    parser.add_argument("--type", choices=["hint", "score", "followup"], required=True,
                        help="要导出的内容类型：hint 提示卡 / score 考核 / followup 跟进")
    parser.add_argument("--format", choices=["docx", "pdf", "xlsx", "pptx"],
                        help="输出格式（缺省：全格式都生成到同名前缀）")
    parser.add_argument("--output", "-o", help="输出文件路径")
    parser.add_argument("--input", help="输入文件（脚本的 --json 输出或 plan.md）")
    parser.add_argument("--demo", action="store_true", help="使用内置示例")
    args = parser.parse_args(argv)

    if args.demo:
        # demo 模式：调原脚本的 --demo
        if args.type == "hint":
            from infer_customer import DEMO_DIALOGUE, analyze, format_card
            res = analyze(DEMO_DIALOGUE.split("\n"), 30)
            text = format_card(res)
        elif args.type == "score":
            from score_meeting import DEMO_METRICS, evaluate, DEFAULT_WEIGHTS, format_report
            res = evaluate(DEMO_METRICS, DEFAULT_WEIGHTS)
            text = format_report(res)
        else:
            from followup_plan import build_plan
            text = build_plan("A", _dt.date.today(), "示例客户", "示例产品")
    elif args.input:
        text = Path(args.input).read_text(encoding="utf-8")
    else:
        print("错误: 必须提供 --input 或 --demo", file=sys.stderr)
        return 2

    # 决定输出格式
    if args.format:
        formats = [args.format]
    else:
        formats = ["docx", "pdf", "xlsx", "pptx"]

    base = args.output or f"exports/{args.type}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    base = str(base).rsplit(".", 1)[0] if "." in str(base) else str(base)
    Path(base).parent.mkdir(parents=True, exist_ok=True)

    results = []
    for fmt in formats:
        out = f"{base}.{fmt}"
        if args.type == "hint" and fmt == "docx":
            r = export_hint_to_word(text, out)
        elif args.type == "hint" and fmt == "pdf":
            r = export_hint_to_pdf(text, out)
        elif args.type == "hint" and fmt == "pptx":
            r = export_hint_to_ppt(text, out)
        elif args.type == "score" and fmt == "docx":
            r = export_score_to_word(text, out)
        elif args.type == "score" and fmt == "pdf":
            r = export_score_to_pdf(text, out)
        elif args.type == "score" and fmt == "xlsx":
            # 解析为 metrics
            metrics = _parse_score_to_metrics(text, args.demo, args.input)
            r = export_score_to_excel(metrics, out)
        elif args.type == "score" and fmt == "pptx":
            metrics = _parse_score_to_metrics(text, args.demo, args.input)
            r = export_score_to_ppt(metrics, out)
        elif args.type == "followup" and fmt == "docx":
            r = export_followup_to_word(text, out)
        elif args.type == "followup" and fmt == "pdf":
            r = export_followup_to_pdf(text, out)
        else:
            continue
        results.append(r)

    for r in results:
        if "error" in r:
            print(f"❌ {r['error']}")
        else:
            print(f"✅ {r.get('format', '?').upper()}: {r.get('file', '?')}")
    return 0


def _parse_score_to_metrics(text, is_demo, input_path):
    """从文本/JSON 重新构造 metrics dict"""
    if is_demo:
        from score_meeting import DEMO_METRICS, evaluate, DEFAULT_WEIGHTS
        return evaluate(DEMO_METRICS, DEFAULT_WEIGHTS)
    if input_path and input_path.endswith(".json"):
        with open(input_path, "r", encoding="utf-8") as f:
            metrics = json.load(f)
        # v5.0 修复：--input 允许直接喂 score_meeting --json 的评后结果
        # （含 total/dimensions），此时必须透传，不能再 evaluate 一次
        if isinstance(metrics, dict) and "dimensions" in metrics and "total" in metrics:
            return metrics
        from score_meeting import evaluate, DEFAULT_WEIGHTS
        return evaluate(metrics, DEFAULT_WEIGHTS)
    # 从文本回填（不可靠，但兜底）
    return {"salesperson": "未命名", "meeting_date": "", "product": "",
            "total": 0, "grade": "D", "redline_violations": 0,
            "redline_deduction": 0, "dimensions": {},
            "suggestions": [], "compliance_training": False}


if __name__ == "__main__":
    sys.exit(main())
