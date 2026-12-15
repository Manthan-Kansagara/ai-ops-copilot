export type UserRole = "user" | "reviewer" | "admin";

export interface ApiErrorEnvelope {
  error?: {
    code?: string;
    message?: string;
    details?: unknown;
  };
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface UserResponse {
  id: string;
  email: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface LoginInput {
  email: string;
  password: string;
}

export interface RegisterInput {
  email: string;
  full_name: string;
  password: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
}

export type DocumentStatus = "processing" | "ready" | "failed";
export type DocumentVisibility = "private" | "shared";

export interface DocumentResponse {
  id: string;
  owner_id: string;
  title: string;
  original_filename: string;
  file_type: string;
  file_size: number;
  file_hash: string;
  status: DocumentStatus;
  error_message: string | null;
  visibility: DocumentVisibility;
  page_count: number | null;
  created_at: string;
  updated_at: string;
}

export interface CitationItem {
  index: number;
  chunk_id: string;
  document_id: string;
  document_title: string;
  page_number: number | null;
  snippet: string;
  score: number;
}

export type FeedbackRating = "up" | "down";

export interface MessageResponse {
  id: string;
  conversation_id: string;
  role: "user" | "assistant";
  content: string;
  citations: CitationItem[];
  closest_sources: CitationItem[];
  abstained: boolean;
  latency_ms: number | null;
  user_feedback: FeedbackRating | null;
  created_at: string;
}

export interface ConversationResponse {
  id: string;
  user_id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface ConversationDetailResponse extends ConversationResponse {
  messages: MessageResponse[];
}

export interface AskQuestionResponse {
  conversation: ConversationResponse;
  user_message: MessageResponse;
  assistant_message: MessageResponse;
}

export interface KnowledgeSearchResponse {
  query: string;
  abstained: boolean;
  answer: string | null;
  citations: CitationItem[];
  latency_ms: number;
}

export type TicketCategory =
  "hardware" | "software" | "access" | "network" | "billing" | "other";
export type TicketPriority = "low" | "medium" | "high" | "urgent";
export type TicketStatus = "open" | "in_progress" | "resolved" | "closed";

export interface TicketResponse {
  id: string;
  title: string;
  description: string;
  category: TicketCategory;
  priority: TicketPriority;
  status: TicketStatus;
  created_by: string;
  assigned_to: string | null;
  resolved_at: string | null;
  due_at: string;
  is_overdue: boolean;
  created_at: string;
  updated_at: string;
}

export interface TicketCommentResponse {
  id: string;
  ticket_id: string;
  author_id: string;
  author: { id: string; full_name: string; role: string };
  body: string;
  is_internal: boolean;
  created_at: string;
  updated_at: string;
}

export interface TicketActivityResponse {
  id: string;
  ticket_id: string;
  actor_id: string;
  actor: { id: string; full_name: string; role: string };
  action: string;
  details: Record<string, unknown>;
  created_at: string;
}

export interface TriageSuggestResponse {
  category: TicketCategory;
  priority: TicketPriority;
  summary: string;
}

export interface TicketDashboardStatsResponse {
  total_tickets: number;
  overdue_tickets: number;
  sla_compliance_rate: number;
  avg_resolution_hours: number | null;
  by_status: Record<string, number>;
  by_priority: Record<string, number>;
  by_category: Record<string, number>;
  created_last_14_days: Array<{ date: string; count: number }>;
}
