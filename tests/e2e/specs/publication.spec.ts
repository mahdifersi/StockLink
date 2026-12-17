import { expect, test } from "@playwright/test";

import { login } from "./helpers";

const COLUMNS = "sku;gtin;name_fr;name_ar;brand;category;pack_size;min_qty;step_qty;price_tnd;physical_stock;low_stock_threshold";

// Publication journey: wholesaler imports a new reference (preview → apply), platform approves the product,
// a retailer finds the offer in the catalogue. Unique SKU and name per run (re-runnable on the demo data).
test("wholesaler import, product approval, offer visible to retailers", async ({ browser }) => {
  test.setTimeout(120_000);
  const run = Date.now().toString(36).toUpperCase();
  const name = `Confiture figue E2E ${run}`;
  const csv = `${COLUMNS}\nE2E-${run};;${name};مربى تين;Les Vergers;epicerie-seche;12;1;1;15,000;40;5\n`;

  const sellerCtx = await browser.newContext();
  const seller = await sellerCtx.newPage();
  await login(seller, "grossiste-a@example.test");
  await seller.goto("/sell/offers/import");
  await seller.locator("#import-file").setInputFiles({ name: `e2e-${run}.csv`, mimeType: "text/csv", buffer: Buffer.from(csv, "utf-8") });
  await expect(seller.getByText("Aperçu des changements")).toBeVisible();
  await expect(seller.getByText(name)).toBeVisible();
  await seller.getByRole("button", { name: "Appliquer 1 changement(s)" }).click();
  await expect(seller.getByText("Import appliqué")).toBeVisible();
  await sellerCtx.close();

  // New reference: pending until the platform approves it, so not yet visible to retailers.
  const buyerCtx = await browser.newContext();
  const buyer = await buyerCtx.newPage();
  await login(buyer, "epicerie-sfax@example.test");
  const hidden = await (await buyer.request.get(`/api/v1/offers?q=${encodeURIComponent(name)}`)).json();
  expect(hidden.count).toBe(0);

  const adminCtx = await browser.newContext();
  const admin = await adminCtx.newPage();
  await login(admin, "admin@example.test");
  await admin.goto("/platform/products");
  const card = admin.locator("li").filter({ hasText: name });
  await expect(card).toBeVisible();
  await card.getByRole("button", { name: "Valider", exact: true }).click();
  await admin.getByRole("dialog").getByRole("button", { name: "Confirmer" }).click();
  await expect(admin.getByRole("dialog")).toHaveCount(0);
  await adminCtx.close();

  await buyer.goto(`/buy/catalog?q=${encodeURIComponent(name)}`);
  await expect(buyer.getByText(name).first()).toBeVisible();
  await expect(buyer.getByText("15,000").first()).toBeVisible();
  await buyerCtx.close();
});
