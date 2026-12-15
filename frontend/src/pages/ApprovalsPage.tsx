import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  ClipboardCheck,
  Clock,
  Pencil,
  Play,
  ShieldAlert,
  ShieldCheck,
  Wrench,
  XCircle,
} from "lucide-react";
import { useState, type FormEvent } from "react";

import { ApiError } from "@/api/client";
import type {
  AuditLogResponse,
  RunDetailResponse,
  RunState,
  RunSummaryResponse,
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
import {
  useApproveRun,
  useCreateRun,
  useRejectRun,
  useRunAudit,
  useRunDetail,
  useRuns,
} from "@/hooks/useRuns";
import { cn } from "@/lib/utils";

const FILTER_TABS: Array<{ label: string; state?: RunState }> = [
  { label: "All" },
  { label: "Awaiting Approval", state: "awaiting_approval" },
  { label: "Completed", state: "completed" },
  { label: "Rejected", state: "rejected" },
  { label: "Manual Review", state: "needs_manual_review" },
];

function stateVariant(
  state: RunState,
): "default" | "secondary" | "destructive" | "outline" {
  switch (state) {
    case "completed":
    case "approved":
      return "default";
    case "awaiting_approval":
      return "secondary";
    case "rejected":
    case "failed":
    case "needs_manual_review":
      return "destructive";
    default:
      return "outline";
  }
}

function formatStateLabel(state: RunState): string {
  return state.replaceAll("_", " ");
}

function extractActionFields(action: Record<string, unknown> | null): {
  actionType: string;
  argumentsObj: Record<string, unknown>;
  rationale: string;
  requiresAdmin: boolean;
} | null {
  if (!action) {
    return null;
  }
  const actionType =
    typeof action.action_type === "string" ? action.action_type : "unknown";
  const rawArgs = action.arguments;
  const argumentsObj =
    rawArgs && typeof rawArgs === "object" && !Array.isArray(rawArgs)
      ? (rawArgs as Record<string, unknown>)
      : {};
  const rationale =
    typeof action.rationale === "string" ? action.rationale : "";
  const amount =
    typeof argumentsObj.amount === "number" ? argumentsObj.amount : 0;
  const requiresAdmin =
    Boolean(action.requires_admin_approval) ||
    (actionType === "issue_credit" && amount > 100);
  return { actionType, argumentsObj, rationale, requiresAdmin };
}

function RunAuditSection({ items }: { items: AuditLogResponse[] }) {
  return (
    <div className="space-y-2.5">
      <h4 className="flex items-center gap-1.5 text-sm font-semibold">
        <ClipboardCheck className="h-4 w-4 text-primary" aria-hidden="true" />
        <span>Audit Trail ({items.length})</span>
      </h4>
      {items.length === 0 ? (
        <p className="text-xs text-muted-foreground">No audit events yet.</p>
      ) : (
        <ul className="space-y-1.5 text-xs">
          {items.map((entry) => (
            <li
              key={entry.id}
              className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border/70 bg-background/50 px-3 py-2"
            >
              <div className="flex items-center gap-2">
                <Badge variant="outline" className="text-[11px] uppercase">
                  {entry.actor_type}
                </Badge>
                <span className="font-medium text-foreground">
                  {entry.event.replaceAll("_", " ")}
                </span>
              </div>
              <span className="text-muted-foreground">
                {new Date(entry.created_at).toLocaleString()}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function RunDetailPanel({
  detail,
  auditItems,
  isAuditLoading,
}: {
  detail: RunDetailResponse;
  auditItems: AuditLogResponse[];
  isAuditLoading: boolean;
}) {
  const { user, isAdmin } = useAuth();
  const approveMutation = useApproveRun(detail.id);
  const rejectMutation = useRejectRun(detail.id);

  const proposal = extractActionFields(
    detail.final_action ?? detail.proposed_action,
  );
  const proposalJson = proposal
    ? JSON.stringify(proposal.argumentsObj, null, 2)
    : "{}";

  const [comment, setComment] = useState("");
  const [isEditingAction, setIsEditingAction] = useState(false);
  const [editedArgsJson, setEditedArgsJson] = useState(proposalJson);
  const [decisionError, setDecisionError] = useState<string | null>(null);

  const isSelfRun = Boolean(user && user.id === detail.requester_id);
  const isAwaiting = detail.state === "awaiting_approval";
  const adminBlocked = Boolean(
    proposal?.requiresAdmin && !isAdmin && !isEditingAction,
  );

  async function handleApprove() {
    setDecisionError(null);
    let editedAction:
      { action_type: string; arguments: Record<string, unknown> } | undefined;

    if (isEditingAction && proposal) {
      try {
        const parsed = JSON.parse(editedArgsJson) as unknown;
        if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
          setDecisionError("Edited arguments must be a JSON object.");
          return;
        }
        editedAction = {
          action_type: proposal.actionType,
          arguments: parsed as Record<string, unknown>,
        };
      } catch {
        setDecisionError("Edited arguments contain invalid JSON.");
        return;
      }
    }

    try {
      await approveMutation.mutateAsync({
        comment: comment.trim() || undefined,
        edited_action: editedAction,
      });
      setIsEditingAction(false);
    } catch (err) {
      setDecisionError(
        err instanceof ApiError ? err.message : "Failed to approve run.",
      );
    }
  }

  async function handleReject() {
    setDecisionError(null);
    try {
      await rejectMutation.mutateAsync(comment.trim() || undefined);
    } catch (err) {
      setDecisionError(
        err instanceof ApiError ? err.message : "Failed to reject run.",
      );
    }
  }

  const classificationCategory =
    detail.classification && typeof detail.classification.category === "string"
      ? detail.classification.category
      : null;
  const classificationUrgency =
    detail.classification && typeof detail.classification.urgency === "string"
      ? detail.classification.urgency
      : null;

  return (
    <Card>
      <CardHeader className="space-y-2">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <CardTitle className="text-base">
              Run {detail.id.slice(0, 8)}
            </CardTitle>
            <CardDescription className="mt-1">
              {detail.ticket_id
                ? `Linked Ticket: ${detail.ticket_id.slice(0, 8)}`
                : "Standalone Copilot Run"}{" "}
              · Created {new Date(detail.created_at).toLocaleString()}
            </CardDescription>
          </div>
          <Badge variant={stateVariant(detail.state)}>
            {formatStateLabel(detail.state)}
          </Badge>
        </div>

        <p className="whitespace-pre-line rounded-md border border-border/70 bg-background/50 p-3 text-sm text-foreground">
          {detail.input_text}
        </p>

        {(classificationCategory || classificationUrgency) && (
          <div className="flex flex-wrap gap-2 pt-1 text-xs">
            {classificationCategory && (
              <Badge variant="outline">
                Category: {classificationCategory}
              </Badge>
            )}
            {classificationUrgency && (
              <Badge variant="outline">Urgency: {classificationUrgency}</Badge>
            )}
          </div>
        )}

        {detail.failure_reason && (
          <div
            role="alert"
            className="flex items-start gap-2 rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive"
          >
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            <span>{detail.failure_reason}</span>
          </div>
        )}
      </CardHeader>

      <Separator />

      <CardContent className="space-y-5 pt-5">
        <div className="space-y-2.5">
          <h4 className="flex items-center gap-1.5 text-sm font-semibold">
            <Wrench className="h-4 w-4 text-primary" aria-hidden="true" />
            <span>Read-Only Tool Calls ({detail.tool_calls.length})</span>
          </h4>
          {detail.tool_calls.length === 0 ? (
            <p className="text-xs text-muted-foreground">
              No read-only tool calls recorded for this run.
            </p>
          ) : (
            <div className="space-y-2">
              {detail.tool_calls.map((call) => (
                <div
                  key={call.id}
                  className="rounded-lg border border-border bg-background/50 p-3 text-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-mono font-semibold text-foreground">
                      {call.tool_name}
                    </span>
                    <div className="flex items-center gap-2">
                      {call.duration_ms !== null && (
                        <span className="text-muted-foreground">
                          {call.duration_ms} ms
                        </span>
                      )}
                      <Badge
                        variant={
                          call.status === "succeeded"
                            ? "secondary"
                            : "destructive"
                        }
                      >
                        {call.status}
                      </Badge>
                    </div>
                  </div>
                  <pre className="mt-2 overflow-x-auto rounded bg-muted/60 p-2 font-mono text-[11px] text-muted-foreground">
                    {JSON.stringify(call.output ?? call.input, null, 2)}
                  </pre>
                  {call.error_message && (
                    <p className="mt-1 text-destructive">
                      {call.error_message}
                    </p>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>

        <Separator />

        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h4 className="flex items-center gap-1.5 text-sm font-semibold">
              <Bot className="h-4 w-4 text-primary" aria-hidden="true" />
              <span>Proposed Action</span>
            </h4>
            {proposal && (
              <Badge variant="outline" className="font-mono">
                {proposal.actionType}
              </Badge>
            )}
          </div>

          {!proposal ? (
            <p className="text-xs text-muted-foreground">
              No side-effect action proposed.
            </p>
          ) : (
            <div className="space-y-3 rounded-lg border border-border bg-background/50 p-3.5">
              {proposal.requiresAdmin && (
                <div className="flex items-center gap-2 rounded-md border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-xs text-amber-700 dark:text-amber-300">
                  <ShieldAlert className="h-4 w-4 shrink-0" />
                  <span>Credits above $100 require Admin approval.</span>
                </div>
              )}

              {proposal.rationale && (
                <p className="text-xs text-muted-foreground">
                  {proposal.rationale}
                </p>
              )}

              {isEditingAction ? (
                <div className="space-y-1.5">
                  <Label htmlFor="edited-action-json" className="text-xs">
                    Edited Action Arguments (JSON)
                  </Label>
                  <textarea
                    id="edited-action-json"
                    rows={5}
                    value={editedArgsJson}
                    onChange={(e) => setEditedArgsJson(e.target.value)}
                    className="w-full rounded-md border border-input bg-background px-3 py-2 font-mono text-xs ring-offset-background focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  />
                </div>
              ) : (
                <pre className="overflow-x-auto rounded bg-muted/60 p-2.5 font-mono text-xs text-foreground">
                  {JSON.stringify(proposal.argumentsObj, null, 2)}
                </pre>
              )}

              {isAwaiting && (
                <div className="space-y-3 pt-1">
                  {isSelfRun ? (
                    <div className="rounded-md border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-xs text-amber-700 dark:text-amber-300">
                      Self-approval is disabled: another reviewer or admin must
                      approve or reject this run.
                    </div>
                  ) : (
                    <>
                      <div className="space-y-1.5">
                        <Label htmlFor="decision-comment" className="text-xs">
                          Reviewer Comment (optional)
                        </Label>
                        <Input
                          id="decision-comment"
                          value={comment}
                          onChange={(e) => setComment(e.target.value)}
                          placeholder="Note why you approved, edited, or rejected..."
                        />
                      </div>

                      {decisionError && (
                        <div
                          role="alert"
                          className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive"
                        >
                          {decisionError}
                        </div>
                      )}

                      <div className="flex flex-wrap gap-2">
                        <Button
                          size="sm"
                          disabled={
                            approveMutation.isPending ||
                            rejectMutation.isPending ||
                            adminBlocked
                          }
                          onClick={() => void handleApprove()}
                        >
                          <CheckCircle2 className="h-3.5 w-3.5" />
                          <span>
                            {approveMutation.isPending
                              ? "Executing..."
                              : isEditingAction
                                ? "Save Edit & Approve"
                                : "Approve & Execute"}
                          </span>
                        </Button>

                        <Button
                          size="sm"
                          type="button"
                          variant="outline"
                          onClick={() => setIsEditingAction((prev) => !prev)}
                        >
                          <Pencil className="h-3.5 w-3.5" />
                          <span>
                            {isEditingAction ? "Cancel Edit" : "Edit Arguments"}
                          </span>
                        </Button>

                        <Button
                          size="sm"
                          type="button"
                          variant="destructive"
                          disabled={
                            approveMutation.isPending ||
                            rejectMutation.isPending
                          }
                          onClick={() => void handleReject()}
                        >
                          <XCircle className="h-3.5 w-3.5" />
                          <span>
                            {rejectMutation.isPending
                              ? "Rejecting..."
                              : "Reject"}
                          </span>
                        </Button>
                      </div>
                    </>
                  )}
                </div>
              )}
            </div>
          )}
        </div>

        {(detail.approval || detail.execution) && (
          <>
            <Separator />
            <div className="space-y-2.5 text-xs">
              {detail.approval && (
                <div className="rounded-md border border-border bg-background/50 p-3">
                  <div className="flex items-center justify-between font-medium">
                    <span>Decision: {detail.approval.decision}</span>
                    <span className="text-muted-foreground">
                      {new Date(detail.approval.decided_at).toLocaleString()}
                    </span>
                  </div>
                  {detail.approval.comment && (
                    <p className="mt-1 text-muted-foreground">
                      Comment: {detail.approval.comment}
                    </p>
                  )}
                </div>
              )}
              {detail.execution && (
                <div className="rounded-md border border-border bg-background/50 p-3">
                  <div className="flex items-center justify-between font-medium">
                    <span>
                      Execution ({detail.execution.action_type}):{" "}
                      {detail.execution.status}
                    </span>
                    <span className="font-mono text-[11px] text-muted-foreground">
                      {detail.execution.execution_key}
                    </span>
                  </div>
                  {detail.execution.result && (
                    <pre className="mt-2 overflow-x-auto rounded bg-muted/60 p-2 font-mono text-[11px]">
                      {JSON.stringify(detail.execution.result, null, 2)}
                    </pre>
                  )}
                </div>
              )}
            </div>
          </>
        )}

        <Separator />

        {isAuditLoading ? (
          <p className="text-xs text-muted-foreground">Loading audit log...</p>
        ) : (
          <RunAuditSection items={auditItems} />
        )}
      </CardContent>
    </Card>
  );
}

export function ApprovalsPage() {
  const [stateFilter, setStateFilter] = useState<RunState | undefined>(
    undefined,
  );
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);
  const [promptInput, setPromptInput] = useState("");
  const [createError, setCreateError] = useState<string | null>(null);

  const runsQuery = useRuns(stateFilter);
  const createRunMutation = useCreateRun();

  const runs: RunSummaryResponse[] = runsQuery.data?.items ?? [];
  const activeRunId =
    selectedRunId && runs.some((r) => r.id === selectedRunId)
      ? selectedRunId
      : (runs[0]?.id ?? null);

  const detailQuery = useRunDetail(activeRunId);
  const auditQuery = useRunAudit(activeRunId);

  async function handleStartRun(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setCreateError(null);
    if (promptInput.trim().length < 5) {
      setCreateError("Please enter at least 5 characters for the copilot run.");
      return;
    }
    try {
      const created = await createRunMutation.mutateAsync({
        input_text: promptInput.trim(),
      });
      setPromptInput("");
      setSelectedRunId(created.id);
    } catch (err) {
      setCreateError(
        err instanceof ApiError ? err.message : "Failed to start workflow run.",
      );
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-accent text-accent-foreground">
            <ShieldCheck className="h-5 w-5" aria-hidden="true" />
          </div>
          <div>
            <h1 className="text-2xl font-semibold tracking-tight">
              Agent Approvals
            </h1>
            <p className="text-sm text-muted-foreground">
              LangGraph PostgresSaver human-in-the-loop review and FastMCP
              execution controls.
            </p>
          </div>
        </div>
        <Badge variant="outline">LangGraph HITL · /mcp</Badge>
      </div>

      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-base">Start Copilot Workflow</CardTitle>
          <CardDescription>
            Classify a support request, gather context via allowlisted tools,
            and pause for reviewer sign-off.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleStartRun} className="space-y-3">
            <div className="space-y-1.5">
              <Label htmlFor="run-input-text">Request / Prompt</Label>
              <textarea
                id="run-input-text"
                rows={2}
                value={promptInput}
                onChange={(e) => setPromptInput(e.target.value)}
                placeholder="Example: Customer C-101 asks for a $150 SLA credit after repeated ERR-5042 SSO failures."
                className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm ring-offset-background focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              />
            </div>
            {createError && (
              <div
                role="alert"
                className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive"
              >
                {createError}
              </div>
            )}
            <Button
              type="submit"
              size="sm"
              disabled={createRunMutation.isPending}
            >
              <Play className="h-3.5 w-3.5" />
              <span>
                {createRunMutation.isPending
                  ? "Starting Run..."
                  : "Run Copilot"}
              </span>
            </Button>
          </form>
        </CardContent>
      </Card>

      <div className="flex flex-wrap gap-2">
        {FILTER_TABS.map((tab) => {
          const active = stateFilter === tab.state;
          return (
            <Button
              key={tab.label}
              size="sm"
              variant={active ? "default" : "outline"}
              onClick={() => setStateFilter(tab.state)}
            >
              {tab.label}
            </Button>
          );
        })}
      </div>

      <div className="grid gap-6 lg:grid-cols-12">
        <div className="space-y-3 lg:col-span-5">
          {runsQuery.isLoading ? (
            <Card>
              <CardContent className="p-6 text-sm text-muted-foreground">
                Loading workflow runs...
              </CardContent>
            </Card>
          ) : runsQuery.isError ? (
            <Card>
              <CardContent className="p-6 text-sm text-destructive">
                Failed to load workflow runs.
              </CardContent>
            </Card>
          ) : runs.length === 0 ? (
            <Card>
              <CardContent className="p-6 text-sm text-muted-foreground">
                No workflow runs match this filter yet.
              </CardContent>
            </Card>
          ) : (
            runs.map((run) => {
              const selected = run.id === activeRunId;
              return (
                <button
                  key={run.id}
                  type="button"
                  onClick={() => setSelectedRunId(run.id)}
                  className={cn(
                    "w-full rounded-xl border p-4 text-left transition-colors",
                    selected
                      ? "border-primary bg-accent/40"
                      : "border-border bg-card hover:bg-accent/20",
                  )}
                >
                  <div className="flex items-start justify-between gap-2">
                    <p className="line-clamp-2 text-sm font-medium text-foreground">
                      {run.input_text}
                    </p>
                    <Badge
                      variant={stateVariant(run.state)}
                      className="shrink-0"
                    >
                      {formatStateLabel(run.state)}
                    </Badge>
                  </div>
                  <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                    <span className="inline-flex items-center gap-1">
                      <Clock className="h-3 w-3" />
                      {new Date(run.created_at).toLocaleDateString()}
                    </span>
                    {run.ticket_id && (
                      <Badge variant="outline" className="text-[11px]">
                        Ticket {run.ticket_id.slice(0, 8)}
                      </Badge>
                    )}
                  </div>
                </button>
              );
            })
          )}
        </div>

        <div className="lg:col-span-7">
          {!activeRunId ? (
            <Card>
              <CardContent className="p-8 text-center text-sm text-muted-foreground">
                Select a workflow run from the queue to inspect tool calls,
                proposed actions, and approval controls.
              </CardContent>
            </Card>
          ) : detailQuery.isLoading ? (
            <Card>
              <CardContent className="p-8 text-sm text-muted-foreground">
                Loading run details...
              </CardContent>
            </Card>
          ) : detailQuery.isError || !detailQuery.data ? (
            <Card>
              <CardContent className="p-8 text-sm text-destructive">
                Could not load workflow details.
              </CardContent>
            </Card>
          ) : (
            <RunDetailPanel
              key={detailQuery.data.id}
              detail={detailQuery.data}
              auditItems={auditQuery.data?.items ?? []}
              isAuditLoading={auditQuery.isLoading}
            />
          )}
        </div>
      </div>
    </div>
  );
}
