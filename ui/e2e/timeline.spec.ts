import { expect, test } from "playwright/test";
import { readFileSync, writeFileSync } from "node:fs";

const project = process.env.TRACELENS_E2E_PROJECT ?? "record-demo";
const seedTrigger = process.env.TRACELENS_E2E_SEED_TRIGGER;
const seedResult = process.env.TRACELENS_E2E_SEED_RESULT;

let traceId: string | null = null;

function requireHarness(): asserts seedTrigger is string {
  expect(seedTrigger, "TRACELENS_E2E_SEED_TRIGGER is set by scripts/ui_e2e.py").toBeTruthy();
  expect(seedResult, "TRACELENS_E2E_SEED_RESULT is set by scripts/ui_e2e.py").toBeTruthy();
}

async function waitForSeedResult(): Promise<string> {
  requireHarness();
  const deadline = Date.now() + 45_000;
  let lastError = "";
  while (Date.now() < deadline) {
    try {
      const parsed = JSON.parse(readFileSync(seedResult!, "utf8")) as { trace_id?: string; error?: string };
      if (parsed.error) throw new Error(parsed.error);
      if (parsed.trace_id) return parsed.trace_id;
    } catch (error) {
      lastError = error instanceof Error ? error.message : String(error);
    }
    await new Promise((resolve) => setTimeout(resolve, 100));
  }
  throw new Error(`seed result was not written in time: ${lastError}`);
}

test.describe.configure({ mode: "serial" });

test("empty onboarding flips to the first live trace", async ({ page }) => {
  requireHarness();
  await page.goto(`/p/${project}/traces`);

  await expect(page.getByRole("heading", { name: "Waiting for the first trace" })).toBeVisible();
  await expect(page.getByText("live channel connected")).toBeVisible();

  writeFileSync(seedTrigger!, "go");
  traceId = await waitForSeedResult();

  await expect(page).toHaveURL(new RegExp(`/p/${project}/traces/${traceId}`));
  await expect(page.getByRole("heading", { name: "record-demo" })).toBeVisible();
  await expect(page.getByText("SUCCESS").first()).toBeVisible();
  await expect(page.getByText("100").first()).toBeVisible();
});

test("demo trace list and timeline are inspectable", async ({ page }) => {
  traceId ??= await waitForSeedResult();
  await page.goto(`/p/${project}/traces/${traceId}`);
  const inspector = page.getByRole("complementary", { name: "Inspector" });

  await expect(page.getByLabel("Traces")).toContainText("record-demo");
  await expect(page.getByLabel("Trace aggregates")).toContainText("shown");
  await expect(page.locator("canvas")).toBeVisible();
  await expect(page.getByRole("button", { name: /model-ish-call/ })).toBeVisible();
  await expect(page.getByRole("button", { name: /risky-lookup/ })).toBeVisible();

  await page.getByLabel("TQL search").fill('workflow contains "record-demo"');
  await expect(page.getByRole("button", { name: /record-demo/ }).first()).toBeVisible();

  await page.getByRole("button", { name: /model-ish-call/ }).click();
  await expect(inspector).toContainText("model-ish-call");

  await page.getByRole("button", { name: "Input" }).click();
  await expect(inspector).toContainText("Hello demo, your theme is dark");

  await page.getByRole("button", { name: "Provenance" }).click();
  await expect(inspector).toContainText("template:");

  await page.getByRole("button", { name: "Light" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await page.getByRole("button", { name: "Dark" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
});
