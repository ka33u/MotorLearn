"""Small, offline fixtures for failure modes found with real lecture recordings."""

import subprocess

import pytest
from PIL import Image, ImageStat

from workers import media


def _run(*args):
    subprocess.run(
        [media.ffmpeg(), "-v", "error", "-nostdin", "-xerror", *args],
        check=True,
        capture_output=True,
        timeout=45,
    )


def _video(folder):
    source = folder / "原件.mp4"
    _run(
        "-f",
        "lavfi",
        "-i",
        "testsrc2=duration=6:size=320x180:rate=15",
        "-f",
        "lavfi",
        "-i",
        "sine=duration=6",
        "-vf",
        "drawbox=color=black:t=fill:enable='lt(t,1)'",
        "-c:v",
        "libx264",
        "-c:a",
        "aac",
        "-movflags",
        "+faststart",
        source,
    )
    return source


def test_black_lead_in_and_bare_filename(tmp_path, monkeypatch):
    monkeypatch.setenv("HLS_HEIGHTS", "144,720,1080")
    source = _video(tmp_path).rename(tmp_path / ("0" * 64))
    progress = []
    info, _ = media.audiovisual(source, tmp_path, "video", progress.append)
    assert info["heights"] == [144, 180]
    assert info["tracks"] == 1 and info["duration"] == pytest.approx(6, abs=0.1)
    assert info["cover_second"] >= 1
    with Image.open(tmp_path / "cover.jpg") as cover:
        assert ImageStat.Stat(cover.convert("L")).stddev[0] > 10
    assert progress == sorted(set(progress))
    assert progress[0] == 10 and progress[-1] == 98
    for height in info["heights"]:
        playlist = tmp_path / f"{height}.m3u8"
        assert playlist.read_text().count("#EXTINF:") == 2
        _, _, times = media._check_playlist(tmp_path, height, 6)
        assert times == pytest.approx([2, 4], abs=0.1)
        _run("-i", playlist, "-map", "0:v:0", "-map", "0:a:0", "-f", "null", "-")


def test_rotation_and_no_audio(tmp_path, monkeypatch):
    monkeypatch.setenv("HLS_HEIGHTS", "720")
    source = tmp_path / "rotated.mov"
    original = _video(tmp_path)
    try:
        _run("-display_rotation", "90", "-i", original, "-c:v", "copy", "-an", source)
    except subprocess.CalledProcessError:
        # FFmpeg 5 writes the display matrix via the rotate metadata key.
        _run("-i", original, "-c:v", "copy", "-an", "-metadata:s:v:0", "rotate=90", source)
    info, _ = media.audiovisual(source, tmp_path, "video", lambda _: None)
    assert (info["width"], info["height"], info["tracks"]) == (180, 320, 0)
    assert info["heights"] == [320]
    with Image.open(tmp_path / "cover.jpg") as cover:
        assert cover.height > cover.width
    _run("-i", tmp_path / "320.m3u8", "-map", "0:v:0", "-f", "null", "-")


def test_truncated_faststart_video(tmp_path):
    source = _video(tmp_path)
    with pytest.raises(ValueError, match="纯音频"):
        media.audiovisual(source, tmp_path, "audio", lambda _: None)
    source.write_bytes(source.read_bytes()[: source.stat().st_size // 2])
    progress = []
    with pytest.raises(ValueError, match="未完成|不完整|有效媒体轨道"):
        media.audiovisual(source, tmp_path, "video", progress.append)
    assert 98 not in progress


def test_audio_with_album_art(tmp_path):
    cover = tmp_path / "album.jpg"
    Image.new("RGB", (120, 120), "navy").save(cover)
    source = tmp_path / "audio.mp3"
    _run(
        "-f",
        "lavfi",
        "-i",
        "sine=duration=2",
        "-i",
        cover,
        "-map",
        "0:a",
        "-map",
        "1:v",
        "-c:v",
        "copy",
        "-disposition:v",
        "attached_pic",
        source,
    )
    with pytest.raises(ValueError, match="未找到视频画面"):
        media.audiovisual(source, tmp_path, "video", lambda _: None)
    info, _ = media.audiovisual(source, tmp_path, "audio", lambda _: None)
    assert info["tracks"] == 1
    output = tmp_path / "audio.m4a"
    assert media._probe(output, "audio")["duration"] == pytest.approx(2, abs=0.1)
    _run("-i", output, "-map", "0:a:0", "-f", "null", "-")


def test_short_audio_cannot_pass_validation(tmp_path, monkeypatch):
    source = tmp_path / "audio.wav"
    _run("-f", "lavfi", "-i", "sine=duration=2", source)
    _run("-f", "lavfi", "-i", "sine=duration=0.6", tmp_path / "audio.m4a")
    monkeypatch.setattr(media, "_encode", lambda *args: None)
    with pytest.raises(ValueError, match="音频转码时长不足"):
        media.audiovisual(source, tmp_path, "audio", lambda _: None)


def test_raw_aac_uses_playback_duration(tmp_path):
    source = tmp_path / "voice.aac"
    _run("-f", "lavfi", "-i", r"sine=duration=8,volume=enable=lt(t\,3):volume=0", source)
    info, _ = media.audiovisual(source, tmp_path, "audio", lambda _: None)
    assert info["duration"] == pytest.approx(8, abs=0.1)


def test_heights_and_invalid_config(monkeypatch):
    monkeypatch.delenv("HLS_HEIGHTS", raising=False)
    assert media._heights(1080) == [180, 360, 720, 1080]
    monkeypatch.setenv("HLS_HEIGHTS", "360, 360, 720,1080")
    assert media._heights(481) == [360, 480]
    for config in ["", "four", "0", "9999", "180,200,210,300,320,360,480"]:
        monkeypatch.setenv("HLS_HEIGHTS", config)
        with pytest.raises(ValueError):
            media._heights(480)


def test_incomplete_playlist(tmp_path):
    index = tmp_path / "360.m3u8"
    part = tmp_path / "360-00000.ts"
    valid = f"#EXTM3U\n#EXTINF:1.0,\n{part.name}\n#EXT-X-ENDLIST\n"
    part.write_bytes(b"segment")
    index.write_text(valid)
    media._check_playlist(tmp_path, 360, 1)
    for damaged in [
        valid.replace("1.0", "nan"),
        valid.replace("1.0", "inf"),
        valid.replace("1.0", "0.2"),
        valid.replace("1.0", "unknown"),
        valid.replace("#EXT-X-ENDLIST", ""),
        valid.replace(part.name, "../other.ts"),
        valid.replace(part.name, f"{part.name}\n#EXTINF:1.0,\n{part.name}"),
    ]:
        index.write_text(damaged)
        with pytest.raises(ValueError, match="视频分片不完整"):
            media._check_playlist(tmp_path, 360, 1)
    index.write_text(valid)
    part.write_bytes(b"")
    with pytest.raises(ValueError, match="视频分片不完整"):
        media._check_playlist(tmp_path, 360, 1)
    part.unlink()
    with pytest.raises(ValueError, match="视频分片不完整"):
        media._check_playlist(tmp_path, 360, 1)
