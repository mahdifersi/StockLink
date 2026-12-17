import { expect, test } from "@playwright/test";

import { login } from "./helpers";

// T18 — the retailer journey is usable on a phone in Arabic (RTL), without horizontal scrolling,
// and shows the same server-computed totals as in French.
test("T18: retailer on mobile in Arabic", async ({ page }) => {
  await login(page, "epicerie-sousse@example.test");
  await expect(page).toHaveURL(/\/buy/);

  const totalsFr = await (await page.request.get("/api/v1/orders")).json();

  // Switch language with the real selector (stored in localStorage, kept across navigation).
  await page.getByRole("button", { name: "Changer de langue" }).first().click();
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  await expect(page.locator("html")).toHaveAttribute("lang", "ar");

  for (const path of ["/buy", "/buy/catalog", "/buy/cart", "/buy/orders", "/buy/account"]) {
    await page.goto(path);
    await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
    await expect(page.locator("main")).toBeVisible();
    await page.waitForLoadState("networkidle");
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow, `horizontal overflow on ${path}`).toBeLessThanOrEqual(1);
  }

  // Same amounts whatever the language: totals come from the API in millimes.
  const totalsAr = await (await page.request.get("/api/v1/orders")).json();
  expect(totalsAr.results.map((o: { total_millimes: number }) => o.total_millimes)).toEqual(
    totalsFr.results.map((o: { total_millimes: number }) => o.total_millimes),
  );

  // Touch targets of the mobile bottom navigation are at least 44 px tall.
  const nav = page.getByRole("navigation").last();
  const links = nav.getByRole("link");
  const n = await links.count();
  expect(n).toBeGreaterThan(2);
  for (let i = 0; i < n; i++) {
    const box = await links.nth(i).boundingBox();
    if (box) expect(box.height).toBeGreaterThanOrEqual(44);
  }
});
