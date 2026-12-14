#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_skill.py — 按 WorkBuddy 规范打包技能 zip（v5.3）

严格按 https://open.workbuddy.cn/docs/skill 的结构出包：

    {name}/
      SKILL.md            ← 唯一必需文件
      references/         ← 参考资料（含 profiles/ samples/）
      scripts/            ← 可执行脚本
      templates/          ← 模板

`tests/`、`tools/`、`run_tests.py` 等开发资产一律不进包（zip 里多一层目录
或混入非规范文件，是最常见的上传解析失败原因）。

流程：先跑 validate_skill 同一套检查 → 只取白名单条目 → 打包 → **读回 zip 复验**
（根目录、必需文件、无二进制、无规范外路径），复验失败自动删除产物并返回非 0。

用法：
    python tools/build_skill.py                          # folder + flat 两种 zip + 解包目录
    python tools/build_skill.py --layout folder           # 只出 {name}/SKILL.md 形态
    python tools/build_skill.py --layout flat             # 只出 SKILL.md 在根目录的形态
    python tools/build_skill.py --out-dir "D:/xxx" --json
    python tools/build_skill.py --no-unpacked             # 不输出解包目录
"""
import argparse
import json
import sys
import zipfile
from pathlib import Path

sys.dont_write_bytecode = True  # 打包过程不得产生 __pycache__

sys.path.insert(0, str(Path(__file__).resolve().parent))
import validate_skill  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def _iter_packable(root):
    """只产出上传包白名单内的文件，且跳过二进制/隐藏文件。"""
    for rel, path in validate_skill._walk_files(root):
        top = rel.parts[0] if rel.parts else ""
        if top in validate_skill.PACK_DIRS:
            pass
        elif top in validate_skill.PACK_FILES and len(rel.parts) == 1:
            pass
        else:
            continue
        if path.suffix.lower() in validate_skill.FORBIDDEN_SUFFIXES:
            continue
        if path.name.startswith("."):
            continue
        yield rel, path


def _read_text_bytes(path):
    """统一行尾为 LF、去掉 UTF-8 BOM，避免解析器因 \\r 或 BOM 认不出文件。"""
    data = path.read_bytes()
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    if b"\x00" in data[:1024]:  # 二进制兜底（白名单里理论上不会有）
        return data
    return data.replace(b"\r\n", b"\n")


def verify_zip(zip_path, name, layout="folder"):
    """读回 zip 复验结构；返回 (ok, 问题列表, 文件数)。

    layout="folder"：`{name}/SKILL.md`（文档目录树的标准形态）
    layout="flat"  ：`SKILL.md` 直接在压缩包根目录（部分解析器只认这一层）
    """
    problems = []
    try:
        with zipfile.ZipFile(zip_path) as zf:
            names = [n for n in zf.namelist() if not n.endswith("/")]
            corrupt = zf.testzip()
    except (zipfile.BadZipFile, OSError) as e:
        return False, ["产物无法作为 zip 打开: %s" % e], 0
    if corrupt:
        problems.append("zip 内文件损坏: %s" % corrupt)

    if layout == "flat":
        if "SKILL.md" not in names:
            problems.append("缺少根目录文件 SKILL.md（flat 布局）")
        for entry in names:
            parts = entry.split("/")
            if parts[0] in validate_skill.PACK_DIRS and len(parts) >= 2:
                continue
            if parts[0] in validate_skill.PACK_FILES and len(parts) == 1:
                continue
            problems.append("规范外路径: %s" % entry)
        return not problems, problems, len(names)

    if "%s/SKILL.md" % name not in names:
        problems.append("缺少根目录文件 %s/SKILL.md" % name)
    for entry in names:
        parts = entry.split("/")
        if parts[0] != name:
            problems.append("根目录不是技能名: %s" % entry)
            continue
        if len(parts) < 2:
            continue
        second = parts[1]
        if second in validate_skill.PACK_DIRS:
            if len(parts) < 3:  # 目录条目（正常打包不会写入空目录）
                problems.append("疑似空目录条目: %s" % entry)
            continue
        if second in validate_skill.PACK_FILES and len(parts) == 2:
            continue
        problems.append("规范外路径: %s" % entry)
    return not problems, problems, len(names)


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError, OSError):
            pass
    ap = argparse.ArgumentParser(description="打包 WorkBuddy 技能 zip（v5.3）")
    ap.add_argument("--out-dir", default=str(ROOT.parent),
                    help="输出目录（默认技能上级目录）")
    ap.add_argument("--layout", choices=("folder", "flat", "both"), default="both",
                    help="folder=带 {name}/ 一层；flat=SKILL.md 在包根；both=两种都出")
    ap.add_argument("--no-unpacked", action="store_true",
                    help="不额外输出解包目录（给按路径导入的场景用）")
    ap.add_argument("--json", action="store_true", help="机读 JSON 输出")
    args = ap.parse_args(argv)

    rep, fm, _ = validate_skill.validate(ROOT)
    if rep.errors:
        validate_skill.print_report(rep, args.json)
        print("打包中止：请先修复上面的错误。", file=sys.stderr)
        return 1

    name = str(fm.get("name") or ROOT.name)
    version = str(fm.get("version") or "0.0.0")
    out_dir = Path(args.out_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    files = list(_iter_packable(ROOT))
    layouts = ("folder", "flat") if args.layout == "both" else (args.layout,)
    outputs = []

    for layout in layouts:
        suffix = "" if layout == "folder" else "-flat"
        zip_path = out_dir / ("%s-v%s%s.zip" % (name, version, suffix))
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for rel, path in files:
                arc = rel.as_posix() if layout == "flat" else "%s/%s" % (name, rel.as_posix())
                zf.writestr(arc, _read_text_bytes(path))
        ok, problems, count = verify_zip(zip_path, name, layout)
        if not ok:
            zip_path.unlink(missing_ok=True)
            print("打包复验失败（%s），已删除产物：" % layout, file=sys.stderr)
            for p in problems[:10]:
                print("  - %s" % p, file=sys.stderr)
            return 1
        outputs.append({
            "layout": layout,
            "zip": str(zip_path),
            "size": zip_path.stat().st_size,
            "count": count,
            "root": "SKILL.md" if layout == "flat" else "%s/SKILL.md" % name,
        })

    unpacked = None
    if not args.no_unpacked:
        import shutil
        unpacked = out_dir / name
        if unpacked.exists():
            shutil.rmtree(unpacked)
        for rel, path in files:
            target = unpacked / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(_read_text_bytes(path))

    payload = {
        "name": name,
        "version": version,
        "verified": True,
        "outputs": outputs,
        "unpacked_dir": str(unpacked) if unpacked else None,
        "warnings": rep.warnings,
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print("✓ 已打包并复验（共 %d 个 zip）" % len(outputs))
        for out in outputs:
            print("  [%s] %s" % (out["layout"], out["zip"]))
            print("        根 %s｜文件 %d 个｜%.2fMB" % (
                out["root"], out["count"], out["size"] / 1024 / 1024))
        if unpacked:
            print("  [解包目录] %s（按路径导入时选这里）" % unpacked)
        if rep.warnings:
            print("  提醒：%d 条警告（--json 查看）" % len(rep.warnings))
    return 0


if __name__ == "__main__":
    sys.exit(main())
