#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tencent-meeting-OCR 测试运行器（v1.0）

用法:
    python run_tests.py            # 运行所有测试
    python run_tests.py --quick    # 只跑核心 export_reports 测试
"""
import os
import subprocess
import sys
from pathlib import Path

# v1.0: 禁用 .pyc 生成（避免上传/打包时混入二进制）
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")

ROOT = Path(__file__).resolve().parent


def _cleanup_pyc():
    """测试后兜底清理 .pyc + __pycache__ + .pytest_cache（防止环境变量失效）。

    注意：subprocess 测试用例子进程可能未继承禁写字节码设置，
    会生成 .pyc，上传系统会拒绝二进制文件，必须全部清掉。
    """
    import shutil
    for pyc in ROOT.rglob("*.pyc"):
        try:
            pyc.unlink()
        except OSError:
            pass
    for cache_dir in sorted(ROOT.rglob("__pycache__"), reverse=True):
        try:
            if cache_dir.is_dir():
                shutil.rmtree(cache_dir)
        except OSError:
            pass
    for pytest_cache in ROOT.rglob(".pytest_cache"):
        try:
            shutil.rmtree(pytest_cache)
        except OSError:
            pass


def _cleanup_exports_artifacts():
    """清理 CLI 验证运行生成的 exports/ 产物（docx/pdf/pptx/xlsx 二进制，
    会被上传系统拒绝），保留空目录不影响脚本默认输出路径。"""
    exports_dir = ROOT / "exports"
    if not exports_dir.is_dir():
        return
    for f in exports_dir.iterdir():
        try:
            if f.is_file():
                f.unlink()
        except OSError:
            pass


def _cleanup_runtime_data_dirs():
    """v3.0：清理测试意外写入的运行期目录（正常测试用 tempfile 隔离，
    此处仅兜底防护，防止上传时带入本地客户数据/计划文件）。"""
    import shutil
    for name in ("crm", "sales-calendar", "followups", "sales-meetings"):
        d = ROOT / name
        try:
            if d.is_dir():
                shutil.rmtree(d)
        except OSError:
            pass


def main():
    args = sys.argv[1:]
    if "--quick" in args:
        target = "tests/test_export_reports.py"
    else:
        target = "tests/"

    cmd = [sys.executable, "-m", "pytest", target, "-v", "--tb=short"]
    rc = subprocess.call(cmd, cwd=str(ROOT))
    _cleanup_pyc()
    _cleanup_exports_artifacts()
    _cleanup_runtime_data_dirs()
    sys.exit(rc)


if __name__ == "__main__":
    main()
