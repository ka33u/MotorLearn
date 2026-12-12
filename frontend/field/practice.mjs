// Only run against the temporary SQLite service created by employee.py.
import { chromium, expect } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { existsSync, readFileSync, realpathSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { join } from "node:path";

const {
  BASE_URL: baseURL,
  BOOTSTRAP_PASSWORD: password,
  SCREEN_DIR,
  DATABASE_URL,
} = process.env;
if (
  !/^http:\/\/127\.0\.0\.1:\d+$/.test(baseURL ?? "") ||
  !/^sqlite:\/\/\/.*\/test\.db$/.test(DATABASE_URL ?? "") ||
  !password ||
  !SCREEN_DIR
)
  throw Error("请使用 employee.py --practice");

// Create all samples inside this test's disposable directory, including in CI.
const venv = fileURLToPath(new URL("../../.venv/bin/python", import.meta.url));
if (
  realpathSync(DATABASE_URL.slice("sqlite:///".length)) !==
  realpathSync("test.db")
)
  throw Error("需要独立临时目录");
execFileSync(existsSync(venv) ? venv : "python3", [
  "-c",
  String.raw`
from PIL import Image, ImageDraw, ImageFont
from reportlab.pdfgen.canvas import Canvas
import shutil, subprocess, imageio_ffmpeg
for name, label in [("现场.png","Inspection A"),("返工.jpg","Inspection B")]:
    image=Image.new("RGB",(560,160),"navy")
    ImageDraw.Draw(image).text((48,52),label,fill="white",font=ImageFont.load_default(size=38))
    image.save(name)
c=Canvas("报告.pdf")
for i in (1,2):
    c.drawString(70,700,"Evidence sheet " + str(i))
    c.showPage()
c.save()
subprocess.run([shutil.which("ffmpeg") or imageio_ffmpeg.get_ffmpeg_exe(),"-v","error","-f","lavfi",
                "-i","testsrc2=duration=3:size=320x180:rate=12","-c:v","libx264","-movflags","+faststart","录像.mp4"],
               check=True,timeout=30)
`,
]);

const browser = await chromium.launch({
  channel: process.env.CI ? undefined : "chrome",
});
const errors = [];
async function request(p, path, data) {
  const response = await p.request.fetch("/api/" + path, {
    method: data ? "POST" : "GET",
    data,
    headers: { "X-MotorLearn": "1" },
  });
  expect(response.status(), path).toBe(200);
  return response.json();
}
async function session(login, width = 1280) {
  // Exercise datetime-local in a CI-like environment alongside a Chinese browser.
  const utc = login === "admin" || login === "student";
  const p = await browser.newPage({
    baseURL,
    locale: utc ? "en-US" : "zh-CN",
    timezoneId: utc ? "UTC" : "Asia/Shanghai",
    viewport: { width, height: 880 },
  });
  p.setDefaultTimeout(7000);
  p.on("pageerror", (e) => errors.push(e.message));
  await request(p, "login", { login, password });
  return p;
}
const button = (p, name) => p.getByRole("button", { name, exact: true });
const dialog = (p) => p.getByRole("dialog");
const field = (p, name) => dialog(p).getByLabel(name, { exact: true });
const select = (p, name, value) =>
  dialog(p)
    .getByRole("combobox", { name, exact: true })
    .selectOption(String(value));
const title = "电机铭牌复核";
const steps = ["核对额定电压", "核对额定频率", "填写复核结果"];
async function capture(p, filename) {
  const layout = await p.evaluate(() => {
    const modal = document.querySelector("dialog");
    return [
      document.documentElement.scrollWidth - innerWidth,
      modal ? modal.scrollWidth - modal.clientWidth : 0,
    ];
  });
  expect(Math.max(...layout)).toBeLessThanOrEqual(0);
  await p.screenshot({
    path: join(SCREEN_DIR, filename + ".png"),
    animations: "disabled",
  });
}
async function save(p, label) {
  await button(dialog(p), label).click();
  await expect(dialog(p)).toHaveCount(0);
}
async function createTemplate(p) {
  await button(p, "新建评分模板").click();
  await field(p, "实操项目名称").fill(title);
  for (let i = 0; i < steps.length; i++) {
    if (i)
      await dialog(p)
        .getByRole("button", { name: /添加步骤/ })
        .click();
    await field(p, "步骤 " + (i + 1)).fill(steps[i]);
  }
  await field(p, "步骤 1 设为关键项").check();
  await capture(p, "template");
  await field(p, "步骤 3").fill(steps[1]);
  await button(p, "保存模板").click();
  await expect(dialog(p).getByRole("alert")).toContainText("不能重复");
  await field(p, "步骤 3").fill(steps[2]);
  await save(p, "保存模板");
}
async function assign(p, learner, mentor, assessor) {
  await button(p, "指派任务").click();
  await expect(dialog(p)).toContainText(steps[1]);
  await select(p, "学员", mentor);
  await expect(
    dialog(p)
      .getByRole("combobox", { name: "导师" })
      .locator('option[value="' + mentor + '"]'),
  ).toBeDisabled();
  await select(p, "学员", learner);
  await select(p, "导师", mentor);
  await select(p, "考评员", assessor);
  const deadline = new Date(Date.now() + 86400000 * 3)
    .toISOString()
    .slice(0, 16);
  await field(p, "截止时间").fill(deadline);
  if (p.viewportSize().width === 320) await capture(p, "assign-320");
  await save(p, "确认下发");
  const task = (await request(p, "practice")).items.find(
    (t) => t.learner.id === learner,
  );
  expect(task.due).toBe(new Date(deadline + "Z").getTime() / 1000);
}
async function open(p, id) {
  await p.goto("/practice?id=" + id);
  await expect(dialog(p)).toHaveAccessibleName(title);
}
async function submit(p, id, n) {
  if (n === 1) {
    await p.goto("/practice");
    await expect(button(p, "新建评分模板")).toHaveCount(0);
    await expect(p.getByRole("article")).toHaveCount(1);
    await capture(p, "tasks-390");
    await button(p, "提交实操").click();
    await expect(p).toHaveURL(baseURL + "/practice?id=" + id);
    await expect(dialog(p)).toBeVisible();
    await capture(p, "learner-390");
  } else {
    await p.goto("/tasks");
    if (n === 3)
      await expect(p.getByText(/需返工.*86 分.*关键项未通过/)).toBeVisible();
    await p.getByRole("link", { name: "查看反馈并返工" }).click();
    await expect(p).toHaveURL(baseURL + "/practice?id=" + id);
    await expect(dialog(p)).toHaveAccessibleName(title);
  }
  if (n === 2) await expect(dialog(p)).toContainText("请补充复核依据");
  if (n === 3) await expect(dialog(p)).toContainText("关键项未达标，一票否决");
  await field(p, "现场记录").fill("第 " + n + " 轮现场实操，已核对铭牌数据。");
  const files = field(p, "添加现场附件");
  if (n === 1) {
    await files.setInputFiles(["现场.png", "录像.mp4", "报告.pdf"]);
    await files.setInputFiles(["返工.jpg"]);
    await expect(dialog(p).getByRole("alert")).toContainText("每轮最多 3 件");
    await button(dialog(p), "移除 报告.pdf").click();
    await files.setInputFiles("报告.pdf");
    await button(dialog(p), "移除 报告.pdf").scrollIntoViewIfNeeded();
    await capture(p, "evidence-390");
  } else if (n === 2) await files.setInputFiles("返工.jpg");
  if (n > 1) await field(p, "补充说明（选填）").fill("补充复核记录 " + n);
  await save(p, n === 1 ? "提交实操" : "重新提交");
  await expect(p.getByRole("article")).toContainText("待导师评价");
}
async function mentor(p, id, n) {
  await open(p, id);
  await expect(dialog(p)).toContainText("第 " + n + " 轮现场实操");
  if (n === 1) {
    await button(p, "预览 现场.png").click();
    await expect
      .poll(() =>
        dialog(p)
          .locator("img")
          .evaluate((img) => img.naturalWidth),
      )
      .toBe(560);
    await button(p, "预览 录像.mp4").click();
    if (
      await p.evaluate(
        () =>
          document
            .createElement("video")
            .canPlayType('video/mp4; codecs="avc1.42E01E"') !== "",
      )
    ) {
      await expect
        .poll(() =>
          dialog(p)
            .locator("video")
            .evaluate((v) => v.videoWidth),
        )
        .toBe(320);
    }
    await button(p, "预览 报告.pdf").click();
    const pdf = dialog(p).locator("canvas");
    await expect
      .poll(() => pdf.evaluate((el) => el.width))
      .toBeGreaterThan(500);
    await button(p, "下一页").click();
    await expect(dialog(p)).toContainText("2 / 2");
    const pending = p.waitForEvent("download");
    await p.getByRole("link", { name: "下载 报告.pdf" }).click();
    const download = await pending;
    expect(download.suggestedFilename()).toBe("报告.pdf");
    expect(readFileSync(await download.path())).toEqual(
      readFileSync("报告.pdf"),
    );
  }
  if (n === 2) await expect(button(p, "预览 返工.jpg")).toBeVisible();
  await field(p, "导师评语").fill(
    n === 1 ? "请补充复核依据" : "已核对现场记录，准予考评。",
  );
  await select(p, "带教结论", n === 1 ? "return" : "accept");
  await save(p, "提交导师评价");
}
async function assess(p, id, pass) {
  await open(p, id);
  await expect(dialog(p)).toContainText("已核对现场记录，准予考评。");
  const scores = pass ? [90, 87, 93] : [58, 100, 100];
  for (const [i, step] of steps.entries())
    await field(p, step + " 得分").fill(String(scores[i]));
  await expect(dialog(p)).toContainText(
    pass ? "符合通过条件" : "关键项低于 60 分，将退回返工",
  );
  await field(p, "考评意见").fill(pass ? "各项均已达标" : "关键项仍需返工");
  await capture(p, pass ? "assessment-pass" : "assessment-veto");
  await save(p, "提交考评");
}

try {
  const admin = await session("admin");
  const org = await request(admin, "org");
  expect(org.users).toHaveLength(1);
  const dept = (await request(admin, "departments", { name: "实操测试班组" }))
    .id;
  const position = (await request(admin, "positions", { name: "实操测试岗位" }))
    .id;
  const user = async (login, name, role) =>
    (
      await request(admin, "users", {
        login,
        name,
        dept,
        position,
        password,
        roles: [org.roles.find((r) => r.name === role).id],
      })
    ).id;
  const student = await user("student", "学员甲", "普通员工");
  const other = await user("other", "学员乙", "普通员工");
  const teacher = await user("teacher", "实操导师", "内部讲师");
  const assessor = await user("assessor", "实操评委", "实操考评员");
  await admin.goto("/");
  await admin.getByRole("link", { name: "实操带教" }).click();
  await expect(admin.getByRole("heading", { name: "实操带教" })).toBeVisible();
  await createTemplate(admin);
  await assign(admin, student, teacher, assessor);
  await admin.setViewportSize({ width: 320, height: 844 });
  await assign(admin, other, teacher, assessor);
  await admin.setViewportSize({ width: 1280, height: 880 });
  await expect(admin.getByRole("article")).toHaveCount(2);
  await admin.getByLabel("搜索实操").fill("学员甲");
  await expect(admin.getByRole("article")).toHaveCount(1);
  await admin.getByLabel("搜索实操").fill("");
  const initial = await request(admin, "practice");
  expect(initial.projects).toHaveLength(1);
  const id = initial.items.find((t) => t.learner.id === student).id;
  const outsider = await session("other", 320);
  await outsider.goto("/practice?id=" + id);
  await expect(outsider.getByRole("alert")).toContainText("暂无查看权限");
  await expect(dialog(outsider)).toHaveCount(0);
  await expect(outsider.getByRole("article")).not.toContainText("学员甲");
  await capture(outsider, "other-320");
  const learner = await session("student", 390),
    coach = await session("teacher"),
    judge = await session("assessor", 390);
  await learner.goto("/");
  await learner
    .getByRole("link", { name: /电机铭牌复核.*待提交实操记录/ })
    .click();
  await expect(learner).toHaveURL(baseURL + "/practice?id=" + id);
  await expect(dialog(learner)).toHaveAccessibleName(title);
  for (const n of [1, 2, 3]) {
    await submit(learner, id, n);
    await mentor(coach, id, n);
    if (n > 1) await assess(judge, id, n === 3);
  }
  await learner.setViewportSize({ width: 320, height: 844 });
  await learner.goto("/profile");
  await expect(learner.getByText("实操已通过 · 90 分")).toBeVisible();
  await learner.getByRole("link", { name: "查看带教与复评" }).click();
  await expect(learner).toHaveURL(baseURL + "/practice?id=" + id);
  await expect(dialog(learner)).toContainText("平均 90 分 · 考评通过");
  await expect(dialog(learner).locator("details")).toHaveCount(3);
  await expect(dialog(learner).locator("textarea")).toHaveCount(0);
  await capture(learner, "history-320");
  await dialog(learner)
    .locator("summary")
    .filter({ hasText: "第 2 次" })
    .click();
  await expect(dialog(learner).getByText("关键项仍需返工")).toBeVisible();
  await dialog(learner)
    .locator("summary")
    .filter({ hasText: "第 1 次" })
    .click();
  await expect(dialog(learner).getByText("请补充复核依据")).toBeVisible();
  await button(learner, "预览 现场.png").click();
  await expect(
    dialog(learner).getByRole("img", { name: "现场.png" }),
  ).toBeVisible();
  await dialog(learner).locator("img").scrollIntoViewIfNeeded();
  await capture(learner, "evidence-history-320");
  await button(learner, "关闭").click();
  await button(learner, "切换主题").click();
  await expect(learner.locator(".shell.dark")).toBeVisible();
  await capture(learner, "learner-dark-320");
  await button(admin, "刷新实操").click();
  await admin.getByLabel("按实操状态筛选").selectOption("passed");
  await expect(admin.getByRole("article")).toHaveCount(1);
  await expect(admin.getByRole("article")).toContainText("平均 90 分");
  await open(admin, id);
  await capture(admin, "history-desktop");
  await admin.goto("/reports");
  const row = admin.getByRole("row").filter({ hasText: "学员甲" });
  await expect(row).toContainText("已完成");
  await button(row, "明细").click();
  await expect(dialog(admin)).toContainText("实操已通过 · 90 分");
  await expect(dialog(admin)).not.toContainText("补充复核记录");
  await button(admin, "关闭").click();
  await admin.getByRole("link", { name: "实操带教" }).click();
  await expect(button(admin, "指派任务")).toBeEnabled();
  const data = await request(learner, "practice");
  expect(data.items).toHaveLength(1);
  const history = data.items[0].history;
  expect(history.map((h) => h.files.length)).toEqual([3, 1, 0]);
  const r = await outsider.request.get(
    "/api/practice/" + id + "/evidence/" + history[0].id + "/1",
  );
  expect(r.status()).toBe(404);
  expect(history.map((h) => h.status)).toEqual(["rework", "rework", "passed"]);
  expect(history[0].grade).toBeNull();
  expect(history[1].grade).toMatchObject({
    scores: [58, 100, 100],
    total: 86,
    veto: true,
  });
  expect(history[2].grade).toMatchObject({
    scores: [90, 87, 93],
    total: 90,
    veto: false,
  });
  const due = Date.now() / 1000 + 2;
  const late = await request(admin, "practice/assign", {
    project: initial.projects[0].id,
    learner: other,
    mentor: teacher,
    assessor,
    due,
  });
  await expect.poll(() => Date.now() / 1000).toBeGreaterThan(due);
  await open(outsider, late.id);
  await expect(dialog(outsider)).toContainText("已逾期");
  await field(outsider, "现场记录").fill("逾期补交现场记录");
  await save(outsider, "提交实操");
  await open(outsider, late.id);
  await expect(dialog(outsider)).toContainText("已逾期");
  await expect(dialog(outsider)).toContainText("逾期补交现场记录");
  expect(errors).toEqual([]);
  console.log(
    "模板复用、两人下发、越权隔离、附件上传与下载、分轮预览、导师退回、关键项否决、复评通过、三轮历史、逾期补交、首页/任务/档案/报表入口、en-US UTC 和 zh-CN 上海时区、320 / 390 视口检查通过",
  );
} finally {
  await browser.close();
}
