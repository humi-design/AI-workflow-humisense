import { expect, test } from "@playwright/test";

test("a new tenant reaches the governed AI workforce", async ({ page }) => {
  const suffix = Date.now().toString(36);
  const slug = `e2e-workforce-${suffix}`;
  const email = `e2e-workforce-${suffix}@example.com`;

  await page.goto("/register");
  await page.getByLabel("Organization name").fill("E2E Workforce Plant");
  await page.getByLabel("Organization slug").fill(slug);
  await page.getByLabel("Your name").fill("E2E Workforce Operator");
  await page.getByLabel("Work email").fill(email);
  await page.getByLabel("Password").fill("correct-horse-battery-staple");
  await page.getByRole("button", { name: "Create workspace" }).click();
  await expect(page.getByRole("heading", { name: /Good (morning|afternoon|evening)/ })).toBeVisible();

  await page.goto("/workforce");
  await expect(page.getByRole("heading", { name: "AI Workforce" })).toBeVisible();
  await expect(page.getByText("Production Agent")).toBeVisible();
  await expect(page.getByText("General Work Assistant")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Tool boundaries" })).toBeVisible();
  await expect(page.getByText("plc_write")).toBeVisible();

  await page.getByText("Production Agent").click();
  await expect(page.getByText("Operating boundary")).toBeVisible();
  await expect(page.getByText(/read_production_summary/)).toBeVisible();
});
