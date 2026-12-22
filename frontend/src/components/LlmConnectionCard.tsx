import { useEffect, useRef, useState } from "react";
import { Plug } from "lucide-react";
import { Alert, Button, StatusPill } from "@/components/ui";

/**
 * Live check of the OpenRouter connection on the analytics service (Flask).
 * Shows whether a key is set and which models are tried, and sends one real test question.
 * In development Vite forwards /flask/* to http://localhost:5001 (see vite.config.ts).
 */
const FLASK = import.meta.env.VITE_ANALYTICS_URL ?? "/flask";

type Status = { configured: boolean; models: string[]; reasoning: string };
type Attempt = { model: string; ok: boolean; code?: string; latencyMs?: number };
type Ping = { reply: string; model: string; latencyMs: number; tokens: { prompt: number; completion: number }; attempts: Attempt[] };

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${FLASK}${path}`, init);
  } catch {
    throw new Error("The analytics service is not reachable. Start it with python app.py in analytics-service.");
  }
  const body = await res.json().catch(() => null);
  if (!res.ok || !body) {
    if (!body) throw new Error("The analytics service is not running on port 5001. Start it with python app.py in analytics-service.");
    throw new Error(body.error?.message ?? `Request failed (HTTP ${res.status})`);
  }
  return body.data as T;
}

const shortName = (m: string) => m.replace(/:free$/, " (free)");

export function LlmConnectionCard() {
  const [status, setStatus] = useState<Status | null>(null);
  const [statusError, setStatusError] = useState<string | null>(null);
  const [ping, setPing] = useState<Ping | null>(null);
  const [pingError, setPingError] = useState<string | null>(null);
  const [testing, setTesting] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const timer = useRef<number>();

  const loadStatus = () => {
    setStatusError(null);
    call<Status>("/ai/llm/status").then(setStatus).catch((e: Error) => {
      setStatus(null);
      setStatusError(e.message);
    });
  };

  useEffect(() => {
    loadStatus();
    return () => window.clearInterval(timer.current);
  }, []);

  const test = async () => {
    setTesting(true);
    setPing(null);
    setPingError(null);
    const started = performance.now();
    setElapsed(0);
    timer.current = window.setInterval(() => setElapsed((performance.now() - started) / 1000), 100);
    try {
      setPing(await call<Ping>("/ai/llm/ping", { method: "POST" }));
    } catch (e) {
      setPingError((e as Error).message);
    } finally {
      window.clearInterval(timer.current);
      setTesting(false);
      loadStatus();
    }
  };

  const pill = statusError ? (
    <StatusPill tone="critical">Offline</StatusPill>
  ) : !status ? (
    <StatusPill tone="neutral" icon={false}>Checking…</StatusPill>
  ) : status.configured ? (
    <StatusPill tone="good">Key set</StatusPill>
  ) : (
    <StatusPill tone="warning">No API key</StatusPill>
  );

  return (
    <div className="grid gap-space-2 rounded-md border border-line bg-surface p-space-3">
      <div className="flex items-center justify-between gap-space-2">
        <h2 className="text-eyebrow uppercase text-ink-subtle">Live AI connection</h2>
        {pill}
      </div>

      {status ? (
        <ol className="grid gap-0.5 font-mono text-[11px] leading-4 text-ink-muted">
          {status.models.map((m, i) => (
            <li key={m}>
              {i === 0 ? "Main" : "Fallback"}: {shortName(m)}
            </li>
          ))}
        </ol>
      ) : null}
      {statusError ? <p className="text-body-sm text-critical-ink">{statusError}</p> : null}
      {status && !status.configured ? (
        <p className="text-body-sm text-ink-muted">Add OPENROUTER_API_KEY to analytics-service/.env and restart the service.</p>
      ) : null}

      <Button icon={<Plug aria-hidden />} onClick={test} disabled={testing || !status?.configured}>
        {testing ? `Waiting… ${elapsed.toFixed(1)}s` : "Test connection"}
      </Button>

      {ping ? (
        <Alert tone="good" title="The model answered">
          <div className="grid gap-space-1">
            <p className="text-body-sm">“{ping.reply}”</p>
            <p className="font-mono text-[11px] leading-4">
              {shortName(ping.model)} · {ping.latencyMs} ms · {ping.tokens.prompt}/{ping.tokens.completion} tokens
            </p>
            {ping.attempts.length > 1 ? (
              <p className="font-mono text-[11px] leading-4">
                Attempts: {ping.attempts.map((a) => `${shortName(a.model)} (${a.ok ? "ok" : a.code})`).join(" → ")}
              </p>
            ) : null}
          </div>
        </Alert>
      ) : null}
      {pingError ? <Alert tone="critical" title="Test failed">{pingError}</Alert> : null}
    </div>
  );
}
