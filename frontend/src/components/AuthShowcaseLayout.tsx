import {
  BookOpen,
  Bot,
  Moon,
  ShieldCheck,
  Sparkles,
  Sun,
  Ticket,
} from "lucide-react";
import type { ReactNode } from "react";

import { AmbientBackdrop } from "@/components/AmbientBackdrop";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useTheme } from "@/hooks/useTheme";

const FEATURE_PILLARS = [
  {
    icon: Ticket,
    title: "Service Desk & SLA Engine",
    detail:
      "Priority deadlines (4h–120h), overdue filters, internal notes, and RAG ticket deflection.",
  },
  {
    icon: BookOpen,
    title: "Hybrid Vector + FTS Knowledge",
    detail:
      "pgvector HNSW + PostgreSQL full-text RRF with verified inline citations and abstention.",
  },
  {
    icon: ShieldCheck,
    title: "Human-Approved LangGraph & MCP",
    detail:
      "PostgreSQL checkpoints pause at awaiting_approval before /mcp executes approved replies.",
  },
];

export function AuthShowcaseLayout({ children }: { children: ReactNode }) {
  const { isDark, toggleTheme } = useTheme();

  return (
    <div className="relative flex min-h-screen flex-col justify-between overflow-x-hidden p-4 sm:p-6 lg:p-8">
      <AmbientBackdrop variant="vivid" />

      <header className="mx-auto flex w-full max-w-6xl items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 via-primary to-cyan-500 text-white shadow-md shadow-primary/25">
            <Sparkles className="h-5 w-5" aria-hidden="true" />
          </div>
          <div>
            <span className="block text-sm font-semibold tracking-tight text-foreground">
              AI Ops Copilot
            </span>
            <span className="block text-xs text-muted-foreground">
              Service · Knowledge · HITL Agents
            </span>
          </div>
        </div>

        <Button
          variant="outline"
          size="sm"
          onClick={toggleTheme}
          aria-label={isDark ? "Switch to light mode" : "Switch to dark mode"}
          className="gap-2 rounded-full border-border/80 bg-card/75 px-3.5 backdrop-blur-md transition-all hover:border-primary/50 hover:bg-card"
        >
          {isDark ? (
            <Sun
              className="h-4 w-4 text-amber-400 transition-transform duration-300"
              aria-hidden="true"
            />
          ) : (
            <Moon
              className="h-4 w-4 text-indigo-600 transition-transform duration-300"
              aria-hidden="true"
            />
          )}
          <span>{isDark ? "Daylight" : "Night"}</span>
        </Button>
      </header>

      <main className="mx-auto my-auto grid w-full max-w-6xl items-center gap-10 py-8 lg:grid-cols-12">
        <section className="space-y-6 lg:col-span-6">
          <div className="inline-flex items-center gap-2 rounded-full border border-border/80 bg-card/70 px-3 py-1 text-xs font-medium text-foreground shadow-xs backdrop-blur-md">
            <span className="h-2 w-2 animate-pulse rounded-full bg-emerald-500" />
            <span>Unified Operations Platform · v0.1.0</span>
          </div>

          <div className="space-y-3">
            <h1 className="text-3xl font-bold tracking-tight text-foreground sm:text-4xl">
              Resolve operations faster with{" "}
              <span className="bg-gradient-to-r from-indigo-600 via-primary to-cyan-600 bg-clip-text text-transparent dark:from-indigo-400 dark:via-sky-400 dark:to-cyan-300">
                grounded AI &amp; human control
              </span>
              .
            </h1>
            <p className="max-w-xl text-sm leading-relaxed text-muted-foreground sm:text-base">
              Deflect repeat incidents from verified runbooks, track SLA
              deadlines, and inspect every LangGraph tool call before anything
              executes.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            <Badge
              variant="secondary"
              className="bg-card/80 px-2.5 py-1 backdrop-blur-md"
            >
              1. Deflect via Hybrid RAG
            </Badge>
            <span className="text-muted-foreground">&rarr;</span>
            <Badge
              variant="secondary"
              className="bg-card/80 px-2.5 py-1 backdrop-blur-md"
            >
              2. Triage &amp; Classify
            </Badge>
            <span className="text-muted-foreground">&rarr;</span>
            <Badge
              variant="secondary"
              className="bg-card/80 px-2.5 py-1 backdrop-blur-md"
            >
              3. Reviewer Approve &amp; /mcp
            </Badge>
          </div>

          <div className="hidden gap-3 sm:grid">
            {FEATURE_PILLARS.map((item) => {
              const Icon = item.icon;
              return (
                <div
                  key={item.title}
                  className="group flex items-start gap-3.5 rounded-xl border border-border/75 bg-card/70 p-3.5 shadow-xs backdrop-blur-md transition-all duration-200 hover:-translate-y-0.5 hover:border-primary/40 hover:bg-card/90"
                >
                  <div className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-accent text-accent-foreground transition-colors group-hover:bg-primary group-hover:text-primary-foreground">
                    <Icon className="h-4 w-4" aria-hidden="true" />
                  </div>
                  <div>
                    <h2 className="text-sm font-semibold text-foreground">
                      {item.title}
                    </h2>
                    <p className="mt-0.5 text-xs leading-relaxed text-muted-foreground">
                      {item.detail}
                    </p>
                  </div>
                </div>
              );
            })}
          </div>
        </section>

        <section className="mx-auto w-full max-w-md lg:col-span-6 lg:ml-auto lg:mr-0">
          {children}
        </section>
      </main>

      <footer className="mx-auto flex w-full max-w-6xl flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
        <span className="inline-flex items-center gap-1.5">
          <Bot className="h-3.5 w-3.5 text-primary" aria-hidden="true" />
          In-memory JWT + rotating httpOnly refresh cookies
        </span>
        <span>FastAPI · pgvector · LangGraph · FastMCP</span>
      </footer>
    </div>
  );
}
