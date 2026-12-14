# -*- coding: utf-8 -*-
"""字幕 OCR 采集器（ocr_capture.py，可选录入手段之一）

【定位】CRM 销售支持系统的会中信息录入可选手段之一（与手动粘贴/转写文件/线下速记并列），
非核心功能；核心为客户档案、销售日历、流程自动化。

对截图做 OCR，把识别出的字幕行去重后输出，供 infer_customer.py 实时分析。
OCR 后端按顺序尝试：rapidocr_onnxruntime → paddleocr；都没有则打印安装指引并以退出码 2 退出。
第三方依赖全部延迟到使用时才 import，脚本无依赖也能 --help / --demo。

用法：
  python ocr_capture.py --image shot.png                # 单张识别
  python ocr_capture.py --watch shots/ --out live.txt   # 轮询监控文件夹（默认 2 秒）
  python ocr_capture.py --demo                          # 查看用法与管道示例
"""
import argparse
import glob
import os
import sys
import time

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

# 修复 BUG-003：扩展支持的图片格式（bmp/webp/gif/tiff 也是常见截图格式）
IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".bmp", ".webp", ".gif", ".tiff")

INSTALL_HINT = (
    "未找到可用的 OCR 后端。请先安装其一：\n"
    "  pip install rapidocr-onnxruntime   （推荐，轻量离线）\n"
    "  pip install paddleocr paddlepaddle （备选）"
)


def load_backend():
    """按顺序尝试加载 OCR 后端，返回 (名称, 识别函数)；都不可用返回 None。"""
    try:
        from rapidocr_onnxruntime import RapidOCR  # 延迟 import
        engine = RapidOCR()

        def recognize(image_path):
            result, _ = engine(image_path)
            if not result:
                return []
            return [str(item[1]) for item in result]

        return "rapidocr_onnxruntime", recognize
    except Exception:
        pass
    try:
        import paddleocr  # 延迟 import
        import inspect
        try:
            legacy = "show_log" in inspect.signature(paddleocr.PaddleOCR.__init__).parameters
        except (TypeError, ValueError):
            legacy = False
        if legacy:
            # paddleocr 2.x：ocr() 返回嵌套列表 [[box, (text, conf)], ...]
            engine = paddleocr.PaddleOCR(use_angle_cls=True, lang="ch", show_log=False)

            def recognize(image_path):
                result = engine.ocr(image_path, cls=True)
                lines = []
                for page in result or []:
                    for item in page or []:
                        try:
                            lines.append(str(item[1][0]))
                        except (TypeError, IndexError):
                            continue
                return lines
        else:
            # paddleocr 3.x：移除 use_angle_cls/show_log，ocr() 已废弃改用 predict()
            engine = paddleocr.PaddleOCR(lang="ch")

            def recognize(image_path):
                lines = []
                for page in engine.predict(image_path) or []:
                    for text in page.get("rec_texts") or []:
                        lines.append(str(text))
                return lines

        return "paddleocr", recognize
    except Exception:
        pass
    return None


def normalize(text):
    """行规范化：去除全部空白字符后用于去重比较。"""
    return "".join(text.split())


class LineEmitter:
    """去重输出：规范化后与已输出集合比较，重复跳过。"""

    def __init__(self, out_path=None):
        self.seen = set()
        self.out_path = out_path
        self._fh = None
        if out_path:
            self._fh = open(out_path, "a", encoding="utf-8", newline="\n")

    def emit(self, lines):
        new_lines = []
        for line in lines:
            key = normalize(line)
            if not key or key in self.seen:
                continue
            self.seen.add(key)
            new_lines.append(line.strip())
            if self._fh:
                self._fh.write(line.strip() + "\n")
                self._fh.flush()
            else:
                print(line.strip(), flush=True)
        return new_lines

    def close(self):
        if self._fh:
            self._fh.close()


def cmd_image(recognize, image_path, emitter):
    lines = recognize(image_path)
    emitter.emit(lines)
    return 0


def _file_stable(path, interval=0.5, checks=2):
    """检查文件大小是否稳定（避免处理正在写入的截图文件）。"""
    if not os.path.isfile(path):
        return False
    prev = os.path.getsize(path)
    for _ in range(checks):
        time.sleep(interval)
        cur = os.path.getsize(path)
        if cur != prev:
            return False
        prev = cur
    return prev > 0


def cmd_watch(recognize, watch_dir, interval, emitter):
    processed = set()
    print("监控文件夹: %s（每 %.1f 秒轮询，Ctrl+C 停止）" % (watch_dir, interval), flush=True)
    try:
        while True:
            files = sorted(
                p for p in glob.glob(os.path.join(watch_dir, "*"))
                if os.path.splitext(p)[1].lower() in IMAGE_EXTS
            )
            for path in files:
                if path in processed:
                    continue
                if not _file_stable(path):
                    continue
                processed.add(path)
                try:
                    lines = recognize(path)
                except Exception as e:
                    print("识别失败 %s: %s" % (path, e), file=sys.stderr)
                    continue
                news = emitter.emit(lines)
                if news:
                    print("# %s 新增 %d 行" % (os.path.basename(path), len(news)),
                          file=sys.stderr, flush=True)
            time.sleep(interval)
    except KeyboardInterrupt:
        print("\n已停止监控。", file=sys.stderr)
    return 0


def print_demo():
    print("""══════ 字幕 OCR 采集器（可选录入手段之一）══════

定位：CRM 销售支持系统的会中信息录入可选手段之一（与手动粘贴/转写文件/线下速记并列）。
功能：对会议截图做 OCR，把字幕行去重后输出，供人性推测脚本实时分析。

1) 单张图片识别：
   python ocr_capture.py --image shot.png

2) 轮询监控截图文件夹（每 2 秒检查新 jpg/png，识别去重后追加输出）：
   python ocr_capture.py --watch shots/ --out live.txt
   python ocr_capture.py --watch shots/ --interval 1.0        # 直接打印到 stdout

3) 配合会中实时人性推测（推荐管道）：
   终端 A：python ocr_capture.py --watch shots/ --out live.txt
   终端 B：开会过程中随时执行  python infer_customer.py live.txt
   即可按最新字幕刷新提示卡（DISC 画像 / 购买阶段 / 异议 / 合规告警）。

OCR 后端按顺序自动选择：rapidocr_onnxruntime → paddleocr。
都没有时脚本会打印安装指引并以退出码 2 退出（--demo 不受影响）。""")


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="字幕 OCR 采集器（可选录入手段之一）：截图识别 → 行去重 → 输出给 infer_customer.py"
    )
    parser.add_argument("--image", help="单张图片识别（jpg/png）")
    parser.add_argument("--watch", help="轮询监控文件夹，识别新出现的 jpg/png")
    parser.add_argument("--interval", type=float, default=2.0, help="监控轮询间隔秒数（默认 2）")
    parser.add_argument("--out", help="输出追加到文件；缺省打印到 stdout")
    parser.add_argument("--demo", action="store_true", help="打印用法说明与管道示例（不依赖 OCR 库）")
    args = parser.parse_args(argv)

    if args.demo:
        print_demo()
        return 0

    if not args.image and not args.watch:
        parser.print_help()
        return 0

    backend = load_backend()
    if backend is None:
        print(INSTALL_HINT, file=sys.stderr)
        return 2
    name, recognize = backend
    print("OCR 后端: %s" % name, file=sys.stderr)

    try:
        emitter = LineEmitter(args.out)
    except OSError as e:
        print("无法打开输出文件: %s" % e, file=sys.stderr)
        return 2
    try:
        if args.image:
            if not os.path.isfile(args.image):
                print("图片不存在: %s" % args.image, file=sys.stderr)
                return 2
            try:
                return cmd_image(recognize, args.image, emitter)
            except Exception as e:
                print("识别失败 %s: %s" % (args.image, e), file=sys.stderr)
                return 2
        if not os.path.isdir(args.watch):
            print("监控目录不存在: %s" % args.watch, file=sys.stderr)
            return 2
        return cmd_watch(recognize, args.watch, args.interval, emitter)
    finally:
        emitter.close()


if __name__ == "__main__":
    sys.exit(main())
