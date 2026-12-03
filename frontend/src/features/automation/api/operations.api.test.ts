import { afterEach, describe, expect, it, vi } from "vitest";
import { apiClient } from "@/services/api-client";
import { WORKSPACE_A } from "@/test/workspace";
import {
  getAutomationBudgetSummary,
  listAutomationReservations,
  releaseAutomationReservation,
  reviewAutomationReservation,
} from "./operations.api";

vi.mock("@/services/api-client", () => ({
  apiClient: { get: vi.fn(), post: vi.fn() },
}));

const getMock = vi.mocked(apiClient.get);
const postMock = vi.mocked(apiClient.post);

afterEach(() => vi.clearAllMocks());

describe("automation operations API", () => {
  it("binds reads to the captured workspace and omits empty filters", async () => {
    getMock.mockResolvedValue({ data: { items: [], page: 1, page_size: 25, total: 0 } } as never);
    await listAutomationReservations(WORKSPACE_A, {
      page: 1,
      page_size: 25,
      status: undefined,
      model: "",
    });

    expect(getMock).toHaveBeenCalledWith("/automation/ai-reservations", {
      workspaceId: WORKSPACE_A,
      params: { page: 1, page_size: 25 },
    });
  });

  it("uses the exact release and review contracts", async () => {
    postMock.mockResolvedValue({ data: {} } as never);
    await releaseAutomationReservation(WORKSPACE_A, "reservation-a", {
      reason: "operator verified not submitted",
      idempotency_key: "release-key",
    });
    await reviewAutomationReservation(WORKSPACE_A, "reservation-b", {
      note: "operator checked provider outcome",
      idempotency_key: "review-key",
    });

    expect(postMock).toHaveBeenNthCalledWith(
      1,
      "/automation/ai-reservations/reservation-a/release",
      { reason: "operator verified not submitted", idempotency_key: "release-key" },
      { workspaceId: WORKSPACE_A },
    );
    expect(postMock).toHaveBeenNthCalledWith(
      2,
      "/automation/ai-reservations/reservation-b/review",
      { note: "operator checked provider outcome", idempotency_key: "review-key" },
      { workspaceId: WORKSPACE_A },
    );
  });

  it("keeps unavailable budget capacity as null rather than zero", async () => {
    const data = {
      workspace_usage_date: "2026-12-03",
      reserved: { requests: 1, tokens: 100 },
      submitted: { requests: 0, tokens: 0 },
      settled: { requests: 0, tokens: 0 },
      uncertain: { requests: 0, tokens: 0 },
      released: { requests: 0, tokens: 0 },
      accounted: { requests: 1, tokens: 100 },
      remaining_workspace_requests: null,
      remaining_workspace_tokens: null,
      remaining_global_requests: null,
      remaining_global_tokens: null,
    };
    getMock.mockResolvedValue({ data } as never);
    await expect(getAutomationBudgetSummary(WORKSPACE_A)).resolves.toEqual(data);
  });
});
