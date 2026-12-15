import {
  AlertCircle,
  BookOpen,
  ChevronDown,
  ChevronUp,
  FileText,
  Globe,
  Lock,
  MessageSquarePlus,
  Send,
  ThumbsDown,
  ThumbsUp,
  Trash2,
  Upload,
} from "lucide-react";
import { useState, type FormEvent } from "react";

import { ApiError } from "@/api/client";
import type {
  CitationItem,
  DocumentResponse,
  DocumentVisibility,
  MessageResponse,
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
import { useAuth } from "@/hooks/useAuth";
import {
  useAskQuestion,
  useConversationDetail,
  useConversations,
  useCreateConversation,
  useDeleteDocument,
  useDocuments,
  useSubmitFeedback,
  useUpdateDocumentVisibility,
  useUploadDocument,
} from "@/hooks/useKnowledge";
import { cn } from "@/lib/utils";

type KnowledgeTab = "qa" | "docs";

function CitationStrip({
  citations,
  label,
}: {
  citations: CitationItem[];
  label: string;
}) {
  const [expandedIdx, setExpandedIdx] = useState<number | null>(null);
  if (citations.length === 0) {
    return null;
  }

  return (
    <div className="mt-3 space-y-2 border-t border-border pt-2.5">
      <p className="text-xs font-medium text-muted-foreground">{label}</p>
      <div className="flex flex-wrap gap-1.5">
        {citations.map((item) => {
          const isOpen = expandedIdx === item.index;
          return (
            <Button
              key={`${item.chunk_id}-${item.index}`}
              variant="outline"
              size="sm"
              className="h-7 gap-1 text-xs"
              onClick={() => setExpandedIdx(isOpen ? null : item.index)}
            >
              <span>
                [{item.index}] {item.document_title}
                {item.page_number !== null ? ` p.${item.page_number}` : ""}
              </span>
              {isOpen ? (
                <ChevronUp className="h-3 w-3" aria-hidden="true" />
              ) : (
                <ChevronDown className="h-3 w-3" aria-hidden="true" />
              )}
            </Button>
          );
        })}
      </div>
      {expandedIdx !== null && (
        <div className="rounded-md border border-border bg-muted/50 p-2.5 text-xs text-muted-foreground">
          {citations
            .filter((item) => item.index === expandedIdx)
            .map((item) => (
              <p key={item.chunk_id} className="leading-relaxed">
                {item.snippet}
              </p>
            ))}
        </div>
      )}
    </div>
  );
}

function AssistantMessageCard({
  message,
  onFeedback,
}: {
  message: MessageResponse;
  onFeedback: (messageId: string, rating: "up" | "down") => void;
}) {
  return (
    <div className="max-w-2xl rounded-xl border border-border bg-card p-4 shadow-xs">
      <div className="mb-2 flex items-center justify-between gap-2">
        <Badge variant={message.abstained ? "outline" : "default"}>
          {message.abstained
            ? "Not found in accessible docs"
            : "Grounded answer"}
        </Badge>
        {message.latency_ms !== null && (
          <span className="text-xs text-muted-foreground">
            {message.latency_ms} ms
          </span>
        )}
      </div>

      <p className="whitespace-pre-line text-sm leading-relaxed text-foreground">
        {message.content}
      </p>

      {message.citations.length > 0 && (
        <CitationStrip citations={message.citations} label="Sources" />
      )}
      {message.abstained && message.closest_sources.length > 0 && (
        <CitationStrip
          citations={message.closest_sources}
          label="Closest sources checked"
        />
      )}

      <div className="mt-3 flex items-center gap-2 border-t border-border pt-2">
        <Button
          variant={message.user_feedback === "up" ? "default" : "ghost"}
          size="sm"
          aria-label="Mark answer helpful"
          onClick={() => onFeedback(message.id, "up")}
        >
          <ThumbsUp className="h-3.5 w-3.5" aria-hidden="true" />
          <span>Helpful</span>
        </Button>
        <Button
          variant={message.user_feedback === "down" ? "destructive" : "ghost"}
          size="sm"
          aria-label="Mark answer not helpful"
          onClick={() => onFeedback(message.id, "down")}
        >
          <ThumbsDown className="h-3.5 w-3.5" aria-hidden="true" />
          <span>Not helpful</span>
        </Button>
      </div>
    </div>
  );
}

function KnowledgeQAPanel() {
  const [selectedConvoId, setSelectedConvoId] = useState<string | null>(null);
  const [question, setQuestion] = useState("");
  const [askError, setAskError] = useState<string | null>(null);

  const conversationsQuery = useConversations();
  const detailQuery = useConversationDetail(selectedConvoId);
  const createConvo = useCreateConversation();
  const askQuestion = useAskQuestion();
  const submitFeedback = useSubmitFeedback(selectedConvoId);

  const conversations = conversationsQuery.data?.items ?? [];
  const messages = detailQuery.data?.messages ?? [];

  async function handleAsk(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setAskError(null);
    const cleaned = question.trim();
    if (!cleaned) {
      setAskError("Enter a question before sending.");
      return;
    }

    try {
      let targetConvoId = selectedConvoId;
      if (!targetConvoId) {
        const created = await createConvo.mutateAsync(undefined);
        targetConvoId = created.id;
        setSelectedConvoId(created.id);
      }
      await askQuestion.mutateAsync({
        conversationId: targetConvoId,
        question: cleaned,
      });
      setQuestion("");
    } catch (err) {
      if (err instanceof ApiError) {
        setAskError(err.message);
      } else {
        setAskError("Unable to get an answer right now.");
      }
    }
  }

  return (
    <div className="grid gap-4 lg:grid-cols-[260px_1fr]">
      <Card className="h-fit">
        <CardHeader className="pb-3">
          <div className="flex items-center justify-between gap-2">
            <CardTitle className="text-sm">Conversations</CardTitle>
            <Button
              size="sm"
              variant="outline"
              onClick={async () => {
                setAskError(null);
                const created = await createConvo.mutateAsync(undefined);
                setSelectedConvoId(created.id);
              }}
              disabled={createConvo.isPending}
            >
              <MessageSquarePlus className="h-3.5 w-3.5" aria-hidden="true" />
              <span>New</span>
            </Button>
          </div>
        </CardHeader>
        <CardContent className="space-y-1.5">
          {conversationsQuery.isLoading ? (
            <p className="text-xs text-muted-foreground">Loading threads...</p>
          ) : conversations.length === 0 ? (
            <p className="text-xs text-muted-foreground">
              No conversations yet. Ask below to start.
            </p>
          ) : (
            conversations.map((convo) => (
              <button
                key={convo.id}
                type="button"
                onClick={() => setSelectedConvoId(convo.id)}
                className={cn(
                  "w-full truncate rounded-md px-3 py-2 text-left text-xs transition-colors",
                  selectedConvoId === convo.id
                    ? "bg-accent font-medium text-accent-foreground"
                    : "text-muted-foreground hover:bg-secondary hover:text-foreground",
                )}
              >
                {convo.title}
              </button>
            ))
          )}
        </CardContent>
      </Card>

      <Card className="flex min-h-[480px] flex-col">
        <CardHeader className="border-b border-border pb-4">
          <CardTitle className="text-base">Grounded Q&amp;A</CardTitle>
          <CardDescription>
            Smart semantic and keyword search over your private documents and
            shared runbooks.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-1 flex-col justify-between gap-4 pt-4">
          <div className="space-y-4">
            {detailQuery.isLoading ? (
              <p className="text-sm text-muted-foreground">
                Loading conversation...
              </p>
            ) : messages.length === 0 ? (
              <div className="rounded-lg border border-dashed border-border p-6 text-center text-sm text-muted-foreground">
                Ask about error codes (for example ERR-5042), refund policies,
                or any uploaded doc.
              </div>
            ) : (
              messages.map((msg) =>
                msg.role === "user" ? (
                  <div key={msg.id} className="flex justify-end">
                    <div className="max-w-xl rounded-xl bg-primary px-4 py-2.5 text-sm text-primary-foreground">
                      {msg.content}
                    </div>
                  </div>
                ) : (
                  <AssistantMessageCard
                    key={msg.id}
                    message={msg}
                    onFeedback={(messageId, rating) =>
                      submitFeedback.mutate({ messageId, rating })
                    }
                  />
                ),
              )
            )}
          </div>

          <form
            onSubmit={handleAsk}
            className="space-y-2 border-t border-border pt-4"
            noValidate
          >
            {askError && (
              <div
                role="alert"
                className="flex items-center gap-2 rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive"
              >
                <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span>{askError}</span>
              </div>
            )}
            <div className="flex gap-2">
              <Label htmlFor="kb-question" className="sr-only">
                Question
              </Label>
              <Input
                id="kb-question"
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                placeholder="Ask a question about your documents..."
              />
              <Button
                type="submit"
                disabled={askQuestion.isPending || createConvo.isPending}
              >
                <Send className="h-4 w-4" aria-hidden="true" />
                <span>{askQuestion.isPending ? "Searching..." : "Ask"}</span>
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}

function DocumentRow({
  doc,
  canModify,
  onToggleVisibility,
  onDelete,
}: {
  doc: DocumentResponse;
  canModify: boolean;
  onToggleVisibility: (doc: DocumentResponse) => void;
  onDelete: (id: string) => void;
}) {
  const statusVariant =
    doc.status === "ready"
      ? "default"
      : doc.status === "failed"
        ? "destructive"
        : "secondary";

  return (
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-background/50 p-3">
      <div className="min-w-0 space-y-1">
        <div className="flex flex-wrap items-center gap-2">
          <FileText
            className="h-4 w-4 shrink-0 text-muted-foreground"
            aria-hidden="true"
          />
          <span className="truncate text-sm font-medium text-foreground">
            {doc.title}
          </span>
          <Badge variant={statusVariant}>{doc.status}</Badge>
          <Badge variant="outline" className="gap-1">
            {doc.visibility === "shared" ? (
              <Globe className="h-3 w-3" aria-hidden="true" />
            ) : (
              <Lock className="h-3 w-3" aria-hidden="true" />
            )}
            <span>{doc.visibility}</span>
          </Badge>
        </div>
        <p className="text-xs text-muted-foreground">
          {doc.original_filename} ·{" "}
          {Math.max(1, Math.round(doc.file_size / 1024))} KB
        </p>
        {doc.error_message && (
          <p className="text-xs text-destructive">{doc.error_message}</p>
        )}
      </div>

      {canModify && (
        <div className="flex items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={() => onToggleVisibility(doc)}
          >
            {doc.visibility === "shared" ? "Make Private" : "Share with Team"}
          </Button>
          <Button
            variant="ghost"
            size="sm"
            aria-label={`Delete ${doc.title}`}
            className="text-muted-foreground hover:text-destructive"
            onClick={() => onDelete(doc.id)}
          >
            <Trash2 className="h-4 w-4" aria-hidden="true" />
          </Button>
        </div>
      )}
    </div>
  );
}

function DocumentsPanel() {
  const { user, isAdmin } = useAuth();
  const docsQuery = useDocuments();
  const uploadMutation = useUploadDocument();
  const visibilityMutation = useUpdateDocumentVisibility();
  const deleteMutation = useDeleteDocument();

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [visibility, setVisibility] = useState<DocumentVisibility>("private");
  const [uploadError, setUploadError] = useState<string | null>(null);

  async function handleUpload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setUploadError(null);
    if (!selectedFile) {
      setUploadError("Select a PDF, DOCX, TXT, or Markdown file to upload.");
      return;
    }

    try {
      await uploadMutation.mutateAsync({
        file: selectedFile,
        title,
        visibility,
      });
      setSelectedFile(null);
      setTitle("");
    } catch (err) {
      if (err instanceof ApiError) {
        setUploadError(err.message);
      } else {
        setUploadError("Upload failed. Please try again.");
      }
    }
  }

  const docs = docsQuery.data?.items ?? [];

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Upload Document</CardTitle>
          <CardDescription>
            Supports PDF, DOCX, TXT, and MD files up to 10 MB with automatic
            chunking and deduplication.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleUpload} className="space-y-4" noValidate>
            {uploadError && (
              <div
                role="alert"
                className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-sm text-destructive"
              >
                {uploadError}
              </div>
            )}

            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor="doc-file">File</Label>
                <Input
                  id="doc-file"
                  type="file"
                  accept=".pdf,.docx,.txt,.md"
                  onChange={(e) => setSelectedFile(e.target.files?.[0] ?? null)}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="doc-title">Title (optional)</Label>
                <Input
                  id="doc-title"
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="For example: VPN Troubleshooting Guide"
                />
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <Button
                  type="button"
                  size="sm"
                  variant={visibility === "private" ? "default" : "outline"}
                  onClick={() => setVisibility("private")}
                >
                  <Lock className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Private</span>
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant={visibility === "shared" ? "default" : "outline"}
                  onClick={() => setVisibility("shared")}
                >
                  <Globe className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Shared</span>
                </Button>
              </div>
              <Button type="submit" disabled={uploadMutation.isPending}>
                <Upload className="h-4 w-4" aria-hidden="true" />
                <span>
                  {uploadMutation.isPending ? "Uploading..." : "Upload & Index"}
                </span>
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">
            Indexed Documents ({docs.length})
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-2.5">
          {docsQuery.isLoading ? (
            <p className="text-sm text-muted-foreground">
              Loading documents...
            </p>
          ) : docsQuery.isError ? (
            <p className="text-sm text-destructive">
              Failed to load documents.
            </p>
          ) : docs.length === 0 ? (
            <p className="text-sm text-muted-foreground">
              No accessible documents yet.
            </p>
          ) : (
            docs.map((doc) => (
              <DocumentRow
                key={doc.id}
                doc={doc}
                canModify={isAdmin || doc.owner_id === user?.id}
                onToggleVisibility={(item) =>
                  visibilityMutation.mutate({
                    id: item.id,
                    visibility:
                      item.visibility === "shared" ? "private" : "shared",
                  })
                }
                onDelete={(id) => deleteMutation.mutate(id)}
              />
            ))
          )}
        </CardContent>
      </Card>
    </div>
  );
}

export function KnowledgePage() {
  const [activeTab, setActiveTab] = useState<KnowledgeTab>("qa");

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-accent text-accent-foreground">
            <BookOpen className="h-5 w-5" aria-hidden="true" />
          </div>
          <div>
            <h1 className="text-2xl font-semibold tracking-tight">
              Knowledge Base
            </h1>
            <p className="text-sm text-muted-foreground">
              Smart semantic and keyword search, cited answers, and document
              indexing.
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <Button
            variant={activeTab === "qa" ? "default" : "outline"}
            size="sm"
            onClick={() => setActiveTab("qa")}
          >
            Ask Q&amp;A
          </Button>
          <Button
            variant={activeTab === "docs" ? "default" : "outline"}
            size="sm"
            onClick={() => setActiveTab("docs")}
          >
            Documents
          </Button>
        </div>
      </div>

      {activeTab === "qa" ? <KnowledgeQAPanel /> : <DocumentsPanel />}
    </div>
  );
}
