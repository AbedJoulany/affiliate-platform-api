"use client";

import { useEffect, useState } from "react";
import { Card } from "@/components/ui/primitives";
import { getApiErrorMessage, type ApiError } from "@/services/api-client";
import { useActiveWorkspaceId } from "@/lib/workspace";
import { useChannels } from "@/features/channels/hooks/useChannels";
import { useAutomationPolicy } from "../hooks/useAutomationPolicy";
import {
  useArmAutomationPilot,
  useCancelAutomationPilot,
  useConfigureAutomationPilot,
  useCloseoutAutomationPilot,
  useEmergencyStopAutomationPilot,
  useValidateAutomationPilot,
} from "../hooks/useAutomationOperations";
import type {
  AutomationPilot,
  PilotEligibilityMode,
} from "../types/operations";

type PilotLifecyclePanelProps = {
  pilot: AutomationPilot | undefined;
  loading: boolean;
  error: ApiError | null;
};

function idempotencyKey(): string {
  return (
    globalThis.crypto?.randomUUID?.() ??
    `pilot-${Date.now()}-${Math.random().toString(16).slice(2)}`
  );
}

function promptReason(message: string): string | null {
  const value = window.prompt(message, "Owner-approved pilot operation");
  return value?.trim() || null;
}

export function PilotLifecyclePanel({
  pilot,
  loading,
  error,
}: PilotLifecyclePanelProps) {
  const workspaceId = useActiveWorkspaceId();
  const policy = useAutomationPolicy();
  const channels = useChannels();
  const configure = useConfigureAutomationPilot();
  const validate = useValidateAutomationPilot();
  const arm = useArmAutomationPilot();
  const cancel = useCancelAutomationPilot();
  const emergencyStop = useEmergencyStopAutomationPilot();
  const closeout = useCloseoutAutomationPilot();
  const [startDate, setStartDate] = useState("");
  const [channelId, setChannelId] = useState("");
  const [eligibilityMode, setEligibilityMode] = useState<PilotEligibilityMode>(
    "owner_cost_acceptance",
  );
  const [costNote, setCostNote] = useState("");
  const [costAccepted, setCostAccepted] = useState(false);
  const [editing, setEditing] = useState(false);

  useEffect(() => {
    if (!channelId && policy.data?.destination?.channel_id) {
      setChannelId(policy.data.destination.channel_id);
    }
  }, [channelId, policy.data?.destination?.channel_id]);

  if (loading) {
    return <Card aria-label="Pilot lifecycle">Loading pilot lifecycle…</Card>;
  }

  if (error && error.status !== 404) {
    return (
      <Card
        aria-label="Pilot lifecycle"
        className="border-red-500/30 bg-red-500/5"
      >
        Unable to load the pilot lifecycle:{" "}
        {getApiErrorMessage(error, "request failed")}
      </Card>
    );
  }

  const activeChannels = (channels.data?.items ?? []).filter(
    (channel) => channel.is_active && channel.can_post_messages,
  );
  const policyId = policy.data?.id ?? "";
  const isOwnerCost = eligibilityMode === "owner_cost_acceptance";
  const busy =
    configure.isPending ||
    validate.isPending ||
    arm.isPending ||
    cancel.isPending ||
    emergencyStop.isPending ||
    closeout.isPending;

  async function handleConfigure() {
    if (
      !workspaceId ||
      !policyId ||
      !channelId ||
      !startDate ||
      (isOwnerCost && (!costAccepted || !costNote.trim()))
    )
      return;
    await configure.mutateAsync({
      policy_id: policyId,
      telegram_channel_id: channelId,
      start_date: startDate,
      eligibility_mode: eligibilityMode,
      ...(isOwnerCost ? { cost_authorization_note: costNote.trim() } : {}),
      idempotency_key: idempotencyKey(),
    });
    setEditing(false);
  }

  async function handleArm() {
    const reason = promptReason("Reason for arming the bounded pilot:");
    if (!reason) return;
    await arm.mutateAsync({ reason, idempotency_key: idempotencyKey() });
  }

  async function handleCancel() {
    const reason = promptReason("Reason for cancelling the pilot:");
    if (!reason) return;
    await cancel.mutateAsync({ reason, idempotency_key: idempotencyKey() });
  }

  async function handleEmergencyStop() {
    if (!window.confirm("Stop the pilot and cancel all not-yet-started slots?"))
      return;
    const reason = promptReason("Reason for the emergency stop:");
    if (!reason) return;
    await emergencyStop.mutateAsync({
      reason,
      idempotency_key: idempotencyKey(),
    });
  }

  async function handleCloseout() {
    const reason = promptReason("Reason for closing out the expired pilot:");
    if (!reason) return;
    await closeout.mutateAsync({ reason, idempotency_key: idempotencyKey() });
  }

  function beginEditing() {
    if (!pilot) return;
    setStartDate(pilot.start_date);
    setChannelId(pilot.telegram_channel_id);
    setEligibilityMode(pilot.eligibility_mode);
    setCostNote(pilot.cost_authorization_note ?? "");
    setCostAccepted(pilot.eligibility_mode === "owner_cost_acceptance");
    setEditing(true);
  }

  const actionError =
    configure.error ??
    validate.error ??
    arm.error ??
    cancel.error ??
    emergencyStop.error ??
    closeout.error;

  return (
    <Card
      aria-label="Pilot lifecycle"
      className="border-blue-500/30 bg-blue-500/5"
    >
      <div className="flex items-start justify-between gap-3">
        <div>
          <h2 className="font-semibold">Pilot lifecycle</h2>
          <p className="mt-1 text-sm text-muted-foreground">
            Explicit owner controls for one bounded, inactive-by-default 12-hour
            pilot. No action here starts Beat or opens the global execution
            gate.
          </p>
        </div>
        <span
          className="rounded-md border border-border px-2 py-1 text-xs"
          role="status"
        >
          {pilot?.lifecycle_state ?? "not configured"}
        </span>
      </div>

      {!pilot || editing ? (
        <div className="mt-4 space-y-4">
          <div className="grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-4">
            <div>
              <span className="text-muted-foreground">Window</span>
              <br />
              06:00–18:00 Asia/Jerusalem
            </div>
            <div>
              <span className="text-muted-foreground">Slots</span>
              <br />8 every 90 minutes
            </div>
            <div>
              <span className="text-muted-foreground">AI budget</span>
              <br />
              6,000 per attempt / 48,000 total
            </div>
            <div>
              <span className="text-muted-foreground">Retries</span>
              <br />0 external retries
            </div>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="grid gap-1 text-sm">
              Pilot date (unassigned until set)
              <input
                type="date"
                value={startDate}
                onChange={(event) => setStartDate(event.target.value)}
                className="rounded-md border border-border bg-background px-3 py-2"
              />
            </label>
            <label className="grid gap-1 text-sm">
              Telegram destination
              <select
                value={channelId}
                onChange={(event) => setChannelId(event.target.value)}
                className="rounded-md border border-border bg-background px-3 py-2"
                disabled={channels.isPending}
              >
                <option value="">Select an active channel</option>
                {activeChannels.map((channel) => (
                  <option key={channel.id} value={channel.id}>
                    {channel.title ||
                      channel.username ||
                      channel.telegram_channel_id}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <label className="grid gap-1 text-sm">
            AI eligibility
            <select
              value={eligibilityMode}
              onChange={(event) =>
                setEligibilityMode(event.target.value as PilotEligibilityMode)
              }
              className="rounded-md border border-border bg-background px-3 py-2"
            >
              <option value="owner_cost_acceptance">
                Bounded owner cost acceptance
              </option>
              <option value="verified_free_tier">
                Verified free tier evidence
              </option>
            </select>
          </label>
          {isOwnerCost ? (
            <>
              <label className="grid gap-1 text-sm">
                Cost authorization note
                <textarea
                  value={costNote}
                  onChange={(event) => setCostNote(event.target.value)}
                  maxLength={1000}
                  rows={3}
                  className="rounded-md border border-border bg-background px-3 py-2"
                  placeholder="Record the bounded owner decision and limits."
                />
              </label>
              <label className="flex items-start gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={costAccepted}
                  onChange={(event) => setCostAccepted(event.target.checked)}
                  className="mt-1"
                />{" "}
                I accept only the displayed bounded limits; this is not a claim
                of free-tier eligibility.
              </label>
            </>
          ) : (
            <p className="text-sm text-muted-foreground">
              Verified free-tier evidence must already be configured on the
              server; this form never asserts it.
            </p>
          )}
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              disabled={
                busy ||
                !policyId ||
                !channelId ||
                !startDate ||
                (isOwnerCost && (!costAccepted || !costNote.trim()))
              }
              onClick={() => void handleConfigure()}
              className="rounded-md bg-primary px-4 py-2 text-sm text-primary-foreground disabled:cursor-not-allowed disabled:opacity-50"
            >
              {pilot ? "Update inactive pilot" : "Configure inactive pilot"}
            </button>
            {pilot ? (
              <button
                type="button"
                disabled={busy}
                onClick={() => setEditing(false)}
                className="rounded-md border border-border px-4 py-2 text-sm disabled:opacity-50"
              >
                Keep current configuration
              </button>
            ) : null}
          </div>
          {!policyId ? (
            <p className="text-sm text-amber-700">
              Configure the matching daily Telegram/Gemini/Arabic policy first.
            </p>
          ) : null}
        </div>
      ) : (
        <div className="mt-4 space-y-4">
          <div className="grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-4">
            <div>
              <span className="text-muted-foreground">Date</span>
              <br />
              {pilot.start_date}
            </div>
            <div>
              <span className="text-muted-foreground">Eligibility</span>
              <br />
              {pilot.eligibility_mode}
            </div>
            <div>
              <span className="text-muted-foreground">Window</span>
              <br />
              06:00–18:00 Asia/Jerusalem
            </div>
            <div>
              <span className="text-muted-foreground">Limits</span>
              <br />8 slots / 48,000 tokens
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            {pilot.lifecycle_state === "configured" ? (
              <button
                type="button"
                disabled={busy}
                onClick={beginEditing}
                className="rounded-md border border-border px-3 py-2 text-sm disabled:opacity-50"
              >
                Edit configuration
              </button>
            ) : null}
            <button
              type="button"
              disabled={busy}
              onClick={() => void validate.mutateAsync()}
              className="rounded-md border border-border px-3 py-2 text-sm disabled:opacity-50"
            >
              Validate contract
            </button>
            {pilot.lifecycle_state === "configured" ||
            pilot.lifecycle_state === "armed" ? (
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleArm()}
                className="rounded-md bg-primary px-3 py-2 text-sm text-primary-foreground disabled:opacity-50"
              >
                Arm pilot
              </button>
            ) : null}
            {pilot.lifecycle_state === "configured" ||
            pilot.lifecycle_state === "armed" ? (
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleCancel()}
                className="rounded-md border border-border px-3 py-2 text-sm disabled:opacity-50"
              >
                Cancel
              </button>
            ) : null}
            {!["closed", "failed"].includes(pilot.lifecycle_state) ? (
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleEmergencyStop()}
                className="rounded-md border border-red-500/50 px-3 py-2 text-sm text-red-700 disabled:opacity-50"
              >
                Emergency stop
              </button>
            ) : null}
            {new Date(pilot.expires_at).getTime() <= Date.now() &&
            pilot.lifecycle_state !== "closed" ? (
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleCloseout()}
                className="rounded-md border border-border px-3 py-2 text-sm disabled:opacity-50"
              >
                Close out expired pilot
              </button>
            ) : null}
          </div>
          {validate.data ? (
            <div
              className={
                validate.data.valid
                  ? "text-sm text-green-700"
                  : "text-sm text-red-700"
              }
            >
              {validate.data.valid
                ? "Contract validation passed."
                : `Blocked: ${validate.data.blockers.join(", ")}`}{" "}
              {validate.data.warnings.length
                ? `Warnings: ${validate.data.warnings.join(", ")}`
                : ""}
            </div>
          ) : null}
        </div>
      )}
      {actionError ? (
        <p className="mt-3 text-sm text-red-700">
          {getApiErrorMessage(actionError, "Pilot operation failed")}
        </p>
      ) : null}
    </Card>
  );
}
