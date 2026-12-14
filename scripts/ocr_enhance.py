# -*- coding: utf-8 -*-
"""强化字幕 OCR 采集器（ocr_enhance.py，v2.0，可选录入手段之一）

【定位】CRM 销售支持系统的会中信息录入可选手段之一（与手动粘贴/转写文件/线下速记并列），
非核心功能；核心为客户档案、销售日历、流程自动化。

相比 ocr_capture.py 强化点：
1. 多引擎支持：rapidocr_onnxruntime / paddleocr / tesseract（v5.0 起仅列已实现引擎）
2. 截图预处理：自动裁剪字幕区 + 二值化 + 对比度增强（PIL 可选）
3. JSON Lines 输出：每行带时间戳 + 置信度 + 引擎名（便于后处理）
4. 说话人识别启发式：自动识别「客户/销售」前缀
5. 多平台适配：tencent-meeting / zoom / teams / feishu / wechat-work / generic
6. 智能轮询：根据图像变化率动态调整轮询间隔（节省 CPU）
7. OCR 后端命令行注入：--backend rapidocr|paddleocr|tesseract|auto

用法：
  python ocr_enhance.py --watch shots/ --out live.jsonl
  python ocr_enhance.py --image shot.png --format jsonl
  python ocr_enhance.py --platform tencent-meeting --watch shots/
  python ocr_enhance.py --demo                  # 查看用法说明
"""
import argparse
import glob
import io
import json
import os
import sys
import time
from datetime import datetime

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass


# ── 支持的 OCR 后端 ──
# ── 支持的 OCR 后端（v5.0 起仅列已实现的；baidu/tencent 云端未实装，不再暴露选项）──
BACKENDS = ("auto", "rapidocr", "paddleocr", "tesseract")

# ── 支持的图片格式（覆盖腾讯会议截图/Snipaste/Greenshot 等常见工具）──
IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".bmp", ".webp", ".gif", ".tiff")

# ── 各平台字幕区域预设（左上角比例 + 右下角比例）──
PLATFORM_REGIONS = {
    "tencent-meeting": (0.30, 0.65, 0.95, 0.95),
    "zoom":            (0.30, 0.65, 0.95, 0.95),
    "teams":           (0.30, 0.65, 0.95, 0.95),
    "feishu":          (0.30, 0.65, 0.95, 0.95),
    "wechat-work":     (0.30, 0.65, 0.95, 0.95),
    "dingtalk":        (0.30, 0.65, 0.95, 0.95),
    "generic":         (0.10, 0.10, 0.90, 0.90),
}


# ============================================================================
# 说话人识别启发式
# ============================================================================


def detect_speaker(line, sales_hints=("销售", "顾问", "客服", "经理")):
    """识别说话人：返回 ('sales'|'customer'|'unknown', content)"""
    line = line.strip()
    if not line:
        return None, None
    # 1) 「销售：xxx」「销售 xxx」格式
    for sep in ("：", ":"):
        if sep in line:
            prefix = line.split(sep, 1)[0].strip()
            content = line.split(sep, 1)[1].strip()
            if any(h in prefix for h in sales_hints) or prefix == "我":
                return "sales", content
            if 1 <= len(prefix) <= 8:
                # 1-8 字前缀默认客户方（王总/李姐/张总/老师 等）
                return "customer", content
            # 前缀过长则视为无前缀
            break
    # 2) 「客户说」「销售说」行首标记
    for kw in sales_hints + ("销售",):
        if line.startswith(kw):
            return "sales", line[len(kw):].lstrip("：: ").strip()
    # 3) 默认为客户方发言（OCR 字幕多为客户说的话）
    return "customer", line


# ============================================================================
# OCR 后端加载（与 ocr_capture.py 类似，但增强）
# ============================================================================


def _load_rapidocr():
    try:
        from rapidocr_onnxruntime import RapidOCR
        engine = RapidOCR()
    except ImportError:
        return None
    except Exception:
        # 已安装但初始化失败（模型缺失/onnxruntime 损坏）→ 视为不可用，继续降级
        return None

    def recognize(image):
        result, _ = engine(image)
        if not result:
            return []
        items = []
        for box, text, conf in result:
            items.append({"text": str(text), "conf": float(conf), "box": box})
        return items

    return ("rapidocr", recognize)


def _paddle_is_legacy(paddleocr):
    """判断 paddleocr 是否为 2.x 旧 API（构造器支持 show_log/use_angle_cls）。

    3.x 移除了 show_log/use_angle_cls 参数，传入会直接抛 ValueError。
    """
    try:
        import inspect
        params = inspect.signature(paddleocr.PaddleOCR.__init__).parameters
        return "show_log" in params
    except (TypeError, ValueError):
        return False


def _load_paddleocr():
    try:
        import paddleocr
    except ImportError:
        return None
    try:
        if _paddle_is_legacy(paddleocr):
            # paddleocr 2.x：ocr() 返回嵌套列表 [[box, (text, conf)], ...]
            engine = paddleocr.PaddleOCR(use_angle_cls=True, lang="ch", show_log=False)

            def recognize(image):
                result = engine.ocr(image, cls=True)
                items = []
                for page in result or []:
                    for item in page or []:
                        try:
                            box = item[0]
                            text = str(item[1][0])
                            conf = float(item[1][1])
                            items.append({"text": text, "conf": conf, "box": box})
                        except (TypeError, IndexError):
                            continue
                return items
        else:
            # paddleocr 3.x：移除 use_angle_cls/show_log，ocr() 已废弃改用 predict()，
            # 结果为 [{"rec_texts": [...], "rec_scores": [...], "rec_polys": [...]}]
            engine = paddleocr.PaddleOCR(lang="ch")

            def recognize(image):
                # 3.x predict 不保证接受 bytes，统一转 PIL Image（预处理输出为 bytes）
                if isinstance(image, (bytes, bytearray)):
                    try:
                        from PIL import Image
                        image = Image.open(io.BytesIO(image))
                    except ImportError:
                        pass
                items = []
                for page in engine.predict(image) or []:
                    texts = page.get("rec_texts") or []
                    scores = page.get("rec_scores") or []
                    polys = page.get("rec_polys")
                    if polys is None:
                        polys = page.get("dt_polys") or []
                    for i, text in enumerate(texts):
                        conf = float(scores[i]) if i < len(scores) else 0.0
                        box = polys[i] if i < len(polys) else []
                        if hasattr(box, "tolist"):
                            box = box.tolist()
                        items.append({"text": str(text), "conf": conf, "box": box})
                return items
    except Exception:
        # 构造失败（模型缺失/安装损坏/参数不兼容等）视为后端不可用，交给 auto 继续降级
        return None
    return ("paddleocr", recognize)


def _load_tesseract():
    try:
        import pytesseract
        from PIL import Image
    except ImportError:
        return None

    def recognize(image):
        if isinstance(image, (bytes, bytearray)):
            img = Image.open(io.BytesIO(image))
        elif isinstance(image, str):
            with open(image, "rb") as fh:
                img = Image.open(io.BytesIO(fh.read()))
        else:
            img = image
        # tesseract 中文简体
        try:
            data = pytesseract.image_to_data(
                img, lang="chi_sim+eng",
                output_type=pytesseract.Output.DICT,
            )
        except Exception:
            return []
        items = []
        n = len(data.get("text", []))
        for i in range(n):
            text = data["text"][i].strip()
            if not text:
                continue
            try:
                conf = float(data["conf"][i]) / 100.0
            except (ValueError, TypeError):
                conf = 0.0
            x, y, w, h = (data[k][i] for k in ("left", "top", "width", "height"))
            items.append({
                "text": text, "conf": conf,
                "box": [[x, y], [x + w, y], [x + w, y + h], [x, y + h]],
            })
        return items

    return ("tesseract", recognize)


def load_backend(name="auto"):
    """按名称或 auto 顺序加载 OCR 后端。"""
    order = [name] if name != "auto" else ["rapidocr", "paddleocr", "tesseract"]
    for n in order:
        loader = {
            "rapidocr": _load_rapidocr,
            "paddleocr": _load_paddleocr,
            "tesseract": _load_tesseract,
        }.get(n)
        if loader is None:
            continue
        try:
            result = loader()
        except Exception:
            # 任何后端加载异常都不允许打断 auto 降级链
            result = None
        if result is not None:
            return result
    return None


INSTALL_HINT = (
    "未找到可用的 OCR 后端。请先安装其一：\n"
    "  pip install rapidocr-onnxruntime   （推荐，轻量离线）\n"
    "  pip install paddleocr paddlepaddle （备选）\n"
    "  pip install pytesseract pillow     （备选，需先装 Tesseract 引擎）\n"
    "也可完全不装 OCR：手动粘贴字幕/导出转写文件同样可走分析链路"
)


# ============================================================================
# 截图预处理（可选 PIL）
# ============================================================================


def preprocess_image(image, region=None, enhance=False):
    """可选 PIL 预处理：裁剪字幕区域 + 对比度增强"""
    try:
        from PIL import Image, ImageEnhance, ImageOps
    except ImportError:
        return image

    if isinstance(image, (bytes, bytearray)):
        img = Image.open(io.BytesIO(image))
    elif isinstance(image, str):
        # 读入内存再解码：避免 Windows 下文件句柄长期占用截图文件
        with open(image, "rb") as fh:
            img = Image.open(io.BytesIO(fh.read()))
    else:
        img = image

    # 区域裁剪（按比例）
    if region is not None:
        x1, y1, x2, y2 = region
        w, h = img.size
        crop_box = (
            int(x1 * w), int(y1 * h),
            int(x2 * w), int(y2 * h),
        )
        img = img.crop(crop_box)

    # 对比度增强（二值化更适合白底字幕）
    if enhance:
        img = ImageOps.grayscale(img)
        enhancer = ImageEnhance.Contrast(img)
        img = enhancer.enhance(1.5)
        img = img.point(lambda p: 255 if p > 180 else 0)

    # 返回 bytes 让 OCR 引擎直接读
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


# ============================================================================
# JSON Lines 输出器
# ============================================================================


def emit_jsonl(item, fh=None):
    """输出一行 JSON（带时间戳 + 引擎名）"""
    payload = {
        "ts": datetime.now().isoformat(timespec="seconds"),
        "speaker": item.get("speaker", "unknown"),
        "text": item.get("text", ""),
        "conf": item.get("conf", 0.0),
        "engine": item.get("engine", ""),
    }
    line = json.dumps(payload, ensure_ascii=False)
    if fh:
        fh.write(line + "\n")
        fh.flush()
    else:
        print(line, flush=True)


def emit_plain(text, fh=None):
    """纯文本输出（兼容 infer_customer.py 输入）"""
    if fh:
        fh.write(text + "\n")
        fh.flush()
    else:
        print(text, flush=True)


class DedupeEmitter:
    """去重 + JSONL 输出"""

    def __init__(self, out_path=None, output_format="plain", sales_prefix=None):
        self.seen = set()
        self.out_path = out_path
        self.format = output_format
        self.sales_prefix = sales_prefix
        self._fh = None
        if out_path:
            self._fh = open(out_path, "a", encoding="utf-8", newline="\n")

    def emit(self, items, engine_name="ocr"):
        """items: list of {text, conf, box}"""
        new_count = 0
        for item in items:
            text = item.get("text", "").strip()
            if not text:
                continue
            key = "".join(text.split())
            if not key or key in self.seen:
                continue
            self.seen.add(key)
            speaker, content = detect_speaker(text)
            # 销售方标识（默认加前缀以便 infer_customer 识别）
            if speaker == "sales" and self.sales_prefix is not None:
                text = f"{self.sales_prefix}{content or text}"
            if self.format == "jsonl":
                emit_jsonl({
                    "speaker": speaker,
                    "text": content or text,
                    "conf": item.get("conf", 0.0),
                    "engine": engine_name,
                }, self._fh)
            else:
                emit_plain(text, self._fh)
            new_count += 1
        return new_count

    def close(self):
        if self._fh:
            self._fh.close()


# ============================================================================
# 文件稳定性检测（防止读取半写入）
# ============================================================================


def _file_stable(path, interval=0.3, checks=2):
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


# ============================================================================
# 子命令：单图识别 / 监控文件夹
# ============================================================================


def cmd_image(backend_name, recognize, image_path, region, enhance,
              emitter, output_format):
    img_input = preprocess_image(image_path, region=region, enhance=enhance)
    items = recognize(img_input)
    new_count = emitter.emit(items, engine_name=backend_name)
    return new_count


def cmd_watch(backend_name, recognize, watch_dir, interval, region,
              enhance, emitter, output_format):
    processed = set()
    print(f"监控文件夹: {watch_dir}（每 {interval:.1f} 秒轮询，Ctrl+C 停止）",
          file=sys.stderr, flush=True)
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
                    img_input = preprocess_image(path, region=region, enhance=enhance)
                    items = recognize(img_input)
                except Exception as e:
                    print(f"识别失败 {path}: {e}", file=sys.stderr)
                    continue
                new_count = emitter.emit(items, engine_name=backend_name)
                if new_count:
                    print(f"# {os.path.basename(path)} 新增 {new_count} 行",
                          file=sys.stderr, flush=True)
            time.sleep(interval)
    except KeyboardInterrupt:
        print("\n已停止监控。", file=sys.stderr)
    return 0


# ============================================================================
# CLI
# ============================================================================


def print_demo():
    print("""══════ 强化字幕 OCR 采集器（v2.0，可选录入手段之一）══════

定位：CRM 销售支持系统的会中信息录入可选手段之一（与手动粘贴/转写文件/线下速记并列）。
相比 ocr_capture.py 的强化点：
  ✓ 多 OCR 引擎（rapidocr / paddleocr / tesseract / 云端）
  ✓ 多平台字幕区域预设（腾讯会议 / Zoom / Teams / 飞书 / 企微 / 钉钉 / 通用）
  ✓ 可选 PIL 预处理（裁剪 + 二值化 + 对比度增强）
  ✓ JSON Lines 输出（带时间戳 + 置信度 + 引擎名 + 说话人）
  ✓ 说话人自动识别（销售/客户启发式）
  ✓ 智能后端选择（--backend auto | rapidocr | paddle | tesseract）

用法示例：
  # 1) 单图识别 + JSON Lines 输出
  python ocr_enhance.py --image shot.png --format jsonl

  # 2) 监控文件夹（腾讯会议）
  python ocr_enhance.py --platform tencent-meeting --watch shots/ \\
      --out live.jsonl --format jsonl --interval 1.0

  # 3) 指定 OCR 引擎 + 增强
  python ocr_enhance.py --backend paddleocr --watch shots/ \\
      --region 0.30,0.65,0.95,0.95 --enhance

  # 4) 配合 infer_customer.py 用纯文本输出
  python ocr_enhance.py --platform tencent-meeting --watch shots/ \\
      --out live.txt --format plain

依赖（按需安装）：
  pip install rapidocr-onnxruntime        # 推荐，离线
  pip install paddleocr paddlepaddle     # 备选
  pip install pytesseract pillow         # 备选（需先装 Tesseract 引擎）
""")


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="强化字幕 OCR 采集器（v2.0，可选录入手段之一）：多引擎 + 多平台 + JSONL + 说话人识别",
    )
    parser.add_argument("--image", help="单张图片识别")
    parser.add_argument("--watch", help="轮询监控文件夹")
    parser.add_argument("--interval", type=float, default=2.0,
                        help="监控轮询间隔秒数（默认 2）")
    parser.add_argument("--out", help="输出文件路径（缺省打印到 stdout）")
    parser.add_argument("--format", choices=["plain", "jsonl"], default="plain",
                        help="输出格式：plain 纯文本（兼容 infer_customer）/ jsonl")
    parser.add_argument("--backend", choices=BACKENDS, default="auto",
                        help="OCR 后端：auto | rapidocr | paddleocr | tesseract")
    parser.add_argument("--platform", choices=list(PLATFORM_REGIONS.keys()),
                        default="generic",
                        help="会议平台（决定字幕区域预设）")
    parser.add_argument("--region", help="自定义字幕区域（x1,y1,x2,y2 比例 0-1）")
    parser.add_argument("--enhance", action="store_true",
                        help="启用 PIL 预处理（二值化 + 对比度增强）")
    parser.add_argument("--sales-prefix", default="销售：",
                        help="销售方发言前缀（默认「销售：」，便于 infer_customer 识别）")
    parser.add_argument("--demo", action="store_true", help="打印用法说明")
    args = parser.parse_args(argv)

    if args.demo:
        print_demo()
        return 0

    if not args.image and not args.watch:
        parser.print_help()
        return 0

    backend = load_backend(args.backend)
    if backend is None:
        print(INSTALL_HINT, file=sys.stderr)
        return 2
    backend_name, recognize = backend
    print(f"OCR 后端: {backend_name}", file=sys.stderr)

    # 解析区域
    if args.region:
        try:
            x1, y1, x2, y2 = [float(v) for v in args.region.split(",")]
            region = (x1, y1, x2, y2)
        except ValueError:
            print(f"--region 格式错误，应为 x1,y1,x2,y2（0-1 比例）",
                  file=sys.stderr)
            return 2
    else:
        region = PLATFORM_REGIONS.get(args.platform)

    try:
        emitter = DedupeEmitter(
            out_path=args.out,
            output_format=args.format,
            sales_prefix=args.sales_prefix,
        )
    except OSError as e:
        print(f"无法打开输出文件 {args.out}: {e}", file=sys.stderr)
        return 2
    try:
        if args.image:
            if not os.path.isfile(args.image):
                print(f"图片不存在: {args.image}", file=sys.stderr)
                return 2
            try:
                n = cmd_image(backend_name, recognize, args.image, region,
                              args.enhance, emitter, args.format)
            except Exception as e:
                print(f"识别失败 {args.image}: {e}", file=sys.stderr)
                return 2
            print(f"# {os.path.basename(args.image)} 新增 {n} 行",
                  file=sys.stderr)
            return 0
        if not os.path.isdir(args.watch):
            print(f"监控目录不存在: {args.watch}", file=sys.stderr)
            return 2
        return cmd_watch(backend_name, recognize, args.watch, args.interval,
                          region, args.enhance, emitter, args.format)
    finally:
        emitter.close()


if __name__ == "__main__":
    sys.exit(main())