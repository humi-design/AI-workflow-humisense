import { expect, test } from "@playwright/test";

test("a new tenant opens the Humisense Mini assistant on desktop and mobile", async ({ page }) => {
  const suffix = Date.now().toString(36);
  const slug = `e2e-mini-${suffix}`;
  const email = `e2e-mini-${suffix}@example.com`;

  await page.goto("/register");
  await page.getByLabel("Organization name").fill("E2E Mini Plant");
  await page.getByLabel("Organization slug").fill(slug);
  await page.getByLabel("Your name").fill("E2E Mini Operator");
  await page.getByLabel("Work email").fill(email);
  await page.getByLabel("Password").fill("correct-horse-battery-staple");
  await page.getByRole("button", { name: "Create workspace" }).click();
  await expect(page.getByRole("heading", { name: /Good (morning|afternoon|evening)/ })).toBeVisible();

  const launcher = page.getByRole("button", { name: "Open Humisense Mini" });
  await expect(launcher).toBeVisible();
  await launcher.click();

  await expect(page.getByRole("heading", { name: "Humisense Mini" })).toBeVisible();
  await expect(page.getByRole("group", { name: "Filter work by source" })).toBeVisible();
  await expect(page.getByText("You are caught up.")).toBeVisible();
  await expect(page.getByPlaceholder("Ask about work, assets or approvals…")).toBeVisible();

  await page.getByRole("tab", { name: /Notifications/ }).click();
  await expect(page.getByText("No important updates.")).toBeVisible();

  await page.getByRole("button", { name: "Mini settings" }).click();
  await expect(page.getByRole("dialog", { name: "Mini settings" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Record Mini keyboard shortcut" })).toBeVisible();
  await page.getByRole("button", { name: "Cancel" }).click();

  await page.getByRole("button", { name: "Collapse Humisense Mini" }).click();
  await expect(launcher).toBeVisible();

  await page.setViewportSize({ width: 390, height: 844 });
  await launcher.click();
  await expect(page.getByRole("region", { name: "Humisense Mini" })).toBeVisible();
});
