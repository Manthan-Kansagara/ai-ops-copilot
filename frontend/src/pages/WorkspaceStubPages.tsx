import { BarChart3, BookOpen, ShieldCheck, Ticket } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";

interface SectionMeta {
  title: string;
  subtitle: string;
  sliceLabel: string;
  icon: typeof Ticket;
  details: string[];
}

function WorkspaceSection({ meta }: { meta: SectionMeta }) {
  const Icon = meta.icon;
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-accent text-accent-foreground">
            <Icon className="h-5 w-5" aria-hidden="true" />
          </div>
          <div>
            <h1 className="text-2xl font-semibold tracking-tight">
              {meta.title}
            </h1>
            <p className="text-sm text-muted-foreground">{meta.subtitle}</p>
          </div>
        </div>
        <Badge variant="outline">{meta.sliceLabel}</Badge>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Module Scope</CardTitle>
          <CardDescription>
            Authentication, role checks, and navigation shell are active. This
            workspace view will connect in the upcoming slice.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <ul className="list-disc space-y-1.5 pl-5 text-sm text-muted-foreground">
            {meta.details.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </CardContent>
      </Card>
    </div>
  );
}

export function TicketsPage() {
  return (
    <WorkspaceSection
      meta={{
        title: "Service Tickets",
        subtitle:
          "Priority SLA queues, ticket deflection, and public/internal collaboration.",
        sliceLabel: "Scheduled: Slice 3",
        icon: Ticket,
        details: [
          "Priority-based SLA countdown badges (4h, 24h, 72h, 120h) and overdue filters",
          "Instant Knowledge Base deflection check before opening a new request",
          "Admin triage suggestions, internal-only notes, and sanitized CSV export",
        ],
      }}
    />
  );
}

export function KnowledgePage() {
  return (
    <WorkspaceSection
      meta={{
        title: "Knowledge Base",
        subtitle:
          "Hybrid pgvector + full-text retrieval with optional FlashRank reranking.",
        sliceLabel: "Scheduled: Slice 2",
        icon: BookOpen,
        details: [
          "PDF, DOCX, TXT, and Markdown uploads up to 10 MB with magic-byte validation",
          "SQL-enforced private and shared access control across chunks and citations",
          "Grounded answers with inline source inspection and two-stage abstention",
        ],
      }}
    />
  );
}

export function ApprovalsPage() {
  return (
    <WorkspaceSection
      meta={{
        title: "Agent Approvals",
        subtitle:
          "LangGraph PostgresSaver human-in-the-loop review and embedded MCP tools.",
        sliceLabel: "Scheduled: Slice 4",
        icon: ShieldCheck,
        details: [
          "Trigger AI copilot runs on service tickets and pause at awaiting_approval",
          "Enforce no self-approval, reviewer/admin thresholds, and edited payload validation",
          "Execute approved public replies via FastMCP (/mcp) with append-only audit logs",
        ],
      }}
    />
  );
}

export function AnalyticsPage() {
  return (
    <WorkspaceSection
      meta={{
        title: "Operations & Eval Analytics",
        subtitle:
          "SLA compliance metrics, RAG evaluation benchmarks, and tracing links.",
        sliceLabel: "Scheduled: Slice 5",
        icon: BarChart3,
        details: [
          "Interactive SLA compliance and ticket status charts powered by Recharts",
          "Internal 45-question RAG Hit Rate@5, MRR, and abstention accuracy comparison",
          "Sanitized LLM telemetry visibility via Langfuse and LangSmith tracing hooks",
        ],
      }}
    />
  );
}
