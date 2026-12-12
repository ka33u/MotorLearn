"""Normalize text and raster handouts into passive employee previews."""

import codecs
import re
from io import BytesIO

from PIL import Image, ImageOps

_TEXT_BYTES = 5 * 1024**2
_IMAGE_BYTES = 64 * 1024**2
_STILL_PIXELS = 40_000_000
_ANIMATION_PIXELS = 32_000_000
_ANIMATION_FRAMES = 180
_CONTROLS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")


def _decode(data):
    if data.startswith((codecs.BOM_UTF32_BE, codecs.BOM_UTF32_LE)):
        raise ValueError("请将 UTF-32 文本另存为 UTF-8")
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        order = "LE" if data.startswith(codecs.BOM_UTF16_LE) else "BE"
        return data.decode("utf-16"), f"UTF-16 {order}"
    if data.startswith(codecs.BOM_UTF8):
        return data.decode("utf-8-sig"), "UTF-8"
    try:
        return data.decode("utf-8"), "UTF-8"
    except UnicodeDecodeError:
        return data.decode("gb18030"), "GB18030"


def text_preview(source, out):
    with source.open("rb") as stream:
        data = stream.read(_TEXT_BYTES + 1)
    if len(data) > _TEXT_BYTES:
        raise ValueError("文本不能超过 5 MiB，请分段上传")
    try:
        text, encoding = _decode(data)
    except UnicodeDecodeError:
        raise ValueError("无法识别文本编码，请另存为 UTF-8 后上传") from None
    if _CONTROLS.search(text):
        raise ValueError("检测到二进制内容或异常控制字符，请检查文本")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    warnings = []
    if encoding == "GB18030":
        warnings.append("按 GB18030 识别，请核对中文显示。")
    if len(text) > 300_000:
        warnings.append("仅前 30 万个字符可用于搜索。")
    # HTML and Markdown remain plain text. The preview never executes source markup.
    (out / "content.txt").write_text(text, encoding="utf-8")
    return {"pages": 1, "encoding": encoding, "warnings": warnings}, text[:300_000]


def _frame(image):
    oriented = ImageOps.exif_transpose(image) if image.getexif().get(274) else image
    frame = oriented.convert("RGBA")
    frame.info.clear()
    return frame


def _duration(image):
    return max(20, min(60_000, int(image.info.get("duration") or 100)))


def _motion(image, first, out, warnings):
    if not getattr(image, "is_animated", False):
        return 1
    if image.format not in {"GIF", "WEBP"}:
        warnings.append("该动图格式仅显示第一帧。")
        return 1
    frames = [first]
    durations = [_duration(image)]
    loop = image.info.get("loop", 1)
    if image.format == "GIF" and image.info.get("loop"):
        # GIF stores repeat count, WebP stores total plays. Zero means forever.
        loop = min(65_535, loop + 1)
    # GIF n_frames scans the entire input. Stop at the budget before decoding
    # the next frame and never expose a truncated procedure as a full animation.
    while True:
        try:
            image.seek(len(frames))
        except EOFError:
            break
        if (
            len(frames) >= _ANIMATION_FRAMES
            or image.width * image.height * (len(frames) + 1) > _ANIMATION_PIXELS
            or max(image.size) > 16_383
        ):
            warnings.append("动图超过 180 帧或画面尺寸上限，仅显示第一帧。请分段或改用视频。")
            return 1
        frame = _frame(image)
        if frame.size != first.size:
            raise ValueError("动图画布尺寸不一致，请重新导出")
        frames.append(frame)
        durations.append(_duration(image))
    data = BytesIO()
    # Cropped opaque rectangles on a transparent canvas can make libwebp
    # omit the alpha flag. Full frames keep transparent backgrounds intact.
    transparent = any(frame.getextrema()[3][0] < 255 for frame in frames)
    first.save(
        data,
        format="WEBP",
        save_all=True,
        append_images=frames[1:],
        lossless=True,
        method=3,
        duration=durations,
        loop=loop,
        **({"kmin": 0, "kmax": 1} if transparent else {}),
    )
    # Identical frames can collapse into a static image after re-encoding.
    with Image.open(data, formats=["WEBP"]) as check:
        count = check.n_frames
    if count > 1:
        (out / "motion.webp").write_bytes(data.getbuffer())
    return count


def image_preview(source, out):
    # Pillow's WebP decoder reads the entire input before giving us dimensions.
    if source.stat().st_size > _IMAGE_BYTES:
        raise ValueError("图片不能超过 64 MiB，请先压缩或转为视频")
    warnings = []
    try:
        with Image.open(source, formats=["JPEG", "PNG", "GIF", "WEBP"]) as image:
            if image.width * image.height > _STILL_PIXELS:
                raise ValueError("图片超过 4000 万像素，请缩小后上传")
            first = _frame(image)
            frames = _motion(image, first, out, warnings)
    except (OSError, SyntaxError, EOFError, Image.DecompressionBombError) as exc:
        raise ValueError("图片损坏或格式不支持，请重新导出") from exc
    info = {
        "pages": 1,
        "width": first.width,
        "height": first.height,
        "animated": frames > 1,
        "frames": frames,
        "warnings": warnings,
    }
    first.save(out / "image.png")
    first.thumbnail((520, 360), Image.Resampling.LANCZOS)
    cover = Image.new("RGB", first.size, "white")
    cover.paste(first, mask=first.getchannel("A"))
    cover.save(out / "cover.jpg", quality=88)
    return info, ""
