# Olist Logistics Analytics

A logistics decision-support dashboard built on the Olist Brazilian e-commerce dataset. It helps operations managers monitor delivery reliability, diagnose fulfillment delays, and prioritize orders for review in a historical simulation.

## Explore the dashboard

| Page | Operational question |
| --- | --- |
| Logistics Overview | Is delivery performance changing, and which states warrant a closer look? |
| Order Fulfillment | Which fulfillment stages account for the most time? |
| Delivery Performance | Where are late orders concentrated, and how severe are the delays? |
| Customer Experience | How do customer ratings differ across delivery outcomes? |
| Delivery Risk Assessment | How does the saved policy allocate orders to monitoring, automated reminders, and manual review? |
| Order Details | What delivery, fulfillment, customer, and risk context is available for an individual order? |

Order Details includes an **Order 360°** drawer. When saved predictions and explanation artifacts match, it shows signed, order-level SHAP contributions for the historical ranking score.

## Run locally

Install Python 3.11. From the repository root in PowerShell:

```powershell
cd project
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install -e .
.venv\Scripts\python.exe -m src.api.server
```

Open [127.0.0.1:8501](http://127.0.0.1:8501). Stop the server with **Ctrl+C**.

### Run with order-level SHAP

Follow the [warehouse and model rebuild guide](project/README.md). After exporting predictions to Gold, generate the matching explanations and start the server against the rebuilt warehouse:

```powershell
.venv\Scripts\python.exe -m src.models.export_order_explanations
.venv\Scripts\python.exe -m src.api.server --database data/olist_dw.duckdb --port 8502
```

Open [127.0.0.1:8502](http://127.0.0.1:8502), then use **Order Details → Risk Assessment** to inspect a scored order.

## Architecture

```text
Olist CSVs → DuckDB Bronze → dbt Silver / Gold → Python API → Web dashboard
                                     ↓
                        Feature snapshots → Training → Predictions and SHAP
```

- [Warehouse and dbt tests](project/dbt_olist/README.md)
- [Model training and evaluation](project/src/models/README.md)
- [EDA and SHAP notebooks](project/notebooks/)
- [Dashboard KPI definitions](project/web_dashboard/operations-metrics.md)
- [Pipeline and local verification commands](project/README.md)

Project source lives in `project/`. GitHub Actions runs from `.github/workflows/`.

## Data and interpretation

The risk page uses a historical simulation. Risk scores rank orders for review. Order-level SHAP requires artifacts tied to the exact saved scoring run, so the bundled demo may have predictions without explanations. The dashboard uses geographic distance as a proxy and displays customer review scores as recorded.

Source: [Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce).
