import { expect, test } from "@playwright/test";
import {
  catalogProduct,
  channelBody,
  login,
  queueItem,
  stubPixelImages,
  stubQueueStream,
  stubSession,
} from "./lib/session";

const viewports = [
  { name: "mobile-320", width: 320, height: 844 },
  { name: "mobile-390", width: 390, height: 844 },
  { name: "tablet-768", width: 768, height: 900 },
  { name: "desktop-1280", width: 1280, height: 900 },
];

async function stubInventory(page: Parameters<typeof stubSession>[0]) {
  await stubSession(page);
  await stubPixelImages(page);
  await stubQueueStream(page);
  await page.route("**/api/v1/products**", async (route) => {
    await route.fulfill({
      json: { items: [catalogProduct], total: 1, skip: 0, limit: 25 },
    });
  });
  await page.route("**/api/v1/queues**", async (route) => {
    await route.fulfill({
      json: {
        items: [queueItem({ status: "queued" })],
        total: 1,
        skip: 0,
        limit: 25,
      },
    });
  });
  await page.route("**/api/v1/channels**", async (route) => {
    await route.fulfill({
      json: { items: [channelBody], total: 1, skip: 0, limit: 20 },
    });
  });
  await page.route("**/api/v1/facebook-pages**", async (route) => {
    await route.fulfill({ json: { items: [], total: 0, skip: 0, limit: 20 } });
  });
}

async function assertResponsiveAccessibility(
  page: Parameters<typeof stubSession>[0],
  regionName: string,
  viewportWidth: number,
) {
  const mobileRegion = page.getByRole("region", { name: regionName });
  const isMobile = viewportWidth < 640;
  console.log(
    `[responsive-region] ${JSON.stringify({
      regionName,
      viewportWidth,
      count: await mobileRegion.count(),
      states: await mobileRegion.evaluateAll((regions) =>
        regions.map((region) => {
          const style = window.getComputedStyle(region);
          const rect = region.getBoundingClientRect();
          return {
            display: style.display,
            visibility: style.visibility,
            width: rect.width,
            height: rect.height,
          };
        }),
      ),
    })}`,
  );
  expect(await mobileRegion.isVisible()).toBe(isMobile);

  const exposedInteractiveCount = await mobileRegion.locator(
    "button, a, input, select, textarea, [tabindex]:not([tabindex='-1'])",
  ).evaluateAll((elements) =>
    elements.filter((element) => {
      let current: HTMLElement | null = element as HTMLElement;
      while (current) {
        const style = window.getComputedStyle(current);
        const rect = current.getBoundingClientRect();
        if (
          style.display === "none" ||
          style.visibility === "hidden" ||
          style.opacity === "0" ||
          rect.width === 0 ||
          rect.height === 0
        ) {
          return false;
        }
        current = current.parentElement;
      }
      return true;
    }).length,
  );
  if (isMobile) {
    expect(exposedInteractiveCount).toBeGreaterThan(0);
  } else {
    expect(exposedInteractiveCount).toBe(0);
  }

  const desktopTables = page.locator("table");
  if (isMobile) {
    expect(await desktopTables.count()).toBeGreaterThan(0);
    expect(
      await desktopTables.locator(
        "button, a, input, select, textarea, [tabindex]:not([tabindex='-1'])",
      ).evaluateAll((elements) =>
        elements.filter((element) => {
          let current: HTMLElement | null = element as HTMLElement;
          while (current) {
            const style = window.getComputedStyle(current);
            const rect = current.getBoundingClientRect();
            if (
              style.display === "none" ||
              style.visibility === "hidden" ||
              style.opacity === "0" ||
              rect.width === 0 ||
              rect.height === 0
            ) {
              return false;
            }
            current = current.parentElement;
          }
          return true;
        }).length,
      ),
    ).toBe(0);
  } else {
    await expect(desktopTables.first()).toBeVisible();
  }

  const activeControls = mobileRegion.locator(
    "button, a, input, select, textarea, [tabindex]:not([tabindex='-1'])",
  );
  if (isMobile && (await activeControls.count()) > 0) {
    await activeControls.first().focus();
    expect(
      await page.evaluate((name) => {
        const active = document.activeElement;
        const region = [...document.querySelectorAll('[role="region"]')].find(
          (element) => element.getAttribute("aria-label") === name,
        );
        if (!active || !region || !region.contains(active)) return false;
        const rect = (active as HTMLElement).getBoundingClientRect();
        const style = window.getComputedStyle(active);
        return (
          rect.width > 0 &&
          rect.height > 0 &&
          (active.matches(":focus-visible") ||
            style.outlineStyle !== "none" ||
            style.boxShadow !== "none")
        );
      }, regionName),
    ).toBe(true);
  }

  const metrics = await page.evaluate(() => ({
    viewportWidth: window.innerWidth,
    documentScrollWidth: document.documentElement.scrollWidth,
    bodyScrollWidth: document.body.scrollWidth,
  }));
  console.log(`[responsive-metrics] ${JSON.stringify(metrics)}`);
}

for (const viewport of viewports) {
  test(`products remains usable at ${viewport.name}`, async ({ page }) => {
    await page.setViewportSize({
      width: viewport.width,
      height: viewport.height,
    });
    await stubInventory(page);
    await login(page);
    await page.goto("/products");
    await expect(
      page.getByRole("heading", { name: "مخزون المنتجات" }),
    ).toBeVisible();
    await assertResponsiveAccessibility(
      page,
      "عرض المنتجات على الجوال",
      viewport.width,
    );
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
      ),
    ).toBe(true);
    await page.screenshot({
      path: `test-results/phase-12-1b/products-${viewport.name}.png`,
      fullPage: true,
    });
  });

  test(`queue remains usable at ${viewport.name}`, async ({ page }) => {
    await page.setViewportSize({
      width: viewport.width,
      height: viewport.height,
    });
    await stubInventory(page);
    await login(page);
    await page.goto("/queue");
    await expect(
      page.getByRole("heading", { name: "مركز عمليات النشر" }),
    ).toBeVisible();
    await assertResponsiveAccessibility(
      page,
      "عرض عمليات النشر على الجوال",
      viewport.width,
    );
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
      ),
    ).toBe(true);
    await page.screenshot({
      path: `test-results/phase-12-1b/queue-${viewport.name}.png`,
      fullPage: true,
    });
  });
}
