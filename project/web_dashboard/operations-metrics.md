# Operations analytics and drill-through

`GET /api/operations` accepts `view=fulfillment|delivery|customers|risk` and the inclusive date and item filters used by Logistics Overview. `GET /api/order-details` uses the same filters, plus a view, search term, sort field and page number. Both use purchase dates for observed metrics. Risk views use the historical prediction cutoff date. The details endpoint returns 25 rows per page or the matching rows on export.

Stage cycle time is purchase to delivery. Approval, processing and transit use the same delivered cohort with chronological purchase, approval, carrier handoff and delivery timestamps. Dispatch uses the recorded carrier handoff and the earliest shipping deadline across an order's items, with a deadline required for every item. Its denominator only includes orders with an observed, chronological handoff. The compliance matrix additionally requires an observed delivery outcome. Each cell shows the count and its share of the dispatch row. The cycle waterfall uses stage means from one common cohort.

Seller, seller-state and category segment charts assign each order to the first matching order item by item number. These are mutually exclusive attribution groups. Origin and destination identify the attributed seller state and customer state. Distance uses the order-level geographic estimate from Chapter 2, the mean straight-line distance between sellers and customer based on representative ZIP coordinates.

Late delivery uses the promised calendar day and the severity bands shared with Page 01. The review KPI weights orders equally. Each order's review score is the mean of its available Olist review records. Low rating means an order score at or below two, and drill-through shows its most recent nonempty comment. Risk outputs retain the saved risk zone and action. The risk distribution and observed zone rates show all zones under the selected period and states. The zone selector scopes the KPI, workload and segment views. Observed rates join saved predictions to eligible delivery outcomes by order ID and divide late orders by matched scored orders with known outcomes. The workload groups by decision availability. Its drill-through uses the selected period bucket, action and zone, within the scoring cohort.

## Interaction scopes

The page-level date and cohort filters feed KPIs, mini charts and main charts. Selecting a shared or local parameter changes the named views in place. Trend controls use daily, monthly, quarterly and yearly calendar buckets. Purchase trends aggregate directly across selected orders in each bucket, including partial buckets at the selection edges. Workload groups the selected scoring cohort by decision date. Main trend controls do not change the KPI mini-chart grain.

### Cross-page filters

The browser session stores separate purchase and scoring ranges, plus shared customer state, seller state, seller and category selections. Requests only carry compatible filters. A seller text search matches the seller ID on the same item that satisfies the active seller-state and category constraints.

| Page or Detail View | Date role | Compatible cohort filters |
| --- | --- | --- |
| Logistics Overview | Purchase Date | Customer State |
| Order Fulfillment, Delivery Performance, Delivery Details, Fulfillment Details | Purchase Date | Customer State, Seller State, Seller, Product Category |
| Customer Experience and Customer Details | Purchase Date | Customer State, Product Category |
| Delivery Risk Assessment and Risk Details | Scoring Period | Customer State |

Removing a date chip restores the full range for that date role. Clear all affects only compatible filters in the current view. Reset restores the view's preset date range. Drill-through applies a separate snapshot of the source filters and explicit chart selection, so a hidden filter from another page cannot narrow the result. Edits in that drill-through stay in its snapshot. Chart parameters remain in their own scopes.

- Overview `scope=trends` returns only order-volume/OTD and actual/promised trends. State ranking changes its display metric locally.
- Fulfillment `scope=stage` returns the selected stage distribution and stage-duration ranking. `scope=stage-ranking` returns just the ranking by the selected segment. `scope=stage-trend` returns all three stage averages at the selected time grain. These views use the complete-cycle cohort.
- Delivery `scope=analysis` returns the same exclusive order segments for the Pareto, scatter and delay-severity charts. Distance chooses between late rate and mean actual delivery days, both within eligible deliveries with a distance estimate.
- Customer Experience shares Review Metric between the outcome trend and delay severity. `scope=review-trend` applies the chart's own time grain to underlying review scores, and `scope=review-ranking` returns ranked low ratings among late orders for its segment parameter.
- Risk `scope=workload` returns action counts for the current scoring period, states and zone, using Monday-start weeks by default. The risk overview response includes saved automated reminder and manual review counts, yellow and red zone counts, and the distinct saved actions in each zone. Clicking a zone remains an explicit cross-filter.

SHAP displays mean absolute log-odds attribution for the selected dates and states when verified model artifacts are present. Run the existing `src.models.evaluate` step after exporting the matching predictions to generate that artifact. The bundled demo omits this chart because it has no matching SHAP artifact.

On Overview, Fulfillment, Delivery Performance and Customer Experience, the main KPI uses the entire purchase date selection. The comparison uses the month of the selected end date, capped by observed source coverage. If the reference date reaches month end, the two full calendar months are compared. Otherwise, both periods start on day 1 and use matching day counts. If the prior month is shorter, both comparison windows end on their last shared day number. The same dimension filters apply to both periods, and rates and means are recomputed from the underlying cohort of each period. Risk Assessment uses its existing scoring dates and displays action counts and zone shares.

The API returns both windows and the reference date as `kpi_period`, with the prior and reference aggregates in `kpi_comparison`. The tooltip names the method and gives the exact window bounds. A comparison requires source coverage and records in both filtered windows. If coverage, records or the previous KPI value are unavailable, the comparison line is hidden and the KPI tooltip explains why. The card displays N/A when the reference metric is undefined or relative change has a zero baseline. Rates use percentage points, durations use days, reviews use rating points, and counts use relative percent change.

KPI context uses the selected cohort. Overview separates calendar-day outcomes among eligible deliveries from order status among all orders. Its histogram uses the complete-cycle cohort and seven-day bins, with 28+ days as the overflow bucket. The Overview mini trends, Fulfillment dispatch area, and Delivery Performance late-order columns always use the latest six selected purchase months at most, even when the page trend uses another grain. The other area charts use monthly buckets or Monday-start purchase weeks within a one-month selection. The late-order severity doughnut counts severe and non-severe orders within the late-order cohort. The Customer Experience area covers all reviewed orders. Review counts count distinct reviewed orders at the displayed outcome grain. Risk secondary metrics use the selected dates, states and zone.

Drill-through keeps the source filters and chart selection. Optional `scope_status` intersects the chart selection with the grid’s own `detail_status`. Delivery supports `origin`, `destination` and `band`; customer reviews support `rating`, `low` and `band`; risk supports `workload_period`, `workload_grain`, `action` and `review`. The Back button restores the source page and Clear context removes the chart selection.

## Order inspection

`GET /api/order-inspection?order_id=<32-character hexadecimal ID>` returns one order with `summary`, `items`, `payments`, `customer`, `sellers`, `delivery`, `fulfillment`, `experience`, nullable `risk` and an `explanation` list. It returns 400 for an invalid ID, 404 for an unknown order and 503 when a required data source is unavailable. The drawer is a single scrollable Order 360° view.

Run `python -m src.models.export_order_explanations` to build the optional signed SHAP sidecar for the matching warehouse prediction export. The exporter verifies the feature snapshot and all saved scores, then groups signed linear SHAP contributions by the original feature. The API verifies the sidecar hash, prediction export hash, order score and scoring timestamp. Each entry includes the original feature value at scoring and its contribution in log-odds units. An empty list means a verified explanation was unavailable. The bundled demo has a different prediction export from the rebuilt warehouse.

Each Olist order-item line represents one unit. The items table groups identical product, seller and unit price, counts units, and sums merchandise and freight independently of the payment ledger. Payment entries retain their original sequence and installments. All monetary amounts are BRL. The reconciliation difference is Total Paid minus Merchandise Value and Freight Value. It is unavailable when either ledger is incomplete. If both ledgers have values, the application shows the recorded difference without assigning a cause.
