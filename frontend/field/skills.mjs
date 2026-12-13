// The disposable employee.py instance is the sole source of accounts and test data.
import { chromium, expect } from "@playwright/test";
import { realpathSync } from "node:fs";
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
  !SCREEN_DIR ||
  realpathSync(DATABASE_URL.slice("sqlite:///".length)) !==
    realpathSync("test.db")
)
  throw Error("请通过 employee.py --skills 在独立临时目录中运行");

const browser = await chromium.launch({
  channel: process.env.CI ? undefined : "chrome",
});
const errors = [];
const learnerName = "实训学员";
const title = "铭牌参数核对";
const btn = (scope, name) => scope.getByRole("button", { name, exact: true });
const form = (p) => p.getByRole("dialog");
const field = (p, name) => form(p).locator('[name="' + name + '"]');
const pick = (p, name, id) => field(p, name).selectOption(String(id));
const matrix = (p) => p.getByRole("region", { name: "员工技能矩阵" });

async function req(p, path, data) {
  const res = await p.request.fetch("/api/" + path, {
    method: data ? "POST" : "GET",
    data,
    headers: { "X-MotorLearn": "1" },
    maxRedirects: 0,
  });
  expect(res.status(), path).toBe(200);
  return res.json();
}
async function account(login, width = 1360) {
  const p = await browser.newPage({
    baseURL,
    locale: "zh-CN",
    timezoneId: login === "admin" ? "UTC" : "Asia/Shanghai",
    viewport: { width, height: 900 },
    serviceWorkers: "block",
  });
  await p.route("**/*", (r) =>
    new URL(r.request().url()).origin === baseURL ? r.continue() : r.abort(),
  );
  p.setDefaultTimeout(10000);
  p.on("pageerror", (e) => errors.push(e.message));
  await req(p, "login", { login, password });
  return p;
}
async function capture(p, name) {
  await p.evaluate(() => document.fonts.ready);
  const overflow = await p.evaluate(() =>
    [
      document.documentElement,
      ...document.querySelectorAll("dialog[open]"),
    ].map((node) => node.scrollWidth - node.clientWidth),
  );
  expect(Math.max(...overflow), name).toBeLessThanOrEqual(0);
  await p.screenshot({
    path: join(SCREEN_DIR, name + ".png"),
    animations: "disabled",
    fullPage: true,
  });
}
async function save(p, label) {
  await btn(form(p), label).click();
  await expect(form(p)).toHaveCount(0);
}

async function configure(admin, position, paper, project) {
  await admin.goto("/skills");
  await btn(admin, "新增技能").click();
  await field(admin, "title").fill(title);
  await field(admin, "category").fill("质量检查");
  await pick(admin, "paper", paper);
  await pick(admin, "project", project);
  await field(admin, "days").fill("365");
  await expect(form(admin).locator(".sa-levels input")).toHaveCount(5);
  await capture(admin, "skill-create");
  await save(admin, "保存技能");
  await btn(admin, "设置岗位要求").click();
  await pick(admin, "position", position);
  const skill = (await req(admin, "skills/manage")).skills.find(
    (s) => s.title === title,
  );
  await pick(admin, "skill", skill.id);
  await pick(admin, "level", 3);
  await save(admin, "保存要求");
  await expect(
    matrix(admin).getByRole("button", { name: /实训学员.*差 3 级/ }),
  ).toBeVisible();
  await capture(admin, "matrix-before");
}

async function certify(lead) {
  await lead.goto("/skills");
  await btn(matrix(lead), learnerName).click();
  await expect(form(lead)).toContainText("100 分");
  await expect(form(lead)).toContainText("90 分");
  await pick(lead, "level", 3);
  await field(lead, "observation").fill(
    "连续三次独立核对模拟工单，准确识别参数及单位。",
  );
  await field(lead, "comment").fill(
    "能独立完成复核，记录齐全，达到本岗位要求。",
  );
  await capture(lead, "supervisor");
  const accepted = new Promise((resolve, reject) => {
    lead.once("dialog", async (d) => {
      const expected =
        d.type() === "confirm" &&
        d.message().includes(learnerName) &&
        d.message().includes(title);
      if (!expected) {
        await d.dismiss();
        reject(Error("主管签核确认信息缺失"));
        return;
      }
      await d.accept();
      resolve();
    });
  });
  await Promise.all([accepted, save(lead, "签核并发证")]);
  await expect(
    matrix(lead).getByRole("button", { name: /实训学员.*3 级.*要求 3 级/ }),
  ).toBeVisible();
  await capture(lead, "matrix-after");
}
async function dossier(student, serial) {
  await student.goto("/profile?tab=skills");
  await expect(student.getByRole("link", { name: "查看证书" })).toBeVisible();
  await capture(student, "profile-390");
  await student.getByRole("link", { name: "查看证书" }).click();
  const certificate = student.locator(".skill-diploma");
  await expect(certificate).toContainText(learnerName);
  await expect(certificate).toContainText(serial);
  await expect(certificate).toContainText(title);
  await expect(btn(student, "打印证书")).toBeVisible();
  await capture(student, "certificate-390");
  await student.setViewportSize({ width: 320, height: 780 });
  await student.reload();
  await expect(certificate).toContainText(serial);
  await capture(student, "certificate-320");
  await student.setViewportSize({ width: 1360, height: 900 });
  await capture(student, "certificate-desktop");
  await student.emulateMedia({ media: "print" });
  await expect(certificate).toBeVisible();
  await expect(btn(student, "打印证书")).toBeHidden();
  const printed = await student.pdf({
    path: join(SCREEN_DIR, "internal-certificate.pdf"),
    format: "A4",
    printBackground: true,
    margin: { top: "14mm", bottom: "14mm", left: "12mm", right: "12mm" },
  });
  expect(printed.subarray(0, 5).toString()).toBe("%PDF-");
  await student.emulateMedia({ media: "screen" });
}

async function ledger(admin, uid, serial) {
  await admin.goto("/skills");
  await btn(admin, "证书台账").click();
  await expect(admin.getByText(serial, { exact: true })).toBeVisible();
  await btn(admin, "登记外部证书").click();
  await pick(admin, "user", uid);
  await field(admin, "title").fill("外部培训结业证明");
  await field(admin, "issuer").fill("模拟培训机构");
  await field(admin, "serial").fill("EXT-TEST-01");
  const date = new Date(Date.now() + 90 * 86400000).toISOString().slice(0, 10);
  await field(admin, "expires").fill(date);
  await save(admin, "确认登记");
  await expect(admin.getByText("EXT-TEST-01", { exact: true })).toBeVisible();
  await expect(admin.getByText(serial, { exact: true })).toHaveCount(0);
  const external = (await req(admin, "skills/manage")).certificates.find(
    (c) => c.external,
  );
  expect(external.expires).toBe(Date.parse(date + "T23:59:59+08:00") / 1000);
  await capture(admin, "external-ledger");
  await btn(admin, "检查到期").click();
  await btn(form(admin), "立即检查").click();
  await expect(form(admin)).toContainText("新增复训任务 0 项");
}

try {
  const admin = await account("admin");
  const org = await req(admin, "org");
  expect(org.users).toHaveLength(1);
  const dept = (await req(admin, "departments", { name: "质量部" })).id;
  const other = (await req(admin, "departments", { name: "培训中心" })).id;
  const position = (await req(admin, "positions", { name: "质检员" })).id;
  const support = (await req(admin, "positions", { name: "培训支持" })).id;
  const people = {};
  for (const [login, name, role, department] of [
    ["student", learnerName, "普通员工", dept],
    ["lead", "质检主管", "部门负责人", dept],
    ["mentor", "带教老师", "内部讲师", other],
    ["assessor", "现场考评员", "实操考评员", other],
  ]) {
    people[login] = (
      await req(admin, "users", {
        login,
        name,
        password,
        dept: department,
        position: login === "student" ? position : support,
        roles: [org.roles.find((r) => r.name === role).id],
      })
    ).id;
  }
  const student = await account("student", 390);
  const lead = await account("lead");
  const mentor = await account("mentor");
  const assessor = await account("assessor");
  const question = (
    await req(admin, "questions", {
      bank: "质量检查",
      kind: "判断",
      prompt: "频率的单位是赫兹。",
      answer: ["正确"],
    })
  ).id;
  const paper = (
    await req(admin, "papers", {
      title: "铭牌参数理论考核",
      minutes: 5,
      tries: 2,
      passing: 60,
      questions: [question],
    })
  ).id;
  const project = (
    await req(admin, "practice/projects", {
      title: "现场参数复核",
      steps: [
        { title: "核对额定频率", critical: true },
        { title: "填写核对记录", critical: false },
      ],
    })
  ).id;
  await configure(admin, position, paper, project);
  const due = Math.floor(Date.now() / 1000) + 86400;
  const theory = await req(admin, "tasks", {
    title: "理论考核",
    kind: "技能认证",
    users: [people.student],
    papers: [paper],
    due,
  });
  const en = (await req(student, "tasks")).find((e) => e.task === theory.id);
  const attempt = await req(student, "start/" + en.id + "/" + paper, {});
  const result = await req(student, "attempts/" + attempt.id + "/submit", {
    values: { [question]: ["正确"] },
  });
  expect(result.passed).toBe(true);
  await lead.goto("/skills");
  await expect(matrix(lead)).toBeVisible();
  await expect(btn(matrix(lead), "带教老师")).toHaveCount(0);
  await btn(matrix(lead), learnerName).click();
  await expect(form(lead)).toContainText("暂不可签核");
  await expect(btn(form(lead), "签核并发证")).toHaveCount(0);
  const work = await req(admin, "practice/assign", {
    project,
    learner: people.student,
    mentor: people.mentor,
    assessor: people.assessor,
    due,
  });
  const path = "practice/" + work.id + "/";
  const entry = await req(student, path + "submit", {
    record: "已对照工单复核频率并登记。",
  });
  await req(mentor, path + "mentor", {
    submission: entry.id,
    accept: true,
    note: "同意考核",
  });
  await req(assessor, path + "grade", {
    submission: entry.id,
    scores: [92, 88],
    comment: "复核结果与记录相符。",
  });
  await certify(lead);
  const mine = await req(student, "skills/mine");
  expect(mine.person.qualified).toBe(true);
  expect(mine.certificates).toHaveLength(1);
  const certificate = mine.certificates[0];
  expect(certificate).toMatchObject({
    external: false,
    status: "valid",
    level: 3,
  });
  await dossier(student, certificate.serial);
  await ledger(admin, people.student, certificate.serial);
  expect(errors).toEqual([]);
  console.log(
    "配置技能、岗位差距、真实答卷与实操考评、主管签核、电子证书和打印样式、内外证书隔离、到期检查、320/390/桌面布局通过",
  );
} finally {
  await browser.close();
}
