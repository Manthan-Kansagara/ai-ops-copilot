import { expect, test } from "@playwright/test";

test("full admin walkthrough across tickets, knowledge base, approvals, and analytics", async ({
  page,
}) => {
  const pageErrors: string[] = [];
  page.on("pageerror", (err) => pageErrors.push(err.message));

  await page.goto("/login");
  await page.getByLabel("Email").fill("admin@example.com");
  await page.getByLabel("Password").fill("AdminDemoPassword123!");
  await page.getByRole("button", { name: /Sign in/i }).click();

  await expect(page).toHaveURL(/\/tickets$/);
  await expect(
    page.getByRole("heading", { name: "Service Tickets" }),
  ).toBeVisible();

  await page.getByRole("link", { name: "Knowledge Base" }).click();
  await expect(page).toHaveURL(/\/knowledge$/);
  await expect(
    page.getByRole("heading", { name: "Knowledge Base" }),
  ).toBeVisible();

  await page.getByRole("link", { name: "Approvals" }).click();
  await expect(page).toHaveURL(/\/approvals$/);
  await expect(
    page.getByRole("heading", { name: "Agent Approvals" }),
  ).toBeVisible();
  await expect(page.getByText(/LangGraph HITL/i)).toBeVisible();

  await page.getByRole("link", { name: "Analytics" }).click();
  await expect(page).toHaveURL(/\/analytics$/);
  await expect(
    page.getByRole("heading", { name: /Operations & Eval Analytics/i }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "SLA Compliance" }),
  ).toBeVisible();
  await expect(page.getByText("5 tools mounted")).toBeVisible();

  expect(pageErrors).toEqual([]);
});
