import { expect, test, type Page } from "@playwright/test";

import { login, pendingTour } from "./helpers";

const MAILPIT = process.env.E2E_MAILPIT_URL ?? "http://localhost:8025";

/** Waits for the verification email (sent by the scheduler through the outbox) and returns its link path. */
async function verificationPath(page: Page, email: string): Promise<string> {
  const deadline = Date.now() + 90_000;
  while (Date.now() < deadline) {
    const search = await (await page.request.get(`${MAILPIT}/api/v1/search?query=${encodeURIComponent(`to:"${email}"`)}`)).json();
    const id = search.messages?.[0]?.ID;
    if (id) {
      const msg = await (await page.request.get(`${MAILPIT}/api/v1/message/${id}`)).json();
      const m = /https?:\/\/[^\s"<>]+(\/verify-email\?token=[\w\-.:%]+)/.exec(`${msg.Text ?? ""} ${msg.HTML ?? ""}`);
      if (m?.[1]) return m[1];
    }
    await page.waitForTimeout(2000);
  }
  throw new Error(`no verification email for ${email}`);
}

// T01 through the UI: registration, email verification, file, platform approval, access to prices.
test("retailer registration, email verification, review and approval", async ({ browser }) => {
  test.setTimeout(180_000); // the verification email goes through the outbox and the scheduler (≤ 30 s)
  const email = `e2e-${Date.now()}@example.test`;
  const ctx = await browser.newContext();
  const page = await ctx.newPage();

  await page.goto("/register?profile=RETAILER");
  await page.getByLabel("Prénom").fill("Amel");
  await page.getByLabel("Nom", { exact: true }).fill("Test");
  await page.getByLabel("Adresse e-mail").fill(email);
  await page.getByLabel("Mot de passe").fill("Un-mot-de-passe-solide-2026");
  await page.getByRole("button", { name: "Créer mon compte" }).click();
  await expect(page).toHaveURL(/\/onboarding/);
  await expect(page.getByText("Vérifiez votre adresse e-mail")).toBeVisible();

  // No price before approval: the catalogue API refuses an unapproved organization.
  const before = await page.request.get("/api/v1/offers");
  expect(before.status()).toBeGreaterThanOrEqual(400);

  await page.goto(await verificationPath(page, email));
  await page.goto("/onboarding");
  await expect(page.getByText("Vérifiez votre adresse e-mail")).toHaveCount(0);

  const name = `Épicerie E2E ${Date.now() % 100000}`;
  await page.getByLabel("Raison sociale").fill(`${name} SARL`);
  await page.getByLabel("Nom commercial").fill(name);
  await page.getByLabel("Téléphone").fill("+216 98 123 456");
  await page.getByLabel("Matricule fiscal").fill(`E2E${Date.now() % 10000000}`);
  await page.getByLabel("Gouvernorat").selectOption("SFAX");
  await page.getByLabel("Ville").fill("Sfax");
  await page.getByLabel("Adresse").fill("Route de Tunis km 3");
  await page.getByRole("button", { name: "Enregistrer" }).click();
  await expect(page.getByText("Enregistré").first()).toBeVisible();

  // Retailer file: no supporting document required by default ("si demandé"), the file is complete.
  await expect(page.getByText("Dossier complet")).toBeVisible();
  await page.getByRole("button", { name: "Soumettre pour validation" }).click();
  await expect(page.getByText("Dossier en cours de vérification")).toBeVisible();

  // Platform administrator approves the file.
  const adminCtx = await browser.newContext();
  const admin = await adminCtx.newPage();
  await login(admin, "admin@example.test");
  await admin.goto("/platform/reviews");
  await admin.getByRole("link", { name: new RegExp(name) }).first().click();
  await admin.getByRole("button", { name: "Valider", exact: true }).click();
  await admin.getByRole("dialog").getByRole("button", { name: "Confirmer" }).click();
  await expect(admin.getByRole("dialog")).toHaveCount(0);

  // The retailer now reaches the buyer space and sees prices.
  await page.goto("/buy/catalog");
  await expect(page).toHaveURL(/\/buy\/catalog/);
  const after = await page.request.get("/api/v1/offers?q=tournesol");
  expect(after.status()).toBe(200);
  expect((await after.json()).count).toBeGreaterThan(0);

  await ctx.close();
  await adminCtx.close();
});

test("keyboard-only login reaches the dashboard", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Adresse e-mail").focus();
  await page.keyboard.type("epicerie-tunis@example.test");
  await page.keyboard.press("Tab");
  const { password } = await import("./helpers");
  await page.keyboard.type(password("epicerie-tunis@example.test"));
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/buy/);
  if (await pendingTour(page)) {
    // The first-visit guided tour is a modal dialog: Escape closes it.
    await expect(page.getByRole("button", { name: "Passer le tutoriel" })).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toHaveCount(0);
  }
  // Skip link is the first focusable element of the application shell.
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Aller au contenu" })).toBeFocused();
});
