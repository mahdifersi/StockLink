import { expect, test } from "@playwright/test";

import { apiFor, ensureStock, login } from "./helpers";

// Wholesaler creates a promo code in the UI; a retailer applies it in the cart; the order is discounted.
test("wholesaler promo code applied by a retailer at checkout", async ({ browser }) => {
  const code = `E2E${Date.now().toString(36).toUpperCase()}`;
  await ensureStock(browser, "grossiste-a@example.test", "HUILE-12", 10);

  const sellerCtx = await browser.newContext();
  const seller = await sellerCtx.newPage();
  await login(seller, "grossiste-a@example.test");
  await seller.goto("/sell/promos");
  await seller.getByRole("button", { name: "Nouveau code" }).click();
  const dialog = seller.getByRole("dialog");
  await dialog.getByLabel("Code", { exact: true }).fill(code);
  await dialog.getByLabel("Remise (%)").fill("10");
  await dialog.getByLabel("Description visible du détaillant").fill("Offre e2e");
  await dialog.getByRole("button", { name: "Enregistrer" }).click();
  await expect(dialog).toHaveCount(0);
  await expect(seller.getByText(code)).toBeVisible();
  await sellerCtx.close();

  const buyerCtx = await browser.newContext();
  const buyer = await buyerCtx.newPage();
  await login(buyer, "epicerie-tunis@example.test");
  const api = await apiFor(buyer);
  const before = new Set((await api.get("/api/v1/orders?page_size=100")).results.map((o: { id: string }) => o.id));
  const cart = await api.get("/api/v1/cart");
  for (const g of cart.groups ?? []) for (const l of g.lines) await api.del(`/api/v1/cart/lines/${l.offer_id}`);
  const offer = (await api.get("/api/v1/offers?q=HUILE-12")).results.find((o: { sku: string }) => o.sku === "HUILE-12");
  expect((await api.put(`/api/v1/cart/lines/${offer.id}`, { qty: 10 })).ok()).toBeTruthy();

  await buyer.goto("/buy/cart");
  // Unknown code first: explicit error, then the real one.
  await buyer.getByLabel("Code promo", { exact: true }).fill("INCONNU");
  await buyer.getByRole("button", { name: "Appliquer" }).click();
  await expect(buyer.getByText("Code promo inconnu ou désactivé pour ce grossiste.")).toBeVisible();
  await buyer.getByRole("button", { name: /Retirer le code promo/ }).click();
  await buyer.getByLabel("Code promo", { exact: true }).fill(code.toLowerCase());
  await buyer.getByRole("button", { name: "Appliquer" }).click();
  await expect(buyer.getByText(`Remise (${code})`)).toBeVisible();
  await expect(buyer.getByText("22,500").first()).toBeVisible(); // 10 % of 225,000

  await buyer.getByRole("button", { name: "Vérifier et valider" }).click();
  await expect(buyer).toHaveURL(/\/buy\/checkout$/);
  await expect(buyer.getByText(`Remise (${code})`)).toBeVisible();
  await buyer.getByRole("button", { name: /Valider 1 commande/ }).click();
  await expect(buyer).toHaveURL(/\/buy\/checkout\/success/);

  const created = (await api.get("/api/v1/orders?page_size=100")).results.filter((o: { id: string }) => !before.has(o.id));
  expect(created).toHaveLength(1);
  expect(created[0].discount_millimes).toBe(22500);
  expect(created[0].promo_code).toBe(code);
  // Tunis delivery from wholesaler A: total = goods − discount + fee, computed by the server.
  expect(created[0].total_millimes).toBe(created[0].subtotal_millimes - 22500 + created[0].fee_millimes);
  await buyerCtx.close();
});
