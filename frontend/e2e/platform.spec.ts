import { expect, test } from "@playwright/test";
for (const width of [1440, 390]) {
  test("登录与管理导航 " + width, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/");
    await expect(page.getByRole("heading", { name: "欢迎登录" })).toBeVisible();
    await page.screenshot({ path: "../.local/login-" + width + ".png" });
    await page.getByPlaceholder("请输入员工工号").fill("admin");
    await page
      .getByPlaceholder("请输入密码")
      .fill(process.env.BOOTSTRAP_PASSWORD!);
    await page.getByRole("button", { name: "登录", exact: true }).click();
    await expect(page.locator("main h1")).toBeVisible();
    if (width < 850) await page.getByLabel("展开菜单").click();
    await page.getByText("切换到管理端").click();
    if (width < 850) await page.getByLabel("展开菜单").click();
    await page.getByRole("link", { name: "组织与人员", exact: true }).click();
    await expect(page.getByText("新增员工")).toBeVisible();
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(width);
    await page.screenshot({ path: "../.local/org-" + width + ".png" });
  });
}
