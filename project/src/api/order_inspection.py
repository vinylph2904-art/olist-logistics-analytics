"""Source-backed ledgers and operational context for a single order."""

import json
import logging
import re

import duckdb

from src.api.db_queries import CALENDAR_DELAY, rows
from src.api.operations import DISPATCH_ON_TIME, RAW, risk_period, verified_shap_artifact


def inspection_explanation(connection, metadata, order_id, risk):
    if not risk or not metadata:
        return []
    artifact = metadata.with_name("dashboard_order_shap.parquet")
    manifest = artifact.with_suffix(".json")
    try:
        if not artifact.is_file() or not manifest.is_file():
            return []
        provenance = json.loads(manifest.read_text(encoding="utf-8"))
        prediction = json.loads(metadata.read_text(encoding="utf-8"))
        state = artifact.stat()
        if (provenance["prediction_sha256"] != prediction["output_sha256"]
                or not verified_shap_artifact(artifact, (state.st_size, state.st_mtime_ns), provenance["artifact_sha256"])):
            return []
        return rows(connection, """
            select feature, feature_value, contribution
            from read_parquet(?)
            where order_id = ? and abs(score - ?) <= 1e-12 and scored_at = ?::timestamp
            order by abs(contribution) desc, feature
        """, [str(artifact), order_id, risk["delay_score"], risk["scored_at"]])
    except (OSError, ValueError, KeyError, duckdb.Error):
        logging.getLogger(__name__).warning("Could not read the order explanation artifact", exc_info=True)
        return []


def order_inspection(connection, order_id, prediction_metadata=None):
    if not re.fullmatch(r"[0-9a-fA-F]{32}", order_id):
        raise ValueError("Order ID must contain 32 hexadecimal characters.")
    order_id = order_id.lower()
    order = rows(connection, f"""
        with dispatch as (
            select min(shipping_limit_date) as deadline
            from read_csv_auto(?) where order_id = ?
            having count(shipping_limit_date) = count(*)
        ), review as (
            select review_comment_message as comment
            from read_csv_auto(?)
            where order_id = ? and nullif(trim(review_comment_message), '') is not null
            order by review_answer_timestamp desc nulls last, review_id, review_comment_message limit 1
        )
        select o.order_status, c.customer_id, c.customer_unique_id, c.customer_city, c.customer_state,
               c.customer_zip_code_prefix::varchar as customer_zip,
               order_purchase_timestamp::varchar as purchase_date,
               order_estimated_delivery_date::date::varchar as promised_date,
               order_delivered_customer_date::varchar as delivered_date,
               order_approved_at::varchar as approved_at, order_delivered_carrier_date::varchar as carrier_handoff,
               dispatch.deadline::varchar as dispatch_deadline, {DISPATCH_ON_TIME} as dispatch_on_time,
               actual_delivery_days, estimated_delivery_days, {CALENDAR_DELAY} as delay_days,
               case when is_delivery_label_eligible and is_delayed_calendar_day then 'late'
                    when is_delivery_label_eligible then 'on_time' end as delivery_outcome,
               approval_days, seller_preparation_days, carrier_transit_days, review_score_mean, review.comment
        from gold.dashboard_order_base b
        join read_csv_auto(?) o using (order_id)
        left join read_csv_auto(?, types={{'customer_zip_code_prefix':'VARCHAR'}}) c using (customer_id)
        left join dispatch on true left join review on true
        where b.order_id = ?
    """, [str(RAW / "olist_order_items_dataset.csv"), order_id,
          str(RAW / "olist_order_reviews_dataset.csv"), order_id,
          str(RAW / "olist_orders_dataset.csv"), str(RAW / "olist_customers_dataset.csv"), order_id])
    if not order:
        return None
    order = order[0]
    items = rows(connection, """
        with order_items as (
            select product_id, seller_id, price::decimal(18,2) as unit_price,
                   count(*) as quantity, sum(price::decimal(18,2)) as subtotal,
                   case when count(freight_value) = count(*)
                        then sum(freight_value::decimal(18,2)) end as freight_value,
                   min(order_item_id) as first_item
            from read_csv_auto(?) where order_id = ? group by 1,2,3
        )
        select i.* exclude (first_item), t.product_category_name_english as category,
               p.product_weight_g as weight_g, p.product_length_cm as length_cm,
               p.product_width_cm as width_cm, p.product_height_cm as height_cm,
               s.seller_city, s.seller_state, s.seller_zip_code_prefix as seller_zip
        from order_items i
        left join read_csv_auto(?) p using (product_id)
        left join read_csv_auto(?) t using (product_category_name)
        left join read_csv_auto(?, types={'seller_zip_code_prefix':'VARCHAR'}) s using (seller_id)
        order by first_item
    """, [str(RAW / "olist_order_items_dataset.csv"), order_id, str(RAW / "olist_products_dataset.csv"),
          str(RAW / "product_category_name_translation.csv"), str(RAW / "olist_sellers_dataset.csv")])
    payments = rows(connection, """
        select payment_sequential, payment_type, payment_installments,
               payment_value::decimal(18,2) as payment_amount
        from read_csv_auto(?) where order_id = ? order by payment_sequential
    """, [str(RAW / "olist_order_payments_dataset.csv"), order_id])
    sellers = {}
    for item in items:
        seller = {key: item.pop(key) for key in ("seller_city", "seller_state", "seller_zip")}
        if item["seller_id"]:
            sellers[item["seller_id"]] = {"seller_id": item["seller_id"], **seller}

    def total(ledger, key):
        return sum(entry[key] for entry in ledger) if ledger and all(entry[key] is not None for entry in ledger) else None

    merchandise, freight, paid = total(items, "subtotal"), total(items, "freight_value"), total(payments, "payment_amount")
    expected = merchandise + freight if merchandise is not None and freight is not None else None
    risk = rows(connection, """
        select delay_risk_score as delay_score, risk_zone, recommended_action, predicted_delivery_days, promised_delivery_days,
               prediction_cutoff_ts::varchar as scored_at
        from gold.fact_delivery_predictions where order_id = ?
    """, [order_id]) if risk_period(connection) else []
    risk = risk[0] if risk else None
    return {
        "order_id": order_id,
        "summary": {"merchandise_value": merchandise, "total_items": sum(item["quantity"] for item in items),
                    "freight_value": freight, "total_paid": paid, "merchandise_plus_freight": expected,
                    "payment_difference": paid - expected if paid is not None and expected is not None else None},
        "items": items,
        "payments": payments,
        "customer": {key: order[key] for key in ("customer_id", "customer_unique_id", "customer_city", "customer_state", "customer_zip")},
        "sellers": list(sellers.values()),
        "delivery": {key: order[key] for key in ("order_status", "purchase_date", "promised_date", "delivered_date",
                     "actual_delivery_days", "estimated_delivery_days", "delivery_outcome", "delay_days")},
        "fulfillment": {key: order[key] for key in ("approved_at", "carrier_handoff", "dispatch_deadline",
                        "dispatch_on_time", "approval_days", "seller_preparation_days", "carrier_transit_days")},
        "experience": {key: order[key] for key in ("review_score_mean", "delivery_outcome", "delay_days", "comment")},
        "risk": risk,
        "explanation": inspection_explanation(connection, prediction_metadata, order_id, risk),
    }
