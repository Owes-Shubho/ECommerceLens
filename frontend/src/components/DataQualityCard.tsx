import { useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { Alert, Button, StatusPill } from "@/components/ui";
import { Panel } from "@/components/Panel";
import { int, pct } from "@/lib/format";
import { flask, FlaskError } from "@/services/flask";

/** Shape of GET /data/quality (analytics-service/data/profiler.py → quality_report). */
interface Quality {
  source: "parquet" | "demo";
  builtAt: string | null;
  dateRange: [string, string];
  score: number;
  tables: { name: string; rows: number; columns: number; completenessPct: number; duplicateRows: number; duplicateKeys: number }[];
  missing: { column: string; nulls: number; pct: number; reason: string }[];
  outliers: { column: string; count: number; pct: number; lower: number; upper: number; low: number; high: number }[];
  checks: { check: string; rule: string; passed: number; failed: number; passRate: number }[];
  steps: { table: string; step: string; detail: string; affected: number; unit: string }[];
  piiRemoved: string[];
  storage: { format: string; loadMs: number; files: Record<string, { csvMB: number; parquetMB: number }> };
}

const fmtNum = (v: number) => (Math.abs(v) >= 1000 ? int(Math.round(v)) : v.toFixed(2).replace(/\.00$/, ""));

function Stat({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="grid gap-0.5">
      <dt className="text-label text-ink-muted">{label}</dt>
      <dd className="tabular text-title font-semibold text-ink">{value}</dd>
      {note ? <dd className="text-body-sm text-ink-subtle">{note}</dd> : null}
    </div>
  );
}

/** Live data quality report for the dataset the analytics service has loaded. */
export function DataQualityCard() {
  const [q, setQ] = useState<Quality | null>(null);
  const [error, setError] = useState<FlaskError | null>(null);
  const [loading, setLoading] = useState(true);

  const load = () => {
    setLoading(true);
    setError(null);
    flask<Quality>("/data/quality")
      .then(setQ)
      .catch((e: FlaskError) => setError(e))
      .finally(() => setLoading(false));
  };
  useEffect(load, []);

  const refresh = (
    <Button variant="ghost" icon={<RefreshCw aria-hidden />} onClick={load} disabled={loading}>
      Refresh
    </Button>
  );

  if (error) {
    return (
      <Panel title="Data quality" subtitle="Live report from the analytics service" actions={refresh}>
        <Alert tone={error.offline ? "warning" : "critical"} title={error.offline ? "Analytics service offline" : "Could not load the report"}>
          {error.message}
        </Alert>
      </Panel>
    );
  }
  if (!q) {
    return (
      <Panel title="Data quality" subtitle="Live report from the analytics service">
        <p className="text-body-sm text-ink-subtle" role="status">Loading the data quality report…</p>
      </Panel>
    );
  }

  const orders = q.tables.find((t) => t.name === "orders");
  const csv = Object.values(q.storage.files).reduce((s, f) => s + f.csvMB, 0);
  const parquet = Object.values(q.storage.files).reduce((s, f) => s + f.parquetMB, 0);
  const subtitle = q.source === "parquet"
    ? `Cleaned real dataset · ${q.dateRange[0]} to ${q.dateRange[1]}${q.builtAt ? ` · built ${q.builtAt.slice(0, 10)}` : ""}`
    : "The service is running on demo data: run python -m data.cleaner to build the real dataset";

  return (
    <Panel title="Data quality" subtitle={subtitle} actions={refresh}>
      <div className="flex flex-wrap items-center gap-space-2">
        <StatusPill tone={q.source === "parquet" ? "good" : "warning"}>{q.source === "parquet" ? "Real data" : "Demo data"}</StatusPill>
        <StatusPill tone={q.score >= 95 ? "good" : q.score >= 85 ? "warning" : "critical"}>Quality score {q.score.toFixed(1)}</StatusPill>
      </div>

      <dl className="grid grid-cols-2 gap-space-4 sm:grid-cols-4">
        <Stat label="Orders" value={int(orders?.rows ?? 0)} note={`${orders?.columns ?? 0} columns`} />
        <Stat label="Completeness (orders)" value={pct(orders?.completenessPct ?? 0, 1)} note="Cells with a value" />
        <Stat label="Duplicate rows" value={int(q.tables.reduce((s, t) => s + t.duplicateRows + t.duplicateKeys, 0))} note="After cleaning, all tables" />
        <Stat label="Storage" value={q.storage.format === "parquet" ? `${parquet.toFixed(1)} MB` : "In memory"}
          note={q.storage.format === "parquet" ? `Parquet, from ${csv.toFixed(1)} MB CSV · loads in ${int(q.storage.loadMs)} ms` : undefined} />
      </dl>

      <div className="overflow-x-auto">
        <table className="w-full text-body-sm">
          <caption className="sr-only">Tables</caption>
          <thead className="text-left text-label text-ink-muted">
            <tr><th className="py-space-1 pr-space-3 font-medium">Table</th><th className="pr-space-3 text-right font-medium">Rows</th><th className="pr-space-3 text-right font-medium">Columns</th><th className="pr-space-3 text-right font-medium">Complete</th><th className="text-right font-medium">Duplicates</th></tr>
          </thead>
          <tbody className="tabular">
            {q.tables.map((t) => (
              <tr key={t.name} className="border-t border-line">
                <td className="py-space-1 pr-space-3 font-mono text-code text-ink">{t.name}</td>
                <td className="pr-space-3 text-right">{int(t.rows)}</td>
                <td className="pr-space-3 text-right">{t.columns}</td>
                <td className="pr-space-3 text-right">{pct(t.completenessPct, 2)}</td>
                <td className="text-right">{int(t.duplicateRows + t.duplicateKeys)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="grid gap-space-6 lg:grid-cols-2">
        <div className="grid content-start gap-space-2">
          <h4 className="text-eyebrow uppercase text-ink-subtle">Missing values</h4>
          {q.missing.length === 0 ? <p className="text-body-sm text-ink-muted">No blank values.</p> : (
            <ul className="grid gap-space-2 text-body-sm">
              {q.missing.map((m) => (
                <li key={m.column} className="grid gap-0.5 border-b border-line pb-space-2 last:border-0">
                  <div className="flex items-baseline justify-between gap-space-2">
                    <span className="font-mono text-code text-ink">{m.column}</span>
                    <span className="tabular text-ink">{int(m.nulls)} · {pct(m.pct, 1)}</span>
                  </div>
                  {m.reason ? <span className="text-ink-muted">{m.reason}</span> : null}
                </li>
              ))}
            </ul>
          )}
        </div>
        <div className="grid content-start gap-space-2">
          <h4 className="text-eyebrow uppercase text-ink-subtle">Outliers (IQR rule, 1.5 × IQR)</h4>
          <ul className="grid gap-space-2 text-body-sm">
            {q.outliers.map((o) => (
              <li key={o.column} className="flex items-baseline justify-between gap-space-2 border-b border-line pb-space-2 last:border-0">
                <span className="font-mono text-code text-ink">{o.column}</span>
                <span className="tabular text-ink-muted">{o.low === 0 ? `above ${fmtNum(o.upper)}` : `outside ${fmtNum(o.lower)} … ${fmtNum(o.upper)}`}</span>
                <span className="tabular text-ink">{int(o.count)} · {pct(o.pct, 1)}</span>
              </li>
            ))}
          </ul>
          <p className="text-body-sm text-ink-subtle">Flagged, not removed: these are real large or unusual orders.</p>
        </div>
      </div>

      {q.checks.length ? (
        <div className="grid gap-space-2">
          <h4 className="text-eyebrow uppercase text-ink-subtle">Rule checks</h4>
          <ul className="grid gap-space-2 text-body-sm sm:grid-cols-2">
            {q.checks.map((c) => (
              <li key={c.check} className="grid gap-0.5 rounded-sm border border-line p-space-2">
                <div className="flex items-center justify-between gap-space-2">
                  <span className="font-medium text-ink">{c.check}</span>
                  <StatusPill tone={c.failed === 0 ? "good" : "warning"}>{pct(c.passRate, 2)}</StatusPill>
                </div>
                <span className="font-mono text-[11px] leading-4 text-ink-muted">{c.rule}</span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {q.steps.length ? (
        <details className="group rounded-sm border border-line">
          <summary className="cursor-pointer px-space-3 py-space-2 text-body-sm font-medium text-ink">Cleaning steps applied ({q.steps.length})</summary>
          <ol className="grid gap-space-2 border-t border-line p-space-3 text-body-sm">
            {q.steps.map((s, i) => (
              <li key={`${s.table}-${s.step}`} className="grid gap-0.5">
                <div className="flex flex-wrap items-baseline justify-between gap-space-2">
                  <span className="text-ink"><span className="tabular text-ink-subtle">{i + 1}.</span> {s.step} <span className="font-mono text-code text-ink-subtle">{s.table}</span></span>
                  {s.affected ? <span className="tabular text-ink-muted">{int(s.affected)} {s.affected === 1 ? s.unit.replace(/s$/, "") : s.unit}</span> : null}
                </div>
                <span className="text-ink-muted">{s.detail}</span>
              </li>
            ))}
          </ol>
        </details>
      ) : null}

      {q.piiRemoved.length ? (
        <div className="flex flex-wrap items-center gap-space-2 text-body-sm">
          <span className="text-ink-muted">Personal data removed:</span>
          {q.piiRemoved.map((c) => <StatusPill key={c} tone="neutral" icon={false}><span className="font-mono">{c}</span></StatusPill>)}
        </div>
      ) : null}
    </Panel>
  );
}
