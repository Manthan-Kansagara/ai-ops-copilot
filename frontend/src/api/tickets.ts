import { ApiError, apiRequest } from "@/api/client";
import type {
  KnowledgeSearchResponse,
  PaginatedResponse,
  TicketActivityResponse,
  TicketCategory,
  TicketCommentResponse,
  TicketDashboardStatsResponse,
  TicketPriority,
  TicketResponse,
  TicketStatus,
  TriageSuggestResponse,
} from "@/api/types";

const rawBaseUrl =
  (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "";
const API_BASE_URL = rawBaseUrl.replace(/\/$/, "");

export interface TicketFilters {
  status?: TicketStatus;
  priority?: TicketPriority;
  assigned_to?: string;
  unassigned?: boolean;
  overdue?: boolean;
  q?: string;
  limit?: number;
  offset?: number;
}

export function listTickets(token: string, filters: TicketFilters = {}) {
  const params = new URLSearchParams();
  if (filters.status) params.set("status", filters.status);
  if (filters.priority) params.set("priority", filters.priority);
  if (filters.assigned_to) params.set("assigned_to", filters.assigned_to);
  if (filters.unassigned) params.set("unassigned", "true");
  if (filters.overdue) params.set("overdue", "true");
  if (filters.q?.trim()) params.set("q", filters.q.trim());
  params.set("limit", String(filters.limit ?? 30));
  params.set("offset", String(filters.offset ?? 0));
  return apiRequest<PaginatedResponse<TicketResponse>>(
    `/api/v1/tickets?${params.toString()}`,
    {
      token,
    },
  );
}

export function createTicket(
  token: string,
  input: {
    title: string;
    description: string;
    category: TicketCategory;
    priority: TicketPriority;
  },
) {
  return apiRequest<TicketResponse>("/api/v1/tickets", {
    method: "POST",
    token,
    body: input,
  });
}

export function updateTicket(
  token: string,
  ticketId: string,
  patch: {
    status?: TicketStatus;
    priority?: TicketPriority;
    category?: TicketCategory;
    assigned_to?: string | null;
  },
) {
  return apiRequest<TicketResponse>(`/api/v1/tickets/${ticketId}`, {
    method: "PATCH",
    token,
    body: patch,
  });
}

export function listTicketComments(token: string, ticketId: string) {
  return apiRequest<PaginatedResponse<TicketCommentResponse>>(
    `/api/v1/tickets/${ticketId}/comments?limit=50`,
    { token },
  );
}

export function addTicketComment(
  token: string,
  ticketId: string,
  input: { body: string; is_internal: boolean },
) {
  return apiRequest<TicketCommentResponse>(
    `/api/v1/tickets/${ticketId}/comments`,
    {
      method: "POST",
      token,
      body: input,
    },
  );
}

export function listTicketActivity(token: string, ticketId: string) {
  return apiRequest<PaginatedResponse<TicketActivityResponse>>(
    `/api/v1/tickets/${ticketId}/activity?limit=50`,
    { token },
  );
}

export function deflectTicketQuery(token: string, query: string) {
  return apiRequest<KnowledgeSearchResponse>("/api/v1/tickets/deflect", {
    method: "POST",
    token,
    body: { query, top_k: 3, include_answer: true },
  });
}

export function suggestTicketTriage(
  token: string,
  input: { title: string; description: string },
) {
  return apiRequest<TriageSuggestResponse>("/api/v1/tickets/triage", {
    method: "POST",
    token,
    body: input,
  });
}

export function fetchDashboardStats(token: string) {
  return apiRequest<TicketDashboardStatsResponse>(
    "/api/v1/tickets/dashboard-stats",
    { token },
  );
}

export async function downloadTicketsCsv(
  token: string,
  filters: TicketFilters = {},
): Promise<string> {
  const params = new URLSearchParams();
  if (filters.overdue) params.set("overdue", "true");
  if (filters.priority) params.set("priority", filters.priority);
  if (filters.q?.trim()) params.set("q", filters.q.trim());

  const response = await fetch(
    `${API_BASE_URL}/api/v1/tickets/export?${params.toString()}`,
    {
      method: "GET",
      headers: { Authorization: `Bearer ${token}` },
      credentials: "include",
    },
  );
  if (!response.ok) {
    throw new ApiError(
      response.status,
      `HTTP_${response.status}`,
      "CSV export failed.",
    );
  }
  return response.text();
}
