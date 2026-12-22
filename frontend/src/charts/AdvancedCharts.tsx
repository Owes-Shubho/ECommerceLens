import { useEffect, useMemo, useState } from "react";
import { Pause, Play } from "lucide-react";
import { Button, ChartCard, SegmentedControl, Skeleton } from "@/components/ui";
import { Plot, type PlotData } from "@/charts/Plot";
import { useFiltered } from "@/hooks/useApi";
import { int, money, pct } from "@/lib/format";
import { getCategoryRace, getDiscountMargin, getGeo, getHierarchy } from "@/services/analytics";

const SERIES = Array.from({ length: 8 }, (_, i) => `var(--series-${i + 1})`);
const SEQ = [[0, "var(--seq-1)"], [0.25, "var(--seq-2)"], [0.5, "var(--seq-3)"], [0.75, "var(--seq-4)"], [1, "var(--seq-5)"]];

function Loading({ title }: { title: string }) {
  return (
    <ChartCard title={title}>
      <Skeleton className="h-[320px] w-full" />
    </ChartCard>
  );
}

/* ---------- Dual-axis time series: net sales (bars, left) and orders (line, right) ---------- */
export function DualAxisTrend({ trend, fmtT, subtitle }: { trend: { t: string; netSales: number; orders: number }[]; fmtT: (t: string) => string; subtitle: string }) {
  const x = trend.map((p) => fmtT(p.t));
  const aov = trend.map((p) => (p.orders ? p.netSales / p.orders : 0));
  return (
    <ChartCard
      title="Revenue and order volume"
      subtitle={subtitle}
      legend={[{ label: "Net sales (left axis)", color: "var(--series-7)" }, { label: "Orders (right axis)", color: "var(--series-1)" }]}
      footnote="Two scales on one time axis: when the line rises faster than the bars, order value is falling."
    >
      <Plot
        height={320}
        ariaLabel="Dual-axis chart: net sales as bars on the left axis, order count as a line on the right axis"
        data={[
          { type: "bar", x, y: trend.map((p) => p.netSales), name: "Net sales", marker: { color: "var(--series-7)", opacity: 0.85 }, customdata: aov, hovertemplate: "%{x}<br>Net sales: %{y:$,.0f}<br>AOV: %{customdata:$,.0f}<extra></extra>" },
          { type: "scatter", mode: "lines+markers", x, y: trend.map((p) => p.orders), name: "Orders", yaxis: "y2", line: { color: "var(--series-1)", width: 2.5 }, marker: { size: 5 }, hovertemplate: "%{x}<br>Orders: %{y:,}<extra></extra>" },
        ]}
        layout={{
          showlegend: false, hovermode: "x unified", bargap: 0.25,
          yaxis: { tickprefix: "$", tickformat: "~s", title: { text: "Net sales" }, rangemode: "tozero" },
          yaxis2: { overlaying: "y", side: "right", tickformat: ",", title: { text: "Orders" }, rangemode: "tozero", showgrid: false },
          margin: { r: 64 },
        }}
      />
    </ChartCard>
  );
}

/* ---------- Geographic map: choropleth by country ---------- */
type GeoMetric = "netSales" | "orders" | "aov" | "marginPct" | "returnRate";
const GEO_METRICS: { value: GeoMetric; label: string; fmt: (v: number) => string; hover: string }[] = [
  { value: "netSales", label: "Net sales", fmt: money, hover: "%{z:$,.0f}" },
  { value: "orders", label: "Orders", fmt: int, hover: "%{z:,} orders" },
  { value: "aov", label: "AOV", fmt: money, hover: "%{z:$,.2f} per order" },
  { value: "marginPct", label: "Margin", fmt: (v) => pct(v), hover: "%{z:.1f}% margin" },
  { value: "returnRate", label: "Returns", fmt: (v) => pct(v), hover: "%{z:.2f}% returned" },
];

export function GeoMapCard() {
  const { data } = useFiltered("geo", getGeo);
  const [metric, setMetric] = useState<GeoMetric>("netSales");
  if (!data) return <Loading title="Sales by country" />;
  const m = GEO_METRICS.find((x) => x.value === metric)!;
  const c = data.countries;
  const total = c.reduce((s, r) => s + r.netSales, 0) || 1;
  return (
    <ChartCard
      title="Sales by country"
      subtitle={`${data.period.label} · ${c.length} countries · darker = higher ${m.label.toLowerCase()}`}
      actions={<SegmentedControl label="Map metric" options={GEO_METRICS.map(({ value, label }) => ({ value, label }))} value={metric} onChange={(v) => setMetric(v as GeoMetric)} />}
      footnote={`Top US states: ${data.usStates.slice(0, 5).map((s) => `${s.state} ${money(s.netSales)}`).join(" · ")}`}
    >
      <div className="grid gap-space-4 lg:grid-cols-[1fr_240px]">
        <Plot
          height={360}
          ariaLabel={`World map shaded by ${m.label.toLowerCase()} for each country with orders`}
          data={[{
            type: "choropleth", locationmode: "ISO-3", locations: c.map((r) => r.iso3), z: c.map((r) => r[metric]), text: c.map((r) => r.country),
            colorscale: SEQ, marker: { line: { color: "var(--surface-raised)", width: 0.6 } },
            colorbar: { thickness: 10, len: 0.7, tickformat: metric === "netSales" || metric === "aov" ? "$~s" : metric === "orders" ? "~s" : ".1f", ticksuffix: metric === "marginPct" || metric === "returnRate" ? "%" : "" },
            hovertemplate: `<b>%{text}</b><br>${m.hover}<extra></extra>`,
          }]}
          layout={{
            margin: { l: 0, r: 0, t: 0, b: 0 },
            geo: { projection: { type: "natural earth" }, showframe: false, showcoastlines: false, showcountries: true, countrycolor: "var(--line)", showland: true, landcolor: "var(--surface-sunken)", bgcolor: "rgba(0,0,0,0)", lataxis: { range: [-50, 75] } },
          }}
        />
        <ol className="grid content-start gap-space-1 text-body-sm">
          {[...c].sort((a, b) => b[metric] - a[metric]).map((r, i) => (
            <li key={r.country} className="flex items-baseline justify-between gap-space-2 border-b border-line py-space-1 last:border-0">
              <span className="text-ink"><span className="tabular text-ink-subtle">{i + 1}.</span> {r.country}</span>
              <span className="tabular text-ink">{m.fmt(r[metric])}{metric === "netSales" ? <span className="text-ink-subtle"> · {pct((r.netSales / total) * 100, 0)}</span> : null}</span>
            </li>
          ))}
        </ol>
      </div>
    </ChartCard>
  );
}

/* ---------- Sunburst: category → subcategory → brand ---------- */
export function SunburstCard() {
  const { data } = useFiltered("hierarchy", getHierarchy);
  const trace = useMemo(() => {
    if (!data) return null;
    const ids: string[] = [], labels: string[] = [], parents: string[] = [], values: number[] = [], margins: number[] = [], colors: string[] = [];
    const cats = new Map<string, number>(), subs = new Map<string, number>();
    for (const r of data.rows) {
      cats.set(r.category, (cats.get(r.category) ?? 0) + r.netSales);
      subs.set(`${r.category}/${r.subcategory}`, (subs.get(`${r.category}/${r.subcategory}`) ?? 0) + r.netSales);
    }
    const order = [...cats.entries()].sort((a, b) => b[1] - a[1]).map(([k]) => k);
    const colorOf = new Map(order.map((k, i) => [k, SERIES[i % SERIES.length]]));
    order.forEach((cat) => { ids.push(cat); labels.push(cat); parents.push(""); values.push(cats.get(cat)!); margins.push(NaN); colors.push(colorOf.get(cat)!); });
    for (const [k, v] of subs) { const [cat, sub] = k.split("/"); ids.push(k); labels.push(sub); parents.push(cat); values.push(v); margins.push(NaN); colors.push(colorOf.get(cat)!); }
    for (const r of data.rows) { ids.push(`${r.category}/${r.subcategory}/${r.brand}`); labels.push(r.brand); parents.push(`${r.category}/${r.subcategory}`); values.push(r.netSales); margins.push(r.marginPct); colors.push(colorOf.get(r.category)!); }
    return { ids, labels, parents, values, margins, colors };
  }, [data]);
  if (!data || !trace) return <Loading title="Category, subcategory and brand" />;
  return (
    <ChartCard title="Category, subcategory and brand" subtitle={`${data.period.label} · click a slice to zoom in, the centre to zoom out`} footnote="Ring size is net sales from order lines. Hover a brand to see its margin.">
      <Plot
        height={460}
        ariaLabel="Sunburst chart of net sales by product category, subcategory and brand"
        data={[{
          type: "sunburst", ids: trace.ids, labels: trace.labels, parents: trace.parents, values: trace.values, branchvalues: "total", maxdepth: 2,
          marker: { colors: trace.colors, line: { color: "var(--surface-raised)", width: 1 } }, customdata: trace.margins, insidetextorientation: "radial",
          hovertemplate: "<b>%{label}</b><br>%{value:$,.0f} · %{percentParent:.1%} of %{parent}<extra></extra>",
        }]}
        layout={{ margin: { l: 0, r: 0, t: 0, b: 0 } }}
      />
    </ChartCard>
  );
}

/* ---------- Scatter with regression line and 95% confidence band ---------- */
export function RegressionCard() {
  const { data } = useFiltered("discount-margin", getDiscountMargin);
  if (!data) return <Loading title="Does discounting cost margin?" />;
  const fit = data.fit;
  const pts = data.points;
  const effect = fit ? `${fit.slope >= 0 ? "+" : "−"}${Math.abs(fit.slope).toFixed(2)} pp margin per 1 pp of discount` : "";
  return (
    <ChartCard
      title="Does discounting cost margin?"
      subtitle={`One dot per product (${int(pts.length)} with 5+ orders) · ${data.period.label}`}
      legend={[{ label: "Product", color: "var(--series-7)" }, { label: "Linear fit", color: "var(--series-1)" }, { label: "95% confidence band", color: "var(--series-1)" }]}
      footnote={fit ? `OLS fit: margin = ${fit.intercept.toFixed(1)} ${fit.slope >= 0 ? "+" : "−"} ${Math.abs(fit.slope).toFixed(2)} × discount %. ${effect}; R² = ${fit.r2.toFixed(3)}, p = ${fit.pValue < 0.001 ? "< 0.001" : fit.pValue.toFixed(3)}, n = ${int(fit.n)}. ${fit.r2 < 0.1 ? "Discount explains little of the variation in margin: other factors (category, cost) matter more." : ""}` : "Not enough products in this selection for a fit."}
    >
      <Plot
        height={360}
        ariaLabel="Scatter plot of discount percentage against profit margin per product, with a regression line and confidence band"
        data={[
          { type: "scatter", mode: "markers", x: pts.map((p) => p.discountPct), y: pts.map((p) => p.marginPct), text: pts.map((p) => `${p.name}<br>${p.category} · ${p.orders} orders`),
            marker: { color: "var(--series-7)", size: 6, opacity: 0.45 }, hovertemplate: "%{text}<br>Discount %{x:.1f}% · margin %{y:.1f}%<extra></extra>", name: "Products" },
          ...(fit ? [
            { type: "scatter", mode: "lines", x: [...fit.x, ...[...fit.x].reverse()], y: [...fit.hi, ...[...fit.lo].reverse()], fill: "toself", fillcolor: "rgba(235,104,52,0.18)", line: { width: 0 }, hoverinfo: "skip", name: "95% band" },
            { type: "scatter", mode: "lines", x: fit.x, y: fit.y, line: { color: "var(--series-1)", width: 2.5 }, name: "Fit", hovertemplate: "Fitted margin at %{x:.1f}% discount: %{y:.1f}%<extra></extra>" },
          ] as PlotData[] : []),
        ]}
        layout={{ showlegend: false, xaxis: { title: { text: "Average discount (% of gross sales)" }, ticksuffix: "%" }, yaxis: { title: { text: "Profit margin" }, ticksuffix: "%" } }}
      />
    </ChartCard>
  );
}

/* ---------- Animated category race with a time slider ---------- */
export function CategoryRaceCard() {
  const { data } = useFiltered("category-race", getCategoryRace);
  const [i, setI] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [mode, setMode] = useState<"period" | "cumulative">("cumulative");
  const n = data?.frames.length ?? 0;

  useEffect(() => { setI(Math.max(0, n - 1)); setPlaying(false); }, [n, data]);
  useEffect(() => {
    if (!playing || !n) return;
    const id = window.setInterval(() => setI((x) => { if (x >= n - 1) { setPlaying(false); return x; } return x + 1; }), 700);
    return () => window.clearInterval(id);
  }, [playing, n]);

  if (!data || !n) return <Loading title="Category race" />;
  const fr = data.frames[Math.min(i, n - 1)];
  const vals = mode === "cumulative" ? fr.cumulative : fr.netSales;
  const order = fr.categories.map((c, k) => ({ c, v: vals[k], color: SERIES[k % SERIES.length] })).sort((a, b) => a.v - b.v);
  const max = Math.max(...data.frames.map((f) => Math.max(...(mode === "cumulative" ? f.cumulative : f.netSales))));
  const unit = data.step === "Quarter" ? "quarter" : "month";
  return (
    <ChartCard
      title="Category race"
      subtitle={`${mode === "cumulative" ? "Running total" : `Net sales per ${unit}`} by category · ${fr.period}`}
      actions={<SegmentedControl label="Race values" options={[{ value: "cumulative", label: "Running total" }, { value: "period", label: `Per ${unit}` }]} value={mode} onChange={(v) => setMode(v as "period" | "cumulative")} />}
      footnote="Press play or drag the slider to move through time. Bars re-sort at each step; colours stay with their category."
    >
      <Plot
        height={420}
        ariaLabel={`Horizontal bar chart of net sales by category for ${fr.period}`}
        data={[{ type: "bar", orientation: "h", y: order.map((o) => o.c), x: order.map((o) => o.v), marker: { color: order.map((o) => o.color) },
          text: order.map((o) => money(o.v)), textposition: "outside", cliponaxis: false, hovertemplate: "%{y}: %{x:$,.0f}<extra></extra>" }]}
        layout={{ margin: { l: 150, r: 64 }, xaxis: { range: [0, max * 1.12], tickprefix: "$", tickformat: "~s" }, transition: { duration: 450, easing: "cubic-in-out" } }}
      />
      <div className="flex items-center gap-space-3 pt-space-2">
        <Button size="sm" icon={playing ? <Pause aria-hidden /> : <Play aria-hidden />} onClick={() => { if (!playing && i >= n - 1) setI(0); setPlaying(!playing); }}>
          {playing ? "Pause" : "Play"}
        </Button>
        <input type="range" min={0} max={n - 1} value={i} onChange={(e) => { setPlaying(false); setI(Number(e.target.value)); }} aria-label="Time period" className="flex-1 accent-[var(--lens)]" />
        <span className="tabular w-20 text-right text-body-sm font-medium text-ink">{fr.period}</span>
      </div>
    </ChartCard>
  );
}
