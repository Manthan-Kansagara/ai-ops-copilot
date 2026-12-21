import { expect, test } from "@playwright/test";

test("full admin walkthrough across home, tickets, knowledge base, approvals, and analytics", async ({
  page,
}) => {
  const pageErrors: string[] = [];
  page.on("pageerror", (err) => pageErrors.push(err.message));

  await page.goto("/login");
  await page.getByLabel("Email").fill("admin@example.com");
  await page
    .getByLabel("Password", { exact: true })
    .fill(process.env.SEED_DEMO_PASSWORD ?? "");
  await page.getByRole("button", { name: /Sign in/i }).click();

  await expect(page).toHaveURL(/\/home$/);
  await expect(
    page.getByRole("heading", { name: /Welcome back, Alex Admin/i }),
  ).toBeVisible();
  await expect(page.getByText(/SLA & Queue Reminders/i)).toBeVisible();

  await page.getByRole("link", { name: "Tickets", exact: true }).click();
  await expect(page).toHaveURL(/\/tickets$/);
  await expect(
    page.getByRole("heading", { name: "Service Tickets" }),
  ).toBeVisible();

  await page.getByRole("link", { name: "Knowledge Base", exact: true }).click();
  await expect(page).toHaveURL(/\/knowledge$/);
  await expect(
    page.getByRole("heading", { name: "Knowledge Base" }),
  ).toBeVisible();

  await page.getByRole("link", { name: "Approvals", exact: true }).click();
  await expect(page).toHaveURL(/\/approvals$/);
  await expect(
    page.getByRole("heading", { name: "Agent Approvals" }),
  ).toBeVisible();
  await expect(page.getByText(/Human Review Gate/i)).toBeVisible();

  await page.getByRole("link", { name: "Analytics", exact: true }).click();
  await expect(page).toHaveURL(/\/analytics$/);
  await expect(
    page.getByRole("heading", { name: /Operations & Eval Analytics/i }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "SLA Compliance" }),
  ).toBeVisible();
  await expect(page.getByText("5 tools active")).toBeVisible();

  expect(pageErrors).toEqual([]);
});

test("standard user cannot open admin routes and can switch Daylight/Night mode", async ({
  page,
}) => {
  await page.goto("/login");
  await page.getByLabel("Email").fill("priya@example.com");
  await page
    .getByLabel("Password", { exact: true })
    .fill(process.env.SEED_DEMO_PASSWORD ?? "");
  await page.getByRole("button", { name: /Sign in/i }).click();

  await expect(page).toHaveURL(/\/home$/);
  await expect(
    page.getByRole("heading", { name: /Welcome back, Priya Sharma/i }),
  ).toBeVisible();
  await expect(
    page.getByRole("link", { name: "Approvals", exact: true }),
  ).toHaveCount(0);
  await expect(
    page.getByRole("link", { name: "Analytics", exact: true }),
  ).toHaveCount(0);

  await page.getByRole("button", { name: /Switch to dark mode/i }).click();
  await expect(page.locator("html")).toHaveClass(/dark/);

  await page.goto("/analytics");
  await expect(page.getByText("Admin access required")).toBeVisible();
});
