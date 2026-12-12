"""Bounded parser subprocess. Read one attachment on stdin, never import the application."""

import re
import struct
import sys
from io import BytesIO


def _limits():
    if sys.platform == "win32":
        return
    import resource

    resource.setrlimit(resource.RLIMIT_CPU, (6, 6))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    if sys.platform == "linux":
        ceiling = 384 * 1024**2
        resource.setrlimit(resource.RLIMIT_AS, (ceiling, ceiling))


def _boxes(data):
    # Restricted, non-fragmented ISO BMFF. Reject indefinite sizes and oversized box lists.
    result = {}
    offset = 0
    for _ in range(256):
        if offset == len(data):
            return result
        size, kind = struct.unpack_from(">I4s", data, offset)
        if not 8 <= size <= len(data) - offset:
            raise ValueError
        result.setdefault(kind, []).append(data[offset + 8 : offset + size])
        offset += size
    raise ValueError


def _one(boxes, kind):
    (value,) = boxes[kind]
    return value


def _duration(header):
    if header[0] == 0:
        scale, length = struct.unpack_from(">II", header, 12)
    elif header[0] == 1:
        scale, length = struct.unpack_from(">IQ", header, 20)
    else:
        raise ValueError
    if not scale or not 0 < length <= 120 * scale:
        raise ValueError
    return scale


def _video(data):
    boxes = _boxes(memoryview(data))
    if data[4:8] != b"ftyp" or bytes(_one(boxes, b"ftyp")[:4]) not in {
        b"isom",
        b"iso2",
        b"mp41",
        b"mp42",
        b"avc1",
        b"M4V ",
    }:
        raise ValueError
    if boxes.keys() - {b"ftyp", b"moov", b"mdat", b"free", b"skip", b"wide"}:
        raise ValueError
    media = _one(boxes, b"mdat")
    movie = _boxes(_one(boxes, b"moov"))
    _duration(_one(movie, b"mvhd"))
    kinds = []
    used = 0
    if len(movie[b"trak"]) > 2:
        raise ValueError
    for track in movie[b"trak"]:
        mdia = _boxes(_one(_boxes(track), b"mdia"))
        scale = _duration(_one(mdia, b"mdhd"))
        kind = bytes(_one(mdia, b"hdlr")[8:12])
        kinds.append(kind)
        minf = _boxes(_one(mdia, b"minf"))
        # Allow only self-contained media data, never external references.
        ref = _one(_boxes(_one(minf, b"dinf")), b"dref")
        if bytes(ref[4:]) != struct.pack(">II4sI", 1, 12, b"url ", 1):
            raise ValueError
        table = _boxes(_one(minf, b"stbl"))
        sizes = _one(table, b"stsz")
        fixed, count = struct.unpack_from(">II", sizes, 4)
        if not 0 < count <= 30000:
            raise ValueError
        total = fixed * count if fixed else sum(struct.unpack(f">{count}I", sizes[12:]))
        used += total
        if not 0 < total <= len(media) or used > len(media):
            raise ValueError
        timing = _one(table, b"stts")
        entries = struct.unpack_from(">I", timing, 4)[0]
        if not 0 < entries <= count or len(timing) != 8 + entries * 8:
            raise ValueError
        samples = ticks = 0
        for n, delta in struct.iter_unpack(">II", timing[8:]):
            samples += n
            ticks += n * delta
        if samples != count or not 0 < ticks <= scale * 120:
            raise ValueError
        desc = _one(table, b"stsd")
        codec = b"avc1" if kind == b"vide" else b"mp4a"
        formats = _boxes(desc[8:])
        if len(formats) != 1 or struct.unpack_from(">I", desc, 4)[0] != 1:
            raise ValueError
        sample = _one(formats, codec)
        if kind == b"vide":
            w, h = struct.unpack_from(">HH", sample, 24)
            config = _one(_boxes(sample[78:]), b"avcC")
            if not 0 < w * h <= 4096 * 2160 or len(config) < 7 or config[0] != 1:
                raise ValueError
    if sorted(kinds) not in ([b"vide"], [b"soun", b"vide"]):
        raise ValueError


def _pdf(data):
    from pypdf import PdfReader

    # Permit static print exports only. Object streams can conceal action dictionaries.
    if data.count(b"#") > 100000:
        raise ValueError
    names = re.sub(rb"#([a-fA-F0-9]{2})", lambda m: bytes([int(m[1], 16)]), data)
    if (
        not re.match(rb"%PDF-(1\.[0-7]|2\.0)\b", data)
        or not data.rstrip().endswith(b"%%EOF")
        or re.search(
            rb"/(JS|JavaScript|Launch|AA|OpenAction|Action|AcroForm|XFA|RichMedia|Annots|URI|"
            rb"EmbeddedFiles?|Filespec|EF|ObjStm|Encrypt|GoToR|SubmitForm|ImportData|Sound|Movie|"
            rb"Rendition|Collection|3D|GoToE|Screen|FileAttachment)\b",
            names,
            re.I,
        )
    ):
        raise ValueError
    reader = PdfReader(BytesIO(data), strict=True)
    if (
        reader.is_encrypted
        or not 1 <= reader.root_object["/Pages"]["/Count"] <= 100
        or not 1 <= len(reader.pages) <= 100
    ):
        raise ValueError


def _photo(data, ext):
    from PIL import Image

    expected = "PNG" if ext == "png" else "JPEG"
    end = b"IEND\xaeB\x60\x82" if expected == "PNG" else b"\xff\xd9"
    if not data.endswith(end):
        raise ValueError
    with Image.open(BytesIO(data), formats=[expected]) as image:
        if image.width * image.height > 16_000_000 or getattr(image, "is_animated", False):
            raise ValueError
        image.verify()
    with Image.open(BytesIO(data), formats=[expected]) as image:
        image.load()


if __name__ == "__main__":
    _limits()
    ext = sys.argv[1]
    data = sys.stdin.buffer.read(8 * 1024**2 + 1)
    if len(data) > 8 * 1024**2:
        raise SystemExit(1)
    if ext == "pdf":
        _pdf(data)
    elif ext == "mp4":
        _video(data)
    else:
        _photo(data, ext)
