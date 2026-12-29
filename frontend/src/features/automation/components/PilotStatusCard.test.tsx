import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { PilotStatusCard } from "./PilotStatusCard";
import type { AutomationPilot } from "../types/operations";

const pilot: AutomationPilot = {
  id: "pilot-a",
  workspace_id: "workspace-a",
  policy_id: "policy-a",
  telegram_channel_id: "channel-a",
  start_date: "2027-01-04",
  end_date: "2027-01-04",
  timezone: "Asia/Jerusalem",
  starts_at: "2027-01-04T04:00:00Z",
  expires_at: "2027-01-04T16:00:00Z",
  status: "inactive",
  lifecycle_state: "configured",
  eligibility_mode: "verified_free_tier",
  cost_authorized_by_id: null,
  cost_authorized_at: null,
  cost_authorized_limits: null,
  cost_authorization_note: null,
  activated_at: null,
  closed_at: null,
  closeout_reason: null,
  max_slots: 8,
  max_daily_publications: 8,
  max_total_publications: 8,
  max_total_runs: 8,
  max_discovery_requests: 8,
  max_ai_attempts: 8,
  max_products_per_slot: 1,
  max_ai_tokens_per_attempt: 6000,
  max_daily_ai_tokens: 48000,
  max_total_ai_tokens: 48000,
  duplicate_window_days: 7,
  accounting: {
    publication_attempts: 0,
    confirmed_publications: 0,
    daily_publication_attempts: {},
    remaining_daily_publications: {},
    remaining_total_publications: 8,
    discovery_attempts: 0,
    remaining_discovery_requests: 8,
    ai_attempts: 0,
    remaining_ai_attempts: 8,
    reserved_ai_tokens: 0,
    settled_ai_tokens: 0,
    uncertain_ai_tokens: null,
    remaining_daily_ai_tokens: {},
    remaining_total_ai_tokens: 48000,
  },
  slots: Array.from({ length: 8 }, (_, index) => ({
    id: `slot-${index}`,
    slot_key: `slot-${index}`,
    local_date: "2027-01-04",
    local_time: [
      "06:00",
      "07:30",
      "09:00",
      "10:30",
      "12:00",
      "13:30",
      "15:00",
      "16:30",
    ][index],
    scheduled_for: "2027-01-04T04:00:00Z",
    status: "scheduled",
    claimed_at: null,
    completed_at: null,
    closeout_reason: null,
    discovery_request_reserved: false,
    ai_attempt_reserved: false,
    ai_reserved_tokens: 0,
    publication_attempt_reserved: false,
  })),
};

describe("PilotStatusCard", () => {
  it("shows the inactive contract and all eight slots without mutation controls", () => {
    render(<PilotStatusCard pilot={pilot} loading={false} error={false} />);
    expect(screen.getByRole("status")).toHaveTextContent("configured");
    expect(
      screen.getByRole("table", { name: "Pilot slots" }),
    ).toBeInTheDocument();
    expect(screen.getAllByText("scheduled")).toHaveLength(8);
    expect(screen.getByText(/monitored estimated budget/i)).toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("shows a safe unavailable state", () => {
    render(<PilotStatusCard pilot={undefined} loading={false} error />);
    expect(screen.getByRole("status")).toHaveTextContent("unavailable");
    expect(screen.getByText(/No pilot contract/)).toBeInTheDocument();
  });
});
