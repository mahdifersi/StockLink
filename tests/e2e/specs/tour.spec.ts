import { expect, test, type Page } from "@playwright/test";

import { apiFor, password } from "./helpers";

const USER = "epicerie-ariana@example.test";

async function loginRaw(page: Page) {
  await page.goto("/login");
  await page.getByLabel("Adresse e-mail").fill(USER);
  await page.getByLabel("Mot de passe", { exact: true }).fill(password(USER));
  await page.getByRole("button", { name: "Se connecter" }).click();
  await expect(page).toHaveURL(/\/buy/);
}

// First login: a detailed guided tour of the retailer services opens, shows each page it explains,
// is remembered once finished, and can be replayed (French and Arabic).
test("first-visit guided tour for a retailer", async ({ page }) => {
  await loginRaw(page);
  // Make this account a "first visit" again, whatever earlier runs did.
  const api = await apiFor(page);
  await api.post("/api/v1/me/tutorial", { key: "RETAILER", outcome: "skipped", seen: false });
  await page.reload();

  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await expect(dialog.getByRole("heading", { name: "Bienvenue sur StockLink" })).toBeVisible();
  await expect(dialog.getByText("Étape 1 sur 11")).toBeVisible();

  // Each step opens the page it explains.
  const expected: [string, RegExp][] = [
    ["Votre tableau de bord", /\/buy$/],
    ["Rechercher dans le catalogue", /\/buy\/catalog$/],
    ["Lots, minimums et paliers", /\/buy\/catalog$/],
    ["Comparer pour un besoin réel", /\/buy\/catalog$/],
    ["Un panier pour plusieurs grossistes", /\/buy\/cart$/],
    ["Valider en toute sécurité", /\/buy\/cart$/],
    ["Suivre vos commandes", /\/buy\/orders$/],
    ["Un problème à la livraison ?", /\/buy\/orders$/],
    ["Votre compte et votre équipe", /\/buy\/account$/],
    ["C'est parti !", /\/buy\/account$/],
  ];
  await dialog.getByRole("button", { name: "Commencer la visite" }).click();
  for (const [title, url] of expected) {
    await expect(dialog.getByRole("heading", { name: title })).toBeVisible();
    await expect(page).toHaveURL(url);
    if (title !== "C'est parti !") await dialog.getByRole("button", { name: "Suivant" }).click();
  }
  await dialog.getByRole("button", { name: "Précédent" }).click();
  await expect(dialog.getByRole("heading", { name: "Votre compte et votre équipe" })).toBeVisible();
  await dialog.getByRole("button", { name: "Suivant" }).click();
  await dialog.getByRole("button", { name: "Terminer" }).click();
  await expect(dialog).toHaveCount(0);

  // Remembered on the server: not shown again at the next visit.
  const me = await (await page.request.get("/api/v1/me")).json();
  expect(me.user.tutorials_seen).toContain("RETAILER");
  await page.reload();
  await expect(page.getByRole("main")).toBeVisible();
  await expect(page.getByRole("dialog")).toHaveCount(0);

  // Replayable from the header, also in Arabic.
  await page.getByRole("button", { name: "Changer de langue" }).first().click();
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  await page.getByRole("button", { name: "إعادة الجولة التعريفية" }).click();
  await expect(dialog.getByRole("heading", { name: "مرحبًا بك في StockLink" })).toBeVisible();
  await expect(dialog.getByText("الخطوة 1 من 11")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
});
