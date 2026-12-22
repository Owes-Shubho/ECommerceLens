import { useMemo, useState } from "react";
import { DataTable, SegmentedControl, type Column } from "@/components/ui";
import { Plot, type PlotData } from "@/charts/Plot";
import type { Chart, ChartType, ResultData, Row } from "@/ai/lens";

const MONEY = /(sales|revenue|profit|value|cost|aov|discount|spend|amount|price|turnover|income)/i;
const PCT = /(pct|percent|rate|margin|share)/i;

const isNum = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);

function formatCell(col: string, v: Row[string]) {
  if (!isNum(v)) return v == null ? "–" : String(v);
  if (PCT.test(col)) return `${v.toLocaleString("en-US", { maximumFractionDigits: 2 })}%`;
  if (MONEY.test(col)) return `$${v.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  return v.toLocaleString("en-US", { maximumFractionDigits: 2 });
}

/** Which chart types make sense for this result (the user can switch between them). */
function options(res: ResultData): ChartType[] {
  if (res.kind === "value" || !res.rows.length) return [];
  const first = res.rows[0];
  const nums = res.columns.filter((c) => isNum(first[c]));
  const out: ChartType[] = [];
  if (nums.length && res.rows.length > 1) out.push("bar", "line");
  if (nums.length >= 2) out.push("scatter");
  out.push("table");
  return out;
}

function defaultAxes(res: ResultData, chart: Chart | undefined, type: ChartType): { x: string; y: string } {
  const first = res.rows[0] ?? {};
  const nums = res.columns.filter((c) => isNum(first[c]));
  const labels = res.columns.filter((c) => !nums.includes(c));
  if (chart && chart.x && chart.y && res.columns.includes(chart.x) && res.columns.includes(chart.y)) {
    if (type !== "scatter" || (nums.includes(chart.x) && nums.includes(chart.y))) return { x: chart.x, y: chart.y };
  }
  if (type === "scatter") return { x: nums[0], y: nums[1] ?? nums[0] };
  return { x: labels[0] ?? res.columns[0], y: nums[0] ?? res.columns[1] };
}

/** The query result as a chart chosen by the AI, with an override, a caption and the data table. */
export function ResultView({ result, chart, caption }: { result: ResultData; chart?: Chart; caption?: string }) {
  const opts = useMemo(() => options(result), [result]);
  const suggested = chart && opts.includes(chart.type) ? chart.type : opts[0];
  const [type, setType] = useState<ChartType | undefined>(suggested);

  if (result.kind === "value") return null;
  if (!result.rows.length) return <p className="text-body-sm text-ink-muted">The query returned no rows.</p>;

  const t = type ?? "table";
  const { x, y } = defaultAxes(result, chart, t);
  const xs = result.rows.map((r) => (r[x] == null ? "–" : (r[x] as string | number)));
  const ys = result.rows.map((r) => (isNum(r[y]) ? r[y] : 0));
  const yFmt = PCT.test(y) ? { ticksuffix: "%" } : MONEY.test(y) ? { tickprefix: "$", tickformat: "~s" } : { tickformat: "~s" };
  const hover = `${x}: %{x}<br>${y}: %{y:,.2f}<extra></extra>`;
  const trace: PlotData =
    t === "bar" ? { type: "bar", x: xs, y: ys, marker: { color: "var(--series-1)" }, hovertemplate: hover }
    : t === "line" ? { type: "scatter", mode: "lines+markers", x: xs, y: ys, line: { color: "var(--series-1)", width: 2 }, marker: { size: 5 }, hovertemplate: hover }
    : { type: "scatter", mode: "markers", x: xs, y: ys, marker: { color: "var(--series-1)", size: 8, opacity: 0.8 }, hovertemplate: hover };
  const cols: Column<Row>[] = result.columns.map((c) => ({ key: c, label: c.replace(/_/g, " "), align: isNum(result.rows[0][c]) ? "right" : "left", format: (v) => formatCell(c, v) }));

  return (
    <div className="grid gap-space-2">
      {opts.length > 1 ? (
        <div className="flex flex-wrap items-center justify-between gap-space-2">
          <span className="text-label text-ink-muted">
            {suggested && type === suggested ? "Chart chosen by the AI" : "Your choice"}{suggested && type !== suggested ? ` (AI suggested ${suggested})` : ""}
          </span>
          <SegmentedControl label="Chart type" options={opts.map((o) => ({ value: o, label: o[0].toUpperCase() + o.slice(1) }))} value={t} onChange={(v) => setType(v as ChartType)} />
        </div>
      ) : null}
      {t !== "table" ? (
        <div className="rounded-sm border border-line">
          <Plot
            height={240}
            ariaLabel={caption || `${t} chart of ${y} by ${x}`}
            data={[trace]}
            layout={{ margin: { l: 56, r: 12, t: 8, b: t === "bar" && result.rows.length > 5 ? 72 : 36 }, yaxis: { ...yFmt, title: { text: y.replace(/_/g, " ") } }, xaxis: { tickangle: t === "bar" && result.rows.length > 5 ? -30 : 0, title: { text: x.replace(/_/g, " ") } } }}
          />
        </div>
      ) : (
        <DataTable caption="Query result" columns={cols} rows={result.rows} rowKey={(_, i) => i} />
      )}
      {caption ? <p className="text-body-sm text-ink-muted">{caption}</p> : null}
      {t !== "table" && result.rows.length > 1 ? (
        <details className="rounded-sm border border-line">
          <summary className="cursor-pointer px-space-3 py-space-1 text-label text-ink-muted">Data ({result.totalRows.toLocaleString("en-US")} rows{result.truncated ? `, first ${result.rows.length} shown` : ""})</summary>
          <div className="p-space-2"><DataTable caption="Query result" columns={cols} rows={result.rows} rowKey={(_, i) => i} /></div>
        </details>
      ) : null}
    </div>
  );
}
