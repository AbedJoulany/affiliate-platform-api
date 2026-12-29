"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useActiveWorkspaceId, workspaceScopedQueryKey } from "@/lib/workspace";
import type { ApiError } from "@/services/api-client";
import {
  getAutomationBudgetSummary,
  getAutomationPilot,
  configureAutomationPilot,
  validateAutomationPilot,
  armAutomationPilot,
  cancelAutomationPilot,
  emergencyStopAutomationPilot,
  closeoutAutomationPilot,
  getAutomationReservation,
  getAutomationRun,
  listAutomationAuditEvents,
  listAutomationReservations,
  listAutomationRuns,
  listUnresolvedTelegramAttempts,
  releaseAutomationReservation,
  reviewAutomationReservation,
  resolveTelegramAttempt,
} from "../api/operations.api";
import type {
  AuditQuery,
  AutomationAuditEvent,
  AutomationBudgetSummary,
  AutomationPilot,
  AutomationPilotActionRequest,
  AutomationPilotConfigureRequest,
  AutomationPilotValidation,
  AutomationReservation,
  AutomationRun,
  Paginated,
  ReleaseRequest,
  ReservationQuery,
  ReviewRequest,
  RunQuery,
  TelegramAttempt,
} from "../types/operations";

export const automationOperationsKey = (
  workspaceId: string,
  ...parts: unknown[]
) => workspaceScopedQueryKey("automation", workspaceId, "operations", ...parts);

export function useAutomationBudgetSummary() {
  const workspaceId = useActiveWorkspaceId();
  return useQuery<AutomationBudgetSummary, ApiError>({
    queryKey: workspaceId
      ? automationOperationsKey(workspaceId, "budget")
      : ["automation", "none", "operations", "budget"],
    queryFn: () => getAutomationBudgetSummary(workspaceId as string),
    enabled: Boolean(workspaceId),
    retry: false,
  });
}

export function useAutomationPilot() {
  const workspaceId = useActiveWorkspaceId();
  return useQuery<AutomationPilot, ApiError>({
    queryKey: workspaceId
      ? automationOperationsKey(workspaceId, "pilot")
      : ["automation", "none", "operations", "pilot"],
    queryFn: () => getAutomationPilot(workspaceId as string),
    enabled: Boolean(workspaceId),
    retry: false,
  });
}

export function useAutomationRuns(query: RunQuery, enabled = true) {
  const workspaceId = useActiveWorkspaceId();
  return useQuery<Paginated<AutomationRun>, ApiError>({
    queryKey: workspaceId
      ? automationOperationsKey(workspaceId, "runs", query)
      : ["automation", "none", "operations", "runs", query],
    queryFn: () => listAutomationRuns(workspaceId as string, query),
    enabled: Boolean(workspaceId) && enabled,
    retry: false,
  });
}

function usePilotMutation<TPayload, TResult>(
  mutationFn: (workspaceId: string, payload: TPayload) => Promise<TResult>,
) {
  const client = useQueryClient();
  const workspaceId = useActiveWorkspaceId();
  return useMutation<TResult, ApiError, TPayload>({
    mutationFn: (payload) => {
      if (!workspaceId) throw new Error("No active workspace");
      return mutationFn(workspaceId, payload);
    },
    onSuccess: () => {
      if (workspaceId)
        void client.invalidateQueries({
          queryKey: automationOperationsKey(workspaceId, "pilot"),
        });
    },
    retry: false,
  });
}

export function useConfigureAutomationPilot() {
  return usePilotMutation<AutomationPilotConfigureRequest, AutomationPilot>(
    configureAutomationPilot,
  );
}

export function useValidateAutomationPilot() {
  const client = useQueryClient();
  const workspaceId = useActiveWorkspaceId();
  return useMutation<AutomationPilotValidation, ApiError>({
    mutationFn: () => {
      if (!workspaceId) throw new Error("No active workspace");
      return validateAutomationPilot(workspaceId);
    },
    onSuccess: () => {
      if (workspaceId)
        void client.invalidateQueries({
          queryKey: automationOperationsKey(workspaceId, "pilot"),
        });
    },
    retry: false,
  });
}

export function useArmAutomationPilot() {
  return usePilotMutation<AutomationPilotActionRequest, AutomationPilot>(
    armAutomationPilot,
  );
}

export function useCancelAutomationPilot() {
  return usePilotMutation<AutomationPilotActionRequest, AutomationPilot>(
    cancelAutomationPilot,
  );
}

export function useEmergencyStopAutomationPilot() {
  return usePilotMutation<AutomationPilotActionRequest, AutomationPilot>(
    emergencyStopAutomationPilot,
  );
}

export function useCloseoutAutomationPilot() {
  return usePilotMutation<AutomationPilotActionRequest, AutomationPilot>(
    closeoutAutomationPilot,
  );
}

export function useAutomationRun(runId: string | null) {
  const workspaceId = useActiveWorkspaceId();
  return useQuery<AutomationRun, ApiError>({
    queryKey:
      workspaceId && runId
        ? automationOperationsKey(workspaceId, "run", runId)
        : ["automation", "none", "operations", "run", runId],
    queryFn: () => getAutomationRun(workspaceId as string, runId as string),
    enabled: Boolean(workspaceId && runId),
    retry: false,
  });
}

export function useAutomationReservations(
  query: ReservationQuery,
  enabled = true,
) {
  const workspaceId = useActiveWorkspaceId();
  return useQuery<Paginated<AutomationReservation>, ApiError>({
    queryKey: workspaceId
      ? automationOperationsKey(workspaceId, "reservations", query)
      : ["automation", "none", "operations", "reservations", query],
    queryFn: () => listAutomationReservations(workspaceId as string, query),
    enabled: Boolean(workspaceId) && enabled,
    retry: false,
  });
}

export function useAutomationReservation(reservationId: string | null) {
  const workspaceId = useActiveWorkspaceId();
  return useQuery<AutomationReservation, ApiError>({
    queryKey:
      workspaceId && reservationId
        ? automationOperationsKey(workspaceId, "reservation", reservationId)
        : ["automation", "none", "operations", "reservation", reservationId],
    queryFn: () =>
      getAutomationReservation(workspaceId as string, reservationId as string),
    enabled: Boolean(workspaceId && reservationId),
    retry: false,
  });
}

export function useAutomationAuditEvents(query: AuditQuery, enabled = true) {
  const workspaceId = useActiveWorkspaceId();
  return useQuery<Paginated<AutomationAuditEvent>, ApiError>({
    queryKey: workspaceId
      ? automationOperationsKey(workspaceId, "audit", query)
      : ["automation", "none", "operations", "audit", query],
    queryFn: () => listAutomationAuditEvents(workspaceId as string, query),
    enabled: Boolean(workspaceId) && enabled,
    retry: false,
  });
}

export function useUnresolvedTelegramAttempts(enabled = true) {
  const workspaceId = useActiveWorkspaceId();
  return useQuery<TelegramAttempt[], ApiError>({
    queryKey: workspaceId
      ? automationOperationsKey(workspaceId, "telegram-unresolved")
      : ["automation", "none", "operations", "telegram-unresolved"],
    queryFn: () => listUnresolvedTelegramAttempts(workspaceId as string),
    enabled: Boolean(workspaceId) && enabled,
    retry: false,
  });
}

export function useResolveTelegramAttempt() {
  const client = useQueryClient();
  return useMutation<
    void,
    ApiError,
    {
      workspaceId: string;
      attemptId: string;
      payload: {
        outcome: "confirmed_delivered" | "confirmed_not_delivered";
        reason: string;
        evidence_note?: string;
      };
    }
  >({
    mutationFn: ({ workspaceId, attemptId, payload }) =>
      resolveTelegramAttempt(workspaceId, attemptId, payload),
    onSuccess: (_data, variables) =>
      client.invalidateQueries({
        queryKey: automationOperationsKey(
          variables.workspaceId,
          "telegram-unresolved",
        ),
      }),
  });
}

export function useReleaseAutomationReservation() {
  return useMutation<
    AutomationReservation,
    ApiError,
    { workspaceId: string; reservationId: string; payload: ReleaseRequest }
  >({
    mutationFn: ({ workspaceId, reservationId, payload }) =>
      releaseAutomationReservation(workspaceId, reservationId, payload),
    retry: false,
  });
}

export function useReviewAutomationReservation() {
  return useMutation<
    AutomationReservation,
    ApiError,
    { workspaceId: string; reservationId: string; payload: ReviewRequest }
  >({
    mutationFn: ({ workspaceId, reservationId, payload }) =>
      reviewAutomationReservation(workspaceId, reservationId, payload),
    retry: false,
  });
}

export function useRefreshAutomationOperations(workspaceId: string | null) {
  const client = useQueryClient();
  return () =>
    workspaceId
      ? client.invalidateQueries({
          queryKey: automationOperationsKey(workspaceId),
        })
      : Promise.resolve();
}
