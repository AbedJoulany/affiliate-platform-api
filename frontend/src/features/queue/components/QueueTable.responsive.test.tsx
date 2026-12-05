import { render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { QueueTable } from "./QueueTable";
import type { QueueItem } from "../types/api";

vi.mock("next/image", () => ({
  default: ({ fill, ...props }: Record<string, unknown>) => (
    <span data-has-fill={Boolean(fill)} {...props} />
  ),
}));
vi.mock("@/components/common/ProductImageHoverPreview", () => ({
  ProductImageHoverPreview: () => null,
  useProductImageHover: () => ({
    payload: null,
    show: vi.fn(),
    move: vi.fn(),
    hide: vi.fn(),
  }),
}));
vi.mock("./QueueActionsMenu", () => ({
  QueueActionsMenu: () => <button type="button">خيارات المنشور</button>,
}));
vi.mock("./QueueHealthBadge", () => ({
  QueueHealthBadge: () => <span>جاهز</span>,
}));

const item: QueueItem = {
  id: "queue-1",
  title: "منشور طويل يجب أن يظل مقروءًا على الهاتف دون تمديد الصفحة",
  content: "محتوى اختباري",
  status: "queued",
  scheduled_at: null,
  published_at: null,
  provider: "telegram",
  channel_id: "channel-1",
  facebook_page_id: null,
  product_id: "product-1",
  image_url: null,
  button_text: "اشتري الآن",
  button_url: "https://example.com/affiliate?tracking=long-value",
  telegram_message_id: null,
  created_at: "2026-12-05T10:00:00Z",
  updated_at: "2026-12-05T10:00:00Z",
  last_attempt: null,
  failure_reason: null,
  retry_count: 0,
};

describe("QueueTable responsive layout", () => {
  it("renders a readable mobile card with status and publish action", () => {
    render(
      <QueueTable
        items={[item]}
        selectedIds={[]}
        allSelected={false}
        density="comfortable"
        productsById={new Map()}
        channelsById={
          new Map([
            [
              "channel-1",
              {
                id: "channel-1",
                telegram_channel_id: "-1001",
                title: "P4U",
                username: "@p4u",
                bot_permission_status: "granted" as const,
                can_post_messages: true,
                can_edit_messages: true,
                can_delete_messages: true,
                permissions_checked_at: null,
                permission_detail: null,
                is_active: true,
                created_at: "2026-12-05T10:00:00Z",
                updated_at: "2026-12-05T10:00:00Z",
              },
            ],
          ])
        }
        facebookPagesById={new Map()}
        publishingIds={new Set()}
        failures={{}}
        onToggle={vi.fn()}
        onToggleAll={vi.fn()}
        onView={vi.fn()}
        onOpenProduct={vi.fn()}
        onSchedule={vi.fn()}
        onPublish={vi.fn()}
        onRetry={vi.fn()}
        onOpenAi={vi.fn()}
        onDelete={vi.fn()}
      />,
    );

    const mobile = screen.getByRole("region", {
      name: "عرض عمليات النشر على الجوال",
    });
    expect(mobile).toHaveClass("sm:hidden");
    expect(within(mobile).getByText(item.title!)).toBeInTheDocument();
    expect(
      within(mobile).getByText(/P4U/, { exact: false }),
    ).toBeInTheDocument();
    expect(within(mobile).getByText("في الانتظار")).toBeInTheDocument();
    expect(
      within(mobile).getByRole("button", { name: "نشر الآن" }),
    ).toBeInTheDocument();
    expect(
      within(mobile).getByRole("button", { name: "خيارات المنشور" }),
    ).toBeInTheDocument();
  });
});
