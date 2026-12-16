import { expect, test } from "@playwright/test";

test("a new tenant reaches the production intelligence surface", async ({ page }) => {
  const suffix = Date.now().toString(36);
  const slug = `e2e-production-${suffix}`;
  const email = `e2e-production-${suffix}@example.com`;

  await page.goto("/register");
  await page.getByLabel("Organization name").fill("E2E Production Plant");
  await page.getByLabel("Organization slug").fill(slug);
  await page.getByLabel("Your name").fill("E2E Production Operator");
  await page.getByLabel("Work email").fill(email);
  await page.getByLabel("Password").fill("correct-horse-battery-staple");
  await page.getByRole("button", { name: "Create workspace" }).click();
  await expect(page.getByRole("heading", { name: /Good (morning|afternoon|evening)/ })).toBeVisible();

  await page.goto("/production");
  await expect(page.getByRole("heading", { name: "Production intelligence", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Production trend", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Line performance", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Machine monitoring", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Industrial alerts", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Data health", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Production reports", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Targets", exact: true })).toBeVisible();
  await expect(page.getByText("No production lines")).toBeVisible();
  await expect(page.getByText("No industrial alerts")).toBeVisible();
});
