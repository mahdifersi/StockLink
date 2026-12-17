import { expect, test } from "@playwright/test";

// L0: the page polls /api/v1/health/ready; a 503 shows an understandable message, recovery hides it.
// The real outage (docker compose stop postgres) is replayed manually: see docs/TESTING.md.
test("unavailable backend shows a banner, recovery restores the page", async ({ page }) => {
  let down = true;
  await page.route("**/api/v1/health/ready", (route) =>
    down
      ? route.fulfill({ status: 503, contentType: "application/json", body: '{"status":"unavailable","database":"down"}' })
      : route.continue(),
  );
  await page.goto("/");
  const banner = page.getByRole("alert").filter({ hasText: "indisponible" });
  await expect(banner).toBeVisible();
  down = false;
  await expect(banner).toHaveCount(0, { timeout: 20_000 }); // polled every 10 s while in error
  await expect(page.getByRole("link", { name: "Se connecter" }).first()).toBeVisible();
});
