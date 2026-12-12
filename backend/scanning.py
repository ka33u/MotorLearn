"""File admission checks shared by course conversion and workplace evidence."""

import os
import socket
import struct


def scan(path):
    host = os.getenv("SCAN_HOST")
    if host:
        with socket.create_connection((host, 3310), timeout=90) as sock, path.open("rb") as f:
            sock.sendall(b"zINSTREAM\0")
            while block := f.read(65536):
                sock.sendall(struct.pack("!I", len(block)) + block)
            sock.sendall(bytes(4))
            if sock.recv(1024).strip(b"\0\n") != b"stream: OK":
                raise ValueError("扫描未通过")
    with path.open("rb") as f:
        header = f.read(2048)
    if b"EICAR-STANDARD-ANTIVIRUS-TEST-FILE" in header or header.startswith((b"MZ", b"\x7fELF", b"#!")):
        raise ValueError("文件被拦截")
    return header
