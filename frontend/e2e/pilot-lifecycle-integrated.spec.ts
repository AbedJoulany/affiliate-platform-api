import { expect, test, type Page } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";

type Seed = {
  email: string;
  password: string;
};

const seedPath = process.env.D35B_BROWSER_SEED_FILE;
test.skip(
  !seedPath,
  "The pilot lifecycle scenario requires the isolated pilot integration job.",
);
const seed = seedPath
  ? (JSON.parse(readFileSync(seedPath, "utf8")) as Seed)
  : { email: "", password: "" };

test.describe.configure({ retries: 0 });

async function login(page: Page) {
  await page.goto("/login");
  await page.getByLabel("البريد الإلكتروني").fill(seed.email);
  await page.getByLabel("كلمة المرور").fill(seed.password);
  await page.getByRole("button", { name: "تسجيل الدخول" }).click();
  await expect(page).toHaveURL(/\/dashboard$/);
}

function tomorrow(): string {
  const value = new Date();
  value.setDate(value.getDate() + 1);
  return value.toISOString().slice(0, 10);
}

test("runs the real pilot lifecycle through API, persistence, and UI", async ({ page }) => {
  await login(page);
  await page.goto("/automation/operations");
  const panel = page.getByLabel("Pilot lifecycle");
  await expect(panel).toBeVisible();
  const configureButton = panel.getByRole("button", {
    name: "Configure inactive pilot",
  });
  let configuredPilot: { id: string; lifecycle_state: string };
  if (await configureButton.count()) {
    await panel.locator('input[type="date"]').fill(tomorrow());
    await panel.getByLabel("Cost authorization note").fill(
      "D3.5B.1 isolated test: bounded owner cost acceptance only",
    );
    await panel.locator('input[type="checkbox"]').check();

    const configureResponse = page.waitForResponse(
      (response) =>
        response.url().includes("/api/v1/automation/pilot") &&
        response.request().method() === "POST" &&
        response.ok(),
    );
    await configureButton.click();
    configuredPilot = (await (await configureResponse).json()) as {
      id: string;
      lifecycle_state: string;
    };
    expect(configuredPilot.lifecycle_state).toBe("configured");
  } else {
    const existingPilot = await page.evaluate(async () => {
      const response = await fetch("/api/v1/automation/pilot");
      return response.json();
    });
    configuredPilot = existingPilot as {
      id: string;
      lifecycle_state: string;
    };
    expect(configuredPilot.lifecycle_state).toBe("configured");
  }
  await expect(panel.getByText("Arm pilot")).toBeVisible();

  const validationResponse = page.waitForResponse(
    (response) =>
      response.url().includes("/api/v1/automation/pilot/validate") &&
      response.request().method() === "POST",
  );
  await panel.getByRole("button", { name: "Validate contract" }).click();
  const validation = (await (await validationResponse).json()) as {
    valid: boolean;
    blockers: string[];
    warnings: string[];
  };
  expect(validation.valid, JSON.stringify(validation)).toBe(true);
  await expect(panel.getByText("Contract validation passed.")).toBeVisible();

  page.once("dialog", (dialog) => dialog.accept("D3.5B.1 integrated lifecycle test"));
  const armResponse = page.waitForResponse(
    (response) =>
      response.url().includes("/api/v1/automation/pilot/arm") &&
      response.request().method() === "POST" &&
      response.ok(),
  );
  await panel.getByRole("button", { name: "Arm pilot" }).click();
  const armedPilot = (await (await armResponse).json()) as {
    id: string;
    lifecycle_state: string;
    eligibility_mode: string;
  };
  expect(armedPilot.id).toBe(configuredPilot.id);
  expect(armedPilot.lifecycle_state).toBe("armed");
  expect(armedPilot.eligibility_mode).toBe("owner_cost_acceptance");
  await expect(panel.getByText("armed", { exact: true })).toBeVisible();

  // Move only this disposable pilot clock past expiry. The production API and
  // frontend remain real; no browser API responses are mocked.
  execFileSync("python", ["../tests/pilot_browser_control.py", armedPilot.id], {
    cwd: process.cwd(),
    env: process.env,
    stdio: "pipe",
  });
  await page.reload();
  await expect(panel.getByRole("button", { name: "Close out expired pilot" })).toBeVisible();

  page.once("dialog", (dialog) => dialog.accept("D3.5B.1 controlled expiry closeout"));
  const closeoutResponse = page.waitForResponse(
    (response) =>
      response.url().includes("/api/v1/automation/pilot/closeout") &&
      response.request().method() === "POST" &&
      response.ok(),
  );
  await panel.getByRole("button", { name: "Close out expired pilot" }).click();
  const closedPilot = (await (await closeoutResponse).json()) as {
    lifecycle_state: string;
    closeout_reason: string;
  };
  expect(closedPilot.lifecycle_state).toBe("closed");
  expect(closedPilot.closeout_reason).toBe("expired");
  await expect(panel.getByText("closed", { exact: true })).toBeVisible();
  await expect(panel.getByRole("button", { name: "Arm pilot" })).toHaveCount(0);
  await expect(panel.getByText("expired", { exact: true })).toBeVisible();
});
