import { useState, type RefObject } from "react";
import { FileDown } from "lucide-react";
import { Button } from "@/components/ui";
import { FLASK } from "@/services/flask";

export interface ExportContent {
  kind: "answer" | "insight";
  title: string;
  question?: string | null;
  answer: string;
  caption?: string | null;
  plan?: string | null;
  code?: string | null;
  table?: { columns: string[]; rows: Record<string, unknown>[] } | null;
  models?: string[];
  tokens?: number | null;
  scope?: Record<string, string>;
}

/** PNG of the first chart inside `root`, always on a light background so it prints well. */
async function chartPng(root: HTMLElement | null): Promise<string | null> {
  const gd = root?.querySelector(".js-plotly-plot") as (HTMLElement & { data?: unknown[]; layout?: Record<string, unknown> }) | null;
  if (!gd?.data) return null;
  const { default: Plotly } = await import("plotly.js-dist-min");
  const light = {
    ...gd.layout, paper_bgcolor: "#ffffff", plot_bgcolor: "#ffffff", font: { ...(gd.layout?.font as object), color: "#0e1726" },
    width: 1000, height: 480,
  };
  return Plotly.toImage({ data: gd.data, layout: light } as never, { format: "png", width: 1000, height: 480, scale: 2 });
}

/** "Export PDF" and "Export Word" for an AI answer or insight report. The chart is sent as an image. */
export function ExportButtons({ content, chartRoot }: { content: ExportContent; chartRoot: RefObject<HTMLElement> }) {
  const [busy, setBusy] = useState<"pdf" | "docx" | null>(null);
  const [error, setError] = useState<string | null>(null);

  const run = async (fmt: "pdf" | "docx") => {
    setBusy(fmt);
    setError(null);
    try {
      const body = { ...content, chartPng: await chartPng(chartRoot.current) };
      const res = await fetch(`${FLASK}/export/${fmt}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      if (!res.ok) throw new Error((await res.json().catch(() => null))?.error?.message ?? `Export failed (HTTP ${res.status})`);
      const blob = await res.blob();
      const name = /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") ?? "")?.[1] ?? `ecommercelens-report.${fmt}`;
      const url = URL.createObjectURL(blob);
      const a = Object.assign(document.createElement("a"), { href: url, download: name });
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 2000);
    } catch (e) {
      setError((e as Error).message || "Export failed. Is the analytics service running?");
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="flex flex-wrap items-center gap-space-2">
      <Button size="sm" variant="ghost" icon={<FileDown aria-hidden />} onClick={() => run("pdf")} disabled={!!busy}>
        {busy === "pdf" ? "Preparing PDF…" : "Export PDF"}
      </Button>
      <Button size="sm" variant="ghost" icon={<FileDown aria-hidden />} onClick={() => run("docx")} disabled={!!busy}>
        {busy === "docx" ? "Preparing Word…" : "Export Word"}
      </Button>
      {error ? <span className="text-body-sm text-critical-ink">{error}</span> : null}
    </div>
  );
}
