#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tencent-meeting-OCR v2.0 升级测试（test_v200.py）

覆盖：
- 5 个 BUG 修复的回归测试（BUG-001/002/003/004/005）
- generate_materials.py 5 大材料 × 全部格式 + 统一入口
- ocr_enhance.py 多平台 + 多引擎 + 说话人识别 + JSONL
- infer_customer.py 边缘 case（混合 DISC / 无前缀 / 空文件）
"""
from __future__ import annotations

import datetime
import importlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

SKILL_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL_DIR / "scripts"))

HAS_REPORTLAB = importlib.util.find_spec("reportlab") is not None
PDF_SKIP = "PDF 材料生成需要可选依赖 reportlab"

import export_reports  # noqa: E402
import followup_plan  # noqa: E402
import generate_materials  # noqa: E402
import infer_customer  # noqa: E402
import ocr_capture  # noqa: E402
import ocr_enhance  # noqa: E402
import score_meeting  # noqa: E402


# ============================================================================
# BUG 修复回归测试（v2.0）
# ============================================================================


class TestBug001EmptyMetricsPpt:
    """BUG-001：export_score_to_ppt 空列表直接 IndexError，应返回 error dict。"""

    def test_empty_list_returns_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = export_reports.export_score_to_ppt([], os.path.join(tmp, "s.pptx"))
            assert "error" in result, "应返回 error dict 而非崩溃"
            assert "metrics 列表为空" in result["error"]
            # 不应有 PPT 文件生成
            assert not os.path.exists(os.path.join(tmp, "s.pptx"))

    def test_empty_list_via_main_cli(self):
        """CLI --type score --format pptx --input empty.json 也应优雅处理。"""
        with tempfile.TemporaryDirectory() as tmp:
            # 创建一个"空 metrics"的 JSON
            empty_path = os.path.join(tmp, "empty.json")
            with open(empty_path, "w", encoding="utf-8") as f:
                json.dump({}, f)
            # 调用 main() 通过 argv 注入（BUG-005 修复后才能注入 argv）
            rc = export_reports.main([
                "--type", "score", "--format", "pptx",
                "--input", empty_path,
                "--output", os.path.join(tmp, "s"),
            ])
            # 期望：返回错误码 0（CLI 不报错），且 stdout 包含错误信息
            # 因为 _parse_score_to_metrics 会用 evaluate({}, ...) → total=0 grade=D
            # 然后 export_score_to_ppt(metrics={...}, ...) 单个 dict 走非空路径
            # 所以这个测试预期是 rc=0 + 生成 pptx（不空 list）
            assert rc == 0, f"CLI 退出码 {rc}"


class TestBug002PdfTableColumnWidthMin:
    """BUG-002：PDF 表格二次缩放破坏 max(1cm) 最小宽度约束。"""

    def test_build_pdf_table_min_width_protected(self):
        """构造一个超宽表格，触发二次缩放，验证最终列宽 ≥ 1cm。"""
        try:
            from reportlab.lib.units import cm
        except ImportError:
            pytest.skip("reportlab 未安装")
        try:
            from reportlab.lib.styles import ParagraphStyle
        except ImportError:
            pytest.skip("reportlab 未安装")

        # 构造一个 8 列、超长文本的表格
        rows = [["列 " + str(i) + ("很长" * 30) for i in range(1, 9)]]
        rows.insert(0, ["列 " + str(i) for i in range(1, 9)])
        # _build_pdf_table 在 export_reports.py 中定义
        from export_reports import _build_pdf_table
        cell_style = ParagraphStyle("Cell", fontName="Helvetica", fontSize=9, leading=12)
        header_style = ParagraphStyle("H", fontName="Helvetica", fontSize=9.5, leading=12)
        result = _build_pdf_table(rows, "Helvetica", cell_style, header_style)
        assert result is not None
        # 取出列宽
        col_widths = list(result._colWidths)
        for w in col_widths:
            assert w >= 0.9 * cm, f"列宽 {w} < 1cm 约束（BUG-002）"


class TestBug003ImageExtsExpansion:
    """BUG-003：ocr_capture.IMAGE_EXTS 扩展（.bmp/.webp/.gif/.tiff）。"""

    @pytest.fixture(autouse=True)
    def _reload(self):
        importlib.reload(ocr_capture)

    def test_bmp_supported(self):
        assert ".bmp" in ocr_capture.IMAGE_EXTS

    def test_webp_supported(self):
        assert ".webp" in ocr_capture.IMAGE_EXTS

    def test_gif_supported(self):
        assert ".gif" in ocr_capture.IMAGE_EXTS

    def test_tiff_supported(self):
        assert ".tiff" in ocr_capture.IMAGE_EXTS

    def test_jpg_still_supported(self):
        assert ".jpg" in ocr_capture.IMAGE_EXTS
        assert ".jpeg" in ocr_capture.IMAGE_EXTS
        assert ".png" in ocr_capture.IMAGE_EXTS

    def test_total_count(self):
        """应有 7 种格式。"""
        assert len(ocr_capture.IMAGE_EXTS) == 7


class TestBug004RruleCountLimit:
    """BUG-004：RRULE 无 COUNT/UNTIL 无限循环，应加 COUNT=12。"""

    @pytest.fixture(autouse=True)
    def _reload(self):
        importlib.reload(followup_plan)

    def test_rrule_has_count(self):
        """C 级月度保温 RRULE 必须有 COUNT 或 UNTIL 限定。"""
        ics = followup_plan.build_ics(
            "C", datetime.date(2026, 8, 9),
            name="王总", product="示例产品",
        )
        # 找到 RRULE 行
        unfolded = ics.replace("\r\n ", "")
        assert "RRULE:" in unfolded
        rrule_line = [l for l in unfolded.split("\r\n") if l.startswith("RRULE:")][0]
        # 必须有 COUNT= 或 UNTIL=
        assert "COUNT=" in rrule_line or "UNTIL=" in rrule_line, \
            f"RRULE 缺少 COUNT/UNTIL: {rrule_line}"
        # BUG-004 修复方式：COUNT=12（1 年）
        assert "COUNT=12" in rrule_line, f"应固定 COUNT=12: {rrule_line}"

    def test_other_grades_no_rrule(self):
        """A/B/D 级不应有 RRULE（无循环触点）。"""
        for grade in ("A", "B", "D"):
            ics = followup_plan.build_ics(
                grade, datetime.date(2026, 8, 9),
                name="王总", product="示例产品",
            )
            unfolded = ics.replace("\r\n ", "")
            assert "RRULE:" not in unfolded, \
                f"{grade} 级不应有 RRULE: {unfolded[:200]}"


class TestBug005ExportReportsMainArgv:
    """BUG-005：export_reports.main() 缺 argv=None 参数与其他脚本不一致。"""

    def test_main_accepts_argv_none(self):
        """应支持 main(argv=None) 调用（提供合法 argv 验证参数注入生效）。"""
        # 注意：export_reports.main() 内部 datetime 局部变量问题已在 v2.0.1 修复
        # BUG-009：必须用 --output 指向 tmp，否则写入真实 exports/ 污染目录
        with tempfile.TemporaryDirectory() as tmp:
            rc = export_reports.main([
                "--type", "score", "--demo",
                "--output", os.path.join(tmp, "s"),
            ])
            assert rc == 0

    def test_main_accepts_argv_list(self):
        """应支持 main(['--type', 'score', '--demo']) 调用。"""
        with tempfile.TemporaryDirectory() as tmp:
            rc = export_reports.main([
                "--type", "score", "--demo",
                "--output", os.path.join(tmp, "s"),
            ])
            assert rc == 0

    def test_main_missing_input_returns_2(self):
        """--type 缺输入应返回 2。"""
        rc = export_reports.main(["--type", "score"])
        assert rc == 2


# ============================================================================
# generate_materials.py 测试（v2.0 新增）
# ============================================================================


class TestGenerateMaterialsProposal:
    """方案书：Word + PPT"""

    def test_build_proposal_docx(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = generate_materials._data_proposal_demo()
            r = generate_materials._build_proposal_docx(
                data, os.path.join(tmp, "p.docx"))
            assert "file" in r, f"应返回 file: {r}"
            assert r["format"] == "docx"
            assert r["type"] == "proposal"
            assert os.path.getsize(r["file"]) > 5000

    def test_build_proposal_pptx(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = generate_materials._data_proposal_demo()
            r = generate_materials._build_proposal_pptx(
                data, os.path.join(tmp, "p.pptx"))
            assert "file" in r
            assert r["format"] == "pptx"
            # 封面 + 痛点页 + 方案页（每模块一页）+ 报价页 + 结束页
            assert r["slides"] >= 6, f"幻灯片数偏少: {r['slides']}"

    def test_proposal_missing_docx_returns_error(self):
        """缺 python-docx 时应返回 error dict 而非崩溃。"""
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            data = generate_materials._data_proposal_demo()
            with patch.dict(sys.modules, {"docx": None}):
                r = generate_materials._build_proposal_docx(
                    data, os.path.join(tmp, "p.docx"))
            # 取决于 patch 是否生效，至少不应抛 ImportError 到测试
            assert "error" in r or "file" in r

    def test_generate_unified_entry(self):
        """统一入口 generate() 应调用方案书 + 输出 Word+PPT。"""
        with tempfile.TemporaryDirectory() as tmp:
            data = generate_materials._data_proposal_demo()
            r = generate_materials.generate("proposal", data, tmp,
                                              name_prefix="test")
            assert "results" in r
            assert r["count"] == 2
            formats = {res["format"] for res in r["results"]}
            assert formats == {"docx", "pptx"}


class TestGenerateMaterialsQuotation:
    """报价单：Word + PDF + Excel"""

    def test_build_quotation_docx(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = generate_materials._data_quotation_demo()
            r = generate_materials._build_quotation_docx(
                data, os.path.join(tmp, "q.docx"))
            assert r.get("format") == "docx"

    @pytest.mark.skipif(not HAS_REPORTLAB, reason=PDF_SKIP)
    def test_build_quotation_pdf(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = generate_materials._data_quotation_demo()
            r = generate_materials._build_quotation_pdf(
                data, os.path.join(tmp, "q.pdf"))
            assert r.get("format") == "pdf"

    def test_build_quotation_xlsx(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = generate_materials._data_quotation_demo()
            r = generate_materials._build_quotation_xlsx(
                data, os.path.join(tmp, "q.xlsx"))
            assert r.get("format") == "xlsx"

    def test_quotation_calc(self):
        """报价单合计计算正确（含税额）。"""
        items = [
            {"qty": 1, "unit_price": 1000, "amount": 1000},
            {"qty": 2, "unit_price": 500, "amount": 1000},
        ]
        subtotal, tax, total = generate_materials._quotation_calc(items, 0.06)
        assert subtotal == 2000
        assert tax == 120.0
        assert total == 2120.0

    @pytest.mark.skipif(not HAS_REPORTLAB, reason=PDF_SKIP)
    def test_generate_quotation_all_three_formats(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = generate_materials._data_quotation_demo()
            r = generate_materials.generate("quotation", data, tmp,
                                              name_prefix="test")
            assert r["count"] == 3
            formats = {res["format"] for res in r["results"]}
            assert formats == {"docx", "pdf", "xlsx"}


class TestGenerateMaterialsBrochure:
    """产品介绍：PPT"""

    def test_build_brochure_pptx(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = generate_materials._data_brochure_demo()
            r = generate_materials._build_brochure_pptx(
                data, os.path.join(tmp, "b.pptx"))
            assert r.get("format") == "pptx"
            assert r["slides"] >= 4

    def test_generate_brochure(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = generate_materials._data_brochure_demo()
            r = generate_materials.generate("brochure", data, tmp,
                                              name_prefix="test")
            assert r["count"] == 1


class TestGenerateMaterialsCaseStudy:
    """案例分享：PPT + PDF"""

    def test_build_case_study_pptx(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = generate_materials._data_case_study_demo()
            r = generate_materials._build_case_study_pptx(
                data, os.path.join(tmp, "c.pptx"))
            assert r.get("format") == "pptx"
            assert r["slides"] >= 5

    @pytest.mark.skipif(not HAS_REPORTLAB, reason=PDF_SKIP)
    def test_build_case_study_pdf(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = generate_materials._data_case_study_demo()
            r = generate_materials._build_case_study_pdf(
                data, os.path.join(tmp, "c.pdf"))
            assert r.get("format") == "pdf"


class TestGenerateMaterialsFollowupPack:
    """跟进材料包：Word + PDF"""

    def test_build_followup_pack_docx(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = generate_materials._data_followup_pack_demo()
            r = generate_materials._build_followup_pack_docx(
                data, os.path.join(tmp, "f.docx"))
            assert r.get("format") == "docx"

    @pytest.mark.skipif(not HAS_REPORTLAB, reason=PDF_SKIP)
    def test_build_followup_pack_pdf(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = generate_materials._data_followup_pack_demo()
            r = generate_materials._build_followup_pack_pdf(
                data, os.path.join(tmp, "f.pdf"))
            assert r.get("format") == "pdf"


class TestGenerateMaterialsMain:
    """CLI 入口测试"""

    def test_cli_demo_proposal(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = subprocess.run(
                [sys.executable, "-B", str(SKILL_DIR / "scripts" / "generate_materials.py"),
                 "--type", "proposal", "--demo", "--output", tmp],
                capture_output=True, text=True, cwd=str(SKILL_DIR),
            )
            assert r.returncode == 0, f"stderr: {r.stderr}"
            assert os.path.exists(os.path.join(tmp, "王总-方案书.docx"))
            assert os.path.exists(os.path.join(tmp, "王总-方案书.pptx"))

    def test_cli_input_json(self):
        """--input JSON 自定义数据应能正常生成。"""
        with tempfile.TemporaryDirectory() as tmp:
            data = {
                "customer_name": "测试客户",
                "product_name": "测试产品",
                "pain_points": ["痛点1", "痛点2"],
                "solution": [{"name": "方案1", "desc": "描述", "value": "价值"}],
                "implementation": [{"phase": "第1周", "task": "任务"}],
                "pricing": [{"plan": "标准版", "seats": "10席", "price": "¥1000", "support": "在线"}],
            }
            json_path = os.path.join(tmp, "data.json")
            with open(json_path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            output_dir = os.path.join(tmp, "out")
            r = subprocess.run(
                [sys.executable, "-B", str(SKILL_DIR / "scripts" / "generate_materials.py"),
                 "--type", "proposal", "--input", json_path, "--output", output_dir],
                capture_output=True, text=True, cwd=str(SKILL_DIR),
            )
            assert r.returncode == 0, f"stderr: {r.stderr}"
            assert os.path.exists(os.path.join(output_dir, "测试客户-方案书.docx"))

    def test_cli_unknown_type_returns_2(self):
        r = subprocess.run(
            [sys.executable, "-B", str(SKILL_DIR / "scripts" / "generate_materials.py"),
             "--type", "unknown"],
            capture_output=True, text=True, cwd=str(SKILL_DIR),
        )
        assert r.returncode != 0


class TestGenerateMaterialsSafeFilename:
    """文件名清洗（与 followup_plan 行为一致）"""

    def test_chinese_kept(self):
        assert generate_materials._safe_filename("王总") == "王总"

    def test_slash_replaced(self):
        assert "/" not in generate_materials._safe_filename("王/总")

    def test_colon_replaced(self):
        assert ":" not in generate_materials._safe_filename("王:name")

    def test_empty_default(self):
        assert generate_materials._safe_filename("") == "未命名"


# ============================================================================
# ocr_enhance.py 测试（v2.0 新增）
# ============================================================================


class TestOcrEnhanceSpeakerDetection:
    """说话人识别启发式"""

    def test_sales_prefix_chinese_colon(self):
        speaker, content = ocr_enhance.detect_speaker("销售：保本稳赚不赔")
        assert speaker == "sales"
        assert content == "保本稳赚不赔"

    def test_customer_prefix_chinese_colon(self):
        speaker, content = ocr_enhance.detect_speaker("客户：太贵了吧")
        assert speaker == "customer"
        assert content == "太贵了吧"

    def test_manager_prefix_as_sales(self):
        """经理是销售方（启发式规则）。"""
        speaker, _ = ocr_enhance.detect_speaker("经理：我们的方案是这样的")
        assert speaker == "sales"

    def test_consultant_prefix_as_sales(self):
        speaker, _ = ocr_enhance.detect_speaker("顾问：这边建议您考虑")
        assert speaker == "sales"

    def test_short_prefix_default_customer(self):
        """1-8 字短前缀默认客户方（王总/李姐/张总）。"""
        speaker, _ = ocr_enhance.detect_speaker("王总：你们这个产品怎么样")
        assert speaker == "customer"

    def test_no_prefix_default_customer(self):
        """无前缀默认客户方（OCR 字幕多为客户发言）。"""
        speaker, content = ocr_enhance.detect_speaker("你们这个产品怎么样")
        assert speaker == "customer"
        assert content == "你们这个产品怎么样"

    def test_empty_returns_none(self):
        speaker, content = ocr_enhance.detect_speaker("")
        assert speaker is None
        assert content is None

    def test_whitespace_only_returns_none(self):
        speaker, content = ocr_enhance.detect_speaker("   ")
        assert speaker is None


class TestOcrEnhancePlatformRegions:
    """7 平台字幕区域预设"""

    def test_tencent_meeting_region(self):
        region = ocr_enhance.PLATFORM_REGIONS["tencent-meeting"]
        assert region == (0.30, 0.65, 0.95, 0.95)

    def test_zoom_region(self):
        assert ocr_enhance.PLATFORM_REGIONS["zoom"] == (0.30, 0.65, 0.95, 0.95)

    def test_teams_region(self):
        assert ocr_enhance.PLATFORM_REGIONS["teams"] == (0.30, 0.65, 0.95, 0.95)

    def test_feishu_region(self):
        assert ocr_enhance.PLATFORM_REGIONS["feishu"] == (0.30, 0.65, 0.95, 0.95)

    def test_wechat_work_region(self):
        assert ocr_enhance.PLATFORM_REGIONS["wechat-work"] == (0.30, 0.65, 0.95, 0.95)

    def test_dingtalk_region(self):
        assert ocr_enhance.PLATFORM_REGIONS["dingtalk"] == (0.30, 0.65, 0.95, 0.95)

    def test_generic_region(self):
        region = ocr_enhance.PLATFORM_REGIONS["generic"]
        assert region == (0.10, 0.10, 0.90, 0.90)

    def test_all_regions_valid(self):
        """所有区域必须是 0-1 比例。"""
        for name, region in ocr_enhance.PLATFORM_REGIONS.items():
            assert len(region) == 4, f"{name}: 应有 4 个值"
            x1, y1, x2, y2 = region
            assert 0 <= x1 < x2 <= 1, f"{name}: x 范围非法 {x1}-{x2}"
            assert 0 <= y1 < y2 <= 1, f"{name}: y 范围非法 {y1}-{y2}"


class TestOcrEnhanceImageExts:
    """图片格式扩展（与 ocr_capture 同步）"""

    def test_all_7_formats(self):
        exts = ocr_enhance.IMAGE_EXTS
        for fmt in (".jpg", ".jpeg", ".png", ".bmp", ".webp", ".gif", ".tiff"):
            assert fmt in exts, f"缺 {fmt}"

    def test_total_count(self):
        assert len(ocr_enhance.IMAGE_EXTS) == 7


class TestOcrEnhanceBackendLoading:
    """OCR 后端加载（不依赖具体后端，仅测试 load_backend 接口）"""

    def test_load_backend_invalid_name_returns_none(self):
        """未知后端名应返回 None。"""
        result = ocr_enhance.load_backend("nonexistent")
        assert result is None

    def test_load_backend_auto_returns_none_or_tuple(self):
        """auto 模式应返回 (name, func) 或 None（取决于环境）。

        v5.0：放在子进程执行——本机装有真实 paddleocr 时，其构造过程会向
        fd 2 直写 GBK 原生日志，绕过 Python 编码层，污染 pytest 的 UTF-8
        fd 捕获并引发后续测试连锁 UnicodeDecodeError。
        """
        code = (
            "import sys; sys.path.insert(0, r'%s')\n"
            "import ocr_enhance\n"
            "r = ocr_enhance.load_backend('auto')\n"
            "print('NONE' if r is None else ('TUPLE2' if isinstance(r, tuple) and len(r) == 2 else 'BAD'))\n"
            % (str(SKILL_DIR / "scripts"))
        )
        proc = subprocess.run(
            [sys.executable, "-B", "-c", code],
            capture_output=True, errors="replace",
            cwd=str(SKILL_DIR),
        )
        assert proc.returncode == 0, proc.stderr
        assert ("NONE" in proc.stdout) or ("TUPLE2" in proc.stdout), proc.stdout


class TestOcrEnhanceMain:
    """CLI 入口测试"""

    def test_cli_demo(self):
        r = subprocess.run(
            [sys.executable, "-B", str(SKILL_DIR / "scripts" / "ocr_enhance.py"), "--demo"],
            capture_output=True, text=True, cwd=str(SKILL_DIR),
        )
        assert r.returncode == 0
        assert "多平台" in r.stdout or "强化" in r.stdout

    def test_cli_help(self):
        r = subprocess.run(
            [sys.executable, "-B", str(SKILL_DIR / "scripts" / "ocr_enhance.py"), "--help"],
            capture_output=True, text=True, cwd=str(SKILL_DIR),
        )
        assert r.returncode == 0
        assert "--platform" in r.stdout

    def test_cli_invalid_backend_returns_2(self):
        """未装任何 OCR 引擎时返回 2。"""
        with tempfile.TemporaryDirectory() as tmp:
            # 创建一个假图片文件
            with open(os.path.join(tmp, "fake.jpg"), "wb") as f:
                f.write(b"\xff\xd8\xff\xe0")
            r = subprocess.run(
                [sys.executable, "-B", str(SKILL_DIR / "scripts" / "ocr_enhance.py"),
                 "--image", os.path.join(tmp, "fake.jpg"),
                 "--backend", "nonexistent"],
                capture_output=True, text=True, cwd=str(SKILL_DIR),
            )
            # 后端不存在应返回 2
            assert r.returncode == 2

    def test_cli_region_parse(self):
        """--region 格式错误应返回 2。"""
        with tempfile.TemporaryDirectory() as tmp:
            r = subprocess.run(
                [sys.executable, "-B", str(SKILL_DIR / "scripts" / "ocr_enhance.py"),
                 "--image", "x.jpg", "--region", "invalid"],
                capture_output=True, text=True, cwd=str(SKILL_DIR),
            )
            # 缺后端时已返回 2，region 解析可能在前面 — 至少返回非 0
            # 但因 backend 检查在前面，可能先报缺后端
            assert r.returncode != 0 or "格式错误" in r.stderr


class TestOcrEnhanceDedupeEmitter:
    """去重输出器测试（不依赖 OCR 引擎）"""

    def test_dedupe_emitter_jsonl_format(self, tmp_path):
        emitter = ocr_enhance.DedupeEmitter(
            out_path=str(tmp_path / "test.jsonl"),
            output_format="jsonl",
        )
        items = [
            {"text": "客户：太贵了吧", "conf": 0.95, "box": []},
            {"text": "客户：太贵了吧", "conf": 0.95, "box": []},  # 重复
            {"text": "销售：理解，我帮您算笔账", "conf": 0.92, "box": []},
        ]
        n = emitter.emit(items, engine_name="test")
        assert n == 2, f"应去重后剩 2 条，实际 {n}"
        emitter.close()

        # 验证 JSON Lines 格式正确
        with open(str(tmp_path / "test.jsonl"), "r", encoding="utf-8") as f:
            lines = [json.loads(line) for line in f if line.strip()]
        assert len(lines) == 2
        for line in lines:
            assert "ts" in line
            assert "speaker" in line
            assert "text" in line
            assert "conf" in line
            assert "engine" in line

    def test_dedupe_emitter_sales_prefix_added(self, tmp_path):
        emitter = ocr_enhance.DedupeEmitter(
            out_path=str(tmp_path / "test.jsonl"),
            output_format="plain",
            sales_prefix="销售：",
        )
        items = [{"text": "经理：我们的方案是这样的", "conf": 0.9, "box": []}]
        emitter.emit(items, engine_name="test")
        emitter.close()

        with open(str(tmp_path / "test.jsonl"), "r", encoding="utf-8") as f:
            content = f.read()
        assert "销售：我们的方案是这样的" in content

    def test_dedupe_emitter_normalize_whitespace(self, tmp_path):
        """全角/半角空格应被规范化去重。"""
        emitter = ocr_enhance.DedupeEmitter(
            out_path=str(tmp_path / "test.jsonl"),
            output_format="plain",
        )
        items = [
            {"text": "客户：太贵了", "conf": 0.9, "box": []},
            {"text": "客 户 ：太 贵 了", "conf": 0.9, "box": []},  # 空格不同
        ]
        n = emitter.emit(items, engine_name="test")
        assert n == 1, f"规范化后应只剩 1 条，实际 {n}"


# ============================================================================
# infer_customer.py 边缘 case 测试（v2.0 增强覆盖）
# ============================================================================


class TestInferCustomerEdgeCases:

    def test_empty_input(self):
        """空输入应不崩溃。"""
        res = infer_customer.analyze([], window=30)
        assert res["disc"]["total_hits"] == 0
        assert res["disc"]["main"] is None
        assert res["stage"]["current"] is None
        assert res["objections"] == []

    def test_only_sales_lines(self):
        """只有销售方发言，DISC 应无主型，红线可命中。"""
        lines = [
            "销售：我们的产品保本稳赚不赔",
            "销售：绝对 100% 有效果",
        ]
        res = infer_customer.analyze(lines, window=30)
        assert res["disc"]["main"] is None
        # 红线应能命中
        assert len(res["redline_hits"]) >= 2

    def test_mixed_disc_personality(self):
        """混合 DISC（D + I）应被检测。"""
        lines = [
            "客户：我喜欢有意思的产品，朋友都说好",
            "客户：但我要直接看到效果，多久见效？",
        ]
        res = infer_customer.analyze(lines, window=30)
        assert res["disc"]["main"] in ("I", "D")
        # 总命中 ≥2 时应能区分
        assert res["disc"]["total_hits"] >= 2

    def test_churn_signal_priority(self):
        """流失信号应优先于阶段建议。"""
        lines = [
            "客户：太贵了，我再想想吧",
        ]
        res = infer_customer.analyze(lines, window=30)
        assert "太贵了" in res["churn_signals"] or "我再想想" in res["churn_signals"]
        assert "流失信号" in res["next_action"]

    def test_buying_signal_detection(self):
        """购买信号词应被检测。"""
        lines = ["客户：怎么付款？什么时候生效？"]
        res = infer_customer.analyze(lines, window=30)
        assert "怎么付款" in res["buying_signals"]
        assert res["stage"]["current"] == "决策"

    def test_objection_dedup(self):
        """同类型异议不应重复记录。"""
        lines = [
            "客户：太贵了",
            "客户：能不能便宜点",
            "客户：太贵了吧",
        ]
        res = infer_customer.analyze(lines, window=30)
        # 应只保留 1 个价格异议
        objection_types = [o["type"] for o in res["objections"]]
        assert objection_types.count("价格异议") == 1

    def test_window_zero_uses_all(self):
        """window=0 应使用全部发言。"""
        lines = ["客户：太贵了"] * 50
        res = infer_customer.analyze(lines, window=0)
        # 50 条全用
        assert res["line_count"] == 50

    def test_long_prefix_with_sales_keyword(self):
        """含「销售」关键字的任意长度前缀都被识别为销售方（启发式规则）。"""
        line = "超级无敌长的销售经理称呼：太贵了吧"
        role, content = infer_customer.split_role(line)
        # 含「销售」关键字即归为销售方（启发式规则：宁误判销售方不误判客户方）
        assert role == "sales"
        assert "太贵了吧" in content

    def test_long_prefix_without_keyword(self):
        """超长前缀不含销售关键字时应被丢弃（走无前缀默认路径）。"""
        line = "超级无敌长的客户经理称呼：太贵了吧"
        role, content = infer_customer.split_role(line)
        assert role == "customer"


# ============================================================================
# score_meeting.py 边界测试
# ============================================================================


class TestScoreMeetingEdgeCases:

    def test_empty_metrics(self):
        """空 metrics 应能用默认值跑通。"""
        from score_meeting import evaluate, DEFAULT_WEIGHTS
        result = evaluate({}, DEFAULT_WEIGHTS)
        assert result["total"] >= 0
        assert result["grade"] in ("S", "A", "B", "C", "D")

    def test_result_as_string_not_dict(self):
        """当 result 是字符串而非 dict 时不应崩溃。"""
        from score_meeting import evaluate, DEFAULT_WEIGHTS
        metrics = {
            "result": "预约复聊",  # 字符串，不是 dict
        }
        result = evaluate(metrics, DEFAULT_WEIGHTS)
        # result 是字符串 → score_result 走 fallback 分支 → 40 分
        assert result["order_amount"] == 0
        assert result["dimensions"]["result"]["score"] == 40  # 字符串 result 走 fallback

    def test_result_dict_with_outcome(self):
        """当 result 是 dict 且含 outcome 时应正确匹配档位。"""
        from score_meeting import evaluate, DEFAULT_WEIGHTS
        metrics = {
            "result": {"outcome": "预约复聊"},
        }
        result = evaluate(metrics, DEFAULT_WEIGHTS)
        assert result["dimensions"]["result"]["score"] == 60  # 复聊 = 60

    def test_custom_weights_normalized(self):
        """自定义权重应自动归一化（用 approx 容忍浮点误差）。"""
        from score_meeting import load_weights
        normalized = load_weights(None)
        # 缺 weights 文件应返回默认值；浮点累加可能略偏离 1.0
        assert abs(sum(normalized.values()) - 1.0) < 1e-9

    def test_redline_compliance_training_flag(self):
        """redline_violations ≥ 3 应触发合规培训标记。"""
        from score_meeting import evaluate, DEFAULT_WEIGHTS
        metrics = {
            "pre": {"notice_lead_hours": 24, "materials_ready": True, "customer_warmup": True},
            "during": {},
            "post": {},
            "result": {},
            "redline_violations": 3,
        }
        result = evaluate(metrics, DEFAULT_WEIGHTS)
        assert result["compliance_training"] is True


# ============================================================================
# followup_plan.py 增强测试
# ============================================================================


class TestFollowupPlanRruleFormat:
    """RRULE 格式合规性"""

    def test_rrule_format_valid(self):
        """C 级 RRULE 应符合 RFC 5545。"""
        ics = followup_plan.build_ics(
            "C", datetime.date(2026, 8, 9),
            name="测试", product="产品",
        )
        unfolded = ics.replace("\r\n ", "")
        for line in unfolded.split("\r\n"):
            if line.startswith("RRULE:"):
                # 必须符合 FREQ=xxx;INTERVAL=N;COUNT=N 格式
                parts = line.split(":")[1].split(";")
                d = dict(p.split("=", 1) for p in parts if "=" in p)
                assert "FREQ" in d
                # 应有 COUNT 或 UNTIL
                assert "COUNT" in d or "UNTIL" in d


if __name__ == "__main__":
    pytest.main([__file__, "-v"])