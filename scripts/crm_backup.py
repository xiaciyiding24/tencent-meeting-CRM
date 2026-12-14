#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""crm_backup.py — 客户数据备份 / 校验 / 恢复（v5.2 新增）

客户库与销售日历是本地 JSON 事实源，误删、误合并、迁移失败都会造成不可逆损失。
本脚本提供一条最小可用的数据安全链路：

    create  → 打包 crm/ + sales-calendar/ + followups/，附 manifest（大小 + SHA256）
    list    → 列出备份及其中文件数量、skill 版本、生成时间
    restore → 校验清单与哈希 → 自动做一次"恢复前安全备份" → 逐文件原子覆盖

安全设计：
- **只恢复白名单目录**（crm/、sales-calendar/、followups/、sales-meetings/），
  拒绝绝对路径、盘符、`..` 穿越（zip-slip）。
- **哈希校验**：manifest 里记录的 SHA256 对不上就整体拒绝恢复，不写入半套数据。
- **可预演**：restore 支持 `--dry-run`；真正恢复必须显式 `--yes`。
- **恢复前自动备份**：默认先打一份 pre-restore 备份，失败可回退。
- **只覆盖不删除**：恢复不会删除当前存在但备份里没有的文件，避免误删新数据。

用法：
    python scripts/crm_backup.py create
    python scripts/crm_backup.py list
    python scripts/crm_backup.py restore --file backups/crm-backup-20261202-101500.zip --dry-run
    python scripts/crm_backup.py restore --file <zip> --yes
"""
import argparse
import hashlib
import json
import os
import re
import sys
import zipfile
from datetime import datetime
from pathlib import Path, PurePosixPath

SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_DIR = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import customer_tracker  # noqa: E402
import sales_calendar    # noqa: E402

BACKUP_SCHEMA = 1
ALLOWED_PREFIXES = ("crm/", "sales-calendar/", "followups/", "sales-meetings/")
SKIP_SUFFIXES = (".db", ".sqlite", ".sqlite3", ".tmp", ".pyc")
MAX_FILES = 5000
MAX_TOTAL_BYTES = 200 * 1024 * 1024


def _skill_version():
    """从 SKILL.md frontmatter 读取版本，读不到就用 unknown。"""
    try:
        text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    except OSError:
        return "unknown"
    m = re.search(r"(?m)^version:\s*([0-9][0-9A-Za-z.\-]*)", text)
    return m.group(1) if m else "unknown"


def _sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _rel_posix(path, root):
    try:
        return Path(os.path.abspath(path)).relative_to(root).as_posix()
    except ValueError:
        return None


def _iter_dir(directory, include_backups=False):
    if not os.path.isdir(directory):
        return
    for dirpath, dirnames, filenames in os.walk(directory):
        dirnames[:] = [d for d in dirnames if d not in ("__pycache__", ".git")]
        for name in filenames:
            if name.endswith(SKIP_SUFFIXES):
                continue
            if not include_backups and ".bak" in name:
                continue
            yield os.path.join(dirpath, name)


def collect_sources(crm_path, calendar_path, followups_dir="followups",
                    meetings_dir="sales-meetings", include_index=False,
                    include_backups=False, include_meetings=False):
    """收集待备份文件，返回 [(绝对路径, 相对 POSIX 路径)]。"""
    root = Path(os.getcwd()).resolve()
    candidates = [crm_path, calendar_path]
    candidates += list(_iter_dir(followups_dir, include_backups))
    if include_meetings:
        candidates += list(_iter_dir(meetings_dir, include_backups))
    if include_index:
        candidates.append(str(Path(crm_path).parent / "sales_index.db"))

    items, seen = [], set()
    for raw in candidates:
        if not raw or not os.path.isfile(raw):
            continue
        rel = _rel_posix(raw, root)
        if rel is None:
            print("跳过工作目录外的文件（不可安全恢复）: %s" % raw, file=sys.stderr)
            continue
        if rel.endswith(SKIP_SUFFIXES) or (rel.endswith(".db") and not include_index):
            continue
        if not include_backups and ".bak" in os.path.basename(rel):
            continue
        if rel in seen:
            continue
        seen.add(rel)
        items.append((os.path.abspath(raw), rel))
    return sorted(items, key=lambda x: x[1])


def create_backup(out_dir="backups", crm_path=customer_tracker.DEFAULT_CRM,
                  calendar_path=sales_calendar.DEFAULT_DB, include_index=False,
                  include_backups=False, include_meetings=False, prefix="crm-backup"):
    """打包数据并写入 manifest；返回备份描述 dict。"""
    sources = collect_sources(crm_path, calendar_path,
                              include_index=include_index,
                              include_backups=include_backups,
                              include_meetings=include_meetings)
    if not sources:
        raise ValueError("没有可备份的数据文件（客户库/日历/跟进计划都不存在）")

    os.makedirs(out_dir, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    zip_path = os.path.join(out_dir, "%s-%s.zip" % (prefix, stamp))
    manifest = {
        "schema": BACKUP_SCHEMA,
        "skill": "crm-sales-support",
        "skill_version": _skill_version(),
        "created_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "files": [],
    }
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for abs_path, rel in sources:
            data = Path(abs_path).read_bytes()
            zf.writestr(rel, data)
            manifest["files"].append({
                "path": rel, "size": len(data), "sha256": _sha256_bytes(data),
            })
        zf.writestr("manifest.json",
                    json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"))

    return {
        "path": os.path.abspath(zip_path),
        "created_at": manifest["created_at"],
        "skill_version": manifest["skill_version"],
        "count": len(manifest["files"]),
        "size": os.path.getsize(zip_path),
        "files": [f["path"] for f in manifest["files"]],
    }


def _read_manifest(zf):
    try:
        raw = zf.read("manifest.json")
    except KeyError:
        raise ValueError("备份包缺少 manifest.json，无法校验")
    try:
        manifest = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ValueError("manifest.json 解析失败: %s" % e)
    if not isinstance(manifest, dict) or manifest.get("schema") != BACKUP_SCHEMA:
        raise ValueError("备份包 schema 不受支持（期望 %d）" % BACKUP_SCHEMA)
    if not isinstance(manifest.get("files"), list):
        raise ValueError("manifest.files 缺失或格式错误")
    return manifest


def _safe_member(name):
    """校验 zip 成员路径，拒绝穿越/绝对路径/盘符。"""
    if not name or name.endswith("/"):
        return False
    if "\\" in name:
        raise ValueError("备份包含反斜杠路径（不安全）: %s" % name)
    if name.startswith("/") or re.match(r"^[A-Za-z]:", name):
        raise ValueError("备份包含绝对路径（不安全）: %s" % name)
    parts = PurePosixPath(name).parts
    if ".." in parts or "." in parts:
        raise ValueError("备份包含路径穿越（不安全）: %s" % name)
    return True


def inspect_backup(zip_path):
    """读取并校验备份包（不改动磁盘）。返回 (manifest, files)。"""
    if not os.path.isfile(zip_path):
        raise ValueError("备份文件不存在: %s" % zip_path)
    with zipfile.ZipFile(zip_path) as zf:
        infos = [i for i in zf.infolist() if not i.is_dir()]
        if len(infos) > MAX_FILES:
            raise ValueError("备份文件数量 %d 超过上限 %d" % (len(infos), MAX_FILES))
        total = sum(i.file_size for i in infos)
        if total > MAX_TOTAL_BYTES:
            raise ValueError("备份解压后 %.1fMB 超过上限 %dMB"
                             % (total / 1024 / 1024, MAX_TOTAL_BYTES // 1024 // 1024))
        for info in infos:
            _safe_member(info.filename)
        manifest = _read_manifest(zf)
        files = []
        for entry in manifest["files"]:
            rel = str(entry.get("path") or "")
            _safe_member(rel)
            if not any(rel.startswith(p) for p in ALLOWED_PREFIXES):
                raise ValueError("备份包含不允许恢复的目录: %s（仅允许 %s）"
                                 % (rel, "/".join(ALLOWED_PREFIXES)))
            try:
                info = zf.getinfo(rel)
            except KeyError:
                raise ValueError("manifest 声明的文件在包内缺失: %s" % rel)
            data = zf.read(info)
            if len(data) != entry.get("size"):
                raise ValueError("文件大小校验失败: %s" % rel)
            if _sha256_bytes(data) != entry.get("sha256"):
                raise ValueError("文件哈希校验失败: %s（备份可能损坏）" % rel)
            files.append({"path": rel, "data": data, "size": len(data)})
    return manifest, files


def restore_backup(zip_path, yes=False, dry_run=False, safety_backup=True,
                   crm_path=customer_tracker.DEFAULT_CRM,
                   calendar_path=sales_calendar.DEFAULT_DB):
    """校验并恢复备份。返回结果 dict。"""
    if not yes and not dry_run:
        raise ValueError("恢复是覆盖性操作，需显式 --yes 确认（可先 --dry-run 预演）")
    manifest, files = inspect_backup(zip_path)
    targets = [{"path": f["path"], "size": f["size"],
                "target": os.path.join(os.getcwd(), f["path"])} for f in files]

    if dry_run:
        return {"dry_run": True, "manifest": manifest, "files": targets,
                "count": len(targets), "safety_backup": None}

    safety = None
    if safety_backup:
        try:
            safety = create_backup(prefix="crm-backup-prerestore", crm_path=crm_path,
                                   calendar_path=calendar_path)
        except ValueError as e:
            safety = {"skipped": str(e)}

    for item in files:
        target = os.path.join(os.getcwd(), item["path"])
        os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
        tmp = target + ".restore-tmp"
        with open(tmp, "wb") as f:
            f.write(item["data"])
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, target)

    return {"dry_run": False, "count": len(files), "files": [t["path"] for t in targets],
            "safety_backup": safety, "manifest": manifest,
            "restored_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S")}


def list_backups(directory="backups"):
    """列出目录下备份包摘要（按时间倒序）。"""
    if not os.path.isdir(directory):
        return []
    result = []
    for name in os.listdir(directory):
        if not name.lower().endswith(".zip"):
            continue
        path = os.path.join(directory, name)
        item = {"path": os.path.abspath(path), "name": name,
                "size": os.path.getsize(path), "created_at": None,
                "count": None, "skill_version": None, "valid": True, "error": None}
        try:
            with zipfile.ZipFile(path) as zf:
                manifest = _read_manifest(zf)
            item.update({
                "created_at": manifest.get("created_at"),
                "count": len(manifest.get("files", [])),
                "skill_version": manifest.get("skill_version"),
            })
        except (ValueError, zipfile.BadZipFile, OSError) as e:
            item.update({"valid": False, "error": str(e)})
        result.append(item)
    result.sort(key=lambda x: (x.get("created_at") or "", x["name"]), reverse=True)
    return result


def _mb(size):
    return "%.1fMB" % (size / 1024 / 1024) if size >= 1024 * 1024 else "%.1fKB" % (size / 1024)


def main(argv=None):
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--crm", default=customer_tracker.DEFAULT_CRM, help="客户库路径")
    common.add_argument("--calendar", default=sales_calendar.DEFAULT_DB, help="销售日历路径")

    ap = argparse.ArgumentParser(description="客户数据备份/校验/恢复（v5.2）")
    sub = ap.add_subparsers(dest="command")

    p_create = sub.add_parser("create", parents=[common], help="打包客户库/日历/跟进计划")
    p_create.add_argument("--out", default="backups", help="备份输出目录（默认 backups）")
    p_create.add_argument("--include-index", action="store_true",
                          help="同时备份 SQLite 派生索引（可丢弃，默认不含）")
    p_create.add_argument("--include-backups", action="store_true",
                          help="同时备份 .bak 滚动备份文件")
    p_create.add_argument("--include-meetings", action="store_true",
                          help="同时备份 sales-meetings/ 会议状态目录")
    p_create.add_argument("--json", action="store_true", help="机读 JSON 输出")

    p_list = sub.add_parser("list", help="列出备份包")
    p_list.add_argument("--dir", default="backups", help="备份目录（默认 backups）")
    p_list.add_argument("--json", action="store_true", help="机读 JSON 输出")

    p_restore = sub.add_parser("restore", parents=[common], help="校验并恢复备份（覆盖）")
    p_restore.add_argument("--file", required=True, help="备份 zip 路径")
    p_restore.add_argument("--yes", action="store_true", help="确认覆盖恢复")
    p_restore.add_argument("--dry-run", action="store_true", help="只校验并列出将恢复的文件")
    p_restore.add_argument("--no-safety-backup", action="store_true",
                           help="恢复前不做安全备份（不推荐）")
    p_restore.add_argument("--json", action="store_true", help="机读 JSON 输出")

    args = ap.parse_args(argv)
    if not args.command:
        ap.print_help()
        return 0

    try:
        if args.command == "create":
            info = create_backup(out_dir=args.out, crm_path=args.crm,
                                 calendar_path=args.calendar,
                                 include_index=args.include_index,
                                 include_backups=args.include_backups,
                                 include_meetings=args.include_meetings)
            if args.json:
                print(json.dumps(info, ensure_ascii=False, indent=2))
            else:
                print("✓ 备份完成：%s" % info["path"])
                print("  文件 %d 个｜%s｜skill v%s"
                      % (info["count"], _mb(info["size"]), info["skill_version"]))
                for rel in info["files"]:
                    print("    - %s" % rel)
            return 0

        if args.command == "list":
            items = list_backups(args.dir)
            if args.json:
                print(json.dumps(items, ensure_ascii=False, indent=2))
            elif not items:
                print("目录 %s 下没有备份包" % args.dir)
            else:
                for item in items:
                    flag = "✓" if item["valid"] else "✗"
                    print("%s %s｜%s｜%s 个文件｜v%s%s" % (
                        flag, item["name"], item["created_at"] or "未知时间",
                        item["count"], item["skill_version"],
                        "" if item["valid"] else "｜%s" % item["error"]))
            return 0

        result = restore_backup(args.file, yes=args.yes, dry_run=args.dry_run,
                                safety_backup=not args.no_safety_backup,
                                crm_path=args.crm, calendar_path=args.calendar)
        if args.json:
            out = dict(result)
            if out.get("files") and not result["dry_run"]:
                out["files"] = [f for f in out["files"]]
            print(json.dumps(out, ensure_ascii=False, indent=2))
        elif result["dry_run"]:
            print("预演：将从 %s 恢复 %d 个文件（未写入）" % (args.file, result["count"]))
            for item in result["files"]:
                print("  → %s（%.1fKB）" % (item["path"], item["size"] / 1024))
        else:
            print("✓ 已恢复 %d 个文件" % result["count"])
            if isinstance(result.get("safety_backup"), dict) and result["safety_backup"].get("path"):
                print("  恢复前安全备份：%s" % result["safety_backup"]["path"])
            for rel in result["files"]:
                print("  ← %s" % rel)
        return 0
    except ValueError as e:
        print("错误: %s" % e, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
