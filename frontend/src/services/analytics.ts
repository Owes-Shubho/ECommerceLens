// Analytics service: every page's data comes from the Flask analytics service, which runs on the
// cleaned real dataset (analytics-service/analytics/*). Shapes match the pages' existing types.
import type { Granularity } from "@/data/aggregate";
import type { Filters, Period } from "@/data/filters";
import { flask } from "./flask";

export const autoGranularity = (f: Filters): Granularity => (f.range === "30D" ? "Day" : f.range === "90D" || f.range === "YTD" ? "Week" : "Month");

export interface KpiDelta {
  value: number;
  delta?: number;
}

const qs = (f: Partial<Filters>, extra: Record<string, string | number | null | undefined> = {}) => {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries({ ...f, ...extra })) if (v != null && v !== "") p.set(k, String(v));
  return p.toString();
};

type Split = { key: string; netSales: number; orders: number };

/* ---------- Executive overview ---------- */
export const getOverview = (f: Filters) =>
  flask<{
    period: Period;
    granularity: Granularity;
    kpis: Record<"netSales" | "profit" | "orders" | "aov" | "returnRate" | "avgRating", KpiDelta>;
    trend: { t: string; netSales: number; profit: number; orders: number; gross: number }[];
    byCategory: (Split & { profit: number })[];
    byChannel: Split[];
    byRegion: Split[];
    topProducts: { product_id: string; product_name: string; product_category: string; orders: number; net_sales: number; margin: number }[];
    insights: string[];
  }>(`/analytics/overview?${qs(f)}`);

/* ---------- Sales ---------- */
type SalesDim = { key: string; orders: number; netSales: number; profit: number; aov: number; discountPct: number; marginPct: number };
export const getSales = (f: Filters, g: Granularity) =>
  flask<{
    period: Period;
    kpis: Record<"netSales" | "grossSales" | "discount" | "marginPct", KpiDelta>;
    trend: { t: string; netSales: number; profit: number; orders: number; gross: number }[];
    byChannel: SalesDim[];
    byPayment: SalesDim[];
    byMarketing: SalesDim[];
    byCountry: SalesDim[];
    discountBands: { key: string; orders: number; marginPct: number; aov: number }[];
  }>(`/analytics/sales?${qs(f, { granularity: g })}`);

/* ---------- Customers (RFM) ---------- */
export const RFM_SEGMENTS = ["Champions", "Loyal", "Potential loyalists", "New", "Need attention", "At risk", "Hibernating"] as const;
export type RfmSegment = (typeof RFM_SEGMENTS)[number];

export const getCustomers = (f: Filters) =>
  flask<{
    period: Period;
    totalCustomers: number;
    kpis: Record<"customers" | "repeatRate" | "avgSpend" | "championsShare", KpiDelta>;
    grid: number[][];
    segments: { segment: RfmSegment; customers: number; revenueShare: number; avgSpend: number; avgOrders: number; avgRecency: number }[];
    top: { customer_id: string; customer_segment: string; region: string; orders: number; spend: number; last_order: string; rfm: RfmSegment }[];
    newVsReturning: { t: string; newCustomers: number; returning: number }[];
    bySegment: { key: string; netSales: number; customers: number; aov: number }[];
    clvValues: number[];
  }>(`/analytics/customers?${qs(f)}`);

/* ---------- Products ---------- */
export const getProducts = (f: Filters, focusCategory: string | null) =>
  flask<{
    byCategory: { key: string; netSales: number; marginPct: number; returnRate: number; rating: number; orders: number }[];
    bySub: { key: string; netSales: number; profit: number }[];
    products: { product_id: string; product_name: string; product_category: string; brand: string; orders: number; units: number; net_sales: number; margin: number; return_rate: number; rating: number }[];
    brands: { key: string; netSales: number }[];
    catalogSize: number;
  }>(`/analytics/products?${qs(f, { focusCategory })}`);

/* ---------- Operations ---------- */
export const getOperations = (f: Filters) =>
  flask<{
    period: Period;
    kpis: Record<"onTimeRate" | "avgDeliveryDays" | "cancellationRate" | "returnRate", KpiDelta>;
    byShipping: Record<string, number | string>[];
    hist: { days: number; orders: number }[];
    reasons: { key: string; orders: number }[];
    warehouses: { warehouse: string; orders: number; avg_days: number; on_time: number; return_rate: number }[];
    cancelTrend: { t: string; cancelled: number; returned: number }[];
  }>(`/analytics/operations?${qs(f)}`);

/* ---------- Daily series (whole history; dimension filters apply) for forecasting ---------- */
export const getDailySeries = (f: Pick<Filters, "region" | "channel" | "category" | "segment">) =>
  flask<{ t: string; net: number; orders: number }[]>(`/data/daily?${qs(f)}`);

/* ---------- Anomalies (rolling z-score with a likely driver per anomaly) ---------- */
export interface AnomalyRow {
  t: string;
  value: number;
  expected: number;
  z: number;
  deviationPct: number;
  severity: "critical" | "serious" | "warning";
  direction: "spike" | "drop";
  driver: string;
}
export const getAnomalies = (metric: "orders" | "net", threshold: number, category: string, channel: string) =>
  flask<{ series: { t: string[]; y: number[] }; anomalies: AnomalyRow[] }>(`/ml/anomalies?${qs({}, { metric, threshold, category, channel })}`);

/* ---------- Advanced charts (map, sunburst, regression, animated race) ---------- */
export const getGeo = (f: Filters) =>
  flask<{ period: Period; countries: { country: string; iso3: string; netSales: number; orders: number; aov: number; marginPct: number; returnRate: number; customers: number }[]; usStates: { state: string; netSales: number; orders: number }[] }>(`/analytics/geo?${qs(f)}`);

export const getHierarchy = (f: Filters) =>
  flask<{ period: Period; rows: { category: string; subcategory: string; brand: string; netSales: number; marginPct: number }[] }>(`/analytics/hierarchy?${qs(f)}`);

export const getDiscountMargin = (f: Filters) =>
  flask<{
    period: Period;
    points: { productId: string; name: string; category: string; discountPct: number; marginPct: number; orders: number }[];
    fit: { slope: number; intercept: number; r2: number; pValue: number; n: number; x: number[]; y: number[]; lo: number[]; hi: number[] } | null;
  }>(`/analytics/discount-margin?${qs(f)}`);

export const getCategoryRace = (f: Filters) =>
  flask<{ period: Period; step: "Month" | "Quarter"; frames: { period: string; categories: string[]; netSales: number[]; lines: number[]; cumulative: number[] }[] }>(`/analytics/category-race?${qs(f)}`);

/* ---------- Which data the service is running on ---------- */
export const getHealth = () => flask<{ status: string; orders: number; dataSource: "parquet" | "demo"; minDate: string; maxDate: string }>("/health");

export type { Period };
