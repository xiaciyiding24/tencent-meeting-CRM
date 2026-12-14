# -*- coding: utf-8 -*-
"""scripts/export_reports.py 单元测试（v1.0 新增）

覆盖 4 种格式 × 3 种内容类型 = 9 个导出函数 + 字体/表格/斑马纹/冻结
"""
import os
import sys
import unittest
import tempfile
import zipfile
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

HAS_REPORTLAB = importlib.util.find_spec("reportlab") is not None
HAS_PDF = (HAS_REPORTLAB
           and importlib.util.find_spec("pdfplumber") is not None)
PDF_SKIP = "报告 PDF 校验需要可选依赖 reportlab + pdfplumber"


class TestHintExports(unittest.TestCase):
    """提示卡导出测试"""

    def setUp(self):
        from scripts.infer_customer import DEMO_DIALOGUE, analyze, format_card
        self.text = format_card(analyze(DEMO_DIALOGUE.split("\n"), 30))

    def test_hint_to_word(self):
        from scripts.export_reports import export_hint_to_word
        with tempfile.TemporaryDirectory() as tmp:
            r = export_hint_to_word(self.text, os.path.join(tmp, "h.docx"))
            self.assertIn("file", r)
            self.assertGreater(os.path.getsize(r["file"]), 1000)
            from docx import Document
            doc = Document(r["file"])
            self.assertGreater(len(doc.paragraphs), 0)

    @unittest.skipUnless(HAS_PDF, PDF_SKIP)
    def test_hint_to_pdf(self):
        from scripts.export_reports import export_hint_to_pdf
        with tempfile.TemporaryDirectory() as tmp:
            r = export_hint_to_pdf(self.text, os.path.join(tmp, "h.pdf"))
            self.assertIn("file", r)
            import pdfplumber
            with pdfplumber.open(r["file"]) as pdf:
                content = "\n".join(p.extract_text() or "" for p in pdf.pages)
                self.assertGreater(len(content), 0)

    def test_hint_to_ppt(self):
        from scripts.export_reports import export_hint_to_ppt
        with tempfile.TemporaryDirectory() as tmp:
            r = export_hint_to_ppt(self.text, os.path.join(tmp, "h.pptx"))
            self.assertIn("file", r)
            self.assertGreater(r["slides"], 1)


class TestScoreExports(unittest.TestCase):
    """考核报告导出测试"""

    def setUp(self):
        from scripts.score_meeting import DEMO_METRICS, evaluate, DEFAULT_WEIGHTS
        self.metrics = evaluate(DEMO_METRICS, DEFAULT_WEIGHTS)
        from scripts.score_meeting import format_report
        self.text = format_report(self.metrics)

    def test_score_to_word(self):
        from scripts.export_reports import export_score_to_word
        with tempfile.TemporaryDirectory() as tmp:
            r = export_score_to_word(self.text, os.path.join(tmp, "s.docx"),
                                      metrics=self.metrics)
            self.assertIn("file", r)
            from docx import Document
            doc = Document(r["file"])
            self.assertGreaterEqual(len(doc.tables), 1)
            t = doc.tables[0]
            col0_values = [t.cell(i, 0).text.strip() for i in range(len(t.rows))]
            self.assertIn("会前准备", col0_values)
            self.assertIn("会中表现", col0_values)

    def test_score_to_word_chinese_font(self):
        from scripts.export_reports import export_score_to_word
        from docx.oxml.ns import qn
        with tempfile.TemporaryDirectory() as tmp:
            r = export_score_to_word(self.text, os.path.join(tmp, "s.docx"),
                                      metrics=self.metrics)
            from docx import Document
            doc = Document(r["file"])
            style = doc.styles["Normal"]
            rpr = style.element.find(qn("w:rPr"))
            rfonts = rpr.find(qn("w:rFonts")) if rpr is not None else None
            self.assertIsNotNone(rfonts, "Normal 样式必须设置 rFonts")
            ea = rfonts.get(qn("w:eastAsia"))
            self.assertIn(ea, ("宋体", "微软雅黑", "Microsoft YaHei"))

    @unittest.skipUnless(HAS_PDF, PDF_SKIP)
    def test_score_to_pdf(self):
        from scripts.export_reports import export_score_to_pdf
        with tempfile.TemporaryDirectory() as tmp:
            r = export_score_to_pdf(self.text, os.path.join(tmp, "s.pdf"),
                                     metrics=self.metrics)
            self.assertIn("file", r)
            import pdfplumber
            with pdfplumber.open(r["file"]) as pdf:
                content = "\n".join(p.extract_text() or "" for p in pdf.pages)
                self.assertIn("会前", content)
                self.assertIn("总分", content)

    def test_score_to_excel_header_style(self):
        from scripts.export_reports import export_score_to_excel
        from openpyxl import load_workbook
        with tempfile.TemporaryDirectory() as tmp:
            r = export_score_to_excel([self.metrics], os.path.join(tmp, "s.xlsx"))
            self.assertIn("file", r)
            wb = load_workbook(r["file"])
            ws = wb.active
            cell = ws.cell(1, 1)
            self.assertTrue(cell.font.bold, "表头必须加粗")
            self.assertEqual(cell.font.color.rgb, "00FFFFFF", "表头白字")
            grade_cell = ws.cell(2, 5)
            self.assertIsNotNone(grade_cell.fill.fgColor.rgb, "等级列必须染色")
            self.assertEqual(ws.freeze_panes, "A2")

    def test_score_to_excel_team_ranking(self):
        from scripts.export_reports import export_score_to_excel
        from openpyxl import load_workbook
        with tempfile.TemporaryDirectory() as tmp:
            metrics_list = []
            for i, score in enumerate([80.0, 90.0, 70.0]):
                m = dict(self.metrics)
                m["salesperson"] = f"销售{i+1}"
                m["total"] = score
                m["grade"] = "A" if score >= 80 else "B" if score >= 70 else "C"
                metrics_list.append(m)
            r = export_score_to_excel(metrics_list, os.path.join(tmp, "team.xlsx"))
            wb = load_workbook(r["file"])
            self.assertIn("团队排名", wb.sheetnames)
            ws = wb["团队排名"]
            # openpyxl 单元格的文本用 .value 取，不是 .text
            self.assertEqual(ws.cell(1, 1).value, "排名")
            # 第 1 行是表头，第 2 行开始是数据
            self.assertEqual(ws.cell(2, 1).value, 1)
            # Top 1 应该有金色
            self.assertEqual(ws.cell(2, 1).fill.fgColor.rgb, "00FFD700")

    def test_score_to_ppt_chinese_chart_font(self):
        from scripts.export_reports import export_score_to_ppt
        with tempfile.TemporaryDirectory() as tmp:
            r = export_score_to_ppt(self.metrics, os.path.join(tmp, "s.pptx"))
            self.assertIn("file", r)
            with zipfile.ZipFile(r["file"]) as z:
                chart_xmls = [n for n in z.namelist()
                              if "chart" in n.lower() and n.endswith(".xml")]
                self.assertGreater(len(chart_xmls), 0)
                xml = z.read(chart_xmls[0]).decode("utf-8", errors="ignore")
                self.assertIn("Microsoft YaHei", xml,
                              "图表 XML 应包含中文字体")
                self.assertIn('val="eastAsia"', xml,
                              "图表 XML 应包含 hint=eastAsia")


class TestFollowupExports(unittest.TestCase):
    """跟进计划导出测试"""

    def setUp(self):
        # 用对应客户名生成计划文本（PDF/Word 测试能查到名字）
        from scripts.followup_plan import build_plan
        import datetime
        self.name = "王总"
        self.text = build_plan("A", datetime.date.today(),
                                self.name, "示例产品")
        self.plan_data = {
            "name": "王总", "grade": "A", "product": "CRM",
            "meeting_date": "2026-07-26",
            "touchpoints": [
                {"code": "A1", "date_str": "2026-07-26",
                 "goal": "感谢+纪要", "script": "感谢时间...下一步按约定推进",
                 "criteria": "已发出"},
                {"code": "A2", "date_str": "2026-07-27",
                 "goal": "递方案", "script": "发定制方案+案例",
                 "criteria": "客户打开"},
            ],
        }

    def test_followup_to_word(self):
        from scripts.export_reports import export_followup_to_word
        with tempfile.TemporaryDirectory() as tmp:
            r = export_followup_to_word(self.text, os.path.join(tmp, "f.docx"),
                                         name=self.name, grade="A", product="CRM")
            self.assertIn("file", r)
            from docx import Document
            doc = Document(r["file"])
            self.assertGreaterEqual(len(doc.tables), 1)

    @unittest.skipUnless(HAS_PDF, PDF_SKIP)
    def test_followup_to_pdf(self):
        from scripts.export_reports import export_followup_to_pdf
        with tempfile.TemporaryDirectory() as tmp:
            r = export_followup_to_pdf(self.text, os.path.join(tmp, "f.pdf"),
                                         name=self.name, grade="A")
            self.assertIn("file", r)
            import pdfplumber
            with pdfplumber.open(r["file"]) as pdf:
                content = "\n".join(p.extract_text() or "" for p in pdf.pages)
                self.assertIn(self.name, content,
                              f"PDF 应包含客户名 {self.name}")
                self.assertIn("A1", content)

    def test_followup_to_excel(self):
        from scripts.export_reports import export_followup_to_excel
        from openpyxl import load_workbook
        with tempfile.TemporaryDirectory() as tmp:
            r = export_followup_to_excel([self.plan_data], os.path.join(tmp, "f.xlsx"))
            self.assertIn("file", r)
            wb = load_workbook(r["file"])
            self.assertIn(self.name, wb.sheetnames)
            ws = wb[self.name]
            # 元信息 4 行 + 表头 1 行 + 数据
            self.assertEqual(ws.cell(1, 1).value, "客户")
            self.assertEqual(ws.cell(1, 2).value, self.name)
            # 冻结（表头在第 6 行，所以 A7 冻结）
            self.assertEqual(ws.freeze_panes, "A7")


class TestCLI(unittest.TestCase):
    """CLI 入口测试"""

    def test_cli_demo_score(self):
        """CLI --type score --demo 应生成所有格式"""
        import subprocess
        # 禁止子进程写字节码，避免 scripts/__pycache__/*.pyc 污染上传目录
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
        with tempfile.TemporaryDirectory() as tmp:
            r = subprocess.run(
                [sys.executable, "-B", str(ROOT / "scripts" / "export_reports.py"),
                 "--type", "score", "--demo", "--output",
                 os.path.join(tmp, "s")],
                capture_output=True, text=True,
                cwd=str(ROOT), env=env,
            )
            # 应正常退出
            self.assertEqual(r.returncode, 0, f"stderr: {r.stderr}")
            # 有 reportlab 时应有 4 个文件；缺少可选依赖时降级为其余 3 种格式
            expected = ("docx", "pdf", "xlsx", "pptx") if HAS_REPORTLAB else \
                ("docx", "xlsx", "pptx")
            for fmt in expected:
                self.assertTrue(
                    os.path.exists(os.path.join(tmp, f"s.{fmt}")),
                    f"未生成 s.{fmt}"
                )
            if not HAS_REPORTLAB:
                self.assertFalse(os.path.exists(os.path.join(tmp, "s.pdf")),
                                 "缺少 reportlab 时不应伪造 PDF")


if __name__ == "__main__":
    unittest.main()
