import { expect, test, type Page } from "@playwright/test";
import { login, stubSession, WORKSPACE_ID } from "./lib/session";

const budget = {
  workspace_usage_date: "2026-12-03",
  reserved: { requests: 1, tokens: 100 },
  submitted: { requests: 0, tokens: 0 },
  settled: { requests: 0, tokens: 0 },
  uncertain: { requests: 1, tokens: 100 },
  released: { requests: 0, tokens: 0 },
  accounted: { requests: 1, tokens: 100 },
  remaining_workspace_requests: null,
  remaining_workspace_tokens: null,
  remaining_global_requests: null,
  remaining_global_tokens: null,
};

const uncertainReservation = {
  id: "reservation-a",
  workspace_id: WORKSPACE_ID,
  run_id: "run-a",
  run_item_id: "item-a",
  product_id: null,
  provider: "openai",
  requested_model: "gpt-test",
  actual_model: null,
  workspace_usage_date: "2026-12-03",
  global_usage_date: "2026-12-03",
  status: "uncertain",
  reserved_tokens: 100,
  actual_input_tokens: null,
  actual_output_tokens: null,
  actual_total_tokens: null,
  usage_complete: false,
  submitted_at: "2026-12-03T08:00:00Z" as string | null,
  settled_at: null,
  created_at: "2026-12-03T08:00:00Z",
  updated_at: "2026-12-03T08:00:00Z",
  reviewed_by_id: null,
  reviewed_at: null,
  review_note: null,
};

const reservedReservation = { ...uncertainReservation, status: "reserved", submitted_at: null };

async function stubOperations(page: Page, reservation = uncertainReservation) {
  await page.route("**/api/v1/automation/**", async (route) => {
    expect(route.request().headers()["x-workspace-id"]).toBe(WORKSPACE_ID);
    await route.continue();
  });
  await page.route("**/api/v1/automation/ai-budget/summary", async (route) => {
    await route.fulfill({ json: budget });
  });
  await page.route("**/api/v1/automation/ai-reservations?**", async (route) => {
    await route.fulfill({ json: { items: [reservation], page: 1, page_size: 25, total: 1 } });
  });
  await page.route(`**/api/v1/automation/ai-reservations/${reservation.id}`, async (route) => {
    await route.fulfill({ json: reservation });
  });
  await page.route("**/api/v1/automation/audit-events?**", async (route) => {
    await route.fulfill({ json: { items: [], page: 1, page_size: 25, total: 0 } });
  });
}

test("shows uncertain review without activation or provider calls", async ({ page }) => {
  await stubSession(page);
  await stubOperations(page);
  await login(page);
  await page.goto("/automation/operations");
  await expect(page.getByText("التشغيل التلقائي غير متاح")).toBeVisible();
  await page.getByRole("tab", { name: "الحجوزات" }).click();
  await expect(page.getByRole("table").getByText("غير مؤكد")).toBeVisible();
  await page.getByRole("button", { name: "مراجعة" }).click();
  await expect(page.getByText(/قد يكون الإرسال قد حدث/)).toBeVisible();
  await expect(page.getByRole("button", { name: /تشغيل|نشر|إعادة محاولة/ })).toHaveCount(0);
});

test("submits uncertain review and refreshes audit-safe state", async ({ page }) => {
  await stubSession(page);
  await stubOperations(page);
  await page.route("**/api/v1/automation/ai-reservations/reservation-a/review", async (route) => {
    expect(route.request().postDataJSON()).toMatchObject({ note: "تم التحقق" });
    await route.fulfill({ json: { ...uncertainReservation, reviewed_at: "2026-12-03T09:00:00Z", review_note: "تم التحقق" } });
  });
  await login(page);
  await page.goto("/automation/operations");
  await page.getByRole("tab", { name: "الحجوزات" }).click();
  await page.getByRole("button", { name: "مراجعة" }).click();
  await page.getByPlaceholder("اكتب ملاحظة تشغيلية قصيرة").fill("تم التحقق");
  await page.getByRole("button", { name: "تأكيد المراجعة" }).click();
  await expect(page.getByText("تم تسجيل المراجعة. بقيت حالة الحساب كما هي.")).toBeVisible();
  await page.getByRole("tab", { name: "سجل العمليات" }).click();
  await expect(page.getByText("يسجل هذا العرض العمليات الناجحة فقط.")).toBeVisible();
});

test("requires confirmation and reports a release conflict", async ({ page }) => {
  await stubSession(page);
  await stubOperations(page, reservedReservation);
  let releaseCalls = 0;
  await page.route("**/api/v1/automation/ai-reservations/reservation-a/release", async (route) => {
    releaseCalls += 1;
    await route.fulfill({ status: 409, contentType: "application/json", body: JSON.stringify({ detail: "reservation state changed" }) });
  });
  await login(page);
  await page.goto("/automation/operations");
  await page.getByRole("tab", { name: "الحجوزات" }).click();
  await page.getByRole("button", { name: "تحرير آمن" }).click();
  await expect(page.getByText(/لا يمكن التحرير إلا إذا أثبت الخادم/)).toBeVisible();
  expect(releaseCalls).toBe(0);
  await page.getByPlaceholder("اكتب سبباً واضحاً للتحرير").fill("تم التحقق");
  await page.getByRole("button", { name: "تأكيد التحرير" }).click();
  await expect(page.getByText("تغيّرت حالة الحجز. تم تحديث الحالة من الخادم.")).toBeVisible();
  expect(releaseCalls).toBe(1);
});

test("shows an authorization error without rendering operational data", async ({ page }) => {
  await stubSession(page);
  await page.route("**/api/v1/automation/ai-budget/summary", async (route) => {
    await route.fulfill({ status: 403, contentType: "application/json", body: JSON.stringify({ detail: "forbidden" }) });
  });
  await login(page);
  await page.goto("/automation/operations");
  await expect(page.getByRole("alert").filter({ hasText: "forbidden" })).toBeVisible();
  await expect(page.getByText("reservation-a")).toHaveCount(0);
});
