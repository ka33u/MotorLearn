// This suite is only for the disposable service created by scripts/load_study.py.
import { chromium, expect } from "@playwright/test";

const { BASE_URL: baseURL, LOAD_SESSION: session } = process.env;
if (!/^http:\/\/127\.0\.0\.1:\d+$/.test(baseURL ?? "") || !session)
  throw Error("请通过 scripts.load_study --weak 启动");
const browser = await chromium.launch({
  channel: process.env.CI ? undefined : "chrome",
});
try {
  const context = await browser.newContext({
    baseURL,
    viewport: { width: 390, height: 844 },
    locale: "zh-CN",
  });
  await context.addCookies([
    {
      url: baseURL,
      name: "ml",
      value: session,
      httpOnly: true,
      sameSite: "Strict",
    },
  ]);
  const p = await context.newPage();
  const stats = async () =>
    (await (await p.request.get("/api/learning")).json()).courses[0];
  const course = await stats();
  const movie = course.units.find((u) => u.kind === "video");
  expect(movie.info.adaptive).toBeTruthy();
  const manifests = [],
    parts = [],
    first = [],
    errors = [];
  const cdp = await context.newCDPSession(p);
  await cdp.send("Network.enable");
  const speed = (kbps, latency) =>
    cdp.send("Network.emulateNetworkConditions", {
      offline: false,
      latency,
      downloadThroughput: (kbps * 1000) / 8,
      uploadThroughput: 512000 / 8,
    });
  p.on("pageerror", (e) => errors.push(e.message));
  p.on("response", (r) => {
    const name = new URL(r.url()).pathname.split("/").pop();
    if (/\.(?:m3u8|ts|js)$/.test(name))
      console.log(
        "网络",
        name,
        r.status(),
        r.headers()["content-encoding"] ?? "",
        started ? Date.now() - started : 0,
      );
    if (name.endsWith(".m3u8")) manifests.push(name);
    if (name.endsWith(".ts")) parts.push([name, r.status()]);
  });
  p.on("requestfailed", (r) =>
    console.log("请求失败", r.resourceType(), r.failure()?.errorText),
  );
  await p.addInitScript(() => {
    window.addEventListener(
      "error",
      (e) => {
        if (e.target instanceof HTMLVideoElement)
          console.warn(
            "播放错误",
            e.target.error?.code,
            e.target.error?.message,
          );
      },
      true,
    );
  });
  p.on("console", (msg) => {
    if (msg.text().startsWith("播放错误"))
      console.log(msg.text().slice(0, 130));
  });
  // Throttle the player including HLS.js after the application loads.
  let started;
  await p.route(
    "**/api/access/*",
    async (route) => {
      await speed(650, 150);
      started = Date.now();
      await route.continue();
    },
    { times: 1 },
  );
  await p.route(
    "**/*.ts",
    async (route) => {
      first.push(new URL(route.request().url()).pathname.split("/").pop());
      await route.fulfill({ status: 503, body: "temporary unavailability" });
    },
    { times: 1 },
  );
  await p.goto("/learn?course=" + course.id + "&unit=" + movie.id);
  const video = p.locator("video");
  const auto = p.getByRole("button", { name: "自动清晰度" });
  await expect(auto).toHaveAttribute("aria-pressed", "true", {
    timeout: 20000,
  });
  await expect(p.getByText(/网络不稳定，正在重试/)).toBeVisible({
    timeout: 22000,
  });
  await expect
    .poll(() => video.evaluate((v) => v.readyState), { timeout: 14000 })
    .toBeGreaterThan(1);
  await video.evaluate(async (v) => {
    v.muted = true;
    await v.play();
    window.waits = [];
    v.addEventListener("waiting", () => window.waits.push(v.currentTime));
  });
  const current = () => video.evaluate((v) => v.currentTime);
  await expect.poll(current, { timeout: 10000 }).toBeGreaterThan(0);
  const startup = Date.now() - started;
  console.log("签名请求至起播（毫秒）", startup);
  await expect.poll(current, { timeout: 15000 }).toBeGreaterThan(5.2);
  expect(manifests).toContain("master.m3u8");
  expect(manifests).toContain("180.m3u8");
  expect(first).toEqual(["180-00000.ts"]);
  expect(parts).toContainEqual([first[0], 503]);
  expect(
    parts.some(
      ([name, code]) => name === first[0] && [200, 206].includes(code),
    ),
  ).toBeTruthy();
  expect(
    await p.evaluate(() => document.documentElement.scrollWidth - innerWidth),
  ).toBeLessThanOrEqual(0);
  await expect(p.getByText(/网络不稳定，正在重试/)).toHaveCount(0);
  await speed(6000, 30);
  await expect.poll(current, { timeout: 14000 }).toBeGreaterThan(11);
  await video.evaluate((v) => v.pause());
  const pausedAt = await current();
  const waits = await p.evaluate(() => window.waits);
  // The last timed heartbeat can exceed 10 s before the pause reaches the API.
  // Ensure we compare the restored position to the committed pause, not that tick.
  await expect
    .poll(async () => (await stats()).units[1].progress.position)
    .toBeCloseTo(pausedAt, 0);
  const position = (await stats()).units[1].progress.position;
  expect(position).toBeGreaterThan(10);
  await p.getByLabel("倍速").selectOption("1.5");
  await expect.poll(() => video.evaluate((v) => v.playbackRate)).toBe(1.5);
  await p.reload();
  await expect.poll(current, { timeout: 10000 }).toBeCloseTo(position, 0);
  await expect.poll(() => video.evaluate((v) => v.playbackRate)).toBe(1.5);
  await expect(p.getByLabel("倍速")).toHaveValue("1.5");
  if (await p.evaluate(() => !!document.pictureInPictureEnabled)) {
    await p.getByRole("button", { name: "画中画", exact: true }).click();
    await p
      .getByRole("button", { name: "退出画中画" })
      .click({ timeout: 3500 });
    await expect(
      p.getByRole("button", { name: "画中画", exact: true }),
    ).toBeVisible();
    console.log("画中画进入及退出通过");
  }
  expect(errors).toEqual([]);
  console.log(
    JSON.stringify({ startup_ms: startup, position, waits, manifests, parts }),
  );
} finally {
  await browser.close();
}
