// Runs only against the disposable server in frontend/field/employee.py.
import { chromium, expect } from "@playwright/test";
import { readFile } from "node:fs/promises";
import { createHash } from "node:crypto";
import { join } from "node:path";
import { existsSync } from "node:fs";

const {
  BASE_URL: baseURL,
  BOOTSTRAP_PASSWORD: password,
  SAMPLES,
  SCREEN_DIR,
} = process.env;
if (
  !/^http:\/\/127\.0\.0\.1:\d+$/.test(baseURL ?? "") ||
  !password ||
  !SAMPLES ||
  !SCREEN_DIR
)
  throw Error("请使用 employee.py --slides");
const browser = await chromium.launch({
  channel: process.env.CI ? undefined : "chrome",
});
const p = await browser.newPage({
  baseURL,
  locale: "zh-CN",
  viewport: { width: 1280, height: 900 },
});
const errors = [];
p.on("pageerror", (e) => errors.push(e.message));
async function req(path, data, method = data ? "POST" : "GET") {
  const r = await p.request.fetch("/api/" + path, {
    method,
    data,
    headers: { "X-MotorLearn": "1" },
  });
  expect(r.ok(), r.ok() ? path : await r.text()).toBeTruthy();
  return r.json();
}
async function upload(filename, path) {
  const bytes = await readFile(path);
  const digest = createHash("sha256").update(bytes).digest("hex");
  if (filename === "doc-mit-magnetic.pptx")
    expect(digest).toBe(
      "ecfb7aa460340ef7ca841afa3d0a4751a52ffe81c9b9587e41a932c54e76812d",
    );
  if (filename === "doc-mit-magnetic.pdf")
    expect(digest).toBe(
      "feef6b6e4dc9ff4c43b5d0920eb5ecb885440675793e2fbe6615b31e7d85bbce",
    );
  const row = await req("uploads", { filename, size: bytes.length, digest });
  await req("uploads/" + row.id + "?offset=0", bytes, "PUT");
  return (await req("uploads/" + row.id + "/finish", {})).id;
}
async function fixture() {
  await req("login", { login: "admin", password });
  const dept = (await req("departments", { name: "测试部门" })).id;
  const position = (await req("positions", { name: "测试岗位" })).id;
  const learner = await req("users", {
    login: "step_learner",
    name: "测试学员",
    dept,
    position,
    password,
    roles: [(await req("org")).roles.find((r) => r.name === "普通员工").id],
  });
  const sample = await upload(
    "step-slides.pptx",
    new URL("../../.local/samples/step-slides.pptx", import.meta.url),
  );
  const units = [{ title: "识读铭牌", version: sample }];
  const mit = "doc-mit-magnetic.pptx";
  if (existsSync(join(SAMPLES, mit)))
    units.push({
      title: "MIT 公开样本",
      version: await upload(mit, join(SAMPLES, mit)),
    });
  const pdf = "doc-mit-magnetic.pdf";
  if (units.length === 2 && existsSync(join(SAMPLES, pdf)))
    units.push({
      title: "MIT 原始 PDF",
      version: await upload(pdf, join(SAMPLES, pdf)),
    });
  await expect
    .poll(async () => (await req("assets")).files.map((x) => x.state), {
      timeout: 120000,
    })
    .toEqual(units.map(() => "ready"));
  expect(
    (await req("assets?q=额定电压")).files.map((file) => file.filename),
  ).toEqual(["step-slides.pptx"]);
  for (const { version } of units)
    await req("versions/" + version + "/approve", {});
  const course = await req("courses", {
    title: "分步演示验收",
    chapters: [{ title: "课件", units }],
    rules: { document: 100 },
  });
  await req("courses/" + course.id + "/submit", {});
  await req("courses/" + course.id + "/publish", {});
  await req("tasks", {
    title: "测试培训",
    kind: "专项培训",
    due: Math.floor(Date.now() / 1000) + 86400,
    courses: [course.id],
    users: [learner.id],
  });
  await req("logout", {});
  await req("login", { login: "step_learner", password });
  return course.id;
}
const button = (name) => p.getByRole("button", { name, exact: true });
const click = (name) => button(name).click();
const expectFrame = async (page, index) => {
  const image = p.locator(".step-preview img");
  await expect(image).toHaveAttribute(
    "src",
    new RegExp("step-" + page + "-" + index + "\\.png$"),
  );
  await expect(image).toHaveCSS("visibility", "visible");
  await expect(p.locator(".step-preview")).toHaveAttribute(
    "aria-busy",
    "false",
  );
  await expect(p.locator(".preview-mark:visible")).toHaveCount(1);
  await expect(p.locator(".pdf-sheet canvas")).toBeHidden();
  expect(
    await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
  ).toBeTruthy();
};
try {
  const id = await fixture();
  const course = async () =>
    (await req("learning")).courses.find((c) => c.id === id);
  const progress = async () => (await course()).units[0].progress;
  const [first, other, pdf] = (await course()).units;
  let docs = 0;
  p.on("request", (r) => {
    if (r.url().endsWith("preview.pdf")) docs++;
  });
  await p.goto("/learn?course=" + id + "&unit=" + first.id);
  await expect(button("分步演示")).toBeEnabled();
  const thumbs = p.locator(".reader-thumbs canvas[data-ready]");
  await click("缩略图");
  await expect(thumbs).toHaveCount(2);
  await expect.poll(async () => (await progress()).read_pages).toBe(1);
  await click("缩略图");
  await click("页内查找");
  const word = p.getByLabel("查找本页文字");
  await word.fill("额定");
  await expect(p.locator(".reader-find [role=status]")).toHaveText("1 / 3");
  await click("下一个匹配");
  await expect(p.locator(".reader-find [role=status]")).toHaveText("2 / 3");
  const active = p.locator(".pdf-lookup .match-current").first();
  await expect(active).toBeVisible();
  await p
    .locator(".viewer")
    .screenshot({ path: join(SCREEN_DIR, "highlights.png") });
  await word.fill("不存在的词");
  await expect(p.locator(".reader-find [role=status]")).toHaveText("未找到");
  await word.fill("额定电压");
  await expect(active).toBeVisible();
  await click("全屏");
  await expect(button("退出全屏")).toBeVisible();
  await click("激光笔");
  await p.locator(".pdf-sheet").hover();
  await expect(p.locator(".laser-dot")).toBeVisible();
  await click("分步演示");
  await expectFrame(1, 0);
  await expect(word).toHaveCount(0);
  await p.locator(".step-preview img").hover();
  await expect(p.locator(".laser-dot")).toBeVisible();
  await p.screenshot({ path: join(SCREEN_DIR, "presentation.png") });
  expect(
    await p
      .locator(".step-preview")
      .evaluate(
        (e) =>
          e.scrollHeight <= e.clientHeight + 1 &&
          e.scrollWidth <= e.clientWidth + 1,
      ),
  ).toBeTruthy();
  await click("退出全屏");
  await expect(button("全屏")).toBeVisible();
  await click("完整页");
  console.log("缩略图、中文查找高亮与匹配切换、全屏激光笔和演示状态通过");
  await click("分步演示");
  await expectFrame(1, 0);
  await p.keyboard.press("ArrowRight");
  await expectFrame(1, 1);
  await p
    .locator(".viewer")
    .screenshot({ path: join(SCREEN_DIR, "desktop.png") });
  await click("下一步");
  await expect(p.locator(".pdf-sheet canvas")).toBeVisible();
  await expect(button("从头演示")).toBeVisible();
  await click("上一步");
  await expectFrame(1, 1);
  await click("完整页");
  await expect(p.locator(".pdf-sheet canvas")).toBeVisible();
  await p.route("**/step-1-0.png", (r) => r.abort(), { times: 1 });
  await click("分步演示");
  await expect(p.getByText("步骤图片加载失败，已返回完整页")).toBeVisible();
  await expect(p.locator(".pdf-sheet canvas")).toBeVisible();
  for (const width of [320, 390]) {
    await p.setViewportSize({ width, height: 844 });
    await click("缩略图");
    await expect(thumbs).toHaveCount(2);
    expect(
      await p
        .locator(".viewer")
        .evaluate((e) => e.scrollWidth <= e.clientWidth),
    ).toBeTruthy();
    await click("缩略图");
    await click("分步演示");
    await expectFrame(1, 0);
    await click("放大");
    await click("下一步");
    await expectFrame(1, 1);
    await p
      .locator(".viewer")
      .screenshot({ path: join(SCREEN_DIR, "mobile-" + width + ".png") });
    await click("完整页");
    await click("适应宽度");
  }
  expect((await progress()).read_pages).toBe(1);
  expect((await progress()).percent).toBe(50);
  await click("分步演示");
  await expectFrame(1, 0);
  await click("下一页");
  await expect(button("分步演示")).toHaveCount(0);
  await expect(p.locator(".pdf-sheet canvas")).toBeVisible();
  await expect.poll(async () => (await progress()).read_pages).toBe(2);
  expect(docs).toBe(1);
  console.log(
    "合成 PPTX 的两步、键盘、加载失败、缩放、手机 320 与 390、水印和进度校验通过，PDF 下载 1 次",
  );
  if (other) {
    console.log("MIT 转换说明", other.info.warnings);
    await click("下一单元");
    await expect(p.locator(".study h2").first()).toHaveText(other.title);
    await expect(button("跳转")).toBeEnabled();
    const map = other.info.steps;
    expect(Object.keys(map).length).toBeGreaterThan(0);
    // Control images may differ across LibreOffice/font versions.
    if (!map["12"] || !map["7"])
      expect(other.info.warnings[0]).toContain("仅显示完整静态页");
    if (map["12"]) expect(map["12"]).toBe(2);
    await click("缩略图");
    await expect(thumbs).toHaveCount(6);
    await click("下一组缩略图");
    await expect(button("转到第 12 页")).toBeVisible();
    await expect(thumbs).toHaveCount(6);
    expect(
      await p.locator(".page-turn").evaluate((e) => e.clientHeight),
    ).toBeLessThanOrEqual(44);
    await p
      .locator(".viewer")
      .screenshot({ path: join(SCREEN_DIR, "mit-pages.png") });
    await expect
      .poll(async () => (await course()).units[1].progress.read_pages)
      .toBe(1);
    await click("转到第 12 页");
    await expect
      .poll(async () => (await course()).units[1].progress.read_pages)
      .toBe(2);
    await expect(p.getByText("12 / 25", { exact: true })).toBeVisible();
    await expect(button("分步演示")).toHaveCount(map["12"] ? 1 : 0);
    await expect(p.locator(".pdf-sheet canvas")).toBeVisible();
    if (!map["7"]) {
      await p.getByLabel("跳转页码").fill("7");
      await click("跳转");
      await expect(p.getByText("7 / 25", { exact: true })).toBeVisible();
      await expect(button("分步演示")).toHaveCount(0);
      await expect(p.locator(".pdf-sheet canvas")).toBeVisible();
    }
    for (const [page, count] of Object.entries(map)) {
      await p.getByLabel("跳转页码").fill(page);
      await click("跳转");
      await expect(p.getByText(page + " / 25", { exact: true })).toBeVisible();
      if (page === "12") await p.setViewportSize({ width: 1280, height: 900 });
      await click("分步演示");
      for (let index = 0; index < count; index++) {
        await expectFrame(page, index);
        if (page === "12")
          await p.locator(".step-preview").screenshot({
            path: join(SCREEN_DIR, "mit-equation-" + index + ".png"),
          });
        await click("下一步");
      }
      await expect(p.locator(".pdf-sheet canvas")).toBeVisible();
      if (page === "12") {
        await p
          .locator(".pdf-sheet")
          .screenshot({ path: join(SCREEN_DIR, "mit-equation-final.png") });
        await p.setViewportSize({ width: 390, height: 844 });
      }
    }
    expect(docs).toBe(2);
    console.log("MIT 可验证点击状态全部加载通过", map);
  }
  if (pdf) {
    await click("下一单元");
    await expect(p.locator(".study h2").first()).toHaveText(pdf.title);
    await expect(button("页内查找")).toBeEnabled();
    await click("页内查找");
    await word.fill("magnetic flux");
    await expect(active).toBeVisible();
    await click("放大");
    await expect(active).toBeVisible();
    await p
      .locator(".viewer")
      .screenshot({ path: join(SCREEN_DIR, "mit-pdf.png") });
    await p.setViewportSize({ width: 1280, height: 740 });
    await click("全屏");
    await expect(button("适应整页")).toBeVisible();
    const fits = () =>
      p
        .locator(".paper")
        .evaluate(
          (e) =>
            e.scrollHeight <= e.clientHeight + 1 &&
            e.scrollWidth <= e.clientWidth + 1,
        );
    await expect.poll(fits).toBeTruthy();
    const sheet = await p.locator(".pdf-sheet").boundingBox();
    const mark = await p.locator(".preview-mark:visible").boundingBox();
    expect(mark.x).toBeGreaterThanOrEqual(sheet.x);
    expect(mark.x + mark.width).toBeLessThanOrEqual(sheet.x + sheet.width);
    await p.screenshot({ path: join(SCREEN_DIR, "mit-pdf-full.png") });
    await p.keyboard.press("PageDown");
    await expect(p.getByText("2 / 25", { exact: true })).toBeVisible();
    await expect(active).toBeVisible();
    await expect.poll(fits).toBeTruthy();
    await click("退出全屏");
    await expect(button("适应宽度")).toHaveText("125%");
    await expect
      .poll(async () => (await course()).units[2].progress.read_pages)
      .toBe(2);
    expect(docs).toBe(3);
    console.log(
      "独立 MIT PDF 已核验英文查找、高亮、整页显示、键盘翻页、恢复 125% 与两页进度，单元仅请求一次 PDF",
    );
  }
  if (pdf) {
    await p.goto(
      "/learn?course=" + id + "&unit=" + pdf.id + "&at=2&q=magnetic%20flux",
    );
    await expect(p.getByText("2 / 25", { exact: true })).toBeVisible();
    await expect(word).toHaveValue("magnetic flux");
    await expect(active).toBeVisible();
    await expect
      .poll(async () => (await course()).units[2].progress.read_pages)
      .toBe(2);
    console.log(
      "带页码和检索词的入口准确打开 PDF 第 2 页并自动高亮，没有增加重复页数",
    );
  }
  expect(errors).toEqual([]);
} finally {
  await browser.close();
}
