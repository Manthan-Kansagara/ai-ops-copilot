import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { vi } from "vitest";

import { AppShell } from "@/components/AppShell";
import { ProtectedRoute } from "@/components/ProtectedRoute";
import { AuthProvider } from "@/hooks/useAuth";
import { ApprovalsPage } from "@/pages/ApprovalsPage";
import { LoginPage } from "@/pages/LoginPage";

function renderApprovalsPage() {
  window.localStorage.setItem("ai_ops_copilot_has_session", "1");
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <MemoryRouter initialEntries={["/approvals"]}>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route
              path="/approvals"
              element={
                <ProtectedRoute requireReviewer>
                  <AppShell>
                    <ApprovalsPage />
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

describe("Slice 4 agent approvals UI", () => {
  it("shows $100 credit warning, approves run, and supports rejection", async () => {
    let runState: "awaiting_approval" | "completed" | "rejected" =
      "awaiting_approval";
    let rejectedCalled = false;

    const baseRun = {
      id: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
      requester_id: "22222222-2222-2222-2222-222222222222",
      ticket_id: "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
      input_text: "Customer C-101 requests $150 SLA credit for outage",
      classification: { category: "billing", urgency: "high" },
      proposed_action: {
        action_type: "issue_credit",
        arguments: { customer_id: "C-101", amount: 150, reason: "SLA breach" },
        rationale: "Confirmed incident SLA breach.",
        requires_admin_approval: true,
      },
      final_action: null as Record<string, unknown> | null,
      idempotency_key: "run-key-1",
      failure_reason: null,
      completed_at: null,
      created_at: "2026-12-15T04:00:00Z",
      updated_at: "2026-12-15T04:00:00Z",
    };

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      const method = init?.method ?? "GET";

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
      if (url.includes("/api/v1/runs?") && method === "GET") {
        return new Response(
          JSON.stringify({
            items: [{ ...baseRun, state: runState }],
            total: 1,
            limit: 50,
            offset: 0,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.endsWith(`/api/v1/runs/${baseRun.id}`) && method === "GET") {
        return new Response(
          JSON.stringify({
            ...baseRun,
            state: runState,
            gathered_context: {},
            tool_calls: [
              {
                id: "tc-1",
                run_id: baseRun.id,
                tool_name: "lookup_customer",
                input: { customer_id: "C-101" },
                output: { tier: "enterprise" },
                status: "succeeded",
                error_message: null,
                duration_ms: 12,
                attempt: 1,
                created_at: "2026-12-15T04:00:01Z",
              },
            ],
            approval: null,
            execution:
              runState === "completed"
                ? {
                    id: "ex-1",
                    run_id: baseRun.id,
                    action_type: "issue_credit",
                    payload: { customer_id: "C-101", amount: 150 },
                    execution_key: `exec:${baseRun.id}`,
                    status: "succeeded",
                    result: { status: "simulated", amount: 150 },
                    executed_at: "2026-12-15T04:01:00Z",
                  }
                : null,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes(`/api/v1/audit/runs/${baseRun.id}`)) {
        return new Response(
          JSON.stringify({
            items: [
              {
                id: "aud-1",
                run_id: baseRun.id,
                actor_type: "system",
                actor_id: null,
                event: "approval_requested",
                details: {},
                created_at: "2026-12-15T04:00:02Z",
              },
            ],
            total: 1,
            limit: 50,
            offset: 0,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (
        url.endsWith(`/api/v1/runs/${baseRun.id}/approve`) &&
        method === "POST"
      ) {
        runState = "completed";
        return new Response(JSON.stringify({ ...baseRun, state: runState }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (
        url.endsWith(`/api/v1/runs/${baseRun.id}/reject`) &&
        method === "POST"
      ) {
        rejectedCalled = true;
        runState = "rejected";
        return new Response(JSON.stringify({ ...baseRun, state: runState }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response(
        JSON.stringify({ items: [], total: 0, limit: 50, offset: 0 }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    });

    const user = userEvent.setup();
    renderApprovalsPage();

    expect(
      await screen.findByText(/Credits above \$100 require Admin approval/i),
    ).toBeInTheDocument();
    expect(screen.getByText("lookup_customer")).toBeInTheDocument();

    await user.type(
      screen.getByLabelText(/Reviewer Comment/i),
      "Verified outage duration",
    );
    await user.click(
      screen.getByRole("button", { name: /Approve & Execute/i }),
    );

    await waitFor(() => {
      expect(screen.getByText(/exec:aaaaaaaa-aaaa-aaaa/i)).toBeInTheDocument();
    });
    expect(rejectedCalled).toBe(false);
  });

  it("blocks short prompt client-side and triggers run rejection when requested", async () => {
    let rejected = false;
    const baseRun = {
      id: "cccccccc-cccc-cccc-cccc-cccccccccccc",
      requester_id: "22222222-2222-2222-2222-222222222222",
      ticket_id: null,
      input_text: "Draft customer reply for delayed shipment",
      classification: null,
      proposed_action: {
        action_type: "send_reply_draft",
        arguments: {
          recipient_email: "priya@example.com",
          subject: "Update",
          body: "Your package arrives tomorrow.",
        },
      },
      final_action: null,
      idempotency_key: "run-key-2",
      failure_reason: null,
      completed_at: null,
      created_at: "2026-12-15T04:00:00Z",
      updated_at: "2026-12-15T04:00:00Z",
    };

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      if (url.endsWith("/api/v1/auth/refresh")) {
        return new Response(
          JSON.stringify({ access_token: "jwt-rev", token_type: "bearer" }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.endsWith("/api/v1/auth/me")) {
        return new Response(
          JSON.stringify({
            id: "11111111-1111-1111-1111-111111111111",
            email: "reviewer@example.com",
            full_name: "Sam Reviewer",
            role: "reviewer",
            is_active: true,
            created_at: "2026-12-15T00:00:00Z",
            updated_at: "2026-12-15T00:00:00Z",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/api/v1/runs?") && method === "GET") {
        return new Response(
          JSON.stringify({
            items: [
              {
                ...baseRun,
                state: rejected ? "rejected" : "awaiting_approval",
              },
            ],
            total: 1,
            limit: 50,
            offset: 0,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.endsWith(`/api/v1/runs/${baseRun.id}`) && method === "GET") {
        return new Response(
          JSON.stringify({
            ...baseRun,
            state: rejected ? "rejected" : "awaiting_approval",
            gathered_context: {},
            tool_calls: [],
            approval: null,
            execution: null,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (
        url.endsWith(`/api/v1/runs/${baseRun.id}/reject`) &&
        method === "POST"
      ) {
        rejected = true;
        return new Response(JSON.stringify({ ...baseRun, state: "rejected" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response(
        JSON.stringify({ items: [], total: 0, limit: 50, offset: 0 }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    });

    const user = userEvent.setup();
    renderApprovalsPage();

    await screen.findByText(/Draft customer reply/i);
    await user.type(screen.getByLabelText(/Request \/ Prompt/i), "hi");
    await user.click(screen.getByRole("button", { name: /Run Copilot/i }));
    expect(
      await screen.findByText(/Please enter at least 5 characters/i),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /^Reject$/i }));
    await waitFor(() => {
      expect(rejected).toBe(true);
    });
  });
});
