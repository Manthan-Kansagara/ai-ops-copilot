import {
  Activity,
  AlertTriangle,
  BarChart3,
  Bot,
  CheckCircle2,
  Cpu,
  ShieldCheck,
  Ticket,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { Badge } from "@/components/ui/badge";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { useAnalyticsOverview } from "@/hooks/useAnalytics";

function StatusPill({ label, active }: { label: string; active: boolean }) {
  return (
    <div className="flex items-center justify-between gap-3 rounded-lg border border-border bg-background/50 px-3 py-2 text-xs">
      <span className="font-medium text-foreground">{label}</span>
      <Badge variant={active ? "default" : "outline"}>
        {active ? "Enabled" : "Off / Fallback"}
      </Badge>
    </div>
  );
}

export function AnalyticsPage() {
  const overviewQuery = useAnalyticsOverview();

  if (overviewQuery.isLoading) {
    return (
      <Card>
        <CardContent className="p-8 text-sm text-muted-foreground">
          Loading operations analytics and RAG benchmarks...
        </CardContent>
      </Card>
    );
  }

  if (overviewQuery.isError || !overviewQuery.data) {
    return (
      <Card>
        <CardContent className="p-8 text-sm text-destructive">
          Failed to load analytics overview.
        </CardContent>
      </Card>
    );
  }

  const {
    tickets,
    agent,
    eval_runs: evalRuns,
    observability,
  } = overviewQuery.data;

  const evalChartData = evalRuns.map((run) => ({
    name: run.run_name,
    "Hit Rate@5 (%)": Math.round(run.hit_rate_at_k * 1000) / 10,
    "MRR (%)": Math.round(run.mrr * 1000) / 10,
    "Abstention (%)": Math.round(run.abstention_accuracy * 1000) / 10,
  }));

  const volumeChartData = tickets.created_last_14_days.map((pt) => ({
    date: pt.date.slice(5),
    tickets: pt.count,
  }));

  const priorityData = Object.entries(tickets.by_priority).map(
    ([priority, count]) => ({
      priority: priority.toUpperCase(),
      count,
    }),
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-accent text-accent-foreground">
            <BarChart3 className="h-5 w-5" aria-hidden="true" />
          </div>
          <div>
            <h1 className="text-2xl font-semibold tracking-tight">
              Operations &amp; Eval Analytics
            </h1>
            <p className="text-sm text-muted-foreground">
              SLA compliance, 14-day ticket demand, RAG benchmark metrics, and
              platform telemetry.
            </p>
          </div>
        </div>
        <Badge variant="outline">Admin Telemetry</Badge>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Card>
          <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
            <CardTitle className="text-sm font-medium">Total Tickets</CardTitle>
            <Ticket className="h-4 w-4 text-muted-foreground" />
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold">{tickets.total_tickets}</div>
            <p className="text-xs text-muted-foreground">
              Avg resolution:{" "}
              {tickets.avg_resolution_hours !== null
                ? `${tickets.avg_resolution_hours}h`
                : "N/A"}
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
            <CardTitle className="text-sm font-medium">
              SLA Compliance
            </CardTitle>
            <CheckCircle2 className="h-4 w-4 text-emerald-500" />
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold">
              {tickets.sla_compliance_rate.toFixed(1)}%
            </div>
            <p className="text-xs text-muted-foreground">
              Priority windows: 4h / 24h / 72h / 120h
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
            <CardTitle className="text-sm font-medium">Overdue Queue</CardTitle>
            <AlertTriangle className="h-4 w-4 text-amber-500" />
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold">{tickets.overdue_tickets}</div>
            <p className="text-xs text-muted-foreground">
              Open tickets past due_at deadline
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
            <CardTitle className="text-sm font-medium">
              Pending Approvals
            </CardTitle>
            <Bot className="h-4 w-4 text-primary" />
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold">{agent.awaiting_approval}</div>
            <p className="text-xs text-muted-foreground">
              {agent.total_runs} total runs · {agent.completed} completed
            </p>
          </CardContent>
        </Card>
      </div>

      <div className="grid gap-6 lg:grid-cols-12">
        <Card className="lg:col-span-7">
          <CardHeader>
            <CardTitle className="text-base">
              RAG Benchmark Progression (Internal 45-Question Suite)
            </CardTitle>
            <CardDescription>
              Saved `eval_runs` metrics comparing Hit Rate@5, MRR, and
              Abstention Accuracy (%).
            </CardDescription>
          </CardHeader>
          <CardContent>
            {evalChartData.length === 0 ? (
              <p className="py-8 text-center text-sm text-muted-foreground">
                No evaluation runs recorded yet. Run `python -m eval.run_eval`
                to log benchmark results.
              </p>
            ) : (
              <div className="h-64 w-full min-w-[260px]">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={evalChartData}>
                    <CartesianGrid strokeDasharray="3 3" opacity={0.25} />
                    <XAxis dataKey="name" tick={{ fontSize: 12 }} />
                    <YAxis domain={[0, 100]} tick={{ fontSize: 12 }} />
                    <Tooltip />
                    <Legend />
                    <Bar
                      dataKey="Hit Rate@5 (%)"
                      fill="#6366f1"
                      radius={[4, 4, 0, 0]}
                    />
                    <Bar
                      dataKey="MRR (%)"
                      fill="#10b981"
                      radius={[4, 4, 0, 0]}
                    />
                    <Bar
                      dataKey="Abstention (%)"
                      fill="#f59e0b"
                      radius={[4, 4, 0, 0]}
                    />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}
          </CardContent>
        </Card>

        <Card className="lg:col-span-5">
          <CardHeader>
            <CardTitle className="text-base">
              Ticket Volume (Last 14 Days)
            </CardTitle>
            <CardDescription>
              Daily newly filed service requests across all departments.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {volumeChartData.length === 0 ? (
              <p className="py-8 text-center text-sm text-muted-foreground">
                No tickets filed in the last 14 days.
              </p>
            ) : (
              <div className="h-64 w-full min-w-[240px]">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={volumeChartData}>
                    <CartesianGrid strokeDasharray="3 3" opacity={0.25} />
                    <XAxis dataKey="date" tick={{ fontSize: 11 }} />
                    <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
                    <Tooltip />
                    <Bar
                      dataKey="tickets"
                      fill="#3b82f6"
                      radius={[4, 4, 0, 0]}
                    />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      <div className="grid gap-6 lg:grid-cols-12">
        <Card className="lg:col-span-6">
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <Cpu className="h-4 w-4 text-primary" />
              <span>Tickets by Priority &amp; Agent States</span>
            </CardTitle>
            <CardDescription>
              Current ticket priority mix and LangGraph run distribution.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="flex flex-wrap gap-2">
              {priorityData.length === 0 ? (
                <span className="text-xs text-muted-foreground">
                  No priority metrics recorded.
                </span>
              ) : (
                priorityData.map((item) => (
                  <Badge key={item.priority} variant="secondary">
                    {item.priority}: {item.count}
                  </Badge>
                ))
              )}
            </div>
            <div className="grid grid-cols-2 gap-2 text-xs sm:grid-cols-4">
              <div className="rounded-md border border-border p-2.5">
                <div className="text-muted-foreground">Awaiting</div>
                <div className="mt-1 text-base font-semibold">
                  {agent.awaiting_approval}
                </div>
              </div>
              <div className="rounded-md border border-border p-2.5">
                <div className="text-muted-foreground">Completed</div>
                <div className="mt-1 text-base font-semibold">
                  {agent.completed}
                </div>
              </div>
              <div className="rounded-md border border-border p-2.5">
                <div className="text-muted-foreground">Rejected</div>
                <div className="mt-1 text-base font-semibold">
                  {agent.rejected}
                </div>
              </div>
              <div className="rounded-md border border-border p-2.5">
                <div className="text-muted-foreground">Manual Review</div>
                <div className="mt-1 text-base font-semibold">
                  {agent.needs_manual_review}
                </div>
              </div>
            </div>
          </CardContent>
        </Card>

        <Card className="lg:col-span-6">
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <Activity className="h-4 w-4 text-primary" />
              <span>Observability &amp; Bridge Status</span>
            </CardTitle>
            <CardDescription>
              Sanitized integration flags (no API keys or prompt contents
              exposed).
            </CardDescription>
          </CardHeader>
          <CardContent className="grid gap-2 sm:grid-cols-2">
            <StatusPill
              label="Langfuse Sanitized Tracing"
              active={observability.langfuse_configured}
            />
            <StatusPill
              label="LangSmith Graph Tracing"
              active={observability.langsmith_enabled}
            />
            <StatusPill
              label="Redis Rate Limits & Cache"
              active={observability.redis_configured}
            />
            <StatusPill
              label="FlashRank ONNX Reranker"
              active={observability.flashrank_enabled}
            />
            <div className="flex items-center justify-between gap-2 rounded-lg border border-border bg-background/50 px-3 py-2 text-xs sm:col-span-2">
              <span className="flex items-center gap-1.5 font-medium">
                <ShieldCheck className="h-3.5 w-3.5 text-primary" />
                Embedded FastMCP Server ({observability.mcp_mount_path})
              </span>
              <Badge variant="secondary">
                {observability.mcp_tool_count} tools mounted
              </Badge>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
