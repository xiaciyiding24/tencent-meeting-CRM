#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""validate_skill.py — WorkBuddy 技能包上传前自检（v5.3，纯标准库）

对照 https://open.workbuddy.cn/docs/skill 的规范做确定性检查，避免"上传后才解析失败"：

1. SKILL.md 存在，frontmatter 8 个必填字段齐全：name / display_name /
   display_name_en / description / description_zh / description_en / version / author
2. 可选字段类型正确（examples_zh/examples_en 为 1~3 条列表，allowed-tools 为字符串）
3. 目录结构：references/ scripts/ templates/ 至少存在；这三者 + SKILL.md 即上传包内容
4. 包卫生：无 __pycache__/.pyc/.pytest_cache、无隐藏文件、无运行期数据目录、
   无二进制（docx/pdf/pptx/xlsx/zip/db/图片）混入
5. 所有 .py 可编译、所有 .json 可解析
6. SKILL.md 中引用的 references/scripts/templates 路径真实存在
7. mcp_server 的 SERVER_INFO 版本、TOOL_SPECS 工具数与 SKILL.md 声明一致
8. 顶层非规范目录（tests/ tools/ 等）只提示：它们不会进上传包

用法：
    python tools/validate_skill.py
    python tools/validate_skill.py --json
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # 自检/打包本身不得产生 __pycache__

ROOT = Path(__file__).resolve().parent.parent

REQUIRED_FIELDS = ("name", "display_name", "display_name_en", "description",
                   "description_zh", "description_en", "version", "author")
LIST_FIELDS = ("examples_zh", "examples_en")
MAX_EXAMPLES = 3  # 平台硬限制：examples_zh / examples_en 最多 3 条
FORBIDDEN_DIRS = {"__pycache__", ".pytest_cache", ".git", ".claude", ".vscode",
                  ".idea", "dist", "build", "backups", "crm", "sales-calendar",
                  "followups", "sales-meetings", "exports", "ocr_watch", "data"}
FORBIDDEN_SUFFIXES = {".pyc", ".pyo", ".pyd", ".so", ".dll", ".exe", ".db",
                      ".sqlite", ".sqlite3", ".bak", ".zip", ".7z", ".rar",
                      ".docx", ".doc", ".pdf", ".pptx", ".xlsx", ".xls",
                      ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico",
                      ".mp3", ".mp4", ".mov", ".wav"}
TEXT_SUFFIXES = {".md", ".py", ".json", ".txt", ".yml", ".yaml", ".sh", ".csv",
                 ".toml", ".ini", ".cfg", ".tpl"}
MAX_FILE_BYTES = 1024 * 1024          # 单文件 1MB（SKILL.md 允许 2MB）
MAX_TOTAL_BYTES = 20 * 1024 * 1024    # 整包 20MB
MAX_FILES = 500

# 上传包白名单：规范只定义 SKILL.md + 这三类子目录；其余都是开发资产，不进包
PACK_FILES = ("SKILL.md",)
PACK_DIRS = ("references", "scripts", "templates")
DEV_ONLY_DIRS = ("tests", "tools")
REPO_ONLY_FILES = ("README.md", "run_tests.py", "gitignore_rules.txt")


class Report:
    def __init__(self):
        self.errors, self.warnings, self.info = [], [], []

    def error(self, msg):
        self.errors.append(msg)

    def warn(self, msg):
        self.warnings.append(msg)

    def note(self, msg):
        self.info.append(msg)


def parse_frontmatter(text):
    """解析 SKILL.md 的 YAML frontmatter（标量 + 一层列表/映射）。"""
    if not text.startswith("---"):
        return None, text
    parts = text.split("---", 2)
    if len(parts) < 3:
        return None, text
    raw, body = parts[1], parts[2]
    data = {}
    key, block = None, False
    for line in raw.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line.startswith((" ", "\t")) and key:
            stripped = line.strip()
            if block:
                data[key] = (data[key] + " " + stripped).strip()
                continue
            if stripped.startswith("- "):
                if isinstance(data.get(key), dict) and not data[key]:
                    data[key] = []
                if isinstance(data.get(key), list):
                    data[key].append(stripped[2:].strip().strip("\"'"))
                continue
            if ":" in stripped and isinstance(data.get(key), dict):
                k, v = stripped.split(":", 1)
                data[key][k.strip()] = v.strip().strip("\"'")
            continue
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        key, value = key.strip(), value.strip()
        block = value in (">", "|")
        if block:
            data[key] = ""
        elif value == "":
            data[key] = {}
        elif value.startswith("[") and value.endswith("]"):
            inner = value[1:-1].strip()
            data[key] = [x.strip().strip("\"'") for x in inner.split(",") if x.strip()]
        else:
            data[key] = value.strip("\"'")
    return data, body


def _walk_files(root):
    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = Path(dirpath).relative_to(root)
        dirnames[:] = sorted(d for d in dirnames if d not in (".git",))
        for name in sorted(filenames):
            yield rel_dir / name, Path(dirpath) / name


def validate(root=ROOT):
    root = Path(root).resolve()
    rep = Report()

    skill_md = root / "SKILL.md"
    if not skill_md.is_file():
        rep.error("缺少 SKILL.md（技能包必须项）")
        return rep, None, None

    raw = skill_md.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        rep.warn("SKILL.md 带 UTF-8 BOM：部分解析器会把它当作正文首字符，建议去掉（打包时会自动剥离）")
    if b"\r\n" in raw:
        rep.warn("SKILL.md 使用 CRLF 行尾：建议转 LF（打包时会自动转换），个别解析器对 \\r 敏感")
    if not raw.lstrip(b"\xef\xbb\xbf").startswith(b"---"):
        rep.error("SKILL.md 首行必须是 ---（frontmatter 起始），当前为 %r"
                  % raw[:12])

    text = skill_md.read_text(encoding="utf-8", errors="replace")
    fm, body = parse_frontmatter(text)
    if fm is None:
        rep.error("SKILL.md 缺少 --- 包裹的 YAML frontmatter")
        return rep, None, text

    for field in REQUIRED_FIELDS:
        value = fm.get(field)
        if isinstance(value, dict) or not str(value or "").strip():
            rep.error("frontmatter 缺少必填字段或为空: %s" % field)

    for field in LIST_FIELDS:
        if field in fm:
            if not isinstance(fm[field], list) or not fm[field]:
                rep.error("%s 应为非空列表" % field)
            elif len(fm[field]) > MAX_EXAMPLES:
                rep.error("%s 最多 %d 个示例，当前 %d 个（平台会解析失败）"
                          % (field, MAX_EXAMPLES, len(fm[field])))
            elif len(fm[field]) < 3:
                rep.warn("%s 建议至少 3 条（当前 %d 条）" % (field, len(fm[field])))
        else:
            rep.warn("缺少可选字段 %s（详情页【试试这样用】会为空）" % field)

    if "allowed-tools" in fm and not isinstance(fm["allowed-tools"], str):
        rep.error("allowed-tools 应为逗号分隔字符串")

    version = str(fm.get("version", ""))
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        rep.error("version 应为语义化版本（如 5.2.0），当前 %r" % version)

    name = str(fm.get("name", ""))
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name):
        rep.warn("name 非小写连字符格式: %r（规范未强制，但建议统一）" % name)
    if root.name != name:
        rep.warn("目录名 %r 与技能 name %r 不一致（打包时会以 name 作为根目录）"
                 % (root.name, name))

    if len(body.strip()) < 500:
        rep.error("SKILL.md 正文过短（<500 字符），无法承担执行手册")

    for d in PACK_DIRS:
        if not (root / d).is_dir():
            rep.error("缺少子目录 %s/（本包必须有）" % d)

    # 顶层布局：规范只认 SKILL.md + references/scripts/templates
    dev_dirs = []
    for entry in sorted(root.iterdir()):
        if entry.name.startswith(".") or entry.name in PACK_FILES or entry.name in PACK_DIRS:
            continue
        if entry.is_dir() and entry.name in DEV_ONLY_DIRS:
            dev_dirs.append(entry.name)
            continue
        if entry.is_file() and entry.name in REPO_ONLY_FILES:
            continue
        rep.warn("顶层存在规范外的条目 %r：不会进上传包（打包只取 %s）"
                 % (entry.name, " / ".join(PACK_FILES + PACK_DIRS)))
    if dev_dirs:
        rep.note("开发资产目录（不进包）: %s" % " / ".join(dev_dirs))

    # 文件卫生
    total = 0
    count = 0
    binaries = []
    for rel, path in _walk_files(root):
        count += 1
        total += path.stat().st_size
        if any(part in FORBIDDEN_DIRS for part in rel.parts[:-1]):
            rep.error("发现不应上传的目录内容: %s" % rel.as_posix())
            continue
        if path.name.startswith(".") and path.name not in (".gitignore",):
            rep.error("发现隐藏文件（上传系统可能拦截）: %s" % rel.as_posix())
        suffix = path.suffix.lower()
        if suffix in FORBIDDEN_SUFFIXES:
            binaries.append(rel.as_posix())
        limit = MAX_FILE_BYTES * 2 if rel.name == "SKILL.md" else MAX_FILE_BYTES
        if path.stat().st_size > limit:
            rep.error("文件过大（%dKB）: %s" % (path.stat().st_size // 1024, rel.as_posix()))
    if binaries:
        rep.error("发现二进制/运行期文件，上传前必须清理: %s" % ", ".join(binaries[:8]))
    if count > MAX_FILES:
        rep.error("文件数量 %d 超过建议上限 %d" % (count, MAX_FILES))
    if total > MAX_TOTAL_BYTES:
        rep.error("包体 %.1fMB 超过上限 %dMB"
                  % (total / 1024 / 1024, MAX_TOTAL_BYTES // 1024 // 1024))

    # Python / JSON 可解析
    for rel, path in _walk_files(root):
        if path.suffix.lower() == ".py":
            try:
                compile(path.read_text(encoding="utf-8"), str(path), "exec")
            except (SyntaxError, UnicodeDecodeError) as e:
                rep.error("Python 语法错误 %s: %s" % (rel.as_posix(), e))
        elif path.suffix.lower() == ".json":
            try:
                json.loads(path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError) as e:
                rep.error("JSON 解析失败 %s: %s" % (rel.as_posix(), e))

    # 文档引用存在性
    refs = set(re.findall(
        r"(?:^|[\s`(])((?:references|scripts|templates|profiles|samples|tools)/[A-Za-z0-9_\-./]+\.(?:md|py|json|txt|sh))",
        body))
    missing = sorted(r for r in refs if not (root / r).is_file())
    if missing:
        rep.warn("SKILL.md 引用了不存在的文件: %s" % ", ".join(missing[:8]))

    # 版本 / 工具数一致性（MCP 服务对外声明 vs 文档口径）
    mcp = root / "scripts" / "mcp_server.py"
    if mcp.is_file():
        mcp_text = mcp.read_text(encoding="utf-8")
        m = re.search(r'SERVER_INFO\s*=\s*\{[^}]*"version"\s*:\s*"([^"]+)"', mcp_text)
        if m and m.group(1) != version:
            rep.error("mcp_server.SERVER_INFO.version=%s 与 SKILL.md version=%s 不一致"
                      % (m.group(1), version))
        tools = count_mcp_tools(mcp_text)
        # 只认「N 个工具分组」这处权威声明，避免命中历史更新日志里的旧数字
        declared = re.findall(r"(\d+)\s*个工具分组", body)
        wrong = sorted({int(x) for x in declared} - {tools}) if tools else []
        if wrong:
            rep.error("SKILL.md 宣称 %s 个 MCP 工具，但 TOOL_SPECS 实际 %d 个"
                      % ("/".join(str(x) for x in wrong), tools))
        if tools:
            rep.note("MCP 工具数 %d 个（含成交登记与业绩看板）" % tools)

    rep.note("文件 %d 个｜%.2fMB｜名称 %s｜版本 %s｜上传包 = SKILL.md + %s"
             % (count, total / 1024 / 1024, name or "?", version or "?",
                " + ".join(d + "/" for d in PACK_DIRS)))
    return rep, fm, body


def count_mcp_tools(mcp_text):
    """统计 TOOL_SPECS 里的工具条数（不 import，避免副作用）。"""
    start = mcp_text.find("TOOL_SPECS = [")
    if start < 0:
        return 0
    end = mcp_text.find("\n]\n", start)
    block = mcp_text[start:end if end > 0 else len(mcp_text)]
    return len(re.findall(r'\{"name":\s*"', block))


def print_report(rep, as_json=False):
    if as_json:
        print(json.dumps({"errors": rep.errors, "warnings": rep.warnings,
                          "info": rep.info}, ensure_ascii=False, indent=2))
        return
    print("=" * 74)
    print("  WorkBuddy 技能包自检: %s" % ROOT)
    print("=" * 74)
    for line in rep.info:
        print("  [INFO] %s" % line)
    for line in rep.warnings:
        print("  [WARN] %s" % line)
    for line in rep.errors:
        print("  [FAIL] %s" % line)
    print("-" * 74)
    if rep.errors:
        print("  结论：不可上传（%d 个错误 / %d 个警告）" % (len(rep.errors), len(rep.warnings)))
    else:
        print("  结论：通过（0 错误 / %d 个警告），可打包上传" % len(rep.warnings))
    print("=" * 74)


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError, OSError):
            pass
    ap = argparse.ArgumentParser(description="WorkBuddy 技能包上传前自检（v5.3）")
    ap.add_argument("--path", default=str(ROOT), help="技能根目录（默认本脚本上一级）")
    ap.add_argument("--json", action="store_true", help="机读 JSON 输出")
    args = ap.parse_args(argv)

    rep, _, _ = validate(args.path)
    print_report(rep, args.json)
    return 1 if rep.errors else 0


if __name__ == "__main__":
    sys.exit(main())
