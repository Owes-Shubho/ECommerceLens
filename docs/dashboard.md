# Dashboard (Task C)

React + Plotly front end on the Flask analytics service. Every page reads the cleaned real data
(138,116 orders) through `frontend/src/services/analytics.ts`; the header shows the live source.

## Layout and state
- 10 pages in a sidebar: Executive overview, Sales, Customers, Products, Operations, Forecast,
  Anomalies, Lens assistant, AI observatory, Dataset management.
- **Global filters** (date range 30D / 90D / YTD / 1Y / All, region, channel, category, segment) live in
  one store (`store/filters.ts`) and apply to every analytics page; results are cached per filter set
  (TanStack Query), so moving between pages keeps the selection.
- Designed for 1280 px and wider; below 1024 px the sidebar becomes a drawer.

## Chart types (assignment list → where)
| Required type | Where | Data |
|---|---|---|
| Time series with dual axis | Sales · *Revenue and order volume* | net sales (bars, left) and orders (line, right) |
| Geographic map | Sales · *Sales by country* | choropleth by country, switchable metric (net sales, orders, AOV, margin, returns), top US states |
| Heatmap | Customers · *RFM grid* | customers by recency × frequency score |
| Distribution | Customers · *Lifetime spend*, Operations · *Delivery time* | histograms |
| Sunburst | Products · *Category, subcategory and brand* | net sales from order lines, click to zoom |
| Animated chart with slider | Products · *Category race* | net sales per category per month/quarter, running total or per period, play + slider |
| Scatter with regression and CI | Sales · *Does discounting cost margin?* | one dot per product, OLS line, 95 % confidence band, R², p-value |
| Grouped / stacked bar with drill-down | Products · *Net sales by category* (click → subcategories), Operations · stacked delivery outcome | |

Also: line and area trends, horizontal bars, KPI cards with sparklines, anomaly markers, the forecast
with its uncertainty band, and the data-quality card.

**Finding shown by the regression chart:** across products, each extra percentage point of discount
goes with about 0.4 pp lower margin (p ≈ 0.001), but discount explains under 1 % of the variation in
margin (R² ≈ 0.009): product cost and category matter far more.

## AI chart selection
For assistant answers the model chooses the chart (bar, line, scatter, table or none) and writes a
one-sentence caption; the server checks the columns exist and falls back to a rule (time-like first
column → line, categories → bar, two numbers → scatter). A segmented control lets the user override
the choice ("Chart chosen by the AI" / "Your choice").

## Export
- **Every chart:** hover → *Download PNG* (2× resolution) or *Download SVG* (vector).
- **AI answers and insight reports:** *Export PDF* and *Export Word* under each one. The file contains
  an "About this report" table (generated time, dataset, source and row counts, date range, scope,
  AI model and tokens), the question, the AI narrative, the chart image (always rendered on a light
  background), its caption, the result table (styled header, zebra rows) and the generated pandas code.
  Built by `analytics-service/reporting/` with python-docx and fpdf2; the PDF embeds IBM Plex
  (SIL Open Font License) so symbols such as − → ≥ € ₹ print correctly.
- Tables on the dashboard pages also have CSV export.
