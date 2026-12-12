import re
from zipfile import ZipFile


def check_zip(path, ext, max_bytes=512 * 1024**2):
    with ZipFile(path) as z:
        if len(z.infolist()) > 5000 or sum(f.file_size for f in z.infolist()) > max_bytes:
            raise ValueError("压缩包容量超限")
        for f in z.infolist():
            parts = f.filename.replace("\\", "/").split("/")
            if (
                ".." in parts
                or not parts[0]
                or ":" in parts[0]
                or f.flag_bits & 1
                or (f.external_attr >> 28) == 10
                or re.search(r"(vbaProject\.bin|\.(exe|cmd|bat|ps1|js|vbs|dll))$", f.filename, re.I)
            ):
                raise ValueError("不安全的压缩包内容")
        required = {
            "docx": "word/document.xml",
            "pptx": "ppt/presentation.xml",
            "xlsx": "xl/workbook.xml",
        }
        if ext in required and required[ext] not in z.namelist():
            raise ValueError("文件格式与扩展名不符")
