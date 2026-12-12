// No external requests. Use only the local API in employee.py --reader's disposable instance.
import { chromium, expect } from "@playwright/test";
import { readFile } from "node:fs/promises";
import { createHash } from "node:crypto";
import { join } from "node:path";
const {
  BASE_URL: baseURL,
  BOOTSTRAP_PASSWORD: password,
  SAMPLES,
  SCREEN_DIR,
  BASELINE,
} = process.env;
if (
  !/^http:\/\/127\.0\.0\.1:\d+$/.test(baseURL ?? "") ||
  !password ||
  !SAMPLES ||
  !SCREEN_DIR
)
  throw new Error("请通过 employee.py --reader 运行");
const baseline = BASELINE === "1";
const browser = await chromium.launch({
  channel: process.env.CI ? undefined : "chrome",
});
const errors = [];
async function account(login, width = 1280) {
  const p = await browser.newPage({
    baseURL,
    viewport: { width, height: 900 },
    locale: "zh-CN",
  });
  p.setDefaultTimeout(12000);
  p.on("pageerror", (e) => errors.push(e.message));
  await req(p, "login", { login, password });
  return p;
}
async function req(p, route, data, method = data ? "POST" : "GET") {
  const r = await p.request.fetch("/api/" + route, {
    method,
    headers: { "X-MotorLearn": "1" },
    data,
  });
  expect(r.ok(), r.ok() ? route : await r.text()).toBeTruthy();
  return r.json();
}
async function upload(p, filename) {
  const bytes = await readFile(join(SAMPLES, filename));
  const digest = createHash("sha256").update(bytes).digest("hex");
  const row = await req(p, "uploads", { filename, size: bytes.length, digest });
  const step = 4 * 1024 * 1024;
  for (let offset = 0; offset < bytes.length; offset += step)
    await req(
      p,
      "uploads/" + row.id + "?offset=" + offset,
      bytes.subarray(offset, offset + step),
      "PUT",
    );
  return (await req(p, "uploads/" + row.id + "/finish", {})).id;
}
async function fixtures() {
  const admin = await account("admin");
  const org = await req(admin, "org");
  const dept = (await req(admin, "departments", { name: "测试部门" })).id;
  const position = (await req(admin, "positions", { name: "测试岗位" })).id;
  const learner = await req(admin, "users", {
    login: "learner",
    name: "测试学员",
    dept,
    position,
    password,
    roles: [org.roles.find((r) => r.name === "普通员工").id],
  });
  const titles = [
    "法拉第定律",
    "太阳系",
    "调度与规划",
    "电磁学讲义",
    "火星车录音",
  ];
  const files = [
    "doc-mit-magnetic.pptx",
    "av-solar.mp4",
    "doc-mit-linear.ppt",
    "doc-mit-magnetic.pdf",
    "av-rover.mp3",
  ];
  const versions = [];
  for (const file of files) versions.push(await upload(admin, file));
  await expect
    .poll(async () => (await req(admin, "assets")).files.map((f) => f.state), {
      timeout: 200000,
    })
    .toEqual(files.map(() => "ready"));
  if (!baseline) await caption(admin, versions[1]);
  for (const id of versions)
    await req(admin, "versions/" + id + "/approve", {});
  const course = await req(admin, "courses", {
    title: "公开课件测试",
    chapters: [
      {
        title: "课件",
        units: versions.map((version, i) => ({ version, title: titles[i] })),
      },
    ],
    rules: { document: 100, video: 80 },
  });
  await req(admin, "courses/" + course.id + "/submit", {});
  await req(admin, "courses/" + course.id + "/publish", {});
  await req(admin, "tasks", {
    title: "课件测试",
    kind: "专项培训",
    due: Math.floor(Date.now() / 1000) + 86400,
    courses: [course.id],
    users: [learner.id],
  });
  await admin.close();
  return course.id;
}
async function test() {
  const id = await fixtures();
  const p = await account("learner");
  const course = async () =>
    (await req(p, "learning")).courses.find((c) => c.id === id);
  const units = (await course()).units;
  const open = async (i) => {
    await p.goto("/learn?course=" + id + "&unit=" + units[i].id);
    await expect(p.locator(".study h2").first()).toHaveText(units[i].title);
  };
  const shot = async (name) =>
    p.screenshot({
      path: join(SCREEN_DIR, (baseline ? "before-" : "after-") + name + ".png"),
      fullPage: true,
    });
  let downloads = 0,
    beats = [];
  p.on("request", (r) => {
    if (r.url().includes("preview.pdf")) downloads++;
  });
  p.on("response", async (r) => {
    if (r.url().includes("/heartbeat") && r.ok())
      try {
        beats.push(await r.json());
      } catch {}
  });
  await open(0);
  const canvas = p.locator("canvas");
  const pixels = async () =>
    canvas.evaluate((c) =>
      c.width > 300 ? c.toDataURL("image/jpeg", 0.4).length : 0,
    );
  let previous = 0;
  for (let n = 1; n <= 5; n++) {
    if (n > 1)
      await p.getByRole("button", { name: "下一页", exact: true }).click();
    await expect.poll(pixels).toBeGreaterThan(0);
    await expect.poll(pixels).not.toBe(previous);
    await p.waitForTimeout(180);
    previous = await pixels();
  }
  await p.waitForTimeout(3500);
  console.log("PPTX 1-5", JSON.stringify({ downloads, beats }));
  await shot("slides");
  if (!baseline) await checkReading({ p, course, downloads, beats, shot });
  await p.setViewportSize({ width: 390, height: 840 });
  await open(1);
  const video = p.locator("video");
  await expect
    .poll(() => video.evaluate((v) => v.readyState), { timeout: 20000 })
    .toBeGreaterThan(0);
  await video.evaluate(async (v) => {
    v.muted = true;
    await v.play();
    v.currentTime = 45;
  });
  await p.getByLabel("倍速").selectOption("1.5");
  await expect
    .poll(() => video.evaluate((v) => v.currentTime))
    .toBeGreaterThan(45);
  await p.getByRole("button", { name: "360P" }).click();
  await p.waitForTimeout(2000);
  const result = await video.evaluate((v) => ({
    position: v.currentTime,
    playing: !v.paused,
    rate: v.playbackRate,
  }));
  console.log("360P", JSON.stringify(result));
  await shot("video");
  if (!baseline) {
    expect(result.position).toBeGreaterThan(45);
    expect(result.playing).toBe(true);
    expect(result.rate).toBe(1.5);
    await checkMedia({ p, video, course, open, shot });
  }
  expect(errors).toEqual([]);
}
try {
  await test();
} finally {
  await browser.close();
}
async function caption(admin, id) {
  await admin.goto("/resources");
  await admin.getByRole("button", { name: "添加字幕" }).click();
  const box = admin.getByRole("dialog");
  await box.getByLabel("字幕语言").selectOption("en");
  await box
    .getByLabel("WebVTT 字幕文件")
    .setInputFiles(join(SAMPLES, "av-solar.en.vtt"));
  await box.getByRole("button", { name: "保存字幕" }).click();
  await expect(box).toHaveCount(0);
  const asset = (await req(admin, "assets")).files.find((f) => f.id === id);
  expect(asset.info.captions.count).toBe(147);
  console.log("已上传的字幕", asset.info.captions);
}
async function checkReading({ p, course, downloads, beats, shot }) {
  expect(downloads).toBe(1);
  expect(beats.at(-1).read_pages).toBe(5);
  expect(beats.at(-1).percent).toBe(20);
  const input = p.getByLabel("跳转页码");
  const latest = async () => (await course()).units[0].progress;
  await input.fill("10");
  await input.press("Enter");
  await expect.poll(async () => (await latest()).position).toBe(10);
  expect((await latest()).read_pages).toBe(6);
  await p.getByRole("button", { name: "补读第 6 页" }).click();
  await expect.poll(async () => (await latest()).position).toBe(6);
  expect((await latest()).read_pages).toBe(7);
  await p.reload();
  await expect(p.getByText("6 / 25", { exact: true })).toBeVisible();
  await p.getByRole("button", { name: "放大", exact: true }).click();
  await expect(p.locator("canvas")).toHaveCSS("visibility", "visible");
  await p.keyboard.press("ArrowRight");
  await expect.poll(async () => (await latest()).position).toBe(7);
  await p.setViewportSize({ width: 390, height: 840 });
  await shot("mobile-slides");
  await checkWidth(p);
  console.log("跳页、补读、重载、放大、键盘阅读及手机宽度通过", await latest());
  const blocked = [];
  const pattern = "**/api/units/*/heartbeat";
  await p.route(pattern, (route) => {
    const b = route.request().postDataJSON();
    if (b.position === 12) {
      blocked.push(b.nonce);
      return route.abort("internetdisconnected");
    }
    return route.continue();
  });
  await input.fill("12");
  await input.press("Enter");
  await expect(p.getByRole("button", { name: "重新同步" })).toBeVisible();
  expect(blocked.length).toBeGreaterThanOrEqual(2);
  expect(blocked[0]).toBe(blocked[1]);
  expect((await latest()).position).toBe(7);
  await p.unroute(pattern);
  await p.getByRole("button", { name: "下一页", exact: true }).click();
  await expect.poll(async () => (await latest()).position).toBe(13);
  expect((await latest()).read_pages).toBe(10);
  await expect(p.getByRole("button", { name: "重新同步" })).toHaveCount(0);
  await p.getByRole("button", { name: "完成本单元", exact: true }).click();
  await expect(p.getByText(/尚未达标/)).toBeVisible();
  expect((await latest()).done).toBe(false);
  let reloads = 0;
  p.on("request", (r) => {
    if (r.url().includes("preview.pdf")) reloads++;
  });
  await p
    .getByPlaceholder("写下本单元的学习要点…")
    .fill("检查断网后保留第 12 页");
  await p.getByRole("button", { name: "保存笔记" }).click();
  await expect(
    p.locator(".study p").filter({ hasText: "检查断网后保留第 12 页" }),
  ).toHaveCount(1);
  await expect(p.getByText("13 / 25", { exact: true })).toBeVisible();
  expect(reloads).toBe(0);
  console.log(
    "模拟连续两次保存失败后补传、未达标拒绝完成、保存笔记未重载预览通过",
  );
}
async function checkWidth(p) {
  expect(
    await p.evaluate(() => document.documentElement.scrollWidth - innerWidth),
  ).toBeLessThanOrEqual(0);
}
async function checkMedia({ p, video, course, open, shot }) {
  await checkWidth(p);
  await video.evaluate((v) => v.pause());
  console.log(
    "浏览器字幕",
    await video.evaluate((v) =>
      Array.from(v.textTracks, (t) => [t.label, t.mode, t.cues?.length]),
    ),
    await p.locator(".transcript").count(),
  );
  await p.getByText("搜索字幕 · 147 条").click();
  await p.getByLabel("搜索字幕").fill("object");
  for (const width of [320, 360, 390]) {
    await p.setViewportSize({ width, height: 850 });
    await checkWidth(p);
    await expect(p.locator(".transcript time").first()).toBeVisible();
    expect(
      await p
        .locator(".transcript time")
        .evaluateAll((items) =>
          items.every(
            (el) => el.clientHeight < 30 && el.scrollWidth <= el.clientWidth,
          ),
        ),
    ).toBeTruthy();
  }
  const line = p.locator(".transcript button").last();
  await line.click();
  await expect
    .poll(() => video.evaluate((v) => v.currentTime))
    .toBeGreaterThan(320);
  await expect
    .poll(async () => (await course()).units[1].progress.position)
    .toBeGreaterThan(320);
  const getRate = () => video.evaluate((v) => v.playbackRate);
  expect(await getRate()).toBe(1.5);
  const before = await video.evaluate((v) => v.currentTime);
  await p.getByRole("button", { name: "字幕", exact: true }).click();
  expect(
    await video.evaluate(
      (v) => Array.from(v.textTracks).find((t) => t.label === "English")?.mode,
    ),
  ).toBe("hidden");
  await p.getByRole("button", { name: "字幕", exact: true }).click();
  await expect
    .poll(() =>
      video.evaluate(
        (v) =>
          Array.from(v.textTracks).find((t) => t.label === "English")?.mode,
      ),
    )
    .toBe("showing");
  await p.getByRole("button", { name: "后退 10 秒" }).click();
  await expect
    .poll(() => video.evaluate((v) => v.currentTime))
    .toBeCloseTo(before - 10, 0);
  await p.getByRole("button", { name: "480P" }).click();
  await expect
    .poll(() => video.evaluate((v) => v.currentTime))
    .toBeCloseTo(before - 10, 0);
  expect(await video.evaluate((v) => v.paused)).toBeTruthy();
  expect(await getRate()).toBe(1.5);
  await shot("subtitles");
  const progress = (await course()).units[1].progress;
  expect(progress.percent).toBeLessThan(5);
  console.log("字幕跳转、暂停切档、快退、跳过部分未计入", progress);
  await p.reload();
  await expect
    .poll(() => p.locator("video").evaluate((v) => v.currentTime))
    .toBeCloseTo(before - 10, 0);
  await p.getByRole("button", { name: "下一单元", exact: true }).click();
  await expect(p.getByText("1 / 61", { exact: true })).toBeVisible();
  await p.getByLabel("跳转页码").fill("61");
  await p.getByRole("button", { name: "跳转", exact: true }).click();
  await expect
    .poll(async () => (await course()).units[2].progress.position)
    .toBe(61);
  await checkWidth(p);
  await open(3);
  await expect(p.getByText("1 / 25", { exact: true })).toBeVisible();
  await expect
    .poll(async () => (await course()).units[3].progress.position)
    .toBe(1);
  await open(4);
  const audio = p.locator("audio");
  await audio.evaluate((v) => v.play());
  await expect
    .poll(() => audio.evaluate((v) => v.currentTime))
    .toBeGreaterThan(1);
  await audio.evaluate((v) => v.pause());
  await expect
    .poll(async () => (await course()).units[4].progress.position)
    .toBeGreaterThan(1);
  await checkWidth(p);
  console.log("视频重载、下一单元、旧 PPT 末页、PDF、音频已通过");
}
