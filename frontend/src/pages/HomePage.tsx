import {
  AlertTriangle,
  ArrowRight,
  BarChart3,
  Bell,
  BookOpen,
  Clock,
  Home,
  ShieldCheck,
  Sparkles,
  Ticket,
} from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import type { TicketResponse } from "@/api/types";
import { Badge } from "@/components/ui/badge";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { useAuth } from "@/hooks/useAuth";
import { useRuns } from "@/hooks/useRuns";
import { useTickets } from "@/hooks/useTickets";

interface HubDestination {
  to: string;
  title: string;
  description: string;
  icon: typeof Ticket;
  accentClass: string;
  visible: boolean;
}

function formatDueCountdown(
  ticket: TicketResponse,
  nowMs: number,
): {
  label: string;
  overdue: boolean;
} {
  const diffMs = new Date(ticket.due_at).getTime() - nowMs;
  if (ticket.is_overdue || diffMs <= 0) {
    const overdueHours = Math.max(1, Math.ceil(Math.abs(diffMs) / 3_600_000));
    return { label: `Overdue by ${overdueHours}h`, overdue: true };
  }
  const totalMinutes = Math.max(1, Math.round(diffMs / 60_000));
  if (totalMinutes < 60) {
    return { label: `Due in ${totalMinutes}m`, overdue: false };
  }
  const hours = Math.floor(totalMinutes / 60);
  const mins = totalMinutes % 60;
  return {
    label: mins > 0 ? `Due in ${hours}h ${mins}m` : `Due in ${hours}h`,
    overdue: false,
  };
}

export function HomePage() {
  const { user, isReviewer, isAdmin } = useAuth();
  const [nowMs, setNowMs] = useState(() => Date.now());

  useEffect(() => {
    const id = window.setInterval(() => setNowMs(Date.now()), 60_000);
    return () => window.clearInterval(id);
  }, []);

  const ticketsQuery = useTickets({ limit: 50 });
  const pendingRunsQuery = useRuns("awaiting_approval", isReviewer);

  const allTickets = ticketsQuery.data?.items ?? [];
  const activeTickets = allTickets.filter(
    (t) => t.status === "open" || t.status === "in_progress",
  );
  const myTickets = activeTickets
    .filter((t) =>
      user ? t.assigned_to === user.id || t.created_by === user.id : false,
    )
    .sort((a, b) => new Date(a.due_at).getTime() - new Date(b.due_at).getTime())
    .slice(0, 5);

  const overdueCount = activeTickets.filter((t) => t.is_overdue).length;
  const pendingApprovalCount = pendingRunsQuery.data?.total ?? 0;

  const destinations: HubDestination[] = [
    {
      to: "/tickets",
      title: "Service Tickets",
      description:
        "Submit incidents with pre-ticket KB deflection, track SLA timers, and manage queues.",
      icon: Ticket,
      accentClass:
        "from-indigo-500/15 to-blue-500/10 text-indigo-600 dark:text-indigo-300",
      visible: true,
    },
    {
      to: "/knowledge",
      title: "Knowledge Base & Q&A",
      description:
        "Search runbooks with smart semantic + keyword lookup and ask cited AI questions.",
      icon: BookOpen,
      accentClass:
        "from-cyan-500/15 to-teal-500/10 text-cyan-700 dark:text-cyan-300",
      visible: true,
    },
    {
      to: "/approvals",
      title: "Agent Approvals",
      description:
        "Inspect AI context, edit drafts, and approve actions before execution.",
      icon: ShieldCheck,
      accentClass:
        "from-amber-500/15 to-orange-500/10 text-amber-700 dark:text-amber-300",
      visible: isReviewer,
    },
    {
      to: "/analytics",
      title: "Operations & Eval Analytics",
      description:
        "Monitor SLA compliance, 14-day demand, answer accuracy, and system health.",
      icon: BarChart3,
      accentClass:
        "from-emerald-500/15 to-cyan-500/10 text-emerald-700 dark:text-emerald-300",
      visible: isAdmin,
    },
  ].filter((item) => item.visible);

  return (
    <div className="space-y-6">
      <Card className="relative overflow-hidden border-primary/25 bg-gradient-to-br from-card/90 via-card/85 to-accent/40 shadow-md">
        <CardContent className="flex flex-wrap items-center justify-between gap-4 p-6">
          <div className="space-y-2">
            <div className="inline-flex items-center gap-2 rounded-full border border-border/80 bg-background/70 px-3 py-1 text-xs font-medium text-foreground">
              <Home className="h-3.5 w-3.5 text-primary" aria-hidden="true" />
              <span>Workspace Home</span>
              {user && (
                <Badge variant="secondary" className="uppercase">
                  {user.role}
                </Badge>
              )}
            </div>
            <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">
              Welcome back, {user?.full_name ?? "Operator"}
            </h1>
            <p className="max-w-2xl text-sm text-muted-foreground">
              Jump directly to your service queue, search verified runbooks, or
              review human-approved workflows from one command hub.
            </p>
          </div>

          <div className="flex flex-wrap gap-3">
            <div className="rounded-xl border border-border/80 bg-background/70 px-4 py-3 text-center backdrop-blur-sm">
              <div className="text-xs text-muted-foreground">
                Active Tickets
              </div>
              <div className="mt-0.5 text-xl font-bold">
                {activeTickets.length}
              </div>
            </div>
            <div className="rounded-xl border border-border/80 bg-background/70 px-4 py-3 text-center backdrop-blur-sm">
              <div className="text-xs text-muted-foreground">Overdue SLA</div>
              <div className="mt-0.5 text-xl font-bold text-amber-600 dark:text-amber-400">
                {overdueCount}
              </div>
            </div>
            {isReviewer && (
              <div className="rounded-xl border border-border/80 bg-background/70 px-4 py-3 text-center backdrop-blur-sm">
                <div className="text-xs text-muted-foreground">
                  Pending Approvals
                </div>
                <div className="mt-0.5 text-xl font-bold text-primary">
                  {pendingApprovalCount}
                </div>
              </div>
            )}
          </div>
        </CardContent>
      </Card>

      <div className="grid gap-6 lg:grid-cols-12">
        <div className="space-y-4 lg:col-span-7">
          <div className="flex items-center justify-between">
            <h2 className="flex items-center gap-2 text-base font-semibold">
              <Sparkles className="h-4 w-4 text-primary" aria-hidden="true" />
              <span>Workspaces</span>
            </h2>
            <span className="text-xs text-muted-foreground">
              Role-scoped modules
            </span>
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            {destinations.map((dest) => {
              const Icon = dest.icon;
              return (
                <Link key={dest.to} to={dest.to} className="group block">
                  <Card className="h-full transition-all duration-200 hover:-translate-y-1 hover:border-primary/50 hover:shadow-lg hover:shadow-primary/10">
                    <CardHeader className="space-y-3 pb-3">
                      <div className="flex items-center justify-between">
                        <div
                          className={`flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br ${dest.accentClass}`}
                        >
                          <Icon className="h-5 w-5" aria-hidden="true" />
                        </div>
                        <ArrowRight
                          className="h-4 w-4 text-muted-foreground transition-transform duration-200 group-hover:translate-x-1 group-hover:text-primary"
                          aria-hidden="true"
                        />
                      </div>
                      <CardTitle className="text-base">{dest.title}</CardTitle>
                      <CardDescription className="text-xs leading-relaxed">
                        {dest.description}
                      </CardDescription>
                    </CardHeader>
                  </Card>
                </Link>
              );
            })}
          </div>
        </div>

        <div className="space-y-4 lg:col-span-5">
          <div className="flex items-center justify-between">
            <h2 className="flex items-center gap-2 text-base font-semibold">
              <Bell className="h-4 w-4 text-primary" aria-hidden="true" />
              <span>SLA &amp; Queue Reminders</span>
            </h2>
            <Badge variant="outline">Live Timers</Badge>
          </div>

          <Card>
            <CardContent className="space-y-3 p-4">
              {isReviewer && pendingApprovalCount > 0 && (
                <Link
                  to="/approvals"
                  className="flex items-center justify-between gap-3 rounded-lg border border-primary/35 bg-primary/10 p-3 text-xs transition-colors hover:bg-primary/15"
                >
                  <div className="flex items-center gap-2">
                    <ShieldCheck className="h-4 w-4 shrink-0 text-primary" />
                    <span className="font-medium text-foreground">
                      {pendingApprovalCount} Copilot run
                      {pendingApprovalCount === 1 ? "" : "s"} waiting for review
                    </span>
                  </div>
                  <span className="font-semibold text-primary">Review</span>
                </Link>
              )}

              {ticketsQuery.isLoading ? (
                <p className="py-4 text-xs text-muted-foreground">
                  Checking active ticket deadlines...
                </p>
              ) : myTickets.length === 0 ? (
                <p className="py-4 text-xs text-muted-foreground">
                  No open or assigned tickets right now. File a new request on
                  Service Tickets whenever needed.
                </p>
              ) : (
                <ul className="space-y-2.5">
                  {myTickets.map((ticket) => {
                    const countdown = formatDueCountdown(ticket, nowMs);
                    return (
                      <li key={ticket.id}>
                        <Link
                          to="/tickets"
                          className="flex items-start justify-between gap-2 rounded-lg border border-border/80 bg-background/60 p-3 transition-colors hover:border-primary/40 hover:bg-accent/30"
                        >
                          <div className="min-w-0 space-y-1">
                            <p className="truncate text-sm font-medium text-foreground">
                              {ticket.title}
                            </p>
                            <p className="text-xs text-muted-foreground">
                              Priority: {ticket.priority} ·{" "}
                              {ticket.assigned_to === user?.id
                                ? "Assigned to you"
                                : "Created by you"}
                            </p>
                          </div>
                          <Badge
                            variant={
                              countdown.overdue ? "destructive" : "secondary"
                            }
                            className="shrink-0 gap-1"
                          >
                            {countdown.overdue ? (
                              <AlertTriangle
                                className="h-3 w-3"
                                aria-hidden="true"
                              />
                            ) : (
                              <Clock className="h-3 w-3" aria-hidden="true" />
                            )}
                            <span>{countdown.label}</span>
                          </Badge>
                        </Link>
                      </li>
                    );
                  })}
                </ul>
              )}
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}
