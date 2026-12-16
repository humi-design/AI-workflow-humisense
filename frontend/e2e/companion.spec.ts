import { expect, test } from "@playwright/test";

test("a new tenant can hold a private companion thread and hand off a task", async ({ page }) => {
  const suffix = Date.now().toString(36);
  const slug = `e2e-companion-${suffix}`;
  const email = `e2e-companion-${suffix}@example.com`;

  await page.goto("/register");
  await page.getByLabel("Organization name").fill("E2E Companion Plant");
  await page.getByLabel("Organization slug").fill(slug);
  await page.getByLabel("Your name").fill("E2E Companion Operator");
  await page.getByLabel("Work email").fill(email);
  await page.getByLabel("Password").fill("correct-horse-battery-staple");
  await page.getByRole("button", { name: "Create workspace" }).click();
  await expect(page.getByRole("heading", { name: /Good (morning|afternoon|evening)/ })).toBeVisible();

  await page.goto("/companion");
  await expect(page.getByRole("heading", { name: "Your operational companion" })).toBeVisible();
  await expect(page.getByText("No conversations yet")).toBeVisible();

  await page.getByLabel("Message the AI Companion").fill("Summarize my highest-risk open work.");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page.getByText("Summarize my highest-risk open work.").first()).toBeVisible();
  await expect(page.getByRole("button", { name: "Create a task" })).toBeEnabled({ timeout: 15_000 });

  await page.getByRole("button", { name: "Create a task" }).click();
  await expect(page.getByRole("heading", { name: "Create a task" })).toBeVisible();
  await page.getByLabel("Handoff title").fill("Follow up from companion");
  await page.getByLabel("Handoff instructions").fill("Review the open work with the shift lead.");
  await page.getByRole("button", { name: "Create handoff" }).click();
  await expect(page.getByText(/Created task Follow up from companion/)).toBeVisible();

  await page.getByRole("button", { name: "New conversation" }).click();
  await expect(page.getByText("New private conversation")).toBeVisible();
  await expect(page.getByRole("button", { name: "Create a task" })).toBeDisabled();
});
