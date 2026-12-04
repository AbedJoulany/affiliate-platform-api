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
  await login(page);
  await page.goto("/automation/operations");
  await expect(page.getByText("التشغيل التلقائي غير متاح")).toBeVisible();

  await page.getByRole("tab", { name: "الحجوزات" }).click();
  await page.getByLabel("الحالة").selectOption("reserved");
  await page.getByRole("button", { name: "تفاصيل" }).click();
  await expect(page.getByText(seed.release_reservation_id)).toBeVisible();
  await page.getByRole("button", { name: "إغلاق", exact: true }).click();
  await page.getByRole("button", { name: "تحرير آمن" }).click();
  await page.getByPlaceholder("اكتب سبباً واضحاً للتحرير").fill("integration release before submission");
  await page.getByRole("button", { name: "تأكيد التحرير" }).click();
  await expect(page.getByText("تم تحرير الحجز الآمن.")).toBeVisible();

  await page.getByLabel("الحالة").selectOption("uncertain");
  await page.getByRole("button", { name: "تفاصيل" }).click();
  await expect(page.getByText(seed.review_reservation_id)).toBeVisible();
  await page.getByRole("button", { name: "إغلاق", exact: true }).click();
  await page.getByRole("button", { name: "مراجعة" }).click();
  await page.getByPlaceholder("اكتب ملاحظة تشغيلية قصيرة").fill("integration review");
  await page.getByRole("button", { name: "تأكيد المراجعة" }).click();
  await expect(page.getByText("تم تسجيل المراجعة. بقيت حالة الحساب كما هي.")).toBeVisible();

  await page.getByRole("tab", { name: "سجل العمليات" }).click();
  await expect(page.getByText("تحرير حجز")).toBeVisible();
  await expect(page.getByText("مراجعة حجز")).toBeVisible();
  await page.screenshot({ path: "test-results/phase954-desktop.png", fullPage: true });

  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: "test-results/phase954-mobile.png", fullPage: true });
});
