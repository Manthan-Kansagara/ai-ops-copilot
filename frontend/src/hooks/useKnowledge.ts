import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  askInConversation,
  createConversation,
  deleteDocument,
  getConversation,
  listConversations,
  listDocuments,
  submitAnswerFeedback,
  updateDocumentVisibility,
  uploadDocument,
} from "@/api/knowledge";
import type { DocumentVisibility, FeedbackRating } from "@/api/types";
import { useAuth } from "@/hooks/useAuth";

export function useDocuments() {
  const { token } = useAuth();
  return useQuery({
    queryKey: ["documents"],
    queryFn: () => listDocuments(token ?? ""),
    enabled: Boolean(token),
    // Poll briefly when any uploaded document is still processing in background.
    refetchInterval: (query) => {
      const items = query.state.data?.items ?? [];
      return items.some((doc) => doc.status === "processing") ? 2500 : false;
    },
  });
}

export function useUploadDocument() {
  const { token } = useAuth();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: {
      file: File;
      title?: string;
      visibility: DocumentVisibility;
    }) => uploadDocument(token ?? "", input),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["documents"] });
    },
  });
}

export function useUpdateDocumentVisibility() {
  const { token } = useAuth();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      id,
      visibility,
    }: {
      id: string;
      visibility: DocumentVisibility;
    }) => updateDocumentVisibility(token ?? "", id, visibility),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["documents"] });
    },
  });
}

export function useDeleteDocument() {
  const { token } = useAuth();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (documentId: string) => deleteDocument(token ?? "", documentId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["documents"] });
    },
  });
}

export function useConversations() {
  const { token } = useAuth();
  return useQuery({
    queryKey: ["conversations"],
    queryFn: () => listConversations(token ?? ""),
    enabled: Boolean(token),
  });
}

export function useConversationDetail(conversationId: string | null) {
  const { token } = useAuth();
  return useQuery({
    queryKey: ["conversation", conversationId],
    queryFn: () => getConversation(token ?? "", conversationId ?? ""),
    enabled: Boolean(token && conversationId),
  });
}

export function useCreateConversation() {
  const { token } = useAuth();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (title?: string) => createConversation(token ?? "", title),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["conversations"] });
    },
  });
}

export function useAskQuestion() {
  const { token } = useAuth();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      conversationId,
      question,
    }: {
      conversationId: string;
      question: string;
    }) => askInConversation(token ?? "", conversationId, question),
    onSuccess: (_data, variables) => {
      void queryClient.invalidateQueries({
        queryKey: ["conversation", variables.conversationId],
      });
      void queryClient.invalidateQueries({ queryKey: ["conversations"] });
    },
  });
}

export function useSubmitFeedback(conversationId: string | null) {
  const { token } = useAuth();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      messageId,
      rating,
    }: {
      messageId: string;
      rating: FeedbackRating;
    }) => submitAnswerFeedback(token ?? "", messageId, rating),
    onSuccess: () => {
      if (conversationId) {
        void queryClient.invalidateQueries({
          queryKey: ["conversation", conversationId],
        });
      }
    },
  });
}
