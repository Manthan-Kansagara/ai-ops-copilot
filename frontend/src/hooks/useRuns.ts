import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  approveRun,
  createRun,
  getRunDetail,
  listRunAudit,
  listRuns,
  rejectRun,
} from "@/api/runs";
import type { RunState } from "@/api/types";
import { useAuth } from "@/hooks/useAuth";

export function useRuns(state?: RunState, enabled = true) {
  const { token } = useAuth();
  return useQuery({
    queryKey: ["runs", state ?? "all"],
    queryFn: () => listRuns(token ?? "", state),
    enabled: Boolean(token) && enabled,
  });
}

export function useRunDetail(runId: string | null) {
  const { token } = useAuth();
  return useQuery({
    queryKey: ["run-detail", runId],
    queryFn: () => getRunDetail(token ?? "", runId ?? ""),
    enabled: Boolean(token && runId),
  });
}

export function useRunAudit(runId: string | null) {
  const { token } = useAuth();
  return useQuery({
    queryKey: ["run-audit", runId],
    queryFn: () => listRunAudit(token ?? "", runId ?? ""),
    enabled: Boolean(token && runId),
  });
}

export function useCreateRun() {
  const { token } = useAuth();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: { input_text: string; ticket_id?: string }) =>
      createRun(token ?? "", input),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["runs"] });
    },
  });
}

export function useApproveRun(runId: string | null) {
  const { token } = useAuth();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: {
      comment?: string;
      edited_action?: {
        action_type: string;
        arguments: Record<string, unknown>;
      };
    }) => approveRun(token ?? "", runId ?? "", payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["runs"] });
      void queryClient.invalidateQueries({ queryKey: ["run-detail", runId] });
      void queryClient.invalidateQueries({ queryKey: ["run-audit", runId] });
      void queryClient.invalidateQueries({ queryKey: ["ticket-comments"] });
      void queryClient.invalidateQueries({ queryKey: ["tickets"] });
    },
  });
}

export function useRejectRun(runId: string | null) {
  const { token } = useAuth();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (comment?: string) =>
      rejectRun(token ?? "", runId ?? "", comment),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["runs"] });
      void queryClient.invalidateQueries({ queryKey: ["run-detail", runId] });
      void queryClient.invalidateQueries({ queryKey: ["run-audit", runId] });
    },
  });
}
