import { expect, test, type Page } from "@playwright/test";
test("上传、转码、发布、指派、学习、考试与报表", async ({ page, browser }) => {
  test.setTimeout(150000);
  const password = process.env.BOOTSTRAP_PASSWORD!;
  const login = async (p: Page, user: string) => {
    await p.goto("/");
    await p.getByPlaceholder("请输入员工工号").fill(user);
    await p.getByPlaceholder("请输入密码").fill(password);
    await p.getByRole("button", { name: "登录", exact: true }).click();
    await expect(p.locator("main h1")).toBeVisible();
  };
  const post = async (p: Page, path: string, data: any = {}) => {
    const res = await p.request.post("/api/" + path, {
      headers: { "X-MotorLearn": "1" },
      data,
    });
    expect(
      res.ok(),
      path + " " + (res.ok() ? "" : await res.text()),
    ).toBeTruthy();
    return res.json();
  };
  const get = async (p: Page, path: string) =>
    (await p.request.get("/api/" + path)).json();
  const click = async (p: Page, name: string) =>
    p.getByRole("button", { name, exact: true }).first().click();
  page.on("dialog", (d) => d.accept());
  await login(page, "admin");
  await page.goto("/org");
  for (const [type, name] of [
    ["部门", "研发部"],
    ["岗位", "设计岗"],
  ]) {
    await click(page, type);
    await click(page, "新增" + type);
    await page.locator('dialog input[name="name"]').fill(name);
    await click(page, "保存");
    await expect(page.locator("dialog")).toHaveCount(0);
  }
  const org = await get(page, "org"),
    dept = org.departments[0].id,
    position = org.positions[0].id;
  const create = async (login: string, role: string) =>
    post(page, "users", {
      login,
      name: login,
      dept,
      position,
      password,
      roles: [org.roles.find((r: any) => r.name === role).id],
    });
  await create("teacher", "内部讲师");
  const student = await create("student", "普通员工");
  await create("lead", "部门负责人");
  await create("other", "普通员工");
  const teacher = await browser.newPage({ baseURL: process.env.BASE_URL });
  teacher.on("dialog", (d) => d.accept());
  await login(teacher, "teacher");
  await teacher.goto("/resources");
  await teacher
    .locator("input[type=file]")
    .evaluate((el: HTMLInputElement) => (el.multiple = true));
  const exts = ["txt", "pptx", "ppt", "pdf", "docx", "mp4", "mov"];
  await teacher
    .locator("input[type=file]")
    .setInputFiles(exts.map((e) => process.env.SAMPLES + "/motor." + e));
  await expect
    .poll(
      async () =>
        (await get(page, "assets")).files.filter(
          (f: any) => f.state === "ready",
        ).length,
      { timeout: 60000 },
    )
    .toEqual(exts.length);
  const files = (await get(page, "assets")).files.sort(
    (a: any, b: any) => a.id - b.id,
  );
  for (const f of files) await post(page, "versions/" + f.id + "/approve");
  await teacher.goto("/courses");
  await click(teacher, "新建课程");
  await teacher.locator("[name=title]").fill("电机产品基础");
  await teacher.getByPlaceholder("章节名称").fill("铭牌与应用");
  await teacher.getByLabel("选择课件").selectOption(String(files[0].id));
  for (const f of files.slice(1)) {
    await click(teacher, "添加学习单元");
    await teacher.getByLabel("选择课件").last().selectOption(String(f.id));
  }
  await click(teacher, "保存草稿");
  await click(teacher, "提交审核");
  await expect(teacher.getByText("待审核", { exact: true })).toBeVisible();
  await page.goto("/courses");
  await click(page, "审核发布");
  await expect(page.getByText("已发布", { exact: true })).toBeVisible();
  const q = await post(teacher, "questions", {
    bank: "入职",
    kind: "判断",
    prompt: "本次为合成数据验收",
    answer: ["正确"],
  });
  await post(teacher, "papers", {
    title: "结业测验",
    questions: [q.id],
    minutes: 5,
    tries: 2,
    passing: 60,
  });
  await page.goto("/reports");
  await click(page, "下发培训");
  await page.locator("dialog input[name=title]").fill("技术培训");
  await page.locator("dialog input[name=due]").fill("2090-10-12T12:00");
  await page.locator('dialog input[name="courses[]"]').check();
  await page.locator('dialog input[name="papers[]"]').check();
  await page
    .locator('dialog input[name="users[]"][value="' + student.id + '"]')
    .check();
  await click(page, "确认下发");
  await expect(page.locator("dialog")).toHaveCount(0);
  const learner = await browser.newPage({ baseURL: process.env.BASE_URL });
  learner.on("pageerror", (e) => console.log(e.message));
  learner.on("response", (r) => {
    if (r.status() >= 400)
      console.log(r.status(), new URL(r.url()).pathname.split("/").slice(0, 3));
  });
  learner.on("dialog", (d) => d.accept());
  await login(learner, "student");
  await learner.goto("/learn");
  await learner.getByText("开始学习", { exact: true }).first().click();
  await expect(learner.locator("pre")).toContainText("铭牌");
  await click(learner, "完成本单元");
  await expect(
    learner.getByRole("button", { name: "已完成", exact: true }),
  ).toBeVisible();
  await click(learner, "motor.pptx");
  await expect
    .poll(async () =>
      learner.locator("canvas").evaluate((c: HTMLCanvasElement) => c.width),
    )
    .toBeGreaterThan(300);
  await expect
    .poll(
      async () =>
        (await get(learner, "learning")).courses[0].units[1].progress.position,
    )
    .toBe(1);
  await click(learner, "下一页");
  await expect(learner.getByText("2 / 2")).toBeVisible();
  await expect
    .poll(
      async () =>
        (await get(learner, "learning")).courses[0].units[1].progress.position,
      { timeout: 12000 },
    )
    .toBe(2);
  await post(learner, "logout");
  await login(learner, "student");
  await learner.goto("/learn");
  await learner.getByText("继续学习", { exact: true }).first().click();
  await expect(learner.getByText("2 / 2")).toBeVisible();
  for (const ext of exts.slice(1)) {
    await click(learner, "motor." + ext);
    await expect(learner.locator(".study h2").first()).toHaveText(
      "motor." + ext,
    );
    console.log("学习单元", ext);
    if (["mp4", "mov"].includes(ext)) {
      const video = learner.locator("video");
      await expect
        .poll(
          async () => video.evaluate((v: HTMLVideoElement) => v.readyState),
          { timeout: 10000 },
        )
        .toBeGreaterThanOrEqual(2);
      await video.evaluate((v: HTMLVideoElement) => v.play());
      await expect
        .poll(async () => video.evaluate((v: HTMLVideoElement) => v.ended), {
          timeout: 12000,
        })
        .toBeTruthy();
    } else {
      await expect
        .poll(async () =>
          learner.locator("canvas").evaluate((c: HTMLCanvasElement) => c.width),
        )
        .toBeGreaterThan(300);
      await learner.waitForTimeout(350);
    }
    if (ext === "ppt") {
      await expect
        .poll(
          async () =>
            (await get(learner, "learning")).courses[0].units[2].progress
              .position,
        )
        .toBe(1);
      await click(learner, "下一页");
      await expect
        .poll(
          async () =>
            (await get(learner, "learning")).courses[0].units[2].progress
              .position,
        )
        .toBe(2);
    }
    await click(learner, "完成本单元");
    await expect(
      learner.getByRole("button", { name: "已完成", exact: true }),
    ).toBeVisible({ timeout: 3000 });
  }
  await learner.goto("/tasks");
  await click(learner, "开始考试");
  await learner.getByLabel("正确", { exact: true }).check();
  await click(learner, "提交试卷");
  await expect(learner.getByText(/100 分/).first()).toBeVisible();
  await learner.goto("/");
  await expect(learner.locator("main h1")).toBeVisible();
  await learner.screenshot({ path: "../.local/learn.png" });
  const link = (await get(learner, "access/" + files[0].id)).base;
  await post(learner, "logout");
  await login(learner, "other");
  expect((await learner.request.get(link + "content.txt")).status()).toBe(403);
  expect(
    (await learner.request.get("/api/access/" + files[0].id)).status(),
  ).toBe(403);
  await post(learner, "logout");
  await login(learner, "lead");
  await learner.goto("/reports");
  await expect(learner.getByText("已完成", { exact: true })).toBeVisible();
  await page.goto("/reports");
  const downloaded = page.waitForEvent("download");
  await page.getByText("导出 Excel").click();
  expect((await downloaded).suggestedFilename()).toMatch(/xlsx$/);
  await page.goto("/admin");
  await page.waitForTimeout(500);
  await page.screenshot({ path: "../.local/admin.png" });
  await teacher.close();
  await learner.close();
});
