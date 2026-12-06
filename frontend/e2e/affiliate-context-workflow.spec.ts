import { expect, test, type Page } from "@playwright/test";
import {
  CHANNEL_ID,
  catalogProduct,
  channelBody,
  discoveryResponse,
  login,
  stubPixelImages,
  stubSession,
} from "./lib/session";

const LONG_AFFILIATE_URL = `https://s.click.aliexpress.com/e/${"x".repeat(560)}?tracking=phase12c2`;
type FixtureProduct = Omit<typeof catalogProduct, "affiliate_url"> & {
  affiliate_url: string | null;
};

async function stubContextWorkflow(
  page: Page,
  product: FixtureProduct,
  importedProduct: FixtureProduct,
  onQueueCreate: (body: Record<string, unknown>) => void,
) {
  await stubSession(page);
  await stubPixelImages(page);
  await page.route("**/api/v1/aliexpress/categories", async (route) => {
    await route.fulfill({ json: { items: [] } });
  });
  await page.route("**/api/v1/workspace-settings", async (route) => {
    await route.fulfill({ json: { default_telegram_channel_id: CHANNEL_ID } });
  });
  await page.route("**/api/v1/channels**", async (route) => {
    await route.fulfill({ json: { items: [channelBody], total: 1, skip: 0, limit: 20 } });
  });
  await page.route("**/api/v1/facebook/pages**", async (route) => {
    await route.fulfill({ json: { items: [], total: 0, skip: 0, limit: 20 } });
  });
  await page.route("**/api/v1/products**", async (route) => {
    const request = route.request();
    const url = request.url();
    if (request.method() === "POST" && url.endsWith("/products/import")) {
      expect(JSON.parse(request.postData() ?? "{}")).toEqual({ product_id: "100500" });
      await route.fulfill({
        status: 201,
        json: {
          imported: true,
          aliexpress_product_id: "100500",
          image_count: 1,
          product: importedProduct,
        },
      });
      return;
    }
    if (request.method() === "GET" && url.includes("/products/discover")) {
      await route.fulfill({ json: { ...discoveryResponse, items: [{ ...product, id: undefined }] } });
      return;
    }
    if (request.method() === "GET" && url.endsWith(`/products/${importedProduct.id}`)) {
      await route.fulfill({ json: importedProduct });
      return;
    }
    await route.fulfill({ json: { items: [importedProduct], total: 1, skip: 0, limit: 20 } });
  });
  await page.route("**/api/v1/ai-content/generate", async (route) => {
    const body = JSON.parse(route.request().postData() ?? "{}");
    expect(body.product_id).toBe(importedProduct.id);
    await route.fulfill({
      json: {
        product_id: importedProduct.id,
        source_url: null,
        provider: "gemini",
        content: "عنوان تجريبي\n\nنص تسويقي جاهز للمراجعة.",
        content_type: "telegram",
        tone: "persuasive",
        language: "ar",
        length: "medium",
      },
    });
  });
  await page.route("**/api/v1/queues", async (route) => {
    if (route.request().method() === "POST") {
      onQueueCreate(JSON.parse(route.request().postData() ?? "{}"));
      await route.fulfill({
        status: 201,
        json: {
          id: "queue-context-1",
          title: importedProduct.title,
          content: "نص تسويقي بعد المراجعة.",
          status: "queued",
          scheduled_at: null,
          published_at: null,
          channel_id: CHANNEL_ID,
          product_id: importedProduct.id,
          image_url: importedProduct.image_url,
          button_text: "اشتري الآن",
          button_url: importedProduct.affiliate_url,
          telegram_message_id: null,
          created_at: "2026-12-06T00:00:00Z",
          updated_at: "2026-12-06T00:00:00Z",
          last_attempt: null,
          failure_reason: null,
          retry_count: 0,
        },
      });
      return;
    }
    await route.fulfill({ json: { items: [], total: 0, skip: 0, limit: 20 } });
  });
}

async function openImportedAi(page: Page) {
  await login(page);
  await page.goto("/discovery");
  await page.getByRole("button", { name: "تشغيل الاكتشاف" }).first().click();
  await expect(page.getByText("Wireless Earbuds")).toBeVisible();
  await page.getByRole("button", { name: "معاينة" }).click();
  await expect(page.getByRole("button", { name: "استيراد وإنشاء محتوى" })).toBeVisible();
  await page.getByRole("button", { name: "استيراد وإنشاء محتوى" }).click();
  await expect(page).toHaveURL(/\/ai\?product=/);
  await page.getByRole("combobox", { name: "الوجهة" }).selectOption(CHANNEL_ID);
}

test("preserves a canonical long affiliate URL through import, AI review, and Queue", async ({
  page,
}) => {
  let queueBody: Record<string, unknown> | undefined;
  const product = { ...catalogProduct, affiliate_url: LONG_AFFILIATE_URL };
  await stubContextWorkflow(page, product, product, (body) => {
    queueBody = body;
  });

  await openImportedAi(page);
  await expect(page.getByRole("heading", { name: "مساحة محتوى التسويق" })).toBeVisible();
  await page.getByRole("button", { name: "إنشاء المحتوى" }).click();
  await expect(page.getByText("تم إنشاء النسخة الأولى.")).toBeVisible();
  const editor = page.getByLabel("تحرير النص الخام");
  await editor.fill("نص تسويقي بعد المراجعة.");
  await editor.blur();
  await page.getByRole("button", { name: "إضافة إلى جدولة النشر" }).click();
  await expect(page.getByText("تمت الإضافة إلى جدولة النشر.")).toBeVisible();

  expect(queueBody?.product_id).toBe(product.id);
  expect(queueBody?.channel_id).toBe(CHANNEL_ID);
  expect(queueBody?.button_url).toBe(LONG_AFFILIATE_URL);
  expect(String(queueBody?.button_url)).toHaveLength(LONG_AFFILIATE_URL.length);
});

test("keeps a missing affiliate URL absent from the Queue CTA", async ({ page }) => {
  let queueBody: Record<string, unknown> | undefined;
  const product = { ...catalogProduct, affiliate_url: null };
  await stubContextWorkflow(page, product, product, (body) => {
    queueBody = body;
  });

  await openImportedAi(page);
  await page.getByRole("button", { name: "إنشاء المحتوى" }).click();
  await expect(page.getByText("تم إنشاء النسخة الأولى.")).toBeVisible();
  await page.getByRole("button", { name: "إضافة إلى جدولة النشر" }).click();
  await expect(page.getByText("تمت الإضافة إلى جدولة النشر.")).toBeVisible();

  expect(queueBody?.product_id).toBe(product.id);
  expect(queueBody?.channel_id).toBe(CHANNEL_ID);
  expect(queueBody).not.toHaveProperty("button_url");
});
