# Olist dashboard (local)

Run from the project root after installing the package with `pip install -e .`:

```powershell
.venv\Scripts\python.exe -m src.api.server
```

Open `http://127.0.0.1:8501` in a browser. Each request opens DuckDB in
read-only mode. The server prefers the bundled `data/warehouse/dashboard.duckdb`
when present. Pass `--database data/olist_dw.duckdb` to view rebuilt marts
and `--host 127.0.0.1` to bind only to the local computer. Restart the server
after changing `server.py`.
## Dashboard views

1. **Logistics Overview** monitors volume, delivery reliability, lead time, severity and customer states. Its two trends share the month, week or day control.
2. **Order Fulfillment** compares approval, processing and transit and shows dispatch compliance.
3. **Delivery Performance** prioritizes late-order segments and compares origin–destination pairs, straight-line distance bands and delay severity.
4. **Customer Experience** compares order-level review scores and low-rating shares across delivery outcomes.
5. **Delivery Risk Assessment** monitors saved historical scores, risk zones, workload and observed delivery outcomes.
6. **Order Details** supports filtered investigation, sorting, pagination and CSV export. Drill-through carries the source selection.

The four purchase-date pages show a full-month or month-to-date comparison anchored to the selected end date. The main KPI value still covers the entire selected date range.
See [Overview metrics](overview-metrics.md) and [Operations metrics](operations-metrics.md) for the calculation and API contracts.

Build the prediction export after the existing ML artifacts have been produced:

```powershell
.venv\Scripts\python.exe -m src.models.dashboard_prediction_export
```

This writes `saved_models/dashboard_joint_predictions.csv` and its metadata.
Run `python -m src.models.save_predictions_to_gold` afterward. The prediction
tab reads `gold.fact_delivery_predictions` from DuckDB; the CSV is only the
export used to populate that table. Re-run the sync after rebuilding the
prediction export.
The export excludes actual delivery labels. The observed late-rate chart joins the saved scoring cohort to known Gold delivery outcomes. The dashboard retains the frozen risk zone and recommended action, and filtering does not recompute the policy. The score is a ranking signal. SHAP is available when there is a verified matching artifact.

Run the Python checks from the repository root:

```powershell
.venv\Scripts\python.exe -m unittest discover -s project/tests
```
