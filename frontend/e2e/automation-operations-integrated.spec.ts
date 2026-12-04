import { expect, test, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";

type Seed = {
  workspace_id: string;
  release_reservation_id: string;
  review_reservation_id: string;
  email: string;
  password: string;
};

const seed = JSON.parse(
  readFileSync(process.env.PHASE954_SEED_FILE ?? "../tests/integration-seed.json", "utf8"),
) as Seed;

async function login(page: Page) {
  await page.goto("/login");
  await page.getByLabel("البريد الإلكتروني").fill(seed.email);
  await page.getByLabel("كلمة المرور").fill(seed.password);
  await page.getByRole("button", { name: "تسجيل الدخول" }).click();
  await expect(page).toHaveURL(/\/dashboard$/);
}

test("runs release and uncertain-review lifecycles through the real API", async ({ page }) => {
  const budgetResponses: Record<string, unknown>[] = [];
  page.on("response", async (response) => {
    if (response.url().includes("/api/v1/automation/ai-budget/summary") && response.request().method() === "GET" && response.ok()) {
      budgetResponses.push((await response.json()) as Record<string, unknown>);
    }
  });
  await login(page);
  await page.goto("/automation/operations");
  await expect(page.getByText("التشغيل التلقائي غير متاح")).toBeVisible();
  await expect.poll(() => budgetResponses[0]?.accounted).toEqual({ requests: 2, tokens: 300 });

  await page.getByRole("tab", { name: "الحجوزات" }).click();
  await page.getByLabel("الحالة").selectOption("reserved");
  await page.getByRole("button", { name: "تفاصيل" }).click();
  await expect(page.getByRole("dialog", { name: "تفاصيل حجز الذكاء الاصطناعي" })).toBeVisible();
  await expect(page.getByText(seed.release_reservation_id)).toBeVisible();
  await page.getByRole("button", { name: "إغلاق", exact: true }).click();
  await page.getByRole("button", { name: "تحرير آمن" }).click();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog", { name: "تحرير حجز قبل الإرسال" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "تحرير آمن" })).toBeFocused();
  await page.getByRole("button", { name: "تحرير آمن" }).click();
  await expect(page.getByRole("dialog", { name: "تحرير حجز قبل الإرسال" })).toBeVisible();
  await expect(page.getByPlaceholder("اكتب سبباً واضحاً للتحرير")).toBeFocused();
  await page.screenshot({ path: "test-results/phase954-release-dialog-desktop.png" });
  await page.getByPlaceholder("اكتب سبباً واضحاً للتحرير").fill("integration release before submission");
  await page.getByRole("button", { name: "تأكيد التحرير" }).click();
  await expect(page.getByText("تم تحرير الحجز الآمن.")).toBeVisible();
  await expect.poll(() => budgetResponses.at(-1)?.accounted).toEqual({ requests: 1, tokens: 200 });

  await page.getByLabel("الحالة").selectOption("uncertain");
  await page.getByRole("button", { name: "تفاصيل" }).click();
  await expect(page.getByRole("dialog", { name: "تفاصيل حجز الذكاء الاصطناعي" })).toBeVisible();
  await expect(page.getByText(seed.review_reservation_id)).toBeVisible();
  await page.getByRole("button", { name: "إغلاق", exact: true }).click();
  await page.getByRole("button", { name: "مراجعة" }).click();
  await expect(page.getByRole("dialog", { name: "مراجعة نتيجة غير مؤكدة" })).toBeVisible();
  await expect(page.getByPlaceholder("اكتب ملاحظة تشغيلية قصيرة")).toBeFocused();
  await page.screenshot({ path: "test-results/phase954-review-dialog-desktop.png" });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: "test-results/phase954-review-dialog-mobile.png" });
  await page.getByPlaceholder("اكتب ملاحظة تشغيلية قصيرة").fill("integration review");
  await page.getByRole("button", { name: "تأكيد المراجعة" }).click();
  await expect(page.getByText("تم تسجيل المراجعة. بقيت حالة الحساب كما هي.")).toBeVisible();
  await expect.poll(() => budgetResponses.at(-1)?.accounted).toEqual({ requests: 1, tokens: 200 });
  const mobileReservations = page.getByLabel("عرض الجوال للحجوزات");
  await expect(mobileReservations.getByText("تمت المراجعة")).toHaveCount(1);
  await expect(mobileReservations.getByText("تمت المراجعة")).toBeVisible();

  await page.getByRole("tab", { name: "سجل العمليات" }).click();
  await expect(page.getByText("تحرير حجز").filter({ visible: true })).toHaveCount(1);
  await expect(page.getByText("مراجعة حجز").filter({ visible: true })).toHaveCount(1);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.screenshot({ path: "test-results/phase954-desktop.png", fullPage: true });

  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: "test-results/phase954-mobile.png", fullPage: true });
});
