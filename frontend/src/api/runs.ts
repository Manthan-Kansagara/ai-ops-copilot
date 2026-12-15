import { apiRequest } from "@/api/client";
import type {
  AuditLogResponse,
  PaginatedResponse,
  RunDetailResponse,
  RunState,
  RunSummaryResponse,
} from "@/api/types";

const rawBaseUrl =
  (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "";
const API_BASE_URL = rawBaseUrl.replace(/\/$/, "");

export function listRuns(token: string, state?: RunState, limit = 30) {
  const params = new URLSearchParams({ limit: String(limit) });
  if (state) params.set("state", state);
  return apiRequest<PaginatedResponse<RunSummaryResponse>>(
    `/api/v1/runs?${params.toString()}`,
    {
      token,
    },
  );
}

export function getRunDetail(token: string, runId: string) {
  return apiRequest<RunDetailResponse>(`/api/v1/runs/${runId}`, { token });
}

export async function createRun(
  token: string,
  input: { input_text: string; ticket_id?: string },
): Promise<RunSummaryResponse> {
  const idempotencyKey = `ui-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
  const response = await fetch(`${API_BASE_URL}/api/v1/runs`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
      "Idempotency-Key": idempotencyKey,
    },
    credentials: "include",
    body: JSON.stringify(input),
  });
  const parsed = await response.json().catch(() => null);
  if (!response.ok) {
    const err = parsed as { error?: { message?: string } } | null;
    throw new Error(err?.error?.message ?? "Failed to launch AI Copilot run.");
  }
  return parsed as RunSummaryResponse;
}

export function approveRun(
  token: string,
  runId: string,
  payload: {
    comment?: string;
    edited_action?: { action_type: string; arguments: Record<string, unknown> };
  },
) {
  return apiRequest<RunSummaryResponse>(`/api/v1/runs/${runId}/approve`, {
    method: "POST",
    token,
    body: payload,
  });
}

export function rejectRun(token: string, runId: string, comment?: string) {
  return apiRequest<RunSummaryResponse>(`/api/v1/runs/${runId}/reject`, {
    method: "POST",
    token,
    body: { comment },
  });
}

export function listRunAudit(token: string, runId: string) {
  return apiRequest<PaginatedResponse<AuditLogResponse>>(
    `/api/v1/runs/${runId}/audit`,
    {
      token,
    },
  );
}
