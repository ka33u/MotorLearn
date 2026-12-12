// No external requests. Use only the local API in employee.py's disposable instance.
import { chromium, expect } from "@playwright/test";
import { readFile } from "node:fs/promises";
import { createHash, randomUUID } from "node:crypto";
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
  throw new Error("请通过 employee.py 运行");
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
  const ppt = await upload(admin, "doc-mit-magnetic.pptx");
  const audio = await upload(admin, "av-rover.mp3");
  const video = await upload(admin, "av-solar.mp4");
  await expect
    .poll(async () => (await req(admin, "assets")).files.map((f) => f.state), {
      timeout: 200000,
    })
    .toEqual(["ready", "ready", "ready"]);
  for (const id of [ppt, audio, video])
    await req(admin, "versions/" + id + "/approve", {});
  async function publish(title, compulsory, hours, units, tags) {
    const course = await req(admin, "courses", {
      title,
      chapters: [{ title: tags, units }],
      rules: { compulsory, tags, document: 1 },
    });
    await req(admin, "courses/" + course.id + "/submit", {});
    await req(admin, "courses/" + course.id + "/publish", {});
    await req(admin, "tasks", {
      title: tags + "专题培训",
      kind: "专项培训",
      due: Math.floor(Date.now() / 1000) + hours * 3600,
      courses: [course.id],
      users: [learner.id],
    });
    return course.id;
  }
  const course = await publish(
    "电磁感应基础",
    true,
    12,
    [
      { title: "磁通与磁链", version: ppt },
      { title: "电感与储能", version: ppt },
    ],
    "电机理论",
  );
  await publish(
    "漫游车声音记录",
    false,
    24,
    [{ title: "声音采集", version: audio }],
    "音频",
  );
  await publish(
    "太阳能与工程应用",
    false,
    96,
    [{ title: "太阳能入门", version: video }],
    "NASA",
  );
  await admin.close();
  return course;
}
const shot = async (p, name) => {
  await p.screenshot({
    path: join(SCREEN_DIR, (baseline ? "before-" : "after-") + name + ".png"),
    fullPage: !name.startsWith("small-"),
    animations: "disabled",
  });
};
const withSession = async () => {
  const id = await fixtures();
  const phone = await account("learner", 390);
  const pc = await account("learner");
  const course = async () =>
    (await req(pc, "learning")).courses.find((c) => c.id === id);
  const [first, next] = (await course()).units;
  const beat = (unit, position, mode) =>
    req(pc, "units/" + unit.id + "/heartbeat", {
      position,
      mode,
      nonce: randomUUID(),
    });
  await phone.goto("/");
  await expect(phone.locator("main h1")).toBeVisible();
  const firstLink = phone.locator(".welcome a").first();
  console.log(
    "首次首页",
    await firstLink.textContent(),
    await firstLink.getAttribute("href"),
  );
  if (!baseline) {
    await expect(firstLink).toHaveText("开始学习");
    await expect(firstLink).toHaveAttribute("href", "/learn?course=" + id);
    await expect(phone.locator(".welcome")).toContainText("电磁感应基础");
    await expect(
      phone.locator(".learner-dashboard .entry").first(),
    ).toContainText("电机理论");
    await expect(phone.getByText("继续学习", { exact: true })).toHaveCount(0);
    await noOverflow(phone);
  }
  await shot(phone, "first");
  if (!baseline) {
    const audio = (await req(pc, "learning")).courses.find(
      (c) => c.units[0].kind === "audio",
    ).units[0];
    await beat(audio, 0, "start");
    await pc.goto("/");
    await expect(pc.locator(".welcome")).toContainText(first.title);
    await expect(pc.getByText("继续学习", { exact: true })).toHaveCount(0);
  }
  await beat(first, 1, "start");
  expect((await beat(first, 1, "finish")).done).toBeTruthy();
  if (!baseline) {
    // Desktop still shows the first unit. The server has already advanced.
    await pc.locator(".welcome a").first().click();
    await expect(pc.locator(".study h2").first()).toHaveText(next.title);
    await pc.goto("/learn");
    await expect(pc.locator("main article")).toHaveCount(3);
    await expect(
      pc.locator("main article").filter({ hasText: "漫游车声音记录" }),
    ).toContainText("开始学习");
  }
  await phone.reload();
  await expect(phone.locator("main h1")).toBeVisible();
  if (!baseline) {
    await expect(firstLink).toHaveText("继续学习");
    await expect(phone.locator("main progress")).toHaveAttribute("value", "50");
    await expect(phone.locator("main .course-card")).toContainText(
      "必学单元 1 / 2",
    );
  }
  await shot(phone, "half");
  await phone.locator(".welcome a").first().click();
  await expect(phone.locator(".study h2").first()).toBeVisible();
  console.log(
    "完成后首页继续的单元",
    await phone.locator(".study h2").first().textContent(),
  );
  if (!baseline)
    await expect(phone.locator(".study h2").first()).toHaveText(next.title);
  await phone.goto("/learn");
  await expect(phone.locator("main article")).toHaveCount(3);
  const query = phone.getByPlaceholder(/搜索课程/);
  await query.fill("电感与储能");
  console.log("按单元检索结果", await phone.locator("main article").count());
  if (!baseline) await expect(phone.locator("main article")).toHaveCount(1);
  await shot(phone, "search");
  await beat(next, 7, "start");
  await pc.goto("/");
  await expect(pc.locator("main h1")).toBeVisible();
  await shot(pc, "desktop");
  await pc.goto("/learn");
  await expect(pc.locator("main article")).toHaveCount(3);
  if (!baseline)
    await expect(pc.locator("main article").first()).toContainText(
      "第 7 / " + next.info.pages + " 页",
    );
  if (!baseline)
    await expect(pc.locator("main article").first()).toContainText(
      /已读 [12] 页/,
    );
  await shot(pc, "catalog");
  await pc.getByRole("button", { name: "切换主题" }).click();
  await shot(pc, "dark");
  if (!baseline) await verify({ phone, pc, beat, next, id, query });
  expect(errors).toEqual([]);
};
try {
  await withSession();
} finally {
  await browser.close();
}

async function noOverflow(p) {
  const delta = await p.evaluate(
    () =>
      document.documentElement.scrollWidth -
      document.documentElement.clientWidth,
  );
  expect(delta, "检测页面水平溢出").toBe(0);
}
async function verify({ phone, pc, beat, next, id, query }) {
  const cards = phone.locator("main article");
  const button = (name) => phone.getByRole("button", { name, exact: true });
  const matches = phone.locator(".course-matches a");
  await noOverflow(pc);
  await expect(
    pc.locator("main article").first().getByText("继续学习"),
  ).toBeVisible();
  await pc.goto("/");
  await expect(pc.locator(".welcome")).toContainText(next.title);
  await shot(pc, "home-dark");
  await noOverflow(pc);
  await expect(matches).toHaveAttribute(
    "href",
    new RegExp("course=" + id + "&unit=" + next.id + "$"),
  );
  await matches.click();
  await expect(phone.locator(".study h2").first()).toHaveText(next.title);
  await expect(
    phone.getByText("7 / " + next.info.pages, { exact: true }),
  ).toBeVisible();
  await button("返回课程中心").click();
  await expect(query).toHaveValue(next.title);
  await expect(cards).toHaveCount(1);
  await query.fill("");
  await query.pressSequentially("  nasa  ");
  await expect(query).toHaveValue("  nasa  ");
  await expect(cards).toHaveCount(1);
  await expect(cards.first()).toContainText("太阳能与工程应用");
  await phone.getByLabel("仅看必修").check();
  await expect(cards).toHaveCount(0);
  await button("清空筛选").click();
  await expect(cards).toHaveCount(3);
  await button("学习中").click();
  await expect(cards).toHaveCount(1);
  await expect(cards.first()).toContainText("电磁感应基础");
  await button("收藏").click();
  await expect(button("收藏")).toHaveAttribute("aria-pressed", "true");
  await button("我的收藏").click();
  await button("全部").click();
  await expect(cards).toHaveCount(1);
  await button("清空筛选").click();
  await button("未开始").click();
  await expect(cards).toHaveCount(2);
  await button("清空筛选").click();
  const type = phone.getByLabel("课件类型");
  await type.selectOption("video");
  await expect(cards).toHaveCount(1);
  await expect(matches).toContainText("太阳能入门");
  await type.selectOption("audio");
  await expect(cards).toHaveCount(1);
  await expect(matches).toContainText("声音采集");
  await type.selectOption("office");
  await expect(matches).toHaveCount(2);
  console.log(
    "已通过单元直达、返回保留检索、大小写与空格、必修、收藏、进度、课件类型组合筛选",
  );
  await button("切换主题").click();
  await expect(phone.locator(".toast")).toHaveCount(0);
  for (const width of [320, 360, 390, 768, 1024]) {
    await phone.setViewportSize({ width, height: 850 });
    await noOverflow(phone);
    if (width === 320) await shot(phone, "small-dark");
  }
  const learning = await req(pc, "learning");
  const video = learning.courses.find((c) => c.units[0].kind === "video")
    .units[0];
  await beat(video, 42, "start");
  await pc.reload();
  await expect(pc.locator(".welcome")).toContainText("电磁感应基础");
  await expect(pc.locator(".learner-last")).toContainText("太阳能与工程应用");
  await beat(next, 7, "finish");
  await phone.goto("/");
  await expect(phone.locator(".welcome")).toContainText("漫游车声音记录");
  await expect(phone.locator(".welcome a").first()).toHaveText("开始学习");
  for (const width of [320, 360, 390, 768, 1024]) {
    await phone.setViewportSize({ width, height: 850 });
    await noOverflow(phone);
    if (width === 320) await shot(phone, "small-home");
  }
  await phone.goto("/learn");
  await expect(cards).toHaveCount(3);
  await expect(cards.filter({ hasText: "太阳能与工程应用" })).toContainText(
    "00:42 / ",
  );
  const audio = learning.courses.find((c) => c.units[0].kind === "audio")
    .units[0];
  await beat(audio, 13, "start");
  await phone.reload();
  await expect(cards.filter({ hasText: "漫游车声音记录" })).toContainText(
    "00:13 / ",
  );
  await button("已完成").click();
  await expect(cards).toHaveCount(1);
  await expect(cards.first()).toContainText("复习课程");
  await expect(cards.locator("progress")).toHaveAttribute("value", "100");
  console.log(
    "已通过跨会话续学、第 7 页断点、零秒未播放、音视频时间点、优先级、复习入口、首页和课程中心暗色模式与 320/360/390/768/1024 像素无横向溢出",
  );
}
