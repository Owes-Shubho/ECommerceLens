import { useEffect, useRef, useState } from "react";
import { ExportButtons } from "@/components/ExportButtons";
import { ArrowUp, Eraser, FileText, Sparkles } from "lucide-react";
import { Alert, Button, StatusPill } from "@/components/ui";
import { LlmConnectionCard } from "@/components/LlmConnectionCard";
import { Markdown } from "@/components/Markdown";
import { ResultView } from "@/components/ResultView";
import { askLens, getInsight, PRESETS, resetConversation, shortModel, SUGGESTIONS, type AskResponse, type InsightReport, type LlmSummary, type PresetKind } from "@/ai/lens";
import { FlaskError } from "@/services/flask";
import { useChat } from "@/store/chat";

const MAX_MEMORY = 5;
const STAGE: Record<string, string> = { generate_code: "wrote code", fix_code: "fixed code", write_answer: "wrote answer", write_report: "wrote report" };

/** Model, tokens and time for one reply, plus each LLM call on hover. */
function Meta({ llm, elapsedMs, extra }: { llm: LlmSummary; elapsedMs: number; extra?: string[] }) {
  const parts = [
    llm.models.length ? llm.models.map(shortModel).join(" + ") : null,
    llm.totalTokens ? `${llm.totalTokens.toLocaleString("en-US")} tokens` : null,
    `${(elapsedMs / 1000).toFixed(1)} s`,
    ...(extra ?? []),
  ].filter(Boolean) as string[];
  const title = llm.calls.map((c) => `${STAGE[c.stage] ?? c.stage}: ${c.model ? shortModel(c.model) : c.error} ${c.latencyMs ? `${(c.latencyMs / 1000).toFixed(1)} s` : ""}${c.attempts && c.attempts.length > 1 ? ` (after ${c.attempts.filter((a) => !a.ok).map((a) => a.code).join(", ")})` : ""}`).join("\n");
  return (
    <div className="tabular flex flex-wrap gap-x-space-3 gap-y-space-1 font-mono text-[11px] leading-4 text-ink-subtle" title={title}>
      {parts.map((p) => <span key={p}>{p}</span>)}
    </div>
  );
}

function Reply({ r }: { r: AskResponse }) {
  const body = useRef<HTMLDivElement>(null);
  if (r.status === "blocked") {
    return <Alert tone="critical" title={`Blocked by the ${r.guard.rule?.split(":")[0] ?? "guardrails"}`}>{r.answer}</Alert>;
  }
  if (r.status === "error") {
    return (
      <div className="grid gap-space-2">
        <Alert tone="serious" title="The assistant could not answer">{r.answer}</Alert>
        {r.code ? (
          <details className="rounded-sm border border-line bg-surface-sunken">
            <summary className="cursor-pointer px-space-3 py-space-1 text-label text-ink-muted">Last generated code</summary>
            <pre className="overflow-x-auto px-space-3 pb-space-3 pt-space-2 font-mono text-code text-ink">{r.code}</pre>
          </details>
        ) : null}
        <Meta llm={r.llm} elapsedMs={r.elapsedMs} />
      </div>
    );
  }
  return (
    <article className="grid max-w-[760px] gap-space-2">
      <div className="flex flex-wrap items-center gap-space-2 text-eyebrow uppercase text-ink-subtle">
        Lens assistant
        <StatusPill tone={r.retried ? "serious" : "good"}>{r.retried ? "Code auto-repaired" : "Guardrails passed"}</StatusPill>
      </div>
      <div ref={body} className="grid gap-space-3 rounded-md border border-line bg-surface-raised px-space-4 py-space-3">
        <Markdown text={r.answer} />
        {r.result ? <ResultView result={r.result} chart={r.chart} caption={r.caption} /> : null}
      </div>
      {r.code ? (
        <details className="rounded-sm border border-line bg-surface-sunken">
          <summary className="cursor-pointer px-space-3 py-space-1 text-label text-ink-muted">Generated pandas code{r.plan ? ` · ${r.plan}` : ""}</summary>
          <pre className="overflow-x-auto px-space-3 pb-space-3 pt-space-2 font-mono text-code text-ink">{r.code}</pre>
        </details>
      ) : null}
      <div className="flex flex-wrap items-center justify-between gap-space-2">
        <Meta llm={r.llm} elapsedMs={r.elapsedMs} extra={[r.result ? `query ${r.result.executionMs.toFixed(0)} ms` : "", `memory ${r.memoryTurns}/${MAX_MEMORY}`].filter(Boolean)} />
        <ExportButtons
          chartRoot={body}
          content={{
            kind: "answer", title: r.question.length > 90 ? `${r.question.slice(0, 87)}…` : r.question, question: r.question, answer: r.answer, caption: r.caption,
            plan: r.plan, code: r.code, table: r.result?.kind === "table" ? { columns: r.result.columns, rows: r.result.rows } : null,
            models: r.llm.models, tokens: r.llm.totalTokens,
          }}
        />
      </div>
    </article>
  );
}

function Report({ r }: { r: InsightReport }) {
  const body = useRef<HTMLDivElement>(null);
  return (
    <article className="grid max-w-[760px] gap-space-2">
      <div className="flex flex-wrap items-center gap-space-2 text-eyebrow uppercase text-ink-subtle">
        Insight report · {r.title}
        {r.cached ? <StatusPill tone="neutral" icon={false}>Saved copy</StatusPill> : null}
      </div>
      <div ref={body} className="grid gap-space-3 rounded-md border border-line bg-surface-raised px-space-4 py-space-3">
        <Markdown text={r.report} />
        <ResultView
          result={{ kind: "table", columns: Object.keys(r.chart.rows[0] ?? {}), rows: r.chart.rows, value: null, totalRows: r.chart.rows.length, truncated: false, executionMs: 0 }}
          chart={r.chart}
        />
      </div>
      <div className="flex flex-wrap items-center justify-between gap-space-2">
        <Meta llm={r.llm} elapsedMs={r.elapsedMs} extra={["numbers computed with pandas, narrative by the AI"]} />
        <ExportButtons
          chartRoot={body}
          content={{
            kind: "insight", title: r.title, answer: r.report, table: { columns: Object.keys(r.chart.rows[0] ?? {}), rows: r.chart.rows },
            models: r.llm.models, tokens: r.llm.totalTokens, scope: { Report: r.title, Data: r.kind === "overview" ? "Last 12 months vs the 12 before" : r.kind === "trend" ? "All years, last 24 months in detail" : "Daily net sales, whole history" },
          }}
        />
      </div>
    </article>
  );
}

function Thinking({ label }: { label: string }) {
  const [s, setS] = useState(0);
  useEffect(() => {
    const t0 = performance.now();
    const id = window.setInterval(() => setS((performance.now() - t0) / 1000), 100);
    return () => window.clearInterval(id);
  }, []);
  const step = s < 6 ? "writing pandas code" : s < 9 ? "running it on the data" : "writing the answer";
  return (
    <div className="flex items-center gap-space-2 text-body-sm text-ink-subtle" role="status" aria-live="polite">
      <span className="inline-flex gap-1">
        <i className="size-1.5 animate-bounce rounded-full bg-lens" />
        <i className="size-1.5 animate-bounce rounded-full bg-lens [animation-delay:120ms]" />
        <i className="size-1.5 animate-bounce rounded-full bg-lens [animation-delay:240ms]" />
      </span>
      <span className="tabular">{label === "question" ? `Lens is ${step}` : `Writing the ${label}`} · {s.toFixed(1)} s</span>
    </div>
  );
}

export default function AssistantPage() {
  const { conversationId, turns, pending, push, setPending, reset } = useChat();
  const [input, setInput] = useState("");
  const endRef = useRef<HTMLDivElement>(null);
  const answered = turns.filter((t) => t.role === "assistant" && t.reply.status === "answered").length;
  const remembered = Math.min(MAX_MEMORY, answered);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [turns.length, pending]);

  const fail = (e: unknown) => {
    const err = e as FlaskError;
    push({ id: `e${Date.now()}`, role: "error", text: err.message, offline: err.offline });
  };

  const send = async (question: string) => {
    const q = question.trim();
    if (!q || pending) return;
    setInput("");
    push({ id: `u${Date.now()}`, role: "user", text: q });
    setPending("question");
    try {
      push({ id: `a${Date.now()}`, role: "assistant", reply: await askLens(q, conversationId) });
    } catch (e) {
      fail(e);
    } finally {
      setPending(null);
    }
  };

  const preset = async (kind: PresetKind, label: string) => {
    if (pending) return;
    push({ id: `u${Date.now()}`, role: "user", text: `Insight report: ${label}` });
    setPending(label.toLowerCase());
    try {
      push({ id: `r${Date.now()}`, role: "report", report: await getInsight(kind) });
    } catch (e) {
      fail(e);
    } finally {
      setPending(null);
    }
  };

  const newConversation = async () => {
    const old = conversationId;
    reset();
    try {
      await resetConversation(old);
    } catch {
      /* the server forgets idle conversations anyway */
    }
  };

  return (
    <div className="grid gap-space-4 lg:grid-cols-[1fr_300px]">
      <section aria-label="Conversation" className="flex min-h-[calc(100vh-180px)] min-w-0 flex-col rounded-md border border-line bg-surface">
        <div className="flex-1 space-y-space-5 overflow-y-auto p-space-4">
          {turns.length === 0 ? (
            <div className="grid gap-space-3 py-space-8 text-center">
              <Sparkles className="mx-auto size-6 text-lens" aria-hidden />
              <h2 className="font-display text-title text-ink">Ask a question about your sales data</h2>
              <p className="mx-auto max-w-[60ch] text-body text-ink-muted">
                Lens sends your question and the dataset's schema (never the data) to the AI model, which writes pandas code. The code runs in a sandbox on the real 138k orders, and the model then explains the result. Follow-up questions remember the last {MAX_MEMORY} turns.
              </p>
            </div>
          ) : null}
          {turns.map((t) =>
            t.role === "user" ? (
              <div key={t.id} className="flex justify-end">
                <p className="max-w-[640px] rounded-md bg-lens-soft px-space-4 py-space-3 text-body text-ink">{t.text}</p>
              </div>
            ) : t.role === "assistant" ? (
              <Reply key={t.id} r={t.reply} />
            ) : t.role === "report" ? (
              <Report key={t.id} r={t.report} />
            ) : (
              <Alert key={t.id} tone={t.offline ? "warning" : "serious"} title={t.offline ? "Analytics service offline" : "Request failed"}>{t.text}</Alert>
            ),
          )}
          {pending ? <Thinking label={pending} /> : null}
          <div ref={endRef} />
        </div>
        <form
          className="flex items-end gap-space-2 border-t border-line bg-surface-raised p-space-3"
          onSubmit={(e) => {
            e.preventDefault();
            send(input);
          }}
        >
          <label htmlFor="ask" className="sr-only">Ask Lens</label>
          <textarea
            id="ask"
            rows={1}
            value={input}
            maxLength={500}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                send(input);
              }
            }}
            placeholder="e.g. Which region had the highest profit margin in 2024?"
            className="max-h-32 min-h-control flex-1 resize-none rounded-sm border border-line-strong bg-surface-raised px-space-3 py-1.5 text-body text-ink placeholder:text-ink-subtle"
          />
          <Button variant="primary" type="submit" icon={<ArrowUp aria-hidden />} disabled={!input.trim() || !!pending}>
            Ask Lens
          </Button>
        </form>
      </section>

      <aside className="grid content-start gap-space-4">
        <LlmConnectionCard />
        <div className="grid gap-space-2">
          <h2 className="text-eyebrow uppercase text-ink-subtle">Insight reports</h2>
          {PRESETS.map((p) => (
            <Button key={p.kind} className="h-auto justify-start py-space-2 text-left" icon={<FileText aria-hidden />} onClick={() => preset(p.kind, p.label)} disabled={!!pending} title={p.hint}>
              {p.label}
            </Button>
          ))}
        </div>
        <div className="grid gap-space-2">
          <h2 className="text-eyebrow uppercase text-ink-subtle">Try asking</h2>
          {SUGGESTIONS.map((s) => (
            <button key={s} type="button" onClick={() => send(s)} disabled={!!pending} className="rounded-sm px-space-2 py-space-1 text-left text-body-sm text-link hover:bg-surface-sunken disabled:opacity-50">
              {s}
            </button>
          ))}
        </div>
        <div className="grid gap-space-1">
          <Button variant="ghost" icon={<Eraser aria-hidden />} onClick={newConversation} disabled={!turns.length || !!pending}>
            New conversation
          </Button>
          <p className="text-center text-label font-normal text-ink-subtle">Remembering {remembered} of {MAX_MEMORY} recent turns</p>
        </div>
      </aside>
    </div>
  );
}
