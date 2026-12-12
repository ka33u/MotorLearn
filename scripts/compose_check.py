"""Smoke-test a fresh, disposable MotorLearn deployment through its loopback web port."""

import argparse
import hashlib
import re
import time
from io import BytesIO
from pathlib import Path

import httpx
from dotenv import dotenv_values
from PIL import Image, ImageDraw, ImageFont


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def fixtures(folder, ocr):
    samples = {}
    for name in ("step-slides.pptx", "motor.mp4", "motor.png"):
        path = folder / name
        check(
            path.is_file() and not path.is_symlink() and 0 < path.stat().st_size <= 1024**2,
            f"请先生成合成样本 {name}",
        )
        samples[name] = path.read_bytes()
    if ocr != "off":
        image = Image.new("RGB", (1280, 400), "white")
        draw = ImageDraw.Draw(image)
        font = ImageFont.load_default(size=92)
        draw.text((90, 60), "MOTOR TRAINING", font=font, fill="black")
        draw.text((90, 210), "SPEED 1500 RPM", font=font, fill="black")
        data = BytesIO()
        image.save(data, format="PNG")
        samples["number-card.png"] = data.getvalue()
    return samples


def request(client, path, method="GET", expected=200, **kwargs):
    # Never follow remote links from an HTML page, a signed URL or an HLS playlist.
    check(re.fullmatch(r"/[a-zA-Z0-9_./-]*", path) and not path.startswith("//"), "非法本地路径")
    response = client.request(method, path, **kwargs)
    endpoint = "/api/media" if path.startswith("/api/media/") else path
    check(
        response.status_code == expected,
        f"{method} {endpoint} 返回 {response.status_code}，预期 {expected}",
    )
    return response


def frontend(client):
    page = request(client, "/").text
    check("MotorLearn" in page and 'id="root"' in page, "找不到 MotorLearn 首页")
    for ext, mime in (("js", "javascript"), ("css", "text/css")):
        asset = re.search(rf'"/assets/index-[\w-]+\.{ext}"', page)
        check(asset, f"首页缺少 {ext} 入口")
        res = request(client, asset[0][1:-1])
        check(res.content and mime in res.headers.get("content-type", ""), f"{ext} 加载失败")
    health = request(client, "/api/health").json()
    check(health["ok"] and health["revision"], "API 或迁移不可用")
    request(client, "/api/assets", expected=401)


def empty_instance(client, uid):
    org = request(client, "/api/org").json()
    empty = "仅允许全新测试实例，已停止，未上传或审批课件"
    check(
        len(org["users"]) == 1
        and org["users"][0]["id"] == uid
        and org["users"][0]["roleNames"] == ["超级管理员"]
        and all(r["builtin"] for r in org["roles"])
        and not org["departments"]
        and not org["positions"],
        empty,
    )
    for route in ("assets", "courses", "bank"):
        check(not any(request(client, "/api/" + route).json().values()), empty)
    audit = request(client, "/api/audit").json()
    check(audit and all(e["actor"] == uid and e["action"] in ("登录", "退出") for e in audit), empty)


def upload(client, name, data):
    body = {"filename": name, "size": len(data), "digest": hashlib.sha256(data).hexdigest()}
    start = request(client, "/api/uploads", "POST", json=body).json()
    check(not start["received"] and not start["version"], "发现既有上传，停止测试")
    path = f"/api/uploads/{start['id']}"
    for offset in range(0, len(data), 16384):
        chunk = data[offset : offset + 16384]
        ack = request(client, path, "PUT", params={"offset": offset}, content=chunk).json()
        check(ack["received"] == offset + len(chunk), f"{name} 上传偏移错误")
    return request(client, path + "/finish", "POST").json()["id"]


def wait_ready(client, ids):
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        rows = request(client, "/api/assets").json()["files"]
        check({r["id"] for r in rows} == set(ids), "出现其他课件变更，停止测试")
        for row in rows:
            name = ids[row["id"]]
            check(not row["approved"] and row["filename"] == name, "发现其他审核或文件变更")
            check(row["state"] != "failed", f"{name} 转换失败，请检查 worker 日志")
        if all(r["state"] == "ready" and r["progress"] == 100 for r in rows):
            return
        time.sleep(1)
    raise SystemExit("等待课件转换超时，请检查 worker 和共享卷")


def preview(client, vid, name, ocr):
    access = request(client, f"/api/access/{vid}").json()
    base, info = access["base"], access["info"]
    check(re.fullmatch(rf"/api/media/{vid}/\d+/[0-9a-f]{{64}}/", base), "签名路径异常")
    check(access["watermark"].startswith("内部学习 · "), "预览水印缺失")

    def fetch(filename):
        return request(client, base + filename).content

    if name.endswith(".pptx"):
        pdf = fetch("preview.pdf")
        check(pdf.startswith(b"%PDF-") and len(pdf) == access["preview_size"], "PDF 不完整")
        check(info["pages"] == 2 and info.get("steps") == {"1": 2}, "PPT 页数或演示步骤缺失")
        frames = [fetch(f"step-1-{i}.png") for i in (0, 1)]
        check(frames[0] != frames[1], "两张步骤图完全相同")
        for frame in frames:
            with Image.open(BytesIO(frame)) as image:
                check(image.format == "PNG" and image.width == 1600, "步骤图格式错误")
                image.verify()
        return base + "preview.pdf"
    if name.endswith(".mp4"):
        check(info["heights"] and info["duration"] > 2, "视频元数据异常")
        with Image.open(BytesIO(fetch("cover.jpg"))) as image:
            check(image.format == "JPEG", "视频封面异常")
            image.verify()
        for height in info["heights"]:
            playlist = fetch(f"{height}.m3u8").decode("ascii")
            check("#EXT-X-ENDLIST" in playlist and f"{height}-00000.ts" in playlist, "HLS 清单异常")
            chunk = fetch(f"{height}-00000.ts")
            check(chunk.startswith(b"G") and len(chunk) % 188 == 0, "视频分片异常")
        return base + "cover.jpg"
    with Image.open(BytesIO(fetch("image.png"))) as image:
        expected = (160, 100) if name == "motor.png" else (1280, 400)
        check(image.format == "PNG" and image.size == expected, "图片预览异常")
        image.verify()
    if name == "number-card.png":
        check(info.get("ocr") == {"engine": ocr, "pages": 1}, "未得到本地 OCR 结果")
        hits = request(client, "/api/assets", params={"q": "1500"}).json()["files"]
        check(any(row["id"] == vid for row in hits), "OCR 结果未能检索到 1500")
        print(f"{ocr} 文字识别和关键词检索通过", flush=True)
    return base + "image.png"


def smoke(client, credentials, samples, ocr):
    frontend(client)
    uid = request(client, "/api/login", "POST", json=credentials).json()["id"]
    try:
        empty_instance(client, uid)
        print("首页、静态资源、API、管理员登录和空库检查通过", flush=True)
        ids = {upload(client, name, data): name for name, data in samples.items()}
        check(len(ids) == len(samples), "课件版本号重复")
        wait_ready(client, ids)
        paths = []
        for vid, name in ids.items():
            paths.append(preview(client, vid, name, ocr))
            print(f"{name} 转换和签名预览通过", flush=True)
        if ocr == "off":
            print("测试环境关闭 OCR，未验证文字识别")
        request(client, "/api/logout", "POST")
        request(client, paths[0], expected=401)
        request(client, f"/api/versions/{next(iter(ids))}/approve", "POST", expected=401)
        request(client, "/api/login", "POST", json=credentials)
        for path in paths:
            request(client, path, expected=403)
        for vid in ids:
            request(client, f"/api/versions/{vid}/approve", "POST")
        files = request(client, "/api/assets").json()["files"]
        check({r["id"] for r in files if r["approved"]} == set(ids), "审核状态不一致")
        records = request(client, "/api/audit").json()
        for action in ("课件预览", "课件 approve"):
            refs = {
                e["target"].split()[0] for e in records if e["action"] == action and e["actor"] == uid
            }
            check(refs == {str(vid) for vid in ids}, "课件预览或审核审计不完整")
        print("匿名拒绝、跨会话签名失效、审核状态和审计通过")
    finally:
        if "ml" in client.cookies:
            request(client, "/api/logout", "POST")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, required=True, help="独立测试环境的配置文件")
    parser.add_argument("--port", type=int, required=True, help="127.0.0.1 上的测试端口")
    parser.add_argument("--samples", type=Path, required=True, help="本地生成的合成样本目录")
    args = parser.parse_args()
    check(1024 <= args.port <= 65535, "端口超出范围")
    check(
        args.env_file.resolve() != Path(__file__).resolve().parents[1] / ".env", "禁止使用项目试用配置"
    )
    cfg = dotenv_values(args.env_file, interpolate=False)
    check(cfg.get("BOOTSTRAP_PASSWORD"), "缺少测试实例初始化口令")
    credentials = {
        "login": cfg.get("BOOTSTRAP_LOGIN") or "admin",
        "password": cfg["BOOTSTRAP_PASSWORD"],
    }
    ocr = cfg.get("OCR_ENGINE") or "tesseract"
    check(ocr in {"off", "tesseract", "vision"}, "OCR 引擎配置错误")
    samples = fixtures(args.samples, ocr)
    with httpx.Client(
        base_url=f"http://127.0.0.1:{args.port}",
        headers={"X-MotorLearn": "1"},
        timeout=15,
        follow_redirects=False,
        trust_env=False,
    ) as client:
        smoke(client, credentials, samples, ocr)


if __name__ == "__main__":
    try:
        main()
    except (httpx.HTTPError, OSError, ValueError, KeyError, TypeError) as exc:
        raise SystemExit(f"本地冒烟检查失败（{type(exc).__name__}），请检查服务和测试配置") from None
