import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { PilotStatusCard } from "./PilotStatusCard";

const pilot = {
  id: "pilot-a", workspace_id: "workspace-a", policy_id: "policy-a", telegram_channel_id: "channel-a",
  start_date: "2027-01-04", end_date: "2027-01-05", timezone: "Asia/Jerusalem",
  starts_at: "2027-01-04T08:00:00Z", expires_at: "2027-01-06T08:00:00Z", status: "inactive",
  activated_at: null, closed_at: null, closeout_reason: null, max_slots: 6,
  max_daily_publications: 3, max_total_publications: 6, max_total_runs: 6,
  max_discovery_requests: 6, max_ai_attempts: 6, max_products_per_slot: 20,
  max_ai_tokens_per_attempt: 6000, max_daily_ai_tokens: 18000, max_total_ai_tokens: 36000,
  duplicate_window_days: 7,
  accounting: {
    publication_attempts: 0, confirmed_publications: 0, daily_publication_attempts: {},
    remaining_daily_publications: {}, remaining_total_publications: 6,
    discovery_attempts: 0, remaining_discovery_requests: 6,
    ai_attempts: 0, remaining_ai_attempts: 6, reserved_ai_tokens: 0,
    settled_ai_tokens: 0, uncertain_ai_tokens: null, remaining_daily_ai_tokens: {},
    remaining_total_ai_tokens: 36000,
  },
  slots: Array.from({ length: 6 }, (_, index) => ({
    id: `slot-${index}`, slot_key: `slot-${index}`, local_date: index < 3 ? "2027-01-04" : "2027-01-05",
    local_time: ["10:00", "14:00", "18:00"][index % 3], scheduled_for: "2027-01-04T08:00:00Z",
    status: "scheduled", claimed_at: null, completed_at: null, closeout_reason: null,
    discovery_request_reserved: false, ai_attempt_reserved: false, ai_reserved_tokens: 0,
    publication_attempt_reserved: false,
  })),
};

describe("PilotStatusCard", () => {
  it("shows the inactive contract and all six slots without mutation controls", () => {
    render(<PilotStatusCard pilot={pilot} loading={false} error={false} />);
    expect(screen.getByRole("status")).toHaveTextContent("inactive");
    expect(screen.getByRole("table", { name: "Pilot slots" })).toBeInTheDocument();
    expect(screen.getAllByText("scheduled")).toHaveLength(6);
    expect(screen.getByText(/monitored estimated budget/i)).toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("shows a safe unavailable state", () => {
    render(<PilotStatusCard pilot={undefined} loading={false} error />);
    expect(screen.getByRole("status")).toHaveTextContent("unavailable");
    expect(screen.getByText(/No pilot contract/)).toBeInTheDocument();
  });
});
