import { expect, test } from "@playwright/test";

test("logs in, restores default workspace from /auth/me, and renders dashboard", async ({
  page,
}) => {
  const workspaceId = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa";
  await page.route("**/api/v1/auth/login", async (route) => {
    await route.fulfill({
      json: {
        access_token: "fixture-token",
        token_type: "bearer",
        refresh_token: "fixture-refresh-token",
      },
    });
  });
  await page.route("**/api/v1/auth/me", async (route) => {
    await route.fulfill({
      json: {
        id: "00000000-0000-0000-0000-000000000001",
        email: "owner@example.com",
        full_name: "مالك المنصة",
        role: "admin",
        is_active: true,
        created_at: "2026-07-16T00:00:00Z",
        updated_at: "2026-07-16T00:00:00Z",
        default_workspace_id: workspaceId,
      },
    });
  });
  await page.route("**/api/v1/dashboard", async (route) => {
    expect(route.request().headers()["x-workspace-id"]).toBe(workspaceId);
    await route.fulfill({
      json: {
        products: {
          total: 24,
          by_status: { draft: 2, active: 20, inactive: 1, archived: 1 },
        },
        queue: {
          total: 6,
          by_status: { draft: 1, queued: 2, scheduled: 3, published: 0 },
        },
        channels: { total: 3, active: 2, inactive: 1 },
        recent_activity: [],
        system_status: {
          status: "operational",
          database: "up",
          generated_at: "2026-07-16T00:00:00Z",
        },
        reporting: {
          timezone: "UTC",
          day_start_utc: "2026-07-16T00:00:00Z",
          day_end_utc: "2026-07-17T00:00:00Z",
          generated_at: "2026-07-16T00:00:00Z",
        },
        publishing: {
          published_today: 0,
          failed_today: 0,
          ambiguous_unresolved: 0,
          by_provider: {
            telegram: { published: 0, failed: 0 },
            facebook: { published: 0, failed: 0 },
          },
        },
        attention_items: [],
        destination_readiness: {
          telegram: { total: 3, active: 2, permission_granted: 2 },
          facebook: {
            total: 0,
            active: 0,
            validated: 0,
            publishing_permission_verified: false,
          },
        },
        automation: {
          status: "not_configured",
          last_run_at: null,
          observability: {
            latest_run_id: "run-dashboard",
            latest_run_status: "completed",
            latest_run_created_at: "2026-07-16T00:00:00Z",
            latest_run_started_at: "2026-07-16T00:00:00Z",
            latest_run_completed_at: "2026-07-16T00:01:00Z",
            latest_run_duration_seconds: 60,
            latest_run_stale: false,
            discovered_count: null,
            selected_count: 2,
            generated_count: 1,
            queued_count: 1,
            published_count: 0,
            skipped_count: 0,
            failed_count: 0,
            failure_category: null,
            uncertain_reservation_count: 0,
            unresolved_telegram_attempt_count: 0,
            budget: {
              status: "unavailable",
              workspace_usage_date: "2026-07-16",
              accounted_requests: null,
              accounted_tokens: null,
              remaining_workspace_requests: null,
              remaining_workspace_tokens: null,
            },
            alerts: [],
          },
        },
        health: {
          worker: {
            status: "healthy",
            last_observed_at: "2026-07-16T00:00:00Z",
            age_seconds: 30,
          },
          scheduler: {
            status: "unavailable",
            last_observed_at: null,
            age_seconds: null,
          },
          events: {
            scope: "process",
            consumer: {
              status: "healthy",
              last_observed_at: "2026-07-16T00:00:00Z",
              age_seconds: 30,
            },
            last_activity: {
              status: "healthy",
              last_observed_at: "2026-07-16T00:00:00Z",
              age_seconds: 30,
            },
            metrics_fresh_at: "2026-07-16T00:00:00Z",
            reconnect_count: 0,
            invalid_json_count: 0,
            invalid_schema_count: 0,
            broadcaster_delivery_failure_count: 0,
            last_broadcaster_failure_at: null,
          },
        },
      },
    });
  });

  await page.goto("/login");
  await page.getByLabel("البريد الإلكتروني").fill("owner@example.com");
  await page.getByLabel("كلمة المرور").fill("password123");
  await page.getByRole("button", { name: "تسجيل الدخول" }).click();
  await expect(page).toHaveURL(/\/dashboard$/);
  await expect(
    page.getByRole("heading", { name: "لوحة التحكم" }),
  ).toBeVisible();
  await expect(page.getByText("صحة النظام")).toBeVisible();
  await expect(page.getByText("المجدول").locator("..")).toContainText(
    "غير متاح",
  );
  await expect(page.getByText("المكتشف: غير متاح")).toBeVisible();
  await expect(page.getByText("مؤشر محلي للعملية")).toBeVisible();
  await expect(page.getByText("24", { exact: true })).toBeVisible();
  expect(
    await page.evaluate(() =>
      window.sessionStorage.getItem("affiliate_active_workspace_id"),
    ),
  ).toBe(workspaceId);

  await page.setViewportSize({ width: 390, height: 844 });
  await expect(
    page.getByRole("heading", { name: "لوحة التحكم" }),
  ).toBeVisible();
  await page.evaluate(async () => {
    await document.fonts.ready;
  });
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
});
