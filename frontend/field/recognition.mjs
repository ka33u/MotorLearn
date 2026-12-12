// Use employee.py --recognition with an isolated DB, worker and local model.
import { chromium, expect } from "@playwright/test";
import { createHash } from "node:crypto";
import { readFile } from "node:fs/promises";
import { join } from "node:path";

const {
  BASE_URL: baseURL,
  BOOTSTRAP_PASSWORD: password,
  SAMPLES,
  SCREEN_DIR,
  WHISPER_MODEL,
} = process.env;
if (
  !/^http:\/\/127\.0\.0\.1:\d+$/.test(baseURL ?? "") ||
  !password ||
  !SAMPLES ||
  !SCREEN_DIR ||
  !WHISPER_MODEL
)
  throw new Error("请设置 WHISPER_MODEL 后通过 employee.py --recognition 运行");
const filename = "av-solar.mp4";
const videoPath = join(SAMPLES, filename);
expect(
  createHash("sha256")
    .update(await readFile(videoPath))
    .digest("hex"),
).toBe("3f4e16d88fe18f10b48363c7ea90269550def2a5fa90b36ddd61f4314821baec");
const browser = await chromium.launch({
  channel: process.env.CI ? undefined : "chrome",
});
const p = await browser.newPage({
  baseURL,
  locale: "zh-CN",
  viewport: { width: 1280, height: 940 },
  reducedMotion: "no-preference",
});
p.setDefaultTimeout(15000);
const errors = [];
p.on("pageerror", (e) => errors.push(e.message));
p.on("dialog", (d) => d.accept());
const headers = { "X-MotorLearn": "1" };
const button = (name, scope = p) =>
  scope.getByRole("button", { name, exact: true });
const shot = (name) =>
  p.screenshot({ path: join(SCREEN_DIR, "recognition-" + name + ".png") });
const asset = async () =>
  (await (await p.request.get("/api/assets")).json()).files[0];
const dialog = p.getByRole("dialog", { name: filename });
const editor = p.getByRole("dialog", { name: "视频字幕" });
const text = editor.locator('textarea[name="body"]');
const approve = button("审核通过");
const mark = dialog.locator(".preview-mark");
const video = dialog.locator("video");

async function save(body, status) {
  await text.fill(body);
  const request = p.waitForResponse(
    (r) => r.url().includes("/api/captions/") && r.request().method() === "PUT",
  );
  await button("保存字幕", editor).click();
  expect((await request).status()).toBe(status);
}

async function checkWatermark(info, id) {
  expect(info.watermark).toMatch(/^内部学习 · [0-9A-F]{10}$/);
  await expect(mark).toBeVisible();
  await expect(mark).toHaveText(info.watermark);
  await expect(mark).toHaveCSS("pointer-events", "none");
  const audit = await (await p.request.get("/api/audit")).json();
  expect(audit).toContainEqual(
    expect.objectContaining({
      action: "课件预览",
      target: id + " · " + info.watermark.split(" · ")[1],
    }),
  );
  // Sample the browser's own animation at each phase, without waiting a full cycle.
  const points = await mark.evaluate((el) => {
    const [animation] = el.getAnimations();
    if (!animation) return [];
    animation.pause();
    const duration = animation.effect.getTiming().duration;
    const frame = el.parentElement
      .querySelector("video")
      .getBoundingClientRect();
    return [0, 0.25, 0.5, 0.75].map((f) => {
      animation.currentTime = duration * f;
      const r = el.getBoundingClientRect();
      if (
        r.left < frame.left ||
        r.right > frame.right ||
        r.top < frame.top ||
        r.bottom > frame.bottom
      )
        throw Error("水印超出视频画面");
      return [Math.round(r.left - frame.left), Math.round(r.top - frame.top)];
    });
  });
  expect(new Set(points.map(String)).size).toBe(4);
  console.log("水印位置及审计码匹配", points);
}

try {
  expect(
    (
      await p.request.post("/api/login", {
        headers,
        data: { login: "admin", password },
      })
    ).ok(),
  ).toBeTruthy();
  await p.goto("/resources");
  await p.locator('input[type="file"]').setInputFiles(videoPath);
  await expect(p.getByText(/自动识别待校对/)).toBeVisible({ timeout: 180000 });
  const f = await asset();
  const track = f.info.captions;
  expect(track).toMatchObject({
    source: "whisper",
    lang: "en",
    reviewed: false,
  });
  expect(track.count).toBeGreaterThan(50);
  await expect(approve).toBeDisabled();
  expect(
    (
      await p.request.post("/api/versions/" + f.id + "/approve", {
        headers,
        data: {},
      })
    ).status(),
  ).toBe(409);
  console.log("自动字幕", track.count, "条，未校对审核被拦截");
  await shot("draft");

  await button("编辑字幕").click();
  const original = await text.inputValue();
  expect(original).toMatch(/^WEBVTT/);
  expect(original).toMatch(/solar system/i);
  await save("WEBVTT\n\n00:60:00.000 --> 00:00:01.000\nBad timing", 422);
  await expect(editor).toBeVisible();
  await button("关闭", editor).click();
  expect((await asset()).info.captions.reviewed).toBe(false);

  const access = p.waitForResponse(
    (r) => new URL(r.url()).pathname === "/api/access/" + f.id,
  );
  await button("预览").click();
  const info = await (await access).json();
  await expect
    .poll(() => video.evaluate((v) => v.textTracks[0]?.cues?.length), {
      timeout: 15000,
    })
    .toBe(track.count);
  expect(await video.evaluate((v) => v.textTracks[0].mode)).toBe("showing");
  await video.evaluate(async (v) => {
    v.muted = true;
    await v.play();
  });
  await expect
    .poll(() => video.evaluate((v) => v.currentTime))
    .toBeGreaterThan(0.2);
  await video.evaluate((v) => v.pause());
  await checkWatermark(info, f.id);
  await dialog.locator(".transcript summary").click();
  await dialog.getByLabel("搜索字幕").fill("solar system");
  const result = dialog.locator(".transcript button").first();
  await expect(result).toContainText(/solar system/i);
  await result.click();
  await video.evaluate((v) => v.play());
  await expect
    .poll(() => video.evaluate((v) => v.textTracks[0]?.activeCues?.[0]?.text))
    .toMatch(/solar system/i);
  await video.evaluate((v) => {
    v.pause();
    v.scrollIntoView({ block: "center" });
  });
  await shot("preview");
  await button("确认已校对字幕", dialog).click();
  await expect(dialog).toHaveCount(0);
  await expect(approve).toBeEnabled();
  expect((await asset()).info.captions.reviewed).toBe(true);

  await button("编辑字幕").click();
  expect(await text.inputValue()).toBe(original);
  const marker = "ML-QA-3052";
  await save(original.replace(/solar system/i, "$& " + marker), 200);
  await expect(editor).toHaveCount(0);
  await p.emulateMedia({ reducedMotion: "reduce" });
  await button("预览").click();
  await expect(mark).toBeVisible();
  await expect(mark).toHaveCSS("animation-name", "none");
  await dialog.locator(".transcript summary").click();
  await dialog.getByLabel("搜索字幕").fill(marker);
  await expect(dialog.locator(".transcript button")).toHaveCount(1);
  await expect(dialog.locator(".transcript button")).toContainText(marker);
  await shot("edited");
  await p.setViewportSize({ width: 390, height: 844 });
  await expect(mark).toBeVisible();
  await expect
    .poll(() =>
      mark.evaluate((el) => {
        const r = el.getBoundingClientRect();
        const frame = el.parentElement
          .querySelector("video")
          .getBoundingClientRect();
        return (
          r.left >= Math.max(0, frame.left) &&
          r.right <= Math.min(frame.right, innerWidth) &&
          r.top >= frame.top &&
          r.bottom <= frame.bottom
        );
      }),
    )
    .toBe(true);
  await shot("mobile");
  await button("关闭", dialog).click();
  await p.setViewportSize({ width: 1280, height: 940 });
  await approve.click();
  await expect(approve).toHaveCount(0);
  await expect(button("编辑字幕")).toHaveCount(0);
  expect((await asset()).approved).toBe(true);
  expect(
    (
      await p.request.put("/api/captions/" + f.id + "?lang=en", {
        headers: { ...headers, "Content-Type": "text/vtt" },
        data: original,
      })
    ).status(),
  ).toBe(409);
  expect(errors).toEqual([]);
  console.log(
    "预览播放、字幕校验、编辑检索、减少动态效果、校对确认、审核与锁定通过",
  );
} catch (e) {
  await shot("failure").catch(() => {});
  throw e;
} finally {
  await browser.close();
}
