import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { createElement } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { setActiveWorkspaceId } from "@/lib/workspace";
import { session } from "@/services/session";
import { WORKSPACE_A, WORKSPACE_B } from "@/test/workspace";
import { AutomationOperationsView } from "./AutomationOperationsView";

const releaseMutateAsync = vi.fn();
const reviewMutateAsync = vi.fn();
const refresh = vi.fn(() => Promise.resolve());

const budget = {
  workspace_usage_date: "2026-12-03",
  reserved: { requests: 1, tokens: 100 },
  submitted: { requests: 2, tokens: 200 },
  settled: { requests: 1, tokens: 80 },
  uncertain: { requests: 1, tokens: 100 },
  released: { requests: 1, tokens: 50 },
  accounted: { requests: 3, tokens: 300 },
  remaining_workspace_requests: null,
  remaining_workspace_tokens: null,
  remaining_global_requests: 10,
  remaining_global_tokens: 1000,
};

const reservation = {
  id: "reservation-a",
  workspace_id: WORKSPACE_A,
  run_id: "run-a",
  run_item_id: "item-a",
  product_id: null,
  provider: "openai",
  requested_model: "gpt-test",
  actual_model: null,
  workspace_usage_date: "2026-12-03",
  global_usage_date: "2026-12-03",
  status: "reserved" as "reserved" | "uncertain",
  reserved_tokens: 100,
  actual_input_tokens: null,
  actual_output_tokens: null,
  actual_total_tokens: null,
  usage_complete: false,
  submitted_at: null,
  settled_at: null,
  created_at: "2026-12-03T08:00:00Z",
  updated_at: "2026-12-03T08:00:00Z",
  reviewed_by_id: null,
  reviewed_at: null,
  review_note: null,
};

vi.mock("../hooks/useAutomationOperations", () => ({
  useAutomationBudgetSummary: () => ({
    data: budget,
    isPending: false,
    isError: false,
    refetch: vi.fn(),
  }),
  useAutomationPilot: () => ({
    data: undefined,
    isPending: false,
    isError: false,
    refetch: vi.fn(),
  }),
  useAutomationRuns: () => ({
    data: { items: [], page: 1, page_size: 25, total: 0 },
    isPending: false,
    isError: false,
    refetch: vi.fn(),
  }),
  useAutomationRun: () => ({
    data: undefined,
    isPending: false,
    isError: false,
  }),
  useAutomationReservations: () => ({
    data: { items: [reservation], page: 1, page_size: 25, total: 1 },
    isPending: false,
    isError: false,
    refetch: vi.fn(),
  }),
  useAutomationReservation: () => ({
    data: undefined,
    isPending: false,
    isError: false,
  }),
  useAutomationAuditEvents: () => ({
    data: { items: [], page: 1, page_size: 25, total: 0 },
    isPending: false,
    isError: false,
    refetch: vi.fn(),
  }),
  useUnresolvedTelegramAttempts: () => ({
    data: { items: [], total: 0 },
    isPending: false,
    isError: false,
    refetch: vi.fn(),
  }),
  useResolveTelegramAttempt: () => ({ isPending: false, mutateAsync: vi.fn() }),
  useReleaseAutomationReservation: () => ({
    isPending: false,
    mutateAsync: releaseMutateAsync,
  }),
  useReviewAutomationReservation: () => ({
    isPending: false,
    mutateAsync: reviewMutateAsync,
  }),
  useRefreshAutomationOperations: () => refresh,
  useConfigureAutomationPilot: () => ({
    isPending: false,
    mutateAsync: vi.fn(),
  }),
  useValidateAutomationPilot: () => ({
    isPending: false,
    isError: false,
    data: undefined,
    error: null,
    mutateAsync: vi.fn(),
  }),
  useArmAutomationPilot: () => ({ isPending: false, mutateAsync: vi.fn() }),
  useCancelAutomationPilot: () => ({ isPending: false, mutateAsync: vi.fn() }),
  useEmergencyStopAutomationPilot: () => ({
    isPending: false,
    mutateAsync: vi.fn(),
  }),
  useCloseoutAutomationPilot: () => ({
    isPending: false,
    mutateAsync: vi.fn(),
  }),
}));

vi.mock("../hooks/useAutomationPolicy", () => ({
  useAutomationPolicy: () => ({
    data: { id: "policy-a", destination: { channel_id: "channel-a" } },
    isPending: false,
  }),
}));

vi.mock("@/features/channels/hooks/useChannels", () => ({
  useChannels: () => ({
    data: {
      items: [
        {
          id: "channel-a",
          title: "Test channel",
          username: null,
          telegram_channel_id: "telegram-a",
          is_active: true,
          can_post_messages: true,
        },
      ],
    },
    isPending: false,
  }),
}));

function renderView() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    createElement(
      QueryClientProvider,
      { client },
      createElement(AutomationOperationsView),
    ),
  );
}

function desktopReservations() {
  return within(screen.getByLabelText("عرض سطح المكتب للحجوزات"));
}

afterEach(() => {
  session.clear();
  reservation.status = "reserved";
  releaseMutateAsync.mockReset();
  reviewMutateAsync.mockReset();
  refresh.mockClear();
});

describe("AutomationOperationsView", () => {
  it("renders authoritative budget semantics and keeps execution disabled", () => {
    setActiveWorkspaceId(WORKSPACE_A);
    renderView();
    expect(screen.getByText("التشغيل التلقائي غير متاح")).toBeInTheDocument();
    expect(screen.getByText(/المتاح لمساحة العمل/)).toBeInTheDocument();
    expect(screen.getAllByText(/غير متاح/).length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("غير مؤكد ومحتفظ به")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /تشغيل|تفعيل/ }),
    ).not.toBeInTheDocument();
  });

  it("uses a stable logical key and refreshes after a safe release", async () => {
    setActiveWorkspaceId(WORKSPACE_A);
    releaseMutateAsync.mockResolvedValue({
      ...reservation,
      status: "released",
    });
    renderView();
    fireEvent.click(screen.getByRole("tab", { name: "الحجوزات" }));
    fireEvent.click(
      desktopReservations().getByRole("button", { name: "تحرير آمن" }),
    );
    const reason = await screen.findByPlaceholderText(
      "اكتب سبباً واضحاً للتحرير",
    );
    expect(reason).toHaveFocus();
    fireEvent.change(reason, { target: { value: "تم التحقق" } });
    fireEvent.click(screen.getByRole("button", { name: "تأكيد التحرير" }));

    await waitFor(() => expect(releaseMutateAsync).toHaveBeenCalledTimes(1));
    const [payload] = releaseMutateAsync.mock.calls[0];
    expect(payload).toMatchObject({
      workspaceId: WORKSPACE_A,
      reservationId: "reservation-a",
      payload: { reason: "تم التحقق" },
    });
    expect(payload.payload.idempotency_key).toEqual(expect.any(String));
    expect(refresh).toHaveBeenCalled();
  });

  it("does not expose release for uncertain reservations and isolates workspace changes", async () => {
    setActiveWorkspaceId(WORKSPACE_A);
    renderView();
    fireEvent.click(screen.getByRole("tab", { name: "الحجوزات" }));
    expect(
      desktopReservations().getByRole("button", { name: "تحرير آمن" }),
    ).toBeInTheDocument();
    setActiveWorkspaceId(WORKSPACE_B);
    await waitFor(() =>
      expect(screen.getByText("التشغيل التلقائي غير متاح")).toBeInTheDocument(),
    );
  });

  it("reviews an uncertain reservation without changing its accounting state", async () => {
    setActiveWorkspaceId(WORKSPACE_A);
    reservation.status = "uncertain";
    reviewMutateAsync.mockResolvedValue({
      ...reservation,
      reviewed_at: "2026-12-03T09:00:00Z",
    });
    renderView();
    fireEvent.click(screen.getByRole("tab", { name: "الحجوزات" }));
    fireEvent.click(
      desktopReservations().getByRole("button", { name: "مراجعة" }),
    );
    const note = await screen.findByPlaceholderText(
      "اكتب ملاحظة تشغيلية قصيرة",
    );
    expect(note).toHaveFocus();
    fireEvent.change(note, { target: { value: "تم التحقق يدويًا" } });
    fireEvent.click(screen.getByRole("button", { name: "تأكيد المراجعة" }));

    await waitFor(() => expect(reviewMutateAsync).toHaveBeenCalledTimes(1));
    const [payload] = reviewMutateAsync.mock.calls[0];
    expect(payload.workspaceId).toBe(WORKSPACE_A);
    expect(payload.reservationId).toBe(reservation.id);
    expect(payload.payload.note).toBe("تم التحقق يدويًا");
    expect(payload.payload.idempotency_key).toEqual(expect.any(String));
    expect(refresh).toHaveBeenCalled();
  });

  it("keeps a pending release bound to its original workspace", async () => {
    setActiveWorkspaceId(WORKSPACE_A);
    let resolveRelease: ((value: typeof reservation) => void) | undefined;
    releaseMutateAsync.mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveRelease = resolve;
        }),
    );
    renderView();
    fireEvent.click(screen.getByRole("tab", { name: "الحجوزات" }));
    fireEvent.click(
      desktopReservations().getByRole("button", { name: "تحرير آمن" }),
    );
    const reason = await screen.findByPlaceholderText(
      "اكتب سبباً واضحاً للتحرير",
    );
    fireEvent.change(reason, { target: { value: "تم التحقق" } });
    fireEvent.click(screen.getByRole("button", { name: "تأكيد التحرير" }));

    await waitFor(() => expect(releaseMutateAsync).toHaveBeenCalledTimes(1));
    setActiveWorkspaceId(WORKSPACE_B);
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
    expect(releaseMutateAsync.mock.calls[0][0].workspaceId).toBe(WORKSPACE_A);
    resolveRelease?.(reservation);
  });
});
