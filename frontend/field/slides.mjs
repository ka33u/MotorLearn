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
  await expect(p.locator("canvas")).toBeHidden();
  expect(
    await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
  ).toBeTruthy();
};
try {
  const id = await fixture();
  const course = async () =>
    (await req("learning")).courses.find((c) => c.id === id);
  const progress = async () => (await course()).units[0].progress;
  const [first, other] = (await course()).units;
  let docs = 0;
  p.on("request", (r) => {
    if (r.url().endsWith("preview.pdf")) docs++;
  });
  await p.goto("/learn?course=" + id + "&unit=" + first.id);
  await expect(button("分步演示")).toBeEnabled();
  await click("分步演示");
  await expectFrame(1, 0);
  await p.keyboard.press("ArrowRight");
  await expectFrame(1, 1);
  await p
    .locator(".viewer")
    .screenshot({ path: join(SCREEN_DIR, "desktop.png") });
  await click("下一步");
  await expect(p.locator("canvas")).toBeVisible();
  await expect(button("从头演示")).toBeVisible();
  await click("上一步");
  await expectFrame(1, 1);
  await click("完整页");
  await expect(p.locator("canvas")).toBeVisible();
  await p.route("**/step-1-0.png", (r) => r.abort(), { times: 1 });
  await click("分步演示");
  await expect(p.getByText("步骤图片加载失败，已返回完整页")).toBeVisible();
  await expect(p.locator("canvas")).toBeVisible();
  for (const width of [320, 390]) {
    await p.setViewportSize({ width, height: 844 });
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
  await expect(p.locator("canvas")).toBeVisible();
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
    expect(map["12"]).toBeUndefined();
    expect(other.info.warnings[0]).toContain("仅显示完整静态页");
    await p.getByLabel("跳转页码").fill("12");
    await click("跳转");
    await expect(p.getByText("12 / 25", { exact: true })).toBeVisible();
    await expect(button("分步演示")).toHaveCount(0);
    await expect(p.locator("canvas")).toBeVisible();
    for (const [page, count] of Object.entries(map)) {
      await p.getByLabel("跳转页码").fill(page);
      await click("跳转");
      await expect(p.getByText(page + " / 25", { exact: true })).toBeVisible();
      await click("分步演示");
      for (let index = 0; index < count; index++) {
        await expectFrame(page, index);
        await click("下一步");
      }
      await expect(p.locator("canvas")).toBeVisible();
    }
    expect(docs).toBe(2);
    console.log("MIT 可验证点击状态全部加载通过", map);
  }
  expect(errors).toEqual([]);
} finally {
  await browser.close();
}
