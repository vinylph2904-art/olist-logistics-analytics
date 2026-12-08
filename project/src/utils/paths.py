"""Locate checkout data for editable installs and repository deployments."""

import os
from pathlib import Path


_SOURCE_ROOT = Path(__file__).resolve().parents[2]
PROJECT_ROOT = _SOURCE_ROOT if (_SOURCE_ROOT / "dbt_olist" / "dbt_project.yml").is_file() else Path.cwd()
REPORTS_DIR = Path(os.environ.get("OLIST_REPORTS_DIR", PROJECT_ROOT / "reports"))
WAREHOUSE_DB = Path(os.environ.get("OLIST_WAREHOUSE_DB", PROJECT_ROOT / "data/olist_dw.duckdb"))
DASHBOARD_DB = PROJECT_ROOT / "data/warehouse/dashboard.duckdb"
DEMO_PREDICTION_METADATA = DASHBOARD_DB.with_name("dashboard_joint_predictions_metadata.json")
PREDICTION_METADATA = PROJECT_ROOT / "saved_models/dashboard_joint_predictions_metadata.json"
