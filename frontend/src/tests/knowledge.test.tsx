import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { vi } from "vitest";

import { AppShell } from "@/components/AppShell";
import { ProtectedRoute } from "@/components/ProtectedRoute";
import { AuthProvider } from "@/hooks/useAuth";
import { KnowledgePage } from "@/pages/KnowledgePage";
import { LoginPage } from "@/pages/LoginPage";

function renderAuthenticatedKnowledge() {
  window.localStorage.setItem("ai_ops_copilot_has_session", "1");
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <MemoryRouter initialEntries={["/knowledge"]}>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route
              path="/knowledge"
              element={
                <ProtectedRoute>
                  <AppShell>
                    <KnowledgePage />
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

describe("Slice 2 knowledge base UI", () => {
  it("loads documents tab and requires file before submitting upload", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/v1/auth/refresh")) {
        return new Response(
          JSON.stringify({ access_token: "jwt-kb", token_type: "bearer" }),
          {
            status: 200,
            headers: { "Content-Type": "application/json" },
          },
        );
      }
      if (url.endsWith("/api/v1/auth/me")) {
        return new Response(
          JSON.stringify({
            id: "11111111-1111-1111-1111-111111111111",
            email: "priya@example.com",
            full_name: "Priya Sharma",
            role: "user",
            is_active: true,
            created_at: "2026-12-15T00:00:00Z",
            updated_at: "2026-12-15T00:00:00Z",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/api/v1/conversations")) {
        return new Response(
          JSON.stringify({ items: [], total: 0, limit: 30, offset: 0 }),
          {
            status: 200,
            headers: { "Content-Type": "application/json" },
          },
        );
      }
      if (url.includes("/api/v1/documents")) {
        return new Response(
          JSON.stringify({
            items: [
              {
                id: "doc-1",
                owner_id: "11111111-1111-1111-1111-111111111111",
                title: "Incident Runbook",
                original_filename: "incident.md",
                file_type: "md",
                file_size: 1024,
                file_hash: "abc",
                status: "ready",
                error_message: null,
                visibility: "shared",
                page_count: null,
                created_at: "2026-12-15T00:00:00Z",
                updated_at: "2026-12-15T00:00:00Z",
              },
            ],
            total: 1,
            limit: 50,
            offset: 0,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response("{}", { status: 404 });
    });

    const user = userEvent.setup();
    renderAuthenticatedKnowledge();

    expect(
      await screen.findByRole("heading", { name: "Knowledge Base" }),
    ).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Documents" }));

    expect(await screen.findByText("Incident Runbook")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Upload & Index" }));
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Select a PDF, DOCX, TXT, or Markdown file to upload.",
    );
  });

  it("asks a question and displays cited grounded answer", async () => {
    const messages: unknown[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      if (url.endsWith("/api/v1/auth/refresh")) {
        return new Response(
          JSON.stringify({ access_token: "jwt-kb", token_type: "bearer" }),
          {
            status: 200,
            headers: { "Content-Type": "application/json" },
          },
        );
      }
      if (url.endsWith("/api/v1/auth/me")) {
        return new Response(
          JSON.stringify({
            id: "11111111-1111-1111-1111-111111111111",
            email: "priya@example.com",
            full_name: "Priya Sharma",
            role: "user",
            is_active: true,
            created_at: "2026-12-15T00:00:00Z",
            updated_at: "2026-12-15T00:00:00Z",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.endsWith("/api/v1/conversations") && method === "POST") {
        return new Response(
          JSON.stringify({
            id: "convo-1",
            user_id: "11111111-1111-1111-1111-111111111111",
            title: "New conversation",
            created_at: "2026-12-15T00:00:00Z",
            updated_at: "2026-12-15T00:00:00Z",
          }),
          { status: 201, headers: { "Content-Type": "application/json" } },
        );
      }
      if (
        url.endsWith("/api/v1/conversations/convo-1/messages") &&
        method === "POST"
      ) {
        const userMsg = {
          id: "msg-u1",
          conversation_id: "convo-1",
          role: "user",
          content: "What does ERR-5042 mean?",
          citations: [],
          closest_sources: [],
          abstained: false,
          latency_ms: null,
          user_feedback: null,
          created_at: "2026-12-15T00:00:01Z",
        };
        const assistantMsg = {
          id: "msg-a1",
          conversation_id: "convo-1",
          role: "assistant",
          content:
            "ERR-5042 indicates SSO token clock skew exceeding 180 seconds [1].",
          citations: [
            {
              index: 1,
              chunk_id: "chunk-1",
              document_id: "doc-1",
              document_title: "Incident Runbook",
              page_number: 1,
              snippet: "ERR-5042 indicates SSO token clock skew.",
              score: 0.91,
            },
          ],
          closest_sources: [],
          abstained: false,
          latency_ms: 42,
          user_feedback: null,
          created_at: "2026-12-15T00:00:02Z",
        };
        messages.push(userMsg, assistantMsg);
        return new Response(
          JSON.stringify({
            conversation: {
              id: "convo-1",
              user_id: "11111111-1111-1111-1111-111111111111",
              title: "What does ERR-5042 mean?",
              created_at: "2026-12-15T00:00:00Z",
              updated_at: "2026-12-15T00:00:02Z",
            },
            user_message: userMsg,
            assistant_message: assistantMsg,
          }),
          { status: 201, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.endsWith("/api/v1/conversations/convo-1")) {
        return new Response(
          JSON.stringify({
            id: "convo-1",
            user_id: "11111111-1111-1111-1111-111111111111",
            title: "What does ERR-5042 mean?",
            created_at: "2026-12-15T00:00:00Z",
            updated_at: "2026-12-15T00:00:02Z",
            messages,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/api/v1/conversations")) {
        return new Response(
          JSON.stringify({ items: [], total: 0, limit: 30, offset: 0 }),
          {
            status: 200,
            headers: { "Content-Type": "application/json" },
          },
        );
      }
      return new Response("{}", { status: 404 });
    });

    const user = userEvent.setup();
    renderAuthenticatedKnowledge();

    const input = await screen.findByPlaceholderText(
      "Ask a question about your documents...",
    );
    await user.type(input, "What does ERR-5042 mean?");
    await user.click(screen.getByRole("button", { name: "Ask" }));

    await waitFor(() => {
      expect(
        screen.getByText(
          "ERR-5042 indicates SSO token clock skew exceeding 180 seconds [1].",
        ),
      ).toBeInTheDocument();
    });
    expect(
      screen.getByRole("button", { name: "[1] Incident Runbook p.1" }),
    ).toBeInTheDocument();
  });
});
