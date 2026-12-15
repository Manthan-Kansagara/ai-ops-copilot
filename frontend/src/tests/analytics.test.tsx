import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { vi } from "vitest";

import { AppShell } from "@/components/AppShell";
import { ProtectedRoute } from "@/components/ProtectedRoute";
import { AuthProvider } from "@/hooks/useAuth";
import { AnalyticsPage } from "@/pages/AnalyticsPage";
import { LoginPage } from "@/pages/LoginPage";

function renderAnalyticsPage() {
  window.localStorage.setItem("ai_ops_copilot_has_session", "1");
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <MemoryRouter initialEntries={["/analytics"]}>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route
              path="/analytics"
              element={
                <ProtectedRoute requireAdmin>
                  <AppShell>
                    <AnalyticsPage />
                  </AppShell>
                </ProtectedRoute>
              }
            />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>,
  );
}

describe("Slice 5 operations and eval analytics UI", () => {
  it("renders SLA KPIs, RAG benchmark section, and MCP telemetry flags", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/v1/auth/refresh")) {
        return new Response(
          JSON.stringify({ access_token: "jwt-admin", token_type: "bearer" }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.endsWith("/api/v1/auth/me")) {
        return new Response(
          JSON.stringify({
            id: "11111111-1111-1111-1111-111111111111",
            email: "admin@example.com",
            full_name: "Alex Admin",
            role: "admin",
            is_active: true,
            created_at: "2026-12-15T00:00:00Z",
            updated_at: "2026-12-15T00:00:00Z",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.endsWith("/api/v1/analytics/overview")) {
        return new Response(
          JSON.stringify({
            tickets: {
              total_tickets: 12,
              overdue_tickets: 2,
              sla_compliance_rate: 83.3,
              avg_resolution_hours: 3.4,
              by_status: { open: 4, resolved: 8 },
              by_priority: { urgent: 3, high: 5, medium: 4 },
              by_category: { access: 6, software: 6 },
              created_last_14_days: [{ date: "2026-12-14", count: 4 }],
            },
            agent: {
              total_runs: 7,
              awaiting_approval: 2,
              completed: 4,
              rejected: 1,
              needs_manual_review: 0,
              by_state: { awaiting_approval: 2, completed: 4, rejected: 1 },
            },
            eval_runs: [
              {
                id: "ev-1",
                run_name: "Baseline Vector (600)",
                retrieval_mode: "vector",
                reranker_enabled: false,
                chunk_size_tokens: 600,
                chunk_overlap_tokens: 100,
                total_questions: 45,
                hit_rate_at_k: 0.7143,
                mrr: 0.7143,
                abstention_accuracy: 0.7111,
                created_at: "2026-12-15T01:00:00Z",
              },
              {
                id: "ev-2",
                run_name: "Hybrid RRF (150)",
                retrieval_mode: "hybrid",
                reranker_enabled: false,
                chunk_size_tokens: 150,
                chunk_overlap_tokens: 25,
                total_questions: 45,
                hit_rate_at_k: 1.0,
                mrr: 1.0,
                abstention_accuracy: 0.9778,
                created_at: "2026-12-15T02:00:00Z",
              },
            ],
            observability: {
              langfuse_configured: false,
              langsmith_enabled: false,
              redis_configured: true,
              flashrank_enabled: false,
              mcp_mount_path: "/mcp",
              mcp_tool_count: 5,
            },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response("{}", { status: 404 });
    });

    renderAnalyticsPage();

    expect(await screen.findByText("83.3%")).toBeInTheDocument();
    expect(screen.getByText("12")).toBeInTheDocument();
    expect(screen.getByText("5 tools active")).toBeInTheDocument();
    expect(
      screen.getByText(/High-Speed Caching & Rate Limits/i),
    ).toBeInTheDocument();
  });

  it("shows error state when analytics overview fails to load", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/v1/auth/refresh")) {
        return new Response(
          JSON.stringify({ access_token: "jwt-admin", token_type: "bearer" }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.endsWith("/api/v1/auth/me")) {
        return new Response(
          JSON.stringify({
            id: "11111111-1111-1111-1111-111111111111",
            email: "admin@example.com",
            full_name: "Alex Admin",
            role: "admin",
            is_active: true,
            created_at: "2026-12-15T00:00:00Z",
            updated_at: "2026-12-15T00:00:00Z",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(
        JSON.stringify({ error: { code: "SERVER_ERROR", message: "Down" } }),
        { status: 500, headers: { "Content-Type": "application/json" } },
      );
    });

    renderAnalyticsPage();

    expect(
      await screen.findByText(/Failed to load analytics overview/i),
    ).toBeInTheDocument();
  });
});
