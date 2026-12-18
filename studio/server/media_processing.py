"""图片与视频压缩，不依赖模型或执行配置。"""
from __future__ import annotations

import math
import subprocess
from pathlib import Path

_IMAGE_SUFFIX = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp"}

IMG_MAX_W = 2000
IMG_MAX_H = 2000
IMG_MAX_B64 = int(4.5 * 1024 * 1024)
IMG_JPEG_QUALITY = 80  # pi DEFAULT_OPTIONS.jpegQuality
IMG_JPEG_QUALITY_STEPS = (IMG_JPEG_QUALITY, 85, 70, 55, 40)  # pi: unique([jpegQuality,85,70,55,40])
IMG_SHRINK = 0.75  # pi: 当前尺寸全候选超限时尺寸 ×0.75 重试
_IMG_MIME = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
             ".gif": "image/gif", ".webp": "image/webp", ".bmp": "image/bmp"}
_IMG_KEEP = (".png", ".jpg", ".jpeg", ".gif", ".webp")  # pi normalizeSupportedImageMimeType
_IMG_FORMAT_SUFFIX = {"PNG": ".png", "JPEG": ".jpg", "MPO": ".jpg", "GIF": ".gif",
                      "WEBP": ".webp", "BMP": ".bmp"}  # PIL Image.format → 规范后缀


def _b64_size(n: int) -> int:
    """base64 编码后字节数（pi: Buffer.byteLength(base64 串) = ceil(n/3)*4，精确值）。"""
    return (n + 2) // 3 * 4


def _img_to_rgb(img):
    """JPEG 候选用：带 alpha 的图先合成到白底再丢 alpha（PIL RGBA→RGB 直接丢通道会留黑底）。"""
    if img.mode == "RGB":
        return img
    from PIL import Image
    if img.mode in ("RGBA", "LA", "PA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        bg = Image.new("RGB", rgba.size, (255, 255, 255))
        bg.paste(rgba, mask=rgba.split()[-1])
        return bg
    return img.convert("RGB")


def _process_image_bytes(data: bytes, suffix: str):
    """pi processImage 全量移植：①格式归一（png/jpeg/gif/webp 之外 → PNG）"""
    import io
    from PIL import Image, ImageOps
    try:
        im = Image.open(io.BytesIO(data))
        im.load()
    except Exception:  # noqa: BLE001 非真实图片/损坏
        return None
    hints: list[str] = []
    # 真实格式以解码结果为准，不信扩展名（PNG 存成 .jpg 时按 image/jpeg 申报，部分网关会 400）
    real = _IMG_FORMAT_SUFFIX.get((im.format or "").upper())
    if real and real != suffix and _IMG_MIME.get(real) != _IMG_MIME.get(suffix):
        suffix = real
    mime = _IMG_MIME[suffix]

    # ① 格式归一：png/jpeg/gif/webp 之外（.bmp 等）→ PNG（pi normalizeImage → convertToPng）
    if suffix not in _IMG_KEEP:
        im = im.convert("RGBA") if im.mode in ("P", "LA", "PA") or "transparency" in im.info \
            else im.convert("RGB")
        buf = io.BytesIO()
        im.save(buf, format="PNG")
        data = buf.getvalue()
        mime = "image/png"
        hints.append(f"[Image converted from image/{suffix.lstrip('.')} to image/png.]")

    # ② EXIF 方向转正（pi: readOrientationFromTiff + applyExifOrientation；PIL 等价 exif_transpose）
    try:
        im = ImageOps.exif_transpose(im)
    except Exception:  # noqa: BLE001 无 EXIF/解析失败 = 方向 1，原样
        pass
    if im.mode == "P":
        im = im.convert("RGBA")
    elif im.mode not in ("L", "RGB", "RGBA"):
        im = im.convert("RGB")

    # ③ 透传（pi: 尺寸 ≤2000x2000 且 base64 估测 <4.5MB → 原字节不动，不带尺寸提示）
    ow, oh = im.size
    if ow <= IMG_MAX_W and oh <= IMG_MAX_H and _b64_size(len(data)) < IMG_MAX_B64:
        return data, mime, hints

    # ④ 等比缩进盒（pi: 两段 if + Math.round，逐字对齐）
    w, h = ow, oh
    if w > IMG_MAX_W:
        h = int(h * IMG_MAX_W / w + 0.5)
        w = IMG_MAX_W
    if h > IMG_MAX_H:
        w = int(w * IMG_MAX_H / h + 0.5)
        h = IMG_MAX_H

    quality_steps = list(dict.fromkeys(IMG_JPEG_QUALITY_STEPS))  # 保序去重（pi Set 语义）

    def _candidates(img: "Image.Image", cw: int, ch: int):
        """pi tryEncodings：自全分辨率 Lanczos3 缩一次 → [PNG, JPEG 质量梯] 候选序列。"""
        rimg = img if (cw, ch) == img.size else img.resize((cw, ch), Image.LANCZOS)
        buf = io.BytesIO()
        rimg.save(buf, format="PNG")
        yield buf.getvalue(), "image/png"
        rgb = _img_to_rgb(rimg)
        for q in quality_steps:
            buf = io.BytesIO()
            rgb.save(buf, format="JPEG", quality=q)
            yield buf.getvalue(), "image/jpeg"

    # ⑤ 候选循环 + 0.75 轮缩（pi: 首个 base64 实际体积 < 上限胜出；1x1 仍超 → None）
    cw, ch = w, h
    while True:
        for blob, out_mime in _candidates(im, cw, ch):
            if _b64_size(len(blob)) < IMG_MAX_B64:
                hints.append(f"[Image: original {ow}x{oh}, displayed at {cw}x{ch}. "
                             f"Multiply coordinates by {(ow / cw):.2f} to map to original image.]")
                return blob, out_mime, hints
        if cw == 1 and ch == 1:
            break
        nw = 1 if cw == 1 else max(1, math.floor(cw * IMG_SHRINK))
        nh = 1 if ch == 1 else max(1, math.floor(ch * IMG_SHRINK))
        if (nw, nh) == (cw, ch):
            break
        cw, ch = nw, nh
    return None


VID_MAX_B64 = int(4.5 * 1024 * 1024)
# 视频按原片字节数算上限（请求体是它的 4/3 倍以内）；默认值与旧的 4.5MB base64 口径等价
VID_MAX_BYTES = VID_MAX_B64 * 3 // 4
_VIDEO_MIME = {".mp4": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm",
               ".mkv": "video/x-matroska", ".avi": "video/x-msvideo"}
_VIDEO_SUFFIX = set(_VIDEO_MIME)
# 超体积时的重编码梯（高度封顶 / crf / fps）：网关抽帧理解画面，低 fps 足够；去音频（口播以 ASR 为准）
_VIDEO_REENC_LADDER = ((720, 28, 10), (540, 30, 6), (426, 32, 4))


def _process_video_bytes(data: bytes, suffix: str, max_bytes: int | None = None):
    """视频进模型前：原片在 max_bytes 内直接透传（不重编码）；超限 ffmpeg 重编码
    压小（720p/crf28/fps10 → 540p/30/6 → 426p/32/4，mp4 输出）。返回 (bytes, mime, hints)
    或 None（解码失败/压不进上限）。max_bytes 缺省用 VID_MAX_BYTES；模型配置了
    video_inline_mb 时由调用方传更大的上限（网关本身吃得下几十 MB 的视频）。"""
    import tempfile
    hints: list[str] = []
    limit = int(max_bytes or VID_MAX_BYTES)
    # web 工程不用 ffprobe（不带 duration/WxH 提示；
    # 生产 agent 要探测自己走 bash）
    if len(data) <= limit:
        return data, _VIDEO_MIME[suffix], hints
    out_data = None
    out_h = None
    with tempfile.TemporaryDirectory(prefix="studio-vid-") as td:
        src = Path(td) / "src.bin"
        src.write_bytes(data)
        for i, (maxh, crf, fps) in enumerate(_VIDEO_REENC_LADDER):
            dst = Path(td) / f"out{i}.mp4"
            r = subprocess.run(["nice", "-n", "10", "ffmpeg", "-y", "-v", "quiet", "-i", str(src),
                                "-vf", f"scale=-2:'min(ih,{maxh})'",
                                "-r", str(fps), "-c:v", "libx264", "-preset", "veryfast",
                                "-crf", str(crf), "-pix_fmt", "yuv420p", "-an",
                                "-movflags", "+faststart", str(dst)],
                               capture_output=True, timeout=600)
            if r.returncode == 0 and dst.exists() and dst.stat().st_size > 0:
                cand = dst.read_bytes()
                if len(cand) <= limit:
                    out_data, out_h = cand, maxh
                    break
        if out_data is None:
            return None
    hints.append(f"[Video re-encoded to mp4 (height ≤{out_h}px, no audio) "
                 f"to fit the inline size limit.]")
    return out_data, "video/mp4", hints


