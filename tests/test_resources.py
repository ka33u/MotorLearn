"""Raster and text compatibility, limits, and signed preview delivery."""

import codecs
from io import BytesIO

import pytest
from PIL import Image
from test_files import upload

from workers import resources
from workers.run import once


def _animation(fmt):
    data = BytesIO()
    frames = [Image.new("RGBA", (96, 64), color) for color in ["red", "green", "blue"]]
    frames[0].save(
        data,
        format=fmt,
        append_images=frames[1:],
        save_all=True,
        lossless=True,
        duration=[100, 200, 300],
        loop=0,
        comment=b"should not appear in preview",
    )
    return data.getvalue()


@pytest.mark.parametrize("fmt", ["GIF", "WEBP"])
def test_motion_and_static_previews(admin, fmt):
    version = upload(admin, f"步骤演示.{fmt.lower()}", _animation(fmt))
    assert once()
    access = admin.get(f"/api/access/{version}").json()
    info = access["info"]
    assert info["animated"] and info["frames"] == 3 and not info["warnings"]
    base = access["base"]
    response = admin.get(base + "motion.webp")
    assert response.headers["content-type"] == "image/webp"
    with Image.open(BytesIO(response.content)) as animation:
        assert animation.n_frames == 3
        assert animation.info["loop"] == 0
        for i, color in enumerate([(255, 0, 0), (0, 128, 0), (0, 0, 255)]):
            animation.seek(i)
            assert animation.getpixel((20, 20))[:3] == color
            assert animation.info["duration"] == (i + 1) * 100
    with Image.open(BytesIO(admin.get(base + "image.png").content)) as first:
        assert first.n_frames == 1 and first.getpixel((20, 20))[:3] == (255, 0, 0)
        assert "comment" not in first.info
    assert admin.get(base + "cover.jpg").content.startswith(b"\xff\xd8")


def test_transparent_motion_keeps_background_clear(tmp_path):
    frames = [Image.new("RGBA", (96, 64)) for _ in range(4)]
    for i, frame in enumerate(frames):
        frame.paste("blue", (i * 20, 0, i * 20 + 16, 16))
    source = tmp_path / "original"
    frames[0].save(
        source, format="GIF", append_images=frames[1:], save_all=True, duration=100, disposal=2
    )
    resources.image_preview(source, tmp_path)
    with Image.open(tmp_path / "motion.webp") as result:
        for i, frame in enumerate(frames):
            result.seek(i)
            assert result.convert("RGBA").tobytes() == frame.tobytes()


@pytest.mark.parametrize("limit", ["_ANIMATION_FRAMES", "_ANIMATION_PIXELS"])
def test_large_animation_warns_and_keeps_only_still(tmp_path, monkeypatch, limit):
    monkeypatch.setattr(resources, limit, 2 if limit == "_ANIMATION_FRAMES" else 2 * 96 * 64)
    source = tmp_path / "original"
    source.write_bytes(_animation("GIF"))
    info, _ = resources.image_preview(source, tmp_path)
    assert not info["animated"] and info["frames"] == 1 and "第一帧" in info["warnings"][0]
    assert not (tmp_path / "motion.webp").exists()
    assert (tmp_path / "cover.jpg").is_file() and (tmp_path / "image.png").is_file()


def test_orientation_metadata_and_transparency(tmp_path):
    source = tmp_path / "original"
    exif = Image.Exif()
    exif[274] = 6
    exif[315] = "private author"
    Image.new("RGB", (600, 180), "navy").save(source, format="JPEG", exif=exif)
    info, _ = resources.image_preview(source, tmp_path)
    assert (info["width"], info["height"]) == (180, 600)
    with Image.open(tmp_path / "image.png") as still:
        assert still.size == (180, 600) and not still.getexif()
    with Image.open(tmp_path / "cover.jpg") as cover:
        assert cover.size == (108, 360)
    Image.new("RGBA", (40, 40), (0, 0, 0, 0)).save(source, format="PNG")
    resources.image_preview(source, tmp_path)
    with Image.open(tmp_path / "cover.jpg") as cover:
        assert min(cover.getpixel((10, 10))) > 250


def test_image_validation(tmp_path, monkeypatch):
    source = tmp_path / "original"
    source.write_bytes(b"not an image")
    with pytest.raises(ValueError, match="图片损坏"):
        resources.image_preview(source, tmp_path)
    monkeypatch.setattr(resources, "_STILL_PIXELS", 15)
    Image.new("RGB", (4, 4), "red").save(source, format="PNG")
    with pytest.raises(ValueError, match="像素"):
        resources.image_preview(source, tmp_path)
    monkeypatch.setattr(resources, "_IMAGE_BYTES", 5)
    with pytest.raises(ValueError, match="64 MiB"):
        resources.image_preview(source, tmp_path)


def test_gb18030_delivery_stays_plain_text(admin):
    content = "车间操作说明\n<p>小组学习</p>"
    version = upload(admin, "班组.htm", content.encode("gb18030"))
    assert once()
    access = admin.get(f"/api/access/{version}").json()
    assert access["info"]["encoding"] == "GB18030" and access["info"]["warnings"]
    response = admin.get(access["base"] + "content.txt")
    assert response.headers["content-type"].startswith("text/plain")
    assert response.content == content.encode("utf-8")


def test_unicode_text_and_search_limit(tmp_path):
    source = tmp_path / "original"
    for bom, codec, label in [
        (codecs.BOM_UTF8, "utf-8", "UTF-8"),
        (codecs.BOM_UTF16_LE, "utf-16-le", "UTF-16 LE"),
        (codecs.BOM_UTF16_BE, "utf-16-be", "UTF-16 BE"),
    ]:
        source.write_bytes(bom + "电机\t铭牌\r\n阅读".encode(codec))
        info, text = resources.text_preview(source, tmp_path)
        assert info["encoding"] == label and not info["warnings"]
        assert text == "电机\t铭牌\n阅读"
        assert (tmp_path / "content.txt").read_bytes() == text.encode()
    source.write_bytes(b"x" * 300_001)
    info, text = resources.text_preview(source, tmp_path)
    assert info["warnings"] and len(text) == 300_000
    assert (tmp_path / "content.txt").stat().st_size == 300_001


def test_invalid_and_binary_text(tmp_path):
    source = tmp_path / "original"
    for data in [
        b"abc\xff",
        codecs.BOM_UTF8 + b"\xff",
        codecs.BOM_UTF16_LE + b"\x00",
        codecs.BOM_UTF32_LE + b"x\x00\x00\x00",
        b"x" * 4096 + b"\x00",
        b"\x1b[31m",
        "text\u202eexe".encode(),
        b"x" * (5 * 1024**2 + 1),
    ]:
        source.write_bytes(data)
        with pytest.raises(ValueError):
            resources.text_preview(source, tmp_path)
        assert not (tmp_path / "content.txt").exists()
