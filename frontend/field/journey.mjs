// No external requests. Use only the local API in employee.py's disposable instance.
import { chromium, expect } from "@playwright/test";
import { readFile } from "node:fs/promises";
import { createHash } from "node:crypto";
import { join } from "node:path";
const {
  BASE_URL: baseURL,
  BOOTSTRAP_PASSWORD: password,
  SAMPLES,
  SCREEN_DIR,
  DATABASE_URL,
} = process.env;
if (
  !/^http:\/\/127\.0\.0\.1:\d+$/.test(baseURL ?? "") ||
  !password ||
  !SAMPLES ||
  !SCREEN_DIR
)
  throw new Error("请通过 employee.py 运行");
if (!/^sqlite:\/\/\/.*\/test\.db$/.test(DATABASE_URL || ""))
  throw new Error("仅允许临时库");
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
async function photo(p, name) {
  await p.evaluate(() => document.fonts.ready);
  expect(
    await p.evaluate(
      () =>
        document.documentElement.scrollWidth -
        document.documentElement.clientWidth,
    ),
  ).toBe(0);
  await p.screenshot({ path: join(SCREEN_DIR, name + ".png"), fullPage: true });
}
const btn = (p, name) => p.getByRole("button", { name, exact: true });
try {
  const admin = await account("admin");
  const org = await req(admin, "org");
  const dept = (await req(admin, "departments", { name: "设计部" })).id;
  const position = (await req(admin, "positions", { name: "电机设计工程师" }))
    .id;
  const lesson = await upload(admin, "step-slides.pptx");
  const movie = await upload(admin, "motor.mp4");
  await expect
    .poll(async () => (await req(admin, "assets")).files.map((r) => r.state), {
      timeout: 65000,
    })
    .toEqual(["ready", "ready"]);
  await req(
    admin,
    "captions/" + movie + "?lang=zh-CN",
    Buffer.from(
      "WEBVTT\n\n00:00:01.200 --> 00:00:02.900\n模拟测量与接线检查\n",
    ),
    "PUT",
  );
  const category = (await req(admin, "categories", { name: "电机设计" })).id;
  for (const [version, title, unit] of [
    [lesson, "铭牌与额定参数", "电压和频率"],
    [movie, "检验记录", "样件检测"],
  ]) {
    await req(admin, "versions/" + version + "/approve", {});
    const course = await req(admin, "courses", {
      title,
      category,
      chapters: [{ title: "岗位基础", units: [{ version, title: unit }] }],
    });
    for (const action of ["submit", "publish"])
      await req(admin, "courses/" + course.id + "/" + action, {});
  }
  await admin.goto("/paths");
  await admin.getByLabel("设置岗位").selectOption(String(position));
  for (const [level, title, label] of [
    [1, "识读铭牌", "铭牌与额定参数"],
    [2, "完成初检", "检验记录"],
  ]) {
    await btn(admin, "添加 L" + level + " 阶段").click();
    const form = admin.getByRole("dialog");
    await form.getByLabel("阶段名称").fill(title);
    await form
      .getByLabel(/能力目标/)
      .fill(
        level === 1
          ? "准确辨认额定电压、频率和对应单位。"
          : "按工艺要求记录样件检测结果。",
      );
    await form.getByRole("checkbox", { name: new RegExp(label) }).check();
    await btn(form, "发布学习阶段").click();
    await expect(form).toHaveCount(0);
    await expect(admin.locator(".journey h2").last()).toHaveText(
      "L" + level + " · " + title,
    );
  }
  await photo(admin, "configure");
  const uid = (
    await req(admin, "users", {
      login: "learner",
      password,
      name: "实训学员",
      dept,
      position,
      roles: [org.roles.find((r) => r.name === "普通员工").id],
    })
  ).id;
  expect(uid).toBeTruthy();
  const p = await account("learner", 390);
  await p.goto("/");
  await expect(p.locator(".journey-jump")).toContainText("识读铭牌");
  await expect(p.locator(".week-bars>div")).toHaveCount(7);
  await photo(p, "home");
  await p.locator(".mobile-dock").getByText("岗位").click();
  await expect(p.locator(".locked")).toContainText("待解锁");
  await expect(p.locator(".locked a")).toHaveCount(0);
  await photo(p, "map");
  await p.locator(".mobile-dock").getByText("课程").click();
  await expect(p.locator(".course-cover img")).toBeVisible();
  await expect
    .poll(() => p.locator(".course-cover img").evaluate((i) => i.naturalWidth))
    .toBeGreaterThan(0);
  const query = p.getByPlaceholder(/搜索课程/);
  await query.fill("模拟测量");
  await expect(p.locator(".passages")).toHaveCount(0);
  await expect(p.getByText("共 0 门")).toBeVisible();
  await query.fill("频率单位");
  const hit = p.locator(".passages a").first();
  await expect(hit).toContainText("第 2 页");
  await photo(p, "search");
  await hit.click();
  await expect(p.locator('canvas[aria-label="第 2 页"]')).toBeVisible();
  await expect(p.getByText(/已读 1 \/ 2 页/)).toBeVisible();
  await btn(p, "标记当前页").click();
  await expect(btn(p, "回到第 2 页")).toBeVisible();
  await p.getByRole("button", { name: "补读第 1 页" }).click();
  await expect(p.getByText(/已读 2 \/ 2 页/)).toBeVisible();
  await btn(p, "回到第 2 页").click();
  await expect(p.locator('canvas[aria-label="第 2 页"]')).toBeVisible();
  await btn(p, "完成本单元").click();
  await expect(btn(p, "已完成")).toBeVisible();
  await p.goto("/path");
  await expect(p.locator(".journey-ring")).toHaveText("50%");
  await expect(p.locator(".locked")).toHaveCount(0);
  await p.setViewportSize({ width: 1280, height: 900 });
  await photo(p, "map-after");
  await p.goto("/learn");
  await query.fill("模拟测量");
  await expect(hit).toContainText("00:01");
  await hit.click();
  await expect
    .poll(() => p.locator("video").evaluate((v) => v.currentTime), {
      timeout: 12000,
    })
    .toBeGreaterThanOrEqual(1.1);
  await btn(p, "标记当前时间").click();
  await expect(p.getByRole("button", { name: /回到 1.* 秒/ })).toBeVisible();
  await p.goto("/");
  await expect(p.locator(".journey-focus")).toContainText("完成初检");
  await photo(p, "home-desktop");
  await p.setViewportSize({ width: 320, height: 780 });
  await btn(p, "切换主题").click();
  await photo(p, "home-dark");
  await p.goto("/path");
  await expect(p.locator(".journey-ring")).toHaveText("50%");
  await photo(p, "map-dark");
  expect(errors).toEqual([]);
  console.log(
    "岗位配置、新人匹配、权限、分步学习、阶段解锁、课件封面、全文到页、字幕到秒、320/390/桌面布局通过",
  );
} finally {
  await browser.close();
}
