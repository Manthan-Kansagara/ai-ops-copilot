import {
  AlertTriangle,
  BookOpen,
  Bot,
  CheckCircle2,
  Clock,
  Download,
  Lock,
  Plus,
  Search,
  Send,
  Sparkles,
  Ticket,
  UserCheck,
} from "lucide-react";
import { useEffect, useMemo, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { ApiError } from "@/api/client";
import { downloadTicketsCsv, type TicketFilters } from "@/api/tickets";
import type {
  KnowledgeSearchResponse,
  TicketCategory,
  TicketPriority,
  TicketResponse,
  TicketStatus,
} from "@/api/types";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Separator } from "@/components/ui/separator";
import { useAuth } from "@/hooks/useAuth";
import { useCreateRun } from "@/hooks/useRuns";
import {
  useAddTicketComment,
  useCreateTicket,
  useDeflectTicket,
  useTicketActivity,
  useTicketComments,
  useTickets,
  useTriageSuggest,
  useUpdateTicket,
} from "@/hooks/useTickets";
import { cn } from "@/lib/utils";

type QueueTab = "all" | "unassigned" | "assigned_to_me" | "overdue" | "urgent";

const CATEGORIES: TicketCategory[] = [
  "hardware",
  "software",
  "access",
  "network",
  "billing",
  "other",
];
const PRIORITIES: TicketPriority[] = ["low", "medium", "high", "urgent"];

function SlaBadge({
  ticket,
  nowMs,
}: {
  ticket: TicketResponse;
  nowMs: number;
}) {
  if (ticket.status === "resolved" || ticket.status === "closed") {
    return <Badge variant="outline">{ticket.status.replace("_", " ")}</Badge>;
  }
  if (ticket.is_overdue) {
    return (
      <Badge variant="destructive" className="gap-1">
        <AlertTriangle className="h-3 w-3" aria-hidden="true" />
        <span>Overdue</span>
      </Badge>
    );
  }
  const msRemaining = Math.max(0, new Date(ticket.due_at).getTime() - nowMs);
  const hoursRemaining = Math.max(1, Math.ceil(msRemaining / (1000 * 60 * 60)));
  return (
    <Badge variant="secondary" className="gap-1">
      <Clock className="h-3 w-3" aria-hidden="true" />
      <span>Due in {hoursRemaining}h</span>
    </Badge>
  );
}

function NewTicketCard({
  onCreated,
  onCancel,
}: {
  onCreated: (ticket: TicketResponse) => void;
  onCancel: () => void;
}) {
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [category, setCategory] = useState<TicketCategory>("software");
  const [priority, setPriority] = useState<TicketPriority>("medium");
  const [formError, setFormError] = useState<string | null>(null);
  const [triageNote, setTriageNote] = useState<string | null>(null);
  const [deflection, setDeflection] = useState<KnowledgeSearchResponse | null>(
    null,
  );

  const createMutation = useCreateTicket();
  const deflectMutation = useDeflectTicket();
  const triageMutation = useTriageSuggest();

  async function handleDeflect() {
    setFormError(null);
    const query = `${title} ${description}`.trim();
    if (query.length < 3) {
      setFormError(
        "Enter a title or summary before checking the Knowledge Base.",
      );
      return;
    }
    const result = await deflectMutation.mutateAsync(query);
    setDeflection(result);
  }

  async function handleTriage() {
    setFormError(null);
    setTriageNote(null);
    if (title.trim().length < 3 || !description.trim()) {
      setFormError(
        "Provide a title (min 3 chars) and description to run AI triage.",
      );
      return;
    }
    try {
      const suggestion = await triageMutation.mutateAsync({
        title: title.trim(),
        description: description.trim(),
      });
      setCategory(suggestion.category);
      setPriority(suggestion.priority);
      setTriageNote(suggestion.summary);
    } catch (err) {
      if (err instanceof ApiError) {
        setTriageNote(err.message);
      } else {
        setTriageNote(
          "AI triage unavailable; select category and priority manually.",
        );
      }
    }
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFormError(null);
    if (title.trim().length < 3) {
      setFormError("Title must be at least 3 characters.");
      return;
    }
    if (!description.trim()) {
      setFormError("Description is required.");
      return;
    }
    try {
      const created = await createMutation.mutateAsync({
        title: title.trim(),
        description: description.trim(),
        category,
        priority,
      });
      onCreated(created);
    } catch (err) {
      if (err instanceof ApiError) {
        setFormError(err.message);
      } else {
        setFormError("Unable to create ticket.");
      }
    }
  }

  return (
    <Card>
      <CardHeader>
        <div className="flex items-center justify-between gap-2">
          <div>
            <CardTitle className="text-base">New Support Ticket</CardTitle>
            <CardDescription>
              Check the Knowledge Base for instant answers before opening a
              ticket.
            </CardDescription>
          </div>
          <Button variant="ghost" size="sm" onClick={onCancel}>
            Cancel
          </Button>
        </div>
      </CardHeader>
      <CardContent>
        <form onSubmit={handleSubmit} className="space-y-4" noValidate>
          {formError && (
            <div
              role="alert"
              className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-sm text-destructive"
            >
              {formError}
            </div>
          )}

          <div className="space-y-1.5">
            <Label htmlFor="ticket-title">Title</Label>
            <Input
              id="ticket-title"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g. Corporate SSO login fails with ERR-5042"
            />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="ticket-description">Description</Label>
            <textarea
              id="ticket-description"
              rows={3}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Describe what happened and steps you already tried..."
              className="flex w-full rounded-md border border-input bg-card px-3 py-2 text-sm text-foreground shadow-xs placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            />
          </div>

          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={handleDeflect}
              disabled={deflectMutation.isPending}
            >
              <BookOpen className="h-3.5 w-3.5" aria-hidden="true" />
              <span>
                {deflectMutation.isPending
                  ? "Checking KB..."
                  : "Search KB for fix"}
              </span>
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={handleTriage}
              disabled={triageMutation.isPending}
            >
              <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
              <span>
                {triageMutation.isPending
                  ? "Analyzing..."
                  : "AI Triage Suggest"}
              </span>
            </Button>
          </div>

          {deflection && (
            <div className="rounded-lg border border-border bg-accent/40 p-3 text-sm">
              <p className="font-medium text-foreground">
                Instant Knowledge Base Check
              </p>
              {deflection.abstained || !deflection.answer ? (
                <p className="mt-1 text-xs text-muted-foreground">
                  No direct KB fix found — proceed to submit your ticket below.
                </p>
              ) : (
                <div className="mt-1 space-y-1.5">
                  <p className="text-xs leading-relaxed text-foreground">
                    {deflection.answer}
                  </p>
                  {deflection.citations.map((item) => (
                    <p
                      key={item.chunk_id}
                      className="text-xs text-muted-foreground"
                    >
                      [{item.index}] {item.document_title}: {item.snippet}
                    </p>
                  ))}
                </div>
              )}
            </div>
          )}

          {triageNote && (
            <p className="rounded-md border border-border bg-muted/50 px-3 py-2 text-xs text-muted-foreground">
              {triageNote}
            </p>
          )}

          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="ticket-category">Category</Label>
              <select
                id="ticket-category"
                value={category}
                onChange={(e) => setCategory(e.target.value as TicketCategory)}
                className="flex h-9 w-full rounded-md border border-input bg-card px-3 py-1 text-sm text-foreground"
              >
                {CATEGORIES.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="ticket-priority">Priority</Label>
              <select
                id="ticket-priority"
                value={priority}
                onChange={(e) => setPriority(e.target.value as TicketPriority)}
                className="flex h-9 w-full rounded-md border border-input bg-card px-3 py-1 text-sm text-foreground"
              >
                {PRIORITIES.map((p) => (
                  <option key={p} value={p}>
                    {p}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <Button type="submit" disabled={createMutation.isPending}>
            {createMutation.isPending ? "Submitting..." : "Submit Ticket"}
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}

function TicketDetailPanel({
  ticket,
  nowMs,
}: {
  ticket: TicketResponse;
  nowMs: number;
}) {
  const { user, isReviewer } = useAuth();
  const [commentBody, setCommentBody] = useState("");
  const [isInternal, setIsInternal] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [copilotRunId, setCopilotRunId] = useState<string | null>(null);

  const commentsQuery = useTicketComments(ticket.id);
  const activityQuery = useTicketActivity(ticket.id);
  const updateMutation = useUpdateTicket(ticket.id);
  const commentMutation = useAddTicketComment(ticket.id);
  const createRunMutation = useCreateRun();

  async function handleRunCopilot() {
    setActionError(null);
    setCopilotRunId(null);
    try {
      const run = await createRunMutation.mutateAsync({
        input_text: `${ticket.title}\n${ticket.description}`,
        ticket_id: ticket.id,
      });
      setCopilotRunId(run.id);
    } catch (err) {
      setActionError(
        err instanceof ApiError
          ? err.message
          : "Failed to trigger AI Copilot run.",
      );
    }
  }

  async function applyUpdate(patch: {
    status?: TicketStatus;
    assigned_to?: string | null;
  }) {
    setActionError(null);
    try {
      await updateMutation.mutateAsync(patch);
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Update failed.");
    }
  }

  async function handleComment(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setActionError(null);
    if (!commentBody.trim()) {
      setActionError("Comment cannot be blank.");
      return;
    }
    try {
      await commentMutation.mutateAsync({
        body: commentBody.trim(),
        is_internal: isInternal,
      });
      setCommentBody("");
      setIsInternal(false);
    } catch (err) {
      setActionError(
        err instanceof ApiError ? err.message : "Failed to add comment.",
      );
    }
  }

  const comments = commentsQuery.data?.items ?? [];
  const activities = activityQuery.data?.items ?? [];

  return (
    <Card>
      <CardHeader className="space-y-2">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <CardTitle className="text-lg">{ticket.title}</CardTitle>
            <CardDescription className="mt-1">
              {ticket.category} · Priority: {ticket.priority} · Status:{" "}
              {ticket.status.replace("_", " ")}
            </CardDescription>
          </div>
          <SlaBadge ticket={ticket} nowMs={nowMs} />
        </div>
        <p className="whitespace-pre-line text-sm text-foreground">
          {ticket.description}
        </p>

        {actionError && (
          <div
            role="alert"
            className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive"
          >
            {actionError}
          </div>
        )}

        <div className="flex flex-wrap gap-2 pt-2">
          {isReviewer && user && ticket.assigned_to !== user.id && (
            <Button
              size="sm"
              variant="outline"
              onClick={() => void applyUpdate({ assigned_to: user.id })}
            >
              <UserCheck className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Assign to me</span>
            </Button>
          )}
          {isReviewer && ticket.status === "open" && (
            <Button
              size="sm"
              onClick={() => void applyUpdate({ status: "in_progress" })}
            >
              Start Progress
            </Button>
          )}
          {isReviewer && ticket.status === "in_progress" && (
            <Button
              size="sm"
              onClick={() => void applyUpdate({ status: "resolved" })}
            >
              <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Mark Resolved</span>
            </Button>
          )}
          {ticket.status === "resolved" && (
            <Button
              size="sm"
              variant="secondary"
              onClick={() => void applyUpdate({ status: "closed" })}
            >
              Close Ticket
            </Button>
          )}
          {ticket.status !== "closed" && (
            <Button
              size="sm"
              variant="outline"
              disabled={createRunMutation.isPending}
              onClick={() => void handleRunCopilot()}
            >
              <Bot className="h-3.5 w-3.5" aria-hidden="true" />
              <span>
                {createRunMutation.isPending
                  ? "Starting Copilot..."
                  : "Run AI Copilot"}
              </span>
            </Button>
          )}
        </div>
        {copilotRunId && (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-primary/30 bg-primary/5 px-3 py-2 text-xs">
            <span>
              AI Copilot run{" "}
              <span className="font-mono">{copilotRunId.slice(0, 8)}</span> is
              queued for review.
            </span>
            {isReviewer && (
              <Link
                to="/approvals"
                className="font-medium text-primary underline underline-offset-4"
              >
                Open Approvals
              </Link>
            )}
          </div>
        )}
      </CardHeader>

      <Separator />

      <CardContent className="space-y-6 pt-5">
        <div className="space-y-3">
          <h4 className="text-sm font-semibold">
            Comments ({comments.length})
          </h4>
          {comments.length === 0 ? (
            <p className="text-xs text-muted-foreground">No comments yet.</p>
          ) : (
            <div className="space-y-2">
              {comments.map((c) => (
                <div
                  key={c.id}
                  className={cn(
                    "rounded-lg border p-3 text-sm",
                    c.is_internal
                      ? "border-amber-500/40 bg-amber-500/10"
                      : "border-border bg-background/50",
                  )}
                >
                  <div className="mb-1 flex items-center justify-between gap-2 text-xs text-muted-foreground">
                    <span className="font-medium text-foreground">
                      {c.author.full_name}
                    </span>
                    {c.is_internal && (
                      <Badge variant="outline" className="gap-1">
                        <Lock className="h-3 w-3" aria-hidden="true" />
                        <span>Internal note</span>
                      </Badge>
                    )}
                  </div>
                  <p className="whitespace-pre-line">{c.body}</p>
                </div>
              ))}
            </div>
          )}

          <form onSubmit={handleComment} className="space-y-2 pt-2">
            <Label htmlFor="ticket-comment" className="sr-only">
              Comment
            </Label>
            <div className="flex gap-2">
              <Input
                id="ticket-comment"
                value={commentBody}
                onChange={(e) => setCommentBody(e.target.value)}
                placeholder={
                  isInternal
                    ? "Add an internal staff note..."
                    : "Write a reply..."
                }
              />
              <Button type="submit" disabled={commentMutation.isPending}>
                <Send className="h-4 w-4" aria-hidden="true" />
                <span>Send</span>
              </Button>
            </div>
            {isReviewer && (
              <label className="flex items-center gap-2 text-xs text-muted-foreground">
                <input
                  type="checkbox"
                  checked={isInternal}
                  onChange={(e) => setIsInternal(e.target.checked)}
                />
                <span>Internal ops note (hidden from requester)</span>
              </label>
            )}
          </form>
        </div>

        <Separator />

        <div className="space-y-2">
          <h4 className="text-sm font-semibold">Activity Trail</h4>
          {activities.length === 0 ? (
            <p className="text-xs text-muted-foreground">
              No recorded activity.
            </p>
          ) : (
            <ul className="space-y-1 text-xs text-muted-foreground">
              {activities.map((entry) => (
                <li key={entry.id}>
                  <span className="font-medium text-foreground">
                    {entry.actor.full_name}
                  </span>{" "}
                  · {entry.action.replace("_", " ")}
                </li>
              ))}
            </ul>
          )}
        </div>
      </CardContent>
    </Card>
  );
}

export function TicketsPage() {
  const { user, token, isReviewer, isAdmin } = useAuth();
  const [activeTab, setActiveTab] = useState<QueueTab>("all");
  const [searchTerm, setSearchTerm] = useState("");
  const [showNewForm, setShowNewForm] = useState(false);
  const [selectedTicketId, setSelectedTicketId] = useState<string | null>(null);
  const [exportError, setExportError] = useState<string | null>(null);
  const [nowMs, setNowMs] = useState(() => Date.now());

  useEffect(() => {
    const timer = window.setInterval(() => setNowMs(Date.now()), 60_000);
    return () => window.clearInterval(timer);
  }, []);

  const filters: TicketFilters = useMemo(() => {
    const next: TicketFilters = {};
    if (searchTerm.trim()) next.q = searchTerm.trim();
    if (activeTab === "unassigned") next.unassigned = true;
    if (activeTab === "assigned_to_me" && user) next.assigned_to = user.id;
    if (activeTab === "overdue") next.overdue = true;
    if (activeTab === "urgent") next.priority = "urgent";
    return next;
  }, [activeTab, searchTerm, user]);

  const ticketsQuery = useTickets(filters);
  const tickets = ticketsQuery.data?.items ?? [];
  const activeTicket =
    tickets.find((item) => item.id === selectedTicketId) ?? tickets[0] ?? null;

  async function handleExportCsv() {
    if (!token) return;
    setExportError(null);
    try {
      const csvText = await downloadTicketsCsv(token, filters);
      const blob = new Blob([csvText], { type: "text/csv;charset=utf-8;" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = "service_tickets_export.csv";
      link.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setExportError(
        err instanceof ApiError ? err.message : "CSV export failed.",
      );
    }
  }

  const tabs: Array<{ id: QueueTab; label: string; staffOnly?: boolean }> = [
    { id: "all", label: isReviewer ? "All Tickets" : "My Tickets" },
    { id: "unassigned", label: "Unassigned", staffOnly: true },
    { id: "assigned_to_me", label: "Assigned to me", staffOnly: true },
    { id: "overdue", label: "Overdue" },
    { id: "urgent", label: "Urgent" },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-accent text-accent-foreground">
            <Ticket className="h-5 w-5" aria-hidden="true" />
          </div>
          <div>
            <h1 className="text-2xl font-semibold tracking-tight">
              Service Tickets
            </h1>
            <p className="text-sm text-muted-foreground">
              SLA-tracked requests, Knowledge Base deflection, and staff triage.
            </p>
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          {isAdmin && (
            <Button
              variant="outline"
              size="sm"
              onClick={() => void handleExportCsv()}
            >
              <Download className="h-4 w-4" aria-hidden="true" />
              <span>Export CSV</span>
            </Button>
          )}
          <Button size="sm" onClick={() => setShowNewForm((prev) => !prev)}>
            <Plus className="h-4 w-4" aria-hidden="true" />
            <span>New Ticket</span>
          </Button>
        </div>
      </div>

      {exportError && (
        <div
          role="alert"
          className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-sm text-destructive"
        >
          {exportError}
        </div>
      )}

      {showNewForm && (
        <NewTicketCard
          onCreated={(created) => {
            setShowNewForm(false);
            setSelectedTicketId(created.id);
          }}
          onCancel={() => setShowNewForm(false)}
        />
      )}

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-1.5">
          {tabs
            .filter((tab) => !tab.staffOnly || isReviewer)
            .map((tab) => (
              <Button
                key={tab.id}
                size="sm"
                variant={activeTab === tab.id ? "default" : "outline"}
                onClick={() => setActiveTab(tab.id)}
              >
                {tab.label}
              </Button>
            ))}
        </div>

        <div className="relative w-full sm:w-64">
          <Search
            className="pointer-events-none absolute top-2.5 left-2.5 h-4 w-4 text-muted-foreground"
            aria-hidden="true"
          />
          <Label htmlFor="ticket-search" className="sr-only">
            Search tickets
          </Label>
          <Input
            id="ticket-search"
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            placeholder="Search tickets..."
            className="pl-8"
          />
        </div>
      </div>

      <div className="grid gap-4 lg:grid-cols-[340px_1fr]">
        <Card className="h-fit">
          <CardHeader className="pb-3">
            <CardTitle className="text-sm">
              Queue ({ticketsQuery.data?.total ?? 0})
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-2">
            {ticketsQuery.isLoading ? (
              <p className="text-xs text-muted-foreground">
                Loading tickets...
              </p>
            ) : ticketsQuery.isError ? (
              <p className="text-xs text-destructive">
                Failed to load tickets.
              </p>
            ) : tickets.length === 0 ? (
              <p className="text-xs text-muted-foreground">
                No matching tickets.
              </p>
            ) : (
              tickets.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setSelectedTicketId(item.id)}
                  className={cn(
                    "w-full space-y-1 rounded-lg border p-3 text-left transition-colors",
                    activeTicket?.id === item.id
                      ? "border-primary bg-accent/50"
                      : "border-border hover:bg-secondary/60",
                  )}
                >
                  <div className="flex items-start justify-between gap-2">
                    <span className="line-clamp-1 text-sm font-medium text-foreground">
                      {item.title}
                    </span>
                    <SlaBadge ticket={item} nowMs={nowMs} />
                  </div>
                  <p className="text-xs text-muted-foreground">
                    {item.priority} · {item.status.replace("_", " ")}
                  </p>
                </button>
              ))
            )}
          </CardContent>
        </Card>

        {activeTicket ? (
          <TicketDetailPanel
            key={activeTicket.id}
            ticket={activeTicket}
            nowMs={nowMs}
          />
        ) : (
          <Card>
            <CardContent className="p-8 text-center text-sm text-muted-foreground">
              Select a ticket from the queue or create a new request.
            </CardContent>
          </Card>
        )}
      </div>
    </div>
  );
}
