import { apiClient } from "@/services/api-client";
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

function queryParams<T extends object>(query: T): T {
  return Object.fromEntries(
    Object.entries(query).filter(
      ([, value]) => value !== undefined && value !== "",
    ),
  ) as T;
}

export async function getAutomationBudgetSummary(
  workspaceId: string,
): Promise<AutomationBudgetSummary> {
  const { data } = await apiClient.get<AutomationBudgetSummary>(
    "/automation/ai-budget/summary",
    {
      workspaceId,
    },
  );
  return data;
}

export async function getAutomationPilot(
  workspaceId: string,
): Promise<AutomationPilot> {
  const { data } = await apiClient.get<AutomationPilot>("/automation/pilot", {
    workspaceId,
  });
  return data;
}

export async function configureAutomationPilot(
  workspaceId: string,
  payload: AutomationPilotConfigureRequest,
): Promise<AutomationPilot> {
  const { data } = await apiClient.post<AutomationPilot>(
    "/automation/pilot",
    payload,
    { workspaceId },
  );
  return data;
}

export async function validateAutomationPilot(
  workspaceId: string,
): Promise<AutomationPilotValidation> {
  const { data } = await apiClient.post<AutomationPilotValidation>(
    "/automation/pilot/validate",
    undefined,
    { workspaceId },
  );
  return data;
}

export async function armAutomationPilot(
  workspaceId: string,
  payload: AutomationPilotActionRequest,
): Promise<AutomationPilot> {
  const { data } = await apiClient.post<AutomationPilot>(
    "/automation/pilot/arm",
    payload,
    { workspaceId },
  );
  return data;
}

export async function cancelAutomationPilot(
  workspaceId: string,
  payload: AutomationPilotActionRequest,
): Promise<AutomationPilot> {
  const { data } = await apiClient.post<AutomationPilot>(
    "/automation/pilot/cancel",
    payload,
    { workspaceId },
  );
  return data;
}

export async function emergencyStopAutomationPilot(
  workspaceId: string,
  payload: AutomationPilotActionRequest,
): Promise<AutomationPilot> {
  const { data } = await apiClient.post<AutomationPilot>(
    "/automation/pilot/emergency-stop",
    payload,
    { workspaceId },
  );
  return data;
}

export async function closeoutAutomationPilot(
  workspaceId: string,
  payload: AutomationPilotActionRequest,
): Promise<AutomationPilot> {
  const { data } = await apiClient.post<AutomationPilot>(
    "/automation/pilot/closeout",
    payload,
    { workspaceId },
  );
  return data;
}

export async function listAutomationRuns(
  workspaceId: string,
  query: RunQuery,
): Promise<Paginated<AutomationRun>> {
  const { data } = await apiClient.get<Paginated<AutomationRun>>(
    "/automation/runs",
    {
      workspaceId,
      params: queryParams(query),
    },
  );
  return data;
}

export async function getAutomationRun(
  workspaceId: string,
  runId: string,
  page = 1,
  pageSize = 25,
): Promise<AutomationRun> {
  const { data } = await apiClient.get<AutomationRun>(
    `/automation/runs/${runId}`,
    {
      workspaceId,
      params: { item_page: page, item_page_size: pageSize },
    },
  );
  return data;
}

export async function listAutomationReservations(
  workspaceId: string,
  query: ReservationQuery,
): Promise<Paginated<AutomationReservation>> {
  const { data } = await apiClient.get<Paginated<AutomationReservation>>(
    "/automation/ai-reservations",
    {
      workspaceId,
      params: queryParams(query),
    },
  );
  return data;
}

export async function getAutomationReservation(
  workspaceId: string,
  reservationId: string,
): Promise<AutomationReservation> {
  const { data } = await apiClient.get<AutomationReservation>(
    `/automation/ai-reservations/${reservationId}`,
    {
      workspaceId,
    },
  );
  return data;
}

export async function releaseAutomationReservation(
  workspaceId: string,
  reservationId: string,
  payload: ReleaseRequest,
): Promise<AutomationReservation> {
  const { data } = await apiClient.post<AutomationReservation>(
    `/automation/ai-reservations/${reservationId}/release`,
    payload,
    { workspaceId },
  );
  return data;
}

export async function reviewAutomationReservation(
  workspaceId: string,
  reservationId: string,
  payload: ReviewRequest,
): Promise<AutomationReservation> {
  const { data } = await apiClient.post<AutomationReservation>(
    `/automation/ai-reservations/${reservationId}/review`,
    payload,
    { workspaceId },
  );
  return data;
}

export async function listAutomationAuditEvents(
  workspaceId: string,
  query: AuditQuery,
): Promise<Paginated<AutomationAuditEvent>> {
  const { data } = await apiClient.get<Paginated<AutomationAuditEvent>>(
    "/automation/audit-events",
    {
      workspaceId,
      params: queryParams(query),
    },
  );
  return data;
}

export async function listUnresolvedTelegramAttempts(
  workspaceId: string,
): Promise<TelegramAttempt[]> {
  const { data } = await apiClient.get<TelegramAttempt[]>(
    "/automation/telegram-attempts/unresolved",
    { workspaceId },
  );
  return data;
}

export async function resolveTelegramAttempt(
  workspaceId: string,
  attemptId: string,
  payload: {
    outcome: "confirmed_delivered" | "confirmed_not_delivered";
    reason: string;
    evidence_note?: string;
  },
): Promise<void> {
  await apiClient.post(
    `/automation/telegram-attempts/${attemptId}/resolve`,
    payload,
    { workspaceId },
  );
}
