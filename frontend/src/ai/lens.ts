/** Client for the live AI assistant on the analytics service (analytics-service/ai/orchestrator.py). */
import { flask } from "@/services/flask";

export type ChartType = "bar" | "line" | "scatter" | "table" | "none";
export type Row = Record<string, string | number | boolean | null>;

export interface LlmCall {
  stage: "generate_code" | "fix_code" | "write_answer" | "write_report";
  ok: boolean;
  model?: string;
  promptTokens?: number;
  completionTokens?: number;
  latencyMs?: number;
  error?: string;
  attempts?: { model: string; ok: boolean; code?: string }[];
}

export interface LlmSummary {
  calls: LlmCall[];
  models: string[];
  promptTokens: number;
  completionTokens: number;
  totalTokens: number;
  llmLatencyMs: number;
}

export interface ResultData {
  kind: "table" | "value";
  columns: string[];
  rows: Row[];
  value: string | number | boolean | null;
  totalRows: number;
  truncated: boolean;
  executionMs: number;
}

export interface Chart {
  type: ChartType;
  x: string;
  y: string;
}

export interface AskResponse {
  id: string;
  question: string;
  status: "answered" | "blocked" | "error";
  guard: { outcome: "passed" | "repaired" | "blocked"; rule: string | null };
  answer: string;
  plan?: string | null;
  code?: string | null;
  result?: ResultData | null;
  chart?: Chart;
  caption?: string;
  retried?: boolean;
  error?: { code: string; message: string };
  llm: LlmSummary;
  memoryTurns: number;
  elapsedMs: number;
}

export interface InsightReport {
  kind: PresetKind;
  title: string;
  report: string;
  facts: Record<string, unknown>;
  chart: Chart & { rows: Row[]; highlight?: string[] };
  llm: LlmSummary;
  elapsedMs: number;
  cached: boolean;
}

export type PresetKind = "overview" | "trend" | "anomaly";

export const PRESETS: { kind: PresetKind; label: string; hint: string }[] = [
  { kind: "overview", label: "Dataset overview", hint: "Last 12 months vs the year before, top categories, channels and regions" },
  { kind: "trend", label: "Trends and comparison", hint: "Yearly growth, best and worst months, fastest-growing categories" },
  { kind: "anomaly", label: "Anomaly report", hint: "Unusual days in net sales and their likely drivers" },
];

export const SUGGESTIONS = [
  "Which product category had the highest profit margin in 2024?",
  "Show monthly revenue for 2025",
  "Compare the return rate of Website and Mobile App orders",
  "Top 5 brands by profit in Electronics",
  "What's the average order value for VIP customers?",
  "Which payment method has the biggest average discount?",
];

export const askLens = (question: string, conversationId: string) =>
  flask<AskResponse>("/ai/ask", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question, conversationId }) });

export const resetConversation = (conversationId: string) => flask<{ cleared: string }>(`/ai/conversations/${encodeURIComponent(conversationId)}`, { method: "DELETE" });

export const getInsight = (kind: PresetKind, refresh = false) => flask<InsightReport>(`/ai/insights/${kind}${refresh ? "?refresh=1" : ""}`, { method: "POST" });

export const newConversationId = () => `conv-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;

/** "nvidia/nemotron-3-ultra-550b-a55b:free" → "nemotron-3-ultra-550b-a55b (free)" */
export const shortModel = (m: string) => m.split("/").pop()!.replace(/:free$/, " (free)");
