import { expect, test } from "@playwright/test";

test("unauthenticated visitors are sent to sign in", async ({ page }) => {
  await page.goto("/settings");
  await expect(page.getByRole("heading", { name: "Welcome back." })).toBeVisible();
});

test("a new organization reaches the security settings surface", async ({ page }) => {
  const suffix = Date.now().toString(36);
  const slug = `e2e-${suffix}`;
  const email = `e2e-${suffix}@example.com`;

  await page.goto("/register");
  await page.getByLabel("Organization name").fill("E2E Plant");
  await page.getByLabel("Organization slug").fill(slug);
  await page.getByLabel("Your name").fill("E2E Operator");
  await page.getByLabel("Work email").fill(email);
  await page.getByLabel("Password").fill("correct-horse-battery-staple");
  await page.getByRole("button", { name: "Create workspace" }).click();

  await expect(page.getByRole("heading", { name: /Good (morning|afternoon|evening)/ })).toBeVisible();

  await page.goto("/settings");
  await expect(page.getByRole("heading", { name: "Workspace settings" })).toBeVisible();
  await page.getByRole("button", { name: "Security" }).click();
  await expect(page.getByRole("heading", { name: "Active sessions" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Passkeys" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Email & branding" })).toBeVisible();

  await page.getByRole("button", { name: "Email & branding" }).click();
  await expect(page.getByRole("heading", { name: "Email delivery" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Tenant SMTP and branding" })).toBeVisible();

  await page.getByRole("button", { name: "Platform" }).click();
  await expect(page.getByText(/restricted to platform administrators/i)).toBeVisible();
});

test("a new tenant reaches the ML intelligence surface", async ({ page }) => {
  const suffix = Date.now().toString(36);
  const slug = `e2e-ml-${suffix}`;
  const email = `e2e-ml-${suffix}@example.com`;

  await page.goto("/register");
  await page.getByLabel("Organization name").fill("E2E ML Plant");
  await page.getByLabel("Organization slug").fill(slug);
  await page.getByLabel("Your name").fill("E2E ML Operator");
  await page.getByLabel("Work email").fill(email);
  await page.getByLabel("Password").fill("correct-horse-battery-staple");
  await page.getByRole("button", { name: "Create workspace" }).click();
  await expect(page.getByRole("heading", { name: /Good (morning|afternoon|evening)/ })).toBeVisible();

  await page.goto("/ml");
  await expect(page.getByRole("heading", { name: "Industrial ML intelligence" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Analysis scope" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Model registry" })).toBeVisible();
  await expect(page.getByText("No machines available")).toBeVisible();
});
