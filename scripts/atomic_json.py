# -*- coding: utf-8 -*-
"""原子 JSON 存储辅助（v5.0 新增）

customer_tracker / sales_calendar 共用的落盘通道，修复 v4 及以前
「open(path, "w") 先截断再写」在半写崩溃时损坏整个库文件的问题：

- save_json_atomic：写临时文件 → fsync → 滚动备份 .bak → os.replace 原子替换；
  任何一步崩溃，原库文件保持完整，且留有上一次成功写入的 .bak 副本
- FileLock：尽力而为的跨进程文件锁（fcntl/msvcrt），防止 MCP server 并发
  读-改-写互相覆盖；平台不支持或加锁失败时静默降级为无锁（不阻塞 CLI 使用）
"""
import json
import os
import shutil
import tempfile

try:
    import fcntl
except ImportError:
    fcntl = None
try:
    import msvcrt
except ImportError:
    msvcrt = None


class FileLock:
    """基于同名 sidecar（<path>.lock）的排他锁；失败时降级为 no-op。"""

    def __init__(self, path):
        self.lock_path = str(path) + ".lock"
        self._fh = None
        self._locked = False

    def __enter__(self):
        try:
            dir_name = os.path.dirname(self.lock_path)
            if dir_name:
                os.makedirs(dir_name, exist_ok=True)
            fresh = not os.path.exists(self.lock_path)
            self._fh = open(self.lock_path, "a+b")
            if fresh:
                self._fh.write(b"x")
                self._fh.flush()
            self._fh.seek(0)
            if fcntl is not None:
                fcntl.flock(self._fh.fileno(), fcntl.LOCK_EX)
                self._locked = True
            elif msvcrt is not None:
                msvcrt.locking(self._fh.fileno(), msvcrt.LK_LOCK, 1)
                self._locked = True
        except OSError:
            self._locked = False
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        fh = self._fh
        self._fh = None
        if fh is None:
            return False
        try:
            if self._locked and fcntl is not None:
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
            elif self._locked and msvcrt is not None:
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        try:
            fh.close()
        except OSError:
            pass
        return False


def save_json_atomic(path, data, backup=True):
    """原子写入 JSON：tmp → fsync → 备份旧文件为 .bak → os.replace。

    与旧 save_store 行为一致（UTF-8 / ensure_ascii=False / indent=2 / 行尾 \\n、
    自动建目录、异常抛 OSError），仅额外保证崩溃安全。
    """
    dir_name = os.path.dirname(path) or "."
    os.makedirs(dir_name, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    with FileLock(path):
        fd, tmp_path = tempfile.mkstemp(dir=dir_name, prefix=".tmp-", suffix=".json")
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())
            if backup and os.path.exists(path):
                try:
                    shutil.copyfile(path, "%s.bak" % path)
                except OSError:
                    pass
            os.replace(tmp_path, path)
        except BaseException:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise
