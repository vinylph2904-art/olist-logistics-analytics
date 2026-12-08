"""Export signed, per-order SHAP for the frozen dashboard prediction export."""

import json

import duckdb
import joblib
import numpy as np
import pandas as pd
import shap

from src.models.train_delay_risk import MODEL_FEATURES
from src.models.train_delivery_time import file_sha256
from src.utils.paths import PREDICTION_METADATA, PROJECT_ROOT


def main():
    model_dir = PREDICTION_METADATA.parent
    test = PROJECT_ROOT / "data/processed/test.parquet"
    exported = model_dir / "dashboard_joint_predictions.csv"
    manifest = json.loads(PREDICTION_METADATA.read_text(encoding="utf-8"))
    if (manifest["classification_model"] != "logistic_regression"
            or manifest["source_sha256"]["test_parquet"] != file_sha256(test)
            or manifest["output_sha256"] != file_sha256(exported)):
        raise ValueError("The frozen prediction export and feature snapshot must match.")
    predictions = pd.read_csv(exported, usecols=["order_id", "delay_score", "purchase_timestamp"]).set_index("order_id")
    model = joblib.load(model_dir / "historical_logistic_regression.joblib")
    preprocessor, classifier = model.named_steps["preprocessing"], model.named_steps["classifier"]
    with duckdb.connect() as connection:
        orders = connection.read_parquet(str(test)).project(
            ", ".join(("order_id", "prediction_cutoff_ts", *MODEL_FEATURES))).df().set_index("order_id")
    if (orders.empty or not orders.index.is_unique or orders.index.hasnans
            or not predictions.index.is_unique or predictions.index.hasnans or set(orders.index) != set(predictions.index)):
        raise ValueError("Order IDs do not match the prediction export.")
    predictions = predictions.loc[orders.index]
    if not (pd.to_datetime(orders["prediction_cutoff_ts"]) == pd.to_datetime(predictions["purchase_timestamp"])).all():
        raise ValueError("Scoring timestamps do not match the prediction export.")
    transformed = np.asarray(preprocessor.transform(orders.loc[:, MODEL_FEATURES]))
    if not np.allclose(classifier.predict_proba(transformed)[:, 1], predictions["delay_score"], rtol=1e-7, atol=1e-8):
        raise ValueError("The frozen classifier does not reproduce the saved ranking scores.")
    sample = np.random.default_rng(42).choice(len(orders), size=min(1000, len(orders)), replace=False)
    explanation = shap.LinearExplainer(classifier, transformed[sample])(transformed)
    if not np.allclose(explanation.base_values + explanation.values.sum(axis=1),
                       classifier.decision_function(transformed)):
        raise ValueError("The signed contributions do not reconstruct the model output.")
    columns = {}
    for index, transformed_name in enumerate(preprocessor.get_feature_names_out()):
        transformer, feature = transformed_name.split("__", 1)
        feature = "feature_customer_state" if transformer == "categorical" else feature.removeprefix("missingindicator_")
        if feature not in MODEL_FEATURES:
            raise ValueError(f"Unknown explanation feature: {feature}")
        columns.setdefault(feature, []).append(index)
    frames = [pd.DataFrame({
        "order_id": orders.index, "score": predictions["delay_score"].to_numpy(),
        "scored_at": orders["prediction_cutoff_ts"].to_numpy(),
        "feature": feature.removeprefix("feature_"), "feature_value": orders[feature].astype("string").to_numpy(),
        "contribution": explanation.values[:, indices].sum(axis=1),
    }) for feature, indices in columns.items()]
    output = model_dir / "dashboard_order_shap.parquet"
    with duckdb.connect() as connection:
        connection.register("drivers", pd.concat(frames, ignore_index=True))
        connection.table("drivers").write_parquet(str(output))
    output.with_suffix(".json").write_text(json.dumps({
        "prediction_sha256": manifest["output_sha256"], "artifact_sha256": file_sha256(output),
    }), encoding="utf-8")
    print(f"Exported signed SHAP contributions for {len(orders):,} orders.")


if __name__ == "__main__":
    main()
