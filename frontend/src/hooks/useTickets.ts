import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  addTicketComment,
  createTicket,
  deflectTicketQuery,
  listTicketActivity,
  listTicketComments,
  listTickets,
  suggestTicketTriage,
  updateTicket,
  type TicketFilters,
} from "@/api/tickets";
import type { TicketCategory, TicketPriority, TicketStatus } from "@/api/types";
import { useAuth } from "@/hooks/useAuth";

export function useTickets(filters: TicketFilters) {
  const { token } = useAuth();
  return useQuery({
    queryKey: ["tickets", filters],
    queryFn: () => listTickets(token ?? "", filters),
    enabled: Boolean(token),
  });
}

export function useTicketComments(ticketId: string | null) {
  const { token } = useAuth();
  return useQuery({
    queryKey: ["ticket-comments", ticketId],
    queryFn: () => listTicketComments(token ?? "", ticketId ?? ""),
    enabled: Boolean(token && ticketId),
  });
}

export function useTicketActivity(ticketId: string | null) {
  const { token } = useAuth();
  return useQuery({
    queryKey: ["ticket-activity", ticketId],
    queryFn: () => listTicketActivity(token ?? "", ticketId ?? ""),
    enabled: Boolean(token && ticketId),
  });
}

export function useCreateTicket() {
  const { token } = useAuth();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: {
      title: string;
      description: string;
      category: TicketCategory;
      priority: TicketPriority;
    }) => createTicket(token ?? "", input),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["tickets"] });
      void queryClient.invalidateQueries({ queryKey: ["dashboard-stats"] });
    },
  });
}

export function useUpdateTicket(ticketId: string | null) {
  const { token } = useAuth();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (patch: {
      status?: TicketStatus;
      priority?: TicketPriority;
      category?: TicketCategory;
      assigned_to?: string | null;
    }) => updateTicket(token ?? "", ticketId ?? "", patch),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["tickets"] });
      void queryClient.invalidateQueries({
        queryKey: ["ticket-activity", ticketId],
      });
      void queryClient.invalidateQueries({ queryKey: ["dashboard-stats"] });
    },
  });
}

export function useAddTicketComment(ticketId: string | null) {
  const { token } = useAuth();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: { body: string; is_internal: boolean }) =>
      addTicketComment(token ?? "", ticketId ?? "", input),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: ["ticket-comments", ticketId],
      });
      void queryClient.invalidateQueries({
        queryKey: ["ticket-activity", ticketId],
      });
    },
  });
}

export function useDeflectTicket() {
  const { token } = useAuth();
  return useMutation({
    mutationFn: (query: string) => deflectTicketQuery(token ?? "", query),
  });
}

export function useTriageSuggest() {
  const { token } = useAuth();
  return useMutation({
    mutationFn: (input: { title: string; description: string }) =>
      suggestTicketTriage(token ?? "", input),
  });
}
