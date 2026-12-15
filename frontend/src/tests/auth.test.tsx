import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { vi } from "vitest";

import { AppShell } from "@/components/AppShell";
import { ProtectedRoute } from "@/components/ProtectedRoute";
import { AuthProvider } from "@/hooks/useAuth";
import { AnalyticsPage } from "@/pages/AnalyticsPage";
import { ApprovalsPage } from "@/pages/ApprovalsPage";
import { HomePage } from "@/pages/HomePage";
import { LoginPage } from "@/pages/LoginPage";
import { RegisterPage } from "@/pages/RegisterPage";
import { TicketsPage } from "@/pages/TicketsPage";

function renderApp(initialRoute = "/login") {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <MemoryRouter initialEntries={[initialRoute]}>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route path="/register" element={<RegisterPage />} />
            <Route
              path="/home"
              element={
                <ProtectedRoute>
                  <AppShell>
                    <HomePage />
                  </AppShell>
                </ProtectedRoute>
              }
            />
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

describe("Slice 1 auth and app shell", () => {
  it("validates login form client-side before calling the server", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch");
    const user = userEvent.setup();

    renderApp("/login");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    expect(screen.getByRole("alert")).toHaveTextContent(
      "Enter a valid email address.",
    );
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("displays server error message when login credentials fail", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          error: {
            code: "INVALID_CREDENTIALS",
            message: "Invalid email or password.",
          },
        }),
        { status: 401, headers: { "Content-Type": "application/json" } },
      ),
    );
    const user = userEvent.setup();

    renderApp("/login");
    await user.type(screen.getByLabelText("Email"), "user@example.com");
    await user.type(screen.getByLabelText("Password"), "WrongPass123!");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Invalid email or password.",
    );
  });

  it("signs in a standard user and hides admin/reviewer navigation links", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({ access_token: "jwt-abc", token_type: "bearer" }),
          {
            status: 200,
            headers: { "Content-Type": "application/json" },
          },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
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
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            items: [
              {
                id: "t-1",
                title: "Laptop Wi-Fi drops repeatedly",
                description: "Disconnects every 10 minutes",
                status: "open",
                priority: "high",
                category: "network",
                created_by: "11111111-1111-1111-1111-111111111111",
                assigned_to: null,
                due_at: new Date(Date.now() + 5 * 3600_000).toISOString(),
                is_overdue: false,
                resolved_at: null,
                created_at: new Date().toISOString(),
                updated_at: new Date().toISOString(),
              },
            ],
            total: 1,
            limit: 50,
            offset: 0,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      );
    const user = userEvent.setup();

    renderApp("/login");
    await user.type(screen.getByLabelText("Email"), "priya@example.com");
    await user.type(screen.getByLabelText("Password"), "UserDemoPassword123!");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    expect(
      await screen.findByRole("heading", {
        name: "Welcome back, Priya Sharma",
      }),
    ).toBeInTheDocument();
    expect(
      await screen.findByText("Laptop Wi-Fi drops repeatedly"),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Home" })).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Knowledge Base" }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: "Approvals" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: "Analytics" }),
    ).not.toBeInTheDocument();
  });

  it("toggles dark mode class on document root", async () => {
    const user = userEvent.setup();
    renderApp("/login");

    expect(document.documentElement.classList.contains("dark")).toBe(false);
    await user.click(
      screen.getByRole("button", { name: "Switch to dark mode" }),
    );
    expect(document.documentElement.classList.contains("dark")).toBe(true);
    expect(window.localStorage.getItem("ai_ops_copilot_theme")).toBe("dark");
  });

  it("toggles password visibility on login form", async () => {
    const user = userEvent.setup();
    renderApp("/login");

    const passwordInput = screen.getByLabelText("Password");
    expect(passwordInput).toHaveAttribute("type", "password");

    await user.click(screen.getByRole("button", { name: "Show password" }));
    expect(passwordInput).toHaveAttribute("type", "text");

    await user.click(screen.getByRole("button", { name: "Hide password" }));
    expect(passwordInput).toHaveAttribute("type", "password");
  });

  it("validates minimum password length during registration", async () => {
    const user = userEvent.setup();
    renderApp("/register");

    await user.type(screen.getByLabelText("Full name"), "Priya Sharma");
    await user.type(screen.getByLabelText("Email"), "priya@example.com");
    await user.type(screen.getByLabelText("Password"), "short");
    await user.click(screen.getByRole("button", { name: "Create account" }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(
        "Password must be at least 8 characters.",
      );
    });
  });

  it("renders quick-fill demo pills when VITE_SHOW_DEMO_HELP is enabled", async () => {
    vi.stubEnv("VITE_SHOW_DEMO_HELP", "true");
    vi.stubEnv("VITE_DEMO_ADMIN_EMAIL", "admin@example.com");
    vi.stubEnv("VITE_DEMO_ADMIN_PASSWORD", "AdminDemoPassword123!");

    const user = userEvent.setup();
    renderApp("/login");

    await user.click(screen.getByRole("button", { name: "Admin" }));
    expect(screen.getByLabelText("Email")).toHaveValue("admin@example.com");
    expect(screen.getByLabelText("Password")).toHaveValue(
      "AdminDemoPassword123!",
    );
  });

  it("restores persistent session on startup and renders overdue SLA alerts on Home", async () => {
    window.localStorage.setItem("ai_ops_copilot_has_session", "1");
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
      if (url.includes("/api/v1/tickets")) {
        return new Response(
          JSON.stringify({
            items: [
              {
                id: "tkt-overdue",
                title: "VPN gateway broken",
                description: "Timeout ERR-3011",
                category: "network",
                priority: "urgent",
                status: "open",
                created_by: "user-1",
                assigned_to: "rev-1",
                due_at: new Date(Date.now() - 2 * 3600_000).toISOString(),
                is_overdue: true,
                resolved_at: null,
                created_at: new Date(Date.now() - 6 * 3600_000).toISOString(),
                updated_at: new Date(Date.now() - 6 * 3600_000).toISOString(),
              },
            ],
            total: 1,
            limit: 50,
            offset: 0,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/api/v1/runs")) {
        return new Response(
          JSON.stringify({ items: [], total: 2, limit: 50, offset: 0 }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response("{}", { status: 404 });
    });

    renderApp("/home");

    expect(
      await screen.findByRole("heading", {
        name: "Welcome back, Jordan Reviewer",
      }),
    ).toBeInTheDocument();
    expect(await screen.findByText("VPN gateway broken")).toBeInTheDocument();
    expect(await screen.findByText(/Overdue by \d+h/i)).toBeInTheDocument();
    expect(
      await screen.findByText(/2 Copilot runs waiting for review/i),
    ).toBeInTheDocument();
  });
});
