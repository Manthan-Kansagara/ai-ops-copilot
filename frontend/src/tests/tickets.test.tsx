import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { vi } from "vitest";

import { AppShell } from "@/components/AppShell";
import { ProtectedRoute } from "@/components/ProtectedRoute";
import { AuthProvider } from "@/hooks/useAuth";
import { LoginPage } from "@/pages/LoginPage";
import { TicketsPage } from "@/pages/TicketsPage";

function renderTicketsPage() {
  window.localStorage.setItem("ai_ops_copilot_has_session", "1");
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <MemoryRouter initialEntries={["/tickets"]}>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route
              path="/tickets"
              element={
                <ProtectedRoute>
                  <AppShell>
                    <TicketsPage />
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

describe("Slice 3 service tickets and KB deflection UI", () => {
  it("renders overdue SLA badge and checks Knowledge Base deflection before filing", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      if (url.endsWith("/api/v1/auth/refresh")) {
        return new Response(
          JSON.stringify({ access_token: "jwt-tkt", token_type: "bearer" }),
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
      if (url.endsWith("/api/v1/tickets/deflect") && method === "POST") {
        return new Response(
          JSON.stringify({
            query: "ERR-5042 SSO failure",
            abstained: false,
            answer: "Resync NTP clock and clear cookies [1].",
            citations: [
              {
                index: 1,
                chunk_id: "chk-1",
                document_id: "doc-1",
                document_title: "Incident Runbook",
                page_number: 1,
                snippet: "ERR-5042 occurs when clock skew exceeds 180 seconds.",
                score: 0.9,
              },
            ],
            latency_ms: 18,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/comments")) {
        return new Response(
          JSON.stringify({ items: [], total: 0, limit: 50, offset: 0 }),
          {
            status: 200,
            headers: { "Content-Type": "application/json" },
          },
        );
      }
      if (url.includes("/activity")) {
        return new Response(
          JSON.stringify({ items: [], total: 0, limit: 50, offset: 0 }),
          {
            status: 200,
            headers: { "Content-Type": "application/json" },
          },
        );
      }
      if (url.includes("/api/v1/tickets")) {
        return new Response(
          JSON.stringify({
            items: [
              {
                id: "tkt-1",
                title: "SSO ERR-5042 issue",
                description: "Cannot sign in",
                category: "access",
                priority: "urgent",
                status: "open",
                created_by: "11111111-1111-1111-1111-111111111111",
                assigned_to: null,
                resolved_at: null,
                due_at: "2026-12-14T00:00:00Z",
                is_overdue: true,
                created_at: "2026-12-13T20:00:00Z",
                updated_at: "2026-12-13T20:00:00Z",
              },
            ],
            total: 1,
            limit: 30,
            offset: 0,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response("{}", { status: 404 });
    });

    const user = userEvent.setup();
    renderTicketsPage();

    expect(
      await screen.findByRole("heading", { name: "Service Tickets" }),
    ).toBeInTheDocument();
    expect((await screen.findAllByText("Overdue")).length).toBeGreaterThan(0);

    await user.click(screen.getByRole("button", { name: "New Ticket" }));
    await user.type(screen.getByLabelText("Title"), "ERR-5042 SSO failure");
    await user.click(screen.getByRole("button", { name: "Search KB for fix" }));

    await waitFor(() => {
      expect(
        screen.getByText("Resync NTP clock and clear cookies [1]."),
      ).toBeInTheDocument();
    });
  });

  it("validates new ticket title client-side and displays internal staff notes badge", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/v1/auth/refresh")) {
        return new Response(
          JSON.stringify({ access_token: "jwt-rev", token_type: "bearer" }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.endsWith("/api/v1/auth/me")) {
        return new Response(
          JSON.stringify({
            id: "rev-1",
            email: "reviewer@example.com",
            full_name: "Jordan Reviewer",
            role: "reviewer",
            is_active: true,
            created_at: "2026-12-15T00:00:00Z",
            updated_at: "2026-12-15T00:00:00Z",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/comments")) {
        return new Response(
          JSON.stringify({
            items: [
              {
                id: "cmt-int",
                ticket_id: "tkt-1",
                author: { id: "rev-1", full_name: "Jordan Reviewer" },
                body: "Escalated to IAM ops privately.",
                is_internal: true,
                created_at: "2026-12-15T00:00:00Z",
              },
            ],
            total: 1,
            limit: 50,
            offset: 0,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/activity")) {
        return new Response(
          JSON.stringify({ items: [], total: 0, limit: 50, offset: 0 }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/api/v1/tickets")) {
        return new Response(
          JSON.stringify({
            items: [
              {
                id: "tkt-1",
                title: "SSO ERR-5042 issue",
                description: "Cannot sign in",
                category: "access",
                priority: "high",
                status: "open",
                created_by: "user-1",
                assigned_to: null,
                resolved_at: null,
                due_at: "2026-12-16T00:00:00Z",
                is_overdue: false,
                created_at: "2026-12-15T00:00:00Z",
                updated_at: "2026-12-15T00:00:00Z",
              },
            ],
            total: 1,
            limit: 30,
            offset: 0,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response("{}", { status: 404 });
    });

    const user = userEvent.setup();
    renderTicketsPage();

    expect(await screen.findByText("Internal note")).toBeInTheDocument();
    expect(
      screen.getByText("Escalated to IAM ops privately."),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "New Ticket" }));
    await user.click(screen.getByRole("button", { name: "Submit Ticket" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      /Title must be at least 3 characters/i,
    );
  });
});
