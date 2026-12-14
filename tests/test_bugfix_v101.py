#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tencent-meeting-OCR v1.0.1 Bug fix tests.

修复以下 3 类真实缺陷：
1. followup_plan.build_ics DESCRIPTION/SUMMARY/UID 超 75 octets（违反 RFC 5545 §3.1）
2. followup_plan main() 输出文件名未清洗，Windows 上含 /\\: 等特殊字符直接 OSError
3. score_meeting._half_up 对负数退化为"截向零"，与中文"四舍五入"约定不符
"""
from __future__ import annotations

import datetime
import importlib
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

SKILL_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL_DIR / "scripts"))

import followup_plan  # noqa: E402
import score_meeting  # noqa: E402


# ============================================================================
# Bug 1: ICS DESCRIPTION/SUMMARY/UID 超 75 octets（RFC 5545 §3.1 违规）
# ============================================================================


class TestIcsLineFolding:
    """RFC 5545 §3.1 要求所有内容行 ≤ 75 octets，超长必须 CRLF+空格续行。"""

    @pytest.fixture(autouse=True)
    def _reload(self):
        importlib.reload(followup_plan)

    def test_ics_fold_no_change_for_short(self):
        """短行不应被折叠。"""
        from followup_plan import _ics_fold
        assert _ics_fold("BEGIN:VEVENT") == "BEGIN:VEVENT"
        assert _ics_fold("UID:abc@x") == "UID:abc@x"

    def test_ics_fold_simple_long(self):
        """普通 ASCII 超长行按 75 字节切分。"""
        from followup_plan import _ics_fold
        line = "A" * 200
        folded = _ics_fold(line)
        for chunk in folded.split("\r\n "):
            assert len(chunk.encode("utf-8")) <= 75, f"chunk too long: {len(chunk)}"

    def test_ics_fold_chinese_byte_boundary(self):
        """中文 UTF-8 每字符 3 字节，切分必须在字符边界上（不能切坏字符）。"""
        from followup_plan import _ics_fold
        # 50 个中文 = 150 字节，需要切 2 次（150/75=2）
        line = "中" * 50
        folded = _ics_fold(line)
        # 折回原字符串应完全一致
        unfolded = folded.replace("\r\n ", "")
        assert unfolded == line, f"fold/unfold 不一致: {unfolded!r}"

    def test_ics_fold_preserves_total_chars(self):
        """折叠后字符总数不变（折回原内容）。"""
        from followup_plan import _ics_fold
        line = "客户: 王总 | 产品: 复杂产品名 | 目标: 感谢+纪要 | 话术: 详细话术示例" * 5
        folded = _ics_fold(line)
        unfolded = folded.replace("\r\n ", "")
        assert unfolded == line

    def test_build_ics_all_lines_under_75_octets(self):
        """build_ics 生成的 ICS 中每行（续行外）≤ 75 octets。"""
        meeting_date = datetime.date(2026, 7, 20)
        # 故意用超长 name + product 触发长 DESCRIPTION
        ics = followup_plan.build_ics(
            "A", meeting_date,
            name="王总" * 10,            # 30 chars = 90 bytes
            product="超长产品名" * 5,    # 25 chars = 75 bytes
        )
        for line in ics.split("\r\n"):
            blen = len(line.encode("utf-8"))
            assert blen <= 75, f"ICS 行超过 75 octets: {blen} bytes | {line[:60]!r}"

    def test_build_ics_long_english_name(self):
        """英文超长 name 也应折叠。"""
        meeting_date = datetime.date(2026, 7, 20)
        ics = followup_plan.build_ics(
            "A", meeting_date,
            name="VeryLongCustomerNameWithoutSpaces" * 3,
            product="StandardProduct",
        )
        for line in ics.split("\r\n"):
            blen = len(line.encode("utf-8"))
            assert blen <= 75, f"长英文 name 触发的 ICS 行超 75 octets: {blen} bytes"

    def test_build_ics_uses_crlf_line_ending(self):
        """RFC 5545 要求 CRLF（\\r\\n）行结束符。"""
        meeting_date = datetime.date(2026, 7, 20)
        ics = followup_plan.build_ics("A", meeting_date, "王总", "产品")
        assert "\r\n" in ics, "ICS 应使用 CRLF 行结束符"

    def test_build_ics_short_name_short_goal(self):
        """短 name + 短 goal 不应被折叠（行本身 ≤ 75 octets）。"""
        from followup_plan import _ics_fold
        meeting_date = datetime.date(2026, 7, 20)
        # 直接验证 _ics_fold 对短行不折叠
        short = "SUMMARY:[A1] 王总 - 感谢"
        folded = _ics_fold(short)
        assert folded == short, f"短 SUMMARY 行不应折叠: {folded!r}"


# ============================================================================
# Bug 2: 输出文件名未清洗，Windows 上含 /\\: 等特殊字符直接 OSError
# ============================================================================


class TestSafeFilename:
    """客户名包含 Windows 非法字符时须清洗，避免 OSError。"""

    @pytest.fixture(autouse=True)
    def _reload(self):
        importlib.reload(followup_plan)

    def test_safe_filename_chinese_ok(self):
        """中文名直接保留。"""
        from followup_plan import _safe_filename
        assert _safe_filename("王总") == "王总"
        assert _safe_filename("张 三") == "张 三"

    def test_safe_filename_replace_slash(self):
        """正斜杠 '/' 替换为 '_'（Linux 路径分隔符 + Windows 非法）。"""
        from followup_plan import _safe_filename
        assert "/" not in _safe_filename("王/总")
        assert _safe_filename("王/总") == "王_总"

    def test_safe_filename_replace_backslash(self):
        """反斜杠 '\\' 替换为 '_'（Windows 路径分隔符）。"""
        from followup_plan import _safe_filename
        assert "\\" not in _safe_filename("王\\总")

    def test_safe_filename_replace_colon(self):
        """冒号 ':' 是 Windows 非法字符。"""
        from followup_plan import _safe_filename
        assert ":" not in _safe_filename("王:name?")

    def test_safe_filename_replace_all_windows_illegal(self):
        """Windows 全套非法字符 < > : " / \\ | ? * 全部替换。"""
        from followup_plan import _safe_filename
        for ch in '<>:"|?*\\/':
            result = _safe_filename(f"a{ch}b")
            assert ch not in result, f"非法字符 {ch!r} 未替换: {result!r}"

    def test_safe_filename_strip_whitespace(self):
        """首尾空白被去除。"""
        from followup_plan import _safe_filename
        assert _safe_filename("  王总  ") == "王总"

    def test_safe_filename_strip_dots(self):
        """首尾点号（Windows '..' 路径穿越）被去除。"""
        from followup_plan import _safe_filename
        assert _safe_filename("...王总...") == "王总"

    def test_safe_filename_empty_returns_default(self):
        """空字符串返回默认 '未命名客户'。"""
        from followup_plan import _safe_filename
        assert _safe_filename("") == "未命名客户"
        assert _safe_filename("   ") == "未命名客户"
        assert _safe_filename("...") == "未命名客户"

    def test_safe_filename_windows_reserved(self):
        """Windows 保留名（CON/PRN/COM1 等）前缀加 _。"""
        from followup_plan import _safe_filename
        assert _safe_filename("CON") == "_CON"
        assert _safe_filename("con").upper() == "_CON"  # 大小写不敏感
        assert _safe_filename("LPT1") == "_LPT1"

    def test_safe_filename_control_chars_replaced(self):
        """控制字符 0-31 全部替换。"""
        from followup_plan import _safe_filename
        result = _safe_filename("王\x00\x01总")
        assert "\x00" not in result
        assert "\x01" not in result


class TestFollowupMainNoCrash:
    """main() 在客户名含特殊字符时不应 OSError。"""

    @pytest.fixture(autouse=True)
    def _reload(self):
        importlib.reload(followup_plan)

    def test_main_with_slash_in_name(self):
        """客户名含 '/' 时应能正常生成计划文件。"""
        with tempfile.TemporaryDirectory() as tmpdir:
            old_cwd = os.getcwd()
            try:
                os.chdir(tmpdir)
                # main(argv) 期望 argv 不含程序名（与 argparse 约定一致）
                argv = ["--grade", "A", "--name", "王/总", "--product", "产品"]
                rc = followup_plan.main(argv)
                assert rc == 0, f"应成功执行，实际返回 {rc}"
                # 验证文件确实生成（斜杠被替换为下划线）
                assert Path(tmpdir, "followups", "王_总-plan.md").exists()
            finally:
                os.chdir(old_cwd)

    def test_main_with_colon_in_name(self):
        """客户名含 ':' 时应能正常生成计划文件（Windows 非法）。"""
        with tempfile.TemporaryDirectory() as tmpdir:
            old_cwd = os.getcwd()
            try:
                os.chdir(tmpdir)
                argv = ["--grade", "B", "--name", "王:name?", "--product", "X"]
                rc = followup_plan.main(argv)
                assert rc == 0
                # 冒号和问号都应被替换
                assert Path(tmpdir, "followups", "王_name_-plan.md").exists()
            finally:
                os.chdir(old_cwd)


# ============================================================================
# Bug 3: _half_up 对负数退化为"截向零"，与中文"四舍五入"约定不符
# ============================================================================


class TestHalfUp:
    """四舍五入（远离零方向）正确性。"""

    @pytest.fixture(autouse=True)
    def _reload(self):
        importlib.reload(score_meeting)

    def test_positive_rounds(self):
        """正数标准四舍五入。"""
        assert score_meeting._half_up(0.4) == 0
        assert score_meeting._half_up(0.5) == 1
        assert score_meeting._half_up(0.6) == 1
        assert score_meeting._half_up(1.5) == 2
        assert score_meeting._half_up(2.5) == 3

    def test_negative_rounds_away_from_zero(self):
        """负数四舍五入（远离零方向）。

        修复前 -0.5 → 0（截向零）；修复后 -0.5 → -1（远离零）。
        """
        assert score_meeting._half_up(-0.4) == 0
        assert score_meeting._half_up(-0.5) == -1
        assert score_meeting._half_up(-0.6) == -1
        assert score_meeting._half_up(-1.5) == -2
        assert score_meeting._half_up(-2.5) == -3

    def test_zero(self):
        """零直接返回零。"""
        assert score_meeting._half_up(0) == 0
        assert score_meeting._half_up(0.0) == 0
        assert score_meeting._half_up(-0.0) == 0

    def test_redline_deduction_correct_rounding(self):
        """红线扣分经四舍五入后符合"远离零"约定。"""
        # 红线扣分是负值，-1.5 应四舍五入为 -2（不是 -1）
        penalty = -1.5
        rounded = score_meeting._half_up(penalty)
        assert rounded == -2, f"红线扣分应远离零舍入: {penalty} -> {rounded}"


# ============================================================================
# 端到端：followup_plan main() 生成可被 Outlook/手机日历解析的 ICS
# ============================================================================


class TestEndToEndIcs:
    """端到端：build_ics 输出在标准 ICS 解析器下应能解析所有 VEVENT。"""

    @pytest.fixture(autouse=True)
    def _reload(self):
        importlib.reload(followup_plan)

    def test_long_name_ics_parseable(self):
        """长 name 下生成的 ICS 折回后应能解析出 5 个 VEVENT（A 级）。"""
        meeting_date = datetime.date(2026, 7, 20)
        ics = followup_plan.build_ics(
            "A", meeting_date,
            name="客户名称" * 10,        # 长 name
            product="超长产品名" * 5,   # 长 product
        )
        # 折叠还原（去掉 CRLF+空格 续行）
        unfolded = ics.replace("\r\n ", "")
        # 解析：统计 VEVENT 数量
        vevent_count = unfolded.count("BEGIN:VEVENT")
        assert vevent_count == 5, f"A 级应有 5 个 VEVENT，实际 {vevent_count}"

    def test_short_name_ics_long_descriptions_still_fold(self):
        """短 name 下 DESCRIPTION 含长话术，仍会被正确折叠（仅验证 ≤ 75 octets）。"""
        meeting_date = datetime.date(2026, 7, 20)
        ics = followup_plan.build_ics("A", meeting_date, "王总", "产品")
        # 即使短 name，话术文本本身可能超 75 octets，应折叠
        for line in ics.split("\r\n"):
            blen = len(line.encode("utf-8"))
            assert blen <= 75, f"短 name 触发长 DESCRIPTION 未折叠: {blen} bytes | {line[:60]!r}"
        # 折叠后应可还原回原始内容
        unfolded = ics.replace("\r\n ", "")
        assert unfolded.count("BEGIN:VEVENT") == 5


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
