#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tencent-meeting-OCR v2.0.2 修复回归测试（test_bugfix_v202.py）

BUG（paddleocr 3.x 兼容性）：
- paddleocr 3.x 移除了构造参数 show_log / use_angle_cls，传入直接抛
  ValueError: Unknown argument。旧代码按 2.x 写法构造：
  - ocr_enhance._load_paddleocr 只捕获 ImportError → load_backend("auto") 整体崩溃
  - ocr_capture.load_backend 被 except Exception 静默吞掉 → paddleocr 后端永远不可用

修复：inspect.signature 探测版本（构造器含 show_log → 2.x），按版本分支：
- 2.x：PaddleOCR(use_angle_cls=True, lang="ch", show_log=False) + ocr() 嵌套列表解析
- 3.x：PaddleOCR(lang="ch") + predict() 的 rec_texts/rec_scores/rec_polys 解析
- 构造失败（模型缺失/安装损坏）视为后端不可用返回 None，交给 auto 继续降级

测试用 fake paddleocr 模块注入（monkeypatch sys.modules），不依赖真实 OCR 环境。
"""
from __future__ import annotations

import io
import sys
import types
from pathlib import Path

import pytest

SKILL_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL_DIR / "scripts"))

import ocr_capture  # noqa: E402
import ocr_enhance  # noqa: E402


# ============================================================================
# fake paddleocr 模块构造
# ============================================================================


class _FakePoly:
    """模拟 numpy 数组：带 tolist()，验证 box 转换分支。"""

    def tolist(self):
        return [[0, 0], [10, 0], [10, 10], [0, 10]]


def _make_fake_paddleocr(legacy, construct_error=None):
    """构造 fake paddleocr 模块。

    legacy=True  → 2.x 风格：构造器含 show_log/use_angle_cls，ocr() 返回嵌套列表
    legacy=False → 3.x 风格：构造器拒绝 show_log（抛 ValueError），predict() 返回 dict
    construct_error → 构造器抛指定异常（模拟模型缺失/安装损坏）
    """
    mod = types.ModuleType("paddleocr")
    mod.captured_inputs = []

    if legacy:
        class PaddleOCR:
            def __init__(self, use_angle_cls=False, lang=None, show_log=True):
                if construct_error:
                    raise construct_error
                self.use_angle_cls = use_angle_cls
                self.lang = lang

            def ocr(self, image, cls=False):
                return [[
                    [[[0, 0], [10, 0], [10, 10], [0, 10]], ("你好", 0.95)],
                    [[[0, 20], [10, 20], [10, 30], [0, 30]], ("世界", 0.88)],
                    None,  # 损坏条目：应被跳过而非崩溃
                ]]
    else:
        class PaddleOCR:
            def __init__(self, lang=None, **kwargs):
                # 复现 3.x 行为：旧参数传入直接抛 ValueError
                if "show_log" in kwargs or "use_angle_cls" in kwargs:
                    raise ValueError("Unknown argument: show_log")
                if construct_error:
                    raise construct_error
                self.lang = lang

            def predict(self, image):
                mod.captured_inputs.append(image)
                return [{
                    "rec_texts": ["你好", "世界"],
                    "rec_scores": [0.95],  # 故意比 texts 短：缺失处 conf 应取 0.0
                    "rec_polys": [_FakePoly(), _FakePoly()],
                }]

    mod.PaddleOCR = PaddleOCR
    return mod


@pytest.fixture
def fake_paddle(monkeypatch):
    """注入 fake paddleocr；返回工厂函数 install(legacy=..., construct_error=...)。"""
    def install(legacy=False, construct_error=None):
        mod = _make_fake_paddleocr(legacy, construct_error)
        monkeypatch.setitem(sys.modules, "paddleocr", mod)
        return mod
    return install


@pytest.fixture
def block_rapidocr(monkeypatch):
    """屏蔽 rapidocr，让 ocr_capture.load_backend() 走到 paddleocr 分支。"""
    monkeypatch.setitem(sys.modules, "rapidocr_onnxruntime", None)


# ============================================================================
# 版本探测
# ============================================================================


class TestPaddleVersionDetection:
    def test_legacy_2x_detected(self, fake_paddle):
        mod = fake_paddle(legacy=True)
        assert ocr_enhance._paddle_is_legacy(mod) is True

    def test_modern_3x_detected(self, fake_paddle):
        mod = fake_paddle(legacy=False)
        assert ocr_enhance._paddle_is_legacy(mod) is False


# ============================================================================
# ocr_enhance：3.x 分支
# ============================================================================


class TestEnhancePaddle3x:
    def test_load_returns_tuple(self, fake_paddle):
        fake_paddle(legacy=False)
        backend = ocr_enhance._load_paddleocr()
        assert backend is not None
        name, recognize = backend
        assert name == "paddleocr"
        assert callable(recognize)

    def test_recognize_parses_rec_texts(self, fake_paddle):
        mod = fake_paddle(legacy=False)
        _, recognize = ocr_enhance._load_paddleocr()
        items = recognize("fake.png")
        assert [it["text"] for it in items] == ["你好", "世界"]
        assert items[0]["conf"] == pytest.approx(0.95)
        # scores 比 texts 短：第二项 conf 兜底 0.0
        assert items[1]["conf"] == 0.0
        # box 来自 rec_polys 且 tolist() 被调用
        assert items[0]["box"] == [[0, 0], [10, 0], [10, 10], [0, 10]]

    def test_recognize_bytes_converted_to_pil(self, fake_paddle):
        """预处理输出为 bytes，3.x 分支应转 PIL Image 再喂 predict。"""
        Image = pytest.importorskip("PIL.Image")
        mod = fake_paddle(legacy=False)
        _, recognize = ocr_enhance._load_paddleocr()
        buf = io.BytesIO()
        Image.new("RGB", (8, 8), "white").save(buf, format="PNG")
        items = recognize(buf.getvalue())
        assert len(items) == 2
        assert len(mod.captured_inputs) == 1
        assert isinstance(mod.captured_inputs[0], Image.Image)

    def test_missing_polys_fallback_empty_box(self, fake_paddle, monkeypatch):
        """页结果缺 rec_polys/dt_polys 时 box 兜底为空列表。"""
        mod = fake_paddle(legacy=False)

        def predict_no_polys(self, image):
            return [{"rec_texts": ["abc"], "rec_scores": [0.9]}]

        monkeypatch.setattr(mod.PaddleOCR, "predict", predict_no_polys)
        _, recognize = ocr_enhance._load_paddleocr()
        items = recognize("fake.png")
        assert items == [{"text": "abc", "conf": pytest.approx(0.9), "box": []}]


# ============================================================================
# ocr_enhance：2.x legacy 分支
# ============================================================================


class TestEnhancePaddle2x:
    def test_load_legacy_and_parse_nested_list(self, fake_paddle):
        fake_paddle(legacy=True)
        backend = ocr_enhance._load_paddleocr()
        assert backend is not None
        name, recognize = backend
        assert name == "paddleocr"
        items = recognize("fake.png")
        # 损坏条目（None）被跳过，只解析出 2 条
        assert [it["text"] for it in items] == ["你好", "世界"]
        assert items[0]["conf"] == pytest.approx(0.95)
        assert items[1]["conf"] == pytest.approx(0.88)


# ============================================================================
# ocr_enhance：构造失败降级
# ============================================================================


class TestEnhanceDegradation:
    def test_constructor_failure_returns_none(self, fake_paddle):
        """模型缺失/安装损坏 → 返回 None（后端不可用），不抛异常。"""
        fake_paddle(legacy=False, construct_error=RuntimeError("model missing"))
        assert ocr_enhance._load_paddleocr() is None

    def test_load_backend_by_name_degrades_to_none(self, fake_paddle):
        fake_paddle(legacy=False, construct_error=RuntimeError("model missing"))
        assert ocr_enhance.load_backend("paddleocr") is None

    def test_unknown_backend_returns_none(self):
        assert ocr_enhance.load_backend("not_exist_engine") is None


# ============================================================================
# ocr_capture：同样的 2.x/3.x 兼容（原先被 except Exception 静默吞掉）
# ============================================================================


class TestCapturePaddleCompat:
    def test_capture_modern_3x(self, fake_paddle, block_rapidocr):
        fake_paddle(legacy=False)
        backend = ocr_capture.load_backend()
        assert backend is not None, "paddleocr 3.x 环境下后端不应加载失败"
        name, recognize = backend
        assert name == "paddleocr"
        assert recognize("fake.png") == ["你好", "世界"]

    def test_capture_legacy_2x(self, fake_paddle, block_rapidocr):
        fake_paddle(legacy=True)
        backend = ocr_capture.load_backend()
        assert backend is not None
        name, recognize = backend
        assert name == "paddleocr"
        assert recognize("fake.png") == ["你好", "世界"]

    def test_capture_constructor_failure_returns_none(self, fake_paddle, block_rapidocr):
        """构造失败且无其它后端 → 返回 None，不抛异常。"""
        fake_paddle(legacy=False, construct_error=RuntimeError("model missing"))
        assert ocr_capture.load_backend() is None
