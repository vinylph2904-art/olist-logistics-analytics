"""Export predictions for the historical test cohort and sync them to Gold."""

import argparse
import json
from pathlib import Path

from src.models.dashboard_prediction_export import export
from src.models.save_predictions_to_gold import save_to_gold
from src.utils.paths import PROJECT_ROOT, WAREHOUSE_DB


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=WAREHOUSE_DB)
    parser.add_argument("--data-dir", type=Path, default=PROJECT_ROOT / "data/processed")
    parser.add_argument("--model-dir", type=Path, default=PROJECT_ROOT / "saved_models")
    args = parser.parse_args()

    metadata = export(args.data_dir, args.model_dir)
    count, red_count = save_to_gold(args.database, args.model_dir / "dashboard_joint_predictions.csv")
    print(json.dumps({"gold_rows": count, "red_orders": red_count, "metadata": metadata}, indent=2))


if __name__ == "__main__":
    main()
