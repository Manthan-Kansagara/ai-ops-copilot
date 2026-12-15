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

export type RunState =
  | "received"
  | "classified"
  | "gathering"
  | "proposed"
  | "awaiting_approval"
  | "approved"
  | "rejected"
  | "executing"
  | "completed"
  | "failed"
  | "needs_manual_review";

export interface ToolCallResponse {
  id: string;
  run_id: string;
  tool_name: string;
  input: Record<string, unknown>;
  output: Record<string, unknown> | null;
  status: string;
  error_message: string | null;
  duration_ms: number | null;
  attempt: number;
  created_at: string;
}

export interface ApprovalResponse {
  id: string;
  run_id: string;
  reviewer_id: string;
  decision: string;
  comment: string | null;
  edited_action: Record<string, unknown> | null;
  decided_at: string;
}

export interface ExecutionResponse {
  id: string;
  run_id: string;
  action_type: string;
  payload: Record<string, unknown>;
  execution_key: string;
  status: string;
  result: Record<string, unknown> | null;
  executed_at: string;
}

export interface RunSummaryResponse {
  id: string;
  requester_id: string;
  ticket_id: string | null;
  input_text: string;
  state: RunState;
  classification: Record<string, unknown> | null;
  proposed_action: Record<string, unknown> | null;
  final_action: Record<string, unknown> | null;
  idempotency_key: string;
  failure_reason: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface RunDetailResponse extends RunSummaryResponse {
  gathered_context: Record<string, unknown> | null;
  tool_calls: ToolCallResponse[];
  approval: ApprovalResponse | null;
  execution: ExecutionResponse | null;
}

export interface AuditLogResponse {
  id: string;
  run_id: string;
  actor_type: "system" | "model" | "user";
  actor_id: string | null;
  event: string;
  details: Record<string, unknown>;
  created_at: string;
}

export interface EvalRunMetricResponse {
  id: string;
  run_name: string;
  retrieval_mode: string;
  reranker_enabled: boolean;
  chunk_size_tokens: number;
  chunk_overlap_tokens: number;
  total_questions: number;
  hit_rate_at_k: number;
  mrr: number;
  abstention_accuracy: number;
  created_at: string;
}

export interface AgentMetricsResponse {
  total_runs: number;
  awaiting_approval: number;
  completed: number;
  rejected: number;
  needs_manual_review: number;
  by_state: Record<string, number>;
}

export interface ObservabilityStatusResponse {
  langfuse_configured: boolean;
  langsmith_enabled: boolean;
  redis_configured: boolean;
  flashrank_enabled: boolean;
  mcp_mount_path: string;
  mcp_tool_count: number;
}

export interface AnalyticsOverviewResponse {
  tickets: TicketDashboardStatsResponse;
  agent: AgentMetricsResponse;
  eval_runs: EvalRunMetricResponse[];
  observability: ObservabilityStatusResponse;
}
