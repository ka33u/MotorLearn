"""Plain-text WebVTT subset for a single reviewed caption track."""

import re

from .auth import require

LANGUAGES = {"zh-CN": "简体中文", "zh-TW": "繁體中文", "en": "English", "ja": "日本語", "de": "Deutsch"}
TIMECODE = re.compile(r"(?:([0-9]{2,3}):)?([0-5][0-9]):([0-5][0-9])\.([0-9]{3})")


def timestamp(value):
    match = TIMECODE.fullmatch(value)
    require(match, "时间码应为 hh:mm:ss.sss 或 mm:ss.sss", 422)
    h, m, s, ms = (int(n) for n in match.groups("0"))
    return ((h * 60 + m) * 60 + s) * 1000 + ms


def normalize(data, duration):
    try:
        text = data.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    except UnicodeError:
        require(False, "请使用 UTF-8 编码的 WebVTT 字幕", 422)
    require(all(c in "\n\t" or ord(c) >= 32 for c in text), "字幕包含非法控制字符", 422)
    header, *blocks = re.split(r"\n(?:[ \t]*\n)+", text.strip())
    require(re.fullmatch(r"WEBVTT(?:[ \t][^\n]*)?", header), "需要 WEBVTT 文件头和空行", 422)
    require(1 <= len(blocks) <= 10000, "字幕需包含 1 至 10000 个时间段", 422)
    output = ["WEBVTT"]
    previous = 0
    for i, block in enumerate(blocks, 1):
        lines = block.split("\n")
        if "-->" not in lines[0]:
            require(lines[0].strip().isdigit(), f"第 {i} 条字幕序号应为数字", 422)
            lines.pop(0)
        require(len(lines) > 1 and lines[0].count("-->") == 1, f"第 {i} 条缺少时间码或正文", 422)
        start, end = (v.strip() for v in lines[0].split("-->"))
        a, b = timestamp(start), timestamp(end)
        require(
            previous <= a < b <= round(duration * 1000) + 500 and a < duration * 1000,
            f"第 {i} 条时间顺序不正确或超出视频时长",
            422,
        )
        previous = a
        body = "\n".join(lines[1:]).strip()
        require(
            0 < len(body) <= 2000 and "<" not in body and "-->" not in body,
            f"第 {i} 条需使用 1 至 2000 字的纯文本，不支持标签",
            422,
        )
        output.append(f"{start} --> {end}\n{body}")
    return "\n\n".join(output) + "\n", len(blocks)
