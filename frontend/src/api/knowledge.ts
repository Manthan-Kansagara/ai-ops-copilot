import { ApiError, apiRequest } from "@/api/client";
import type {
  AskQuestionResponse,
  ConversationDetailResponse,
  ConversationResponse,
  DocumentResponse,
  DocumentVisibility,
  FeedbackRating,
  KnowledgeSearchResponse,
  PaginatedResponse,
} from "@/api/types";

const rawBaseUrl =
  (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "";
const API_BASE_URL = rawBaseUrl.replace(/\/$/, "");

export function listDocuments(token: string, limit = 50, offset = 0) {
  return apiRequest<PaginatedResponse<DocumentResponse>>(
    `/api/v1/documents?limit=${limit}&offset=${offset}`,
    { token },
  );
}

export async function uploadDocument(
  token: string,
  input: { file: File; title?: string; visibility: DocumentVisibility },
): Promise<DocumentResponse> {
  const formData = new FormData();
  formData.append("file", input.file);
  formData.append("visibility", input.visibility);
  if (input.title?.trim()) {
    formData.append("title", input.title.trim());
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}/api/v1/documents`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
      credentials: "include",
      body: formData,
    });
  } catch {
    throw new ApiError(0, "NETWORK_ERROR", "Unable to reach the server.");
  }

  let parsed: unknown = null;
  try {
    parsed = await response.json();
  } catch {
    // Non-JSON response falls back below.
  }

  if (!response.ok) {
    const err = parsed as {
      error?: { code?: string; message?: string; details?: unknown };
    } | null;
    throw new ApiError(
      response.status,
      err?.error?.code ?? `HTTP_${response.status}`,
      err?.error?.message ?? "Document upload failed.",
      err?.error?.details ?? null,
    );
  }
  return parsed as DocumentResponse;
}

export function updateDocumentVisibility(
  token: string,
  documentId: string,
  visibility: DocumentVisibility,
) {
  return apiRequest<DocumentResponse>(`/api/v1/documents/${documentId}`, {
    method: "PATCH",
    token,
    body: { visibility },
  });
}

export function deleteDocument(token: string, documentId: string) {
  return apiRequest<void>(`/api/v1/documents/${documentId}`, {
    method: "DELETE",
    token,
  });
}

export function listConversations(token: string, limit = 30, offset = 0) {
  return apiRequest<PaginatedResponse<ConversationResponse>>(
    `/api/v1/conversations?limit=${limit}&offset=${offset}`,
    { token },
  );
}

export function createConversation(token: string, title?: string) {
  return apiRequest<ConversationResponse>("/api/v1/conversations", {
    method: "POST",
    token,
    body: title ? { title } : {},
  });
}

export function getConversation(token: string, conversationId: string) {
  return apiRequest<ConversationDetailResponse>(
    `/api/v1/conversations/${conversationId}`,
    {
      token,
    },
  );
}

export function askInConversation(
  token: string,
  conversationId: string,
  question: string,
) {
  return apiRequest<AskQuestionResponse>(
    `/api/v1/conversations/${conversationId}/messages`,
    {
      method: "POST",
      token,
      body: { question },
    },
  );
}

export function submitAnswerFeedback(
  token: string,
  messageId: string,
  rating: FeedbackRating,
) {
  return apiRequest<void>(`/api/v1/messages/${messageId}/feedback`, {
    method: "POST",
    token,
    body: { rating },
  });
}

export function searchSharedKnowledge(
  token: string,
  query: string,
  includeAnswer = true,
) {
  return apiRequest<KnowledgeSearchResponse>("/api/v1/knowledge/search", {
    method: "POST",
    token,
    body: { query, top_k: 5, include_answer: includeAnswer },
  });
}
