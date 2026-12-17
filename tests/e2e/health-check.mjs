// Controlled outage procedure (docs/TESTING.md): waits up to 20 s for the expected banner state, prints it, saves a screenshot.
import { chromium } from "@playwright/test";
const [, , label] = process.argv;
const browser = await chromium.launch();
const page = await browser.newPage();
await page.goto(`${process.env.E2E_BASE_URL}/`);
const expectDown = label === "down";
const t0 = Date.now();
let alerts = [];
while (Date.now() - t0 < 20000) {
  alerts = await page.getByRole("alert").allInnerTexts().catch(() => []);
  if (expectDown === alerts.some((a) => a.includes("indisponible"))) break;
  await page.waitForTimeout(500);
}
console.log(label, "after_ms:", Date.now() - t0);
console.log(label, "alerts:", JSON.stringify(alerts));
await page.screenshot({ path: `test-results/health-${label}.png` });
await browser.close();
