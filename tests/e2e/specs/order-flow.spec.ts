import { expect, test, type Page } from "@playwright/test";

import { apiFor, ensureStock, login } from "./helpers";

const BUYER = "epicerie-sfax@example.test";

type Order = { id: string; reference: string; status: string; total_millimes: number; seller: { name: string } };

/** Collects console errors and uncaught exceptions of a page. */
function watchConsole(page: Page): string[] {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  page.on("console", (m) => {
    if (m.type() === "error") errors.push(`console: ${m.text()}`);
  });
  return errors;
}

/** Clicks an order action, confirming the dialog when the action asks for it. */
async function act(page: Page, label: string) {
  await page.getByRole("button", { name: label, exact: true }).click();
  const dialog = page.getByRole("dialog");
  if (await dialog.waitFor({ timeout: 1500 }).then(() => true, () => false)) {
    await dialog.getByRole("button", { name: "Confirmer" }).click();
    await expect(dialog).toHaveCount(0);
  }
}

// T05 + spec §15 Playwright journeys: multi-seller purchase, then preparation through reception, two sessions.
test("multi-seller checkout, wholesaler processing, retailer reception", async ({ browser }) => {
  await ensureStock(browser, "grossiste-a@example.test", "HUILE-12", 10);
  await ensureStock(browser, "grossiste-b@example.test", "EAU-6", 3);
  const buyerCtx = await browser.newContext();
  const buyer = await buyerCtx.newPage();
  const buyerErrors = watchConsole(buyer);
  await login(buyer, BUYER);
  await expect(buyer).toHaveURL(/\/buy/);

  // Catalogue search through the UI.
  await buyer.goto("/buy/catalog");
  await buyer.getByPlaceholder("Nom, marque ou code-barres").fill("tournesol");
  await buyer.keyboard.press("Enter");
  await expect(buyer.getByText("Huile de tournesol 1 L").first()).toBeVisible();

  // Known cart: 10 cartons HUILE-12 (A, delivery to Sfax) + 3 packs EAU-6 (B, pickup) — contract of §06.
  const api = await apiFor(buyer);
  const before = new Set((await api.get("/api/v1/orders?page_size=100")).results.map((o: Order) => o.id));
  const cart = await api.get("/api/v1/cart");
  for (const g of cart.groups ?? []) for (const l of g.lines) await api.del(`/api/v1/cart/lines/${l.offer_id}`);
  for (const [sku, qty] of [["HUILE-12", 10], ["EAU-6", 3]] as const) {
    const found = await api.get(`/api/v1/offers?q=${sku}`);
    const offer = found.results.find((o: { sku: string }) => o.sku === sku);
    expect(offer, `${sku} visible`).toBeTruthy();
    expect((await api.put(`/api/v1/cart/lines/${offer.id}`, { qty })).ok()).toBeTruthy();
  }

  await buyer.goto("/buy/cart");
  await expect(buyer.getByRole("heading", { name: "Panier" })).toBeVisible();
  // Wholesaler B: pickup at the shop (the only enabled pickup option).
  await buyer.getByRole("radio", { name: /Retrait en magasin/ }).and(buyer.locator(":enabled")).check();
  await buyer.getByRole("button", { name: "Vérifier et valider" }).click();
  await expect(buyer).toHaveURL(/\/buy\/checkout$/);
  await expect(buyer.getByText("278,000").first()).toBeVisible(); // 233,000 (A) + 45,000 (B), computed by the server
  await buyer.getByRole("button", { name: /Valider 2 commande/ }).click();
  await expect(buyer).toHaveURL(/\/buy\/checkout\/success/);
  await expect(buyer.getByText("2 commande(s) envoyée(s)")).toBeVisible();

  const created: Order[] = (await api.get("/api/v1/orders?page_size=100")).results.filter((o: Order) => !before.has(o.id));
  expect(created.map((o) => o.total_millimes).sort((a, b) => a - b)).toEqual([45000, 233000]);
  const orderA = created.find((o) => o.total_millimes === 233000)!;
  const orderB = created.find((o) => o.total_millimes === 45000)!;

  // Wholesaler A, separate session: accept, prepare, ship, deliver.
  const sellerCtx = await browser.newContext();
  const seller = await sellerCtx.newPage();
  const sellerErrors = watchConsole(seller);
  await login(seller, "grossiste-a@example.test");
  // Separation: A cannot read B's order.
  expect((await seller.request.get(`/api/v1/orders/${orderB.id}`)).status()).toBe(404);
  await seller.goto(`/sell/orders/${orderA.id}`);
  await expect(seller.getByText(orderA.reference).first()).toBeVisible();
  await act(seller, "Accepter");
  await expect(seller.getByText("Acceptée").first()).toBeVisible();
  await act(seller, "Commencer la préparation");
  await expect(seller.getByText("En préparation").first()).toBeVisible();
  await act(seller, "Marquer expédiée");
  await expect(seller.getByText("Expédiée").first()).toBeVisible();
  await act(seller, "Marquer livrée");
  await expect(seller.getByText("Livrée").first()).toBeVisible();

  // Retailer confirms the reception.
  await buyer.goto(`/buy/orders/${orderA.id}`);
  await expect(buyer.getByText("Livrée").first()).toBeVisible();
  await act(buyer, "Confirmer la réception");
  await expect(buyer.getByText("Réception confirmée").first()).toBeVisible();
  const done = await api.get(`/api/v1/orders/${orderA.id}`);
  expect(done.status).toBe("COMPLETED");

  expect(buyerErrors, buyerErrors.join("\n")).toEqual([]);
  expect(sellerErrors, sellerErrors.join("\n")).toEqual([]);
  await buyerCtx.close();
  await sellerCtx.close();
});

test("a retailer cannot open another organization's order (404, not 403)", async ({ browser }) => {
  const other = await browser.newContext();
  const p1 = await other.newPage();
  await login(p1, BUYER);
  const foreign: Order = (await (await apiFor(p1)).get("/api/v1/orders")).results[0];
  await other.close();

  const ctx = await browser.newContext();
  const page = await ctx.newPage();
  await login(page, "epicerie-tunis@example.test");
  const r = await page.request.get(`/api/v1/orders/${foreign.id}`);
  expect(r.status()).toBe(404);
  expect(await r.text()).not.toContain(foreign.reference);
  await ctx.close();
});
