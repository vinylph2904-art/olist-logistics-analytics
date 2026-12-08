"""Read the Gold marts and assemble dashboard response data."""

from __future__ import annotations

import calendar
import json
from pathlib import Path

import duckdb

from src.utils.paths import DEMO_PREDICTION_METADATA


BREAKDOWN_DIMENSIONS = {
    "customer_state": "customer_state",
    "order_status": "order_status",
    "order_size_band": "order_size_band",
    "promise_window_band": "promise_window_band",
    "purchase_weekday": "purchase_weekday",
}
MATRIX_DIMENSIONS = ("customer_state", "order_size_band", "purchase_weekday")
EXPERIENCE_DIMENSIONS = ("customer_state", "order_size_band", "promise_window_band", "purchase_weekday")


# The Olist promise timestamps are midnight. Negative delay is an earlier
# calendar date, and the existing Gold label defines late deliveries.
DELIVERY_OUTCOME = """
    case when is_delayed_calendar_day then 'late'
         when delivery_delay_days < 0 then 'early'
         else 'on_date' end
"""
DELAY_BANDS = (
    ("delay_1_2", "1–2 days", 1, 2),
    ("delay_3_6", "3–6 days", 3, 6),
    ("delay_7_13", "7–13 days", 7, 13),
    ("delay_14_plus", "14+ days", 14, None),
)
SEVERE_DELAY_DAYS = 7
COMPLETE_CYCLE = """is_delivery_label_eligible and approval_days >= 0 and seller_preparation_days >= 0
    and carrier_transit_days >= 0
    and abs(approval_days + seller_preparation_days + carrier_transit_days - actual_delivery_days) < 0.00001"""
CALENDAR_DELAY = "floor(delivery_delay_days)"
DELAY_BAND_CASE = "case " + " ".join(
    f"when {CALENDAR_DELAY} >= {lower}"
    + (f" and {CALENDAR_DELAY} <= {upper}" if upper is not None else "")
    + f" then '{key}'"
    for key, _, lower, upper in DELAY_BANDS
) + " end"


def rows(connection: duckdb.DuckDBPyConnection, query: str, parameters: list | None = None) -> list[dict]:
    result = connection.execute(query, parameters or [])
    names = [column[0] for column in result.description]
    return [dict(zip(names, row)) for row in result.fetchall()]


def options(connection: duckdb.DuckDBPyConnection) -> dict:
    bounds = rows(connection, """
        select min(purchase_date_key) as first_date_key,
               max(purchase_date_key) as last_date_key
        from gold.dashboard_order_daily
    """)[0]
    last = str(bounds["last_date_key"])
    month_stats = rows(connection, """
        select floor(purchase_date_key / 100)::integer as month_key,
               min(purchase_date_key) as first_day,
               max(purchase_date_key) as last_day,
               sum(order_count) as orders
        from gold.dashboard_order_daily group by 1 order by 1
    """)
    months = [row["month_key"] for row in month_stats]
    complete_months = [row["month_key"] for row in month_stats
                       if (row["first_day"], row["last_day"]) == month_bounds(row["month_key"])]
    default_month = complete_months[-1] if complete_months else months[-1]
    return {
        "first_date": str(bounds["first_date_key"]),
        "last_date": last,
        "months": months,
        "complete_months": complete_months,
        "default_month": default_month,
        "states": [row["customer_state"] for row in rows(
            connection, "select distinct customer_state from gold.dashboard_order_daily order by 1"
        )],
        "statuses": [row["order_status"] for row in rows(
            connection, "select distinct order_status from gold.dashboard_order_daily order by 1"
        )],
    }


def shift_month(month_key: int, offset: int) -> int:
    year, month = divmod(month_key, 100)
    absolute = year * 12 + month - 1 + offset
    new_year, zero_month = divmod(absolute, 12)
    return new_year * 100 + zero_month + 1


def month_bounds(month_key: int) -> tuple[int, int]:
    year, month = divmod(month_key, 100)
    last_day = calendar.monthrange(year, month)[1]
    return year * 10000 + month * 100 + 1, year * 10000 + month * 100 + last_day


def parse_filters(raw: dict[str, list[str]], valid: dict) -> tuple[int, str, str]:
    try:
        month = int(raw.get("month", [str(valid["default_month"])])[0].replace("-", ""))
    except (ValueError, TypeError) as error:
        raise ValueError("Invalid comparison month") from error
    if month not in valid["months"]:
        raise ValueError("Comparison month has no Olist orders")
    state = raw.get("state", ["all"])[0]
    status = raw.get("status", ["all"])[0]
    if state != "all" and state not in valid["states"]:
        raise ValueError("Unknown customer state")
    if status != "all" and status not in valid["statuses"]:
        raise ValueError("Unknown order status")
    return month, state, status


def logistics_overview(connection, filters, trend, states, valid):
    month, state, status = filters
    previous_month = shift_month(month, -1)
    kpi_months = [shift_month(month, offset) for offset in range(-5, 1)]
    band_counts = ", ".join(
        f"count(*) filter (where is_delayed_calendar_day and delay_band = '{key}') as {key}"
        for key, _, _, _ in DELAY_BANDS
    )
    cohorts = rows(connection, f"""
        select floor(purchase_date_key / 100)::integer as month_key,
               count(*) as orders,
               count(*) filter (where order_status = 'delivered') as delivered_orders,
               count(*) filter (where is_delivery_label_eligible) as eligible_orders,
               count(*) filter (where is_delivery_label_eligible and outcome = 'early') as early,
               count(*) filter (where is_delivery_label_eligible and outcome = 'on_date') as on_date,
               count(*) filter (where is_delivery_label_eligible and outcome = 'late') as late,
               avg({CALENDAR_DELAY}) filter (where is_delayed_calendar_day) as delay_days,
               count(*) filter (where is_delayed_calendar_day and {CALENDAR_DELAY} >= {SEVERE_DELAY_DAYS})
                   as severe_orders,
               {band_counts},
               avg(actual_delivery_days) filter (where is_delivery_label_eligible) as actual_days,
               avg(estimated_delivery_days) filter (where is_delivery_label_eligible) as promised_days,
               quantile_cont(actual_delivery_days, 0.95)
                   filter (where is_delivery_label_eligible) as p95_days
        from (select *, {DELIVERY_OUTCOME} as outcome, {DELAY_BAND_CASE} as delay_band
              from gold.dashboard_order_base)
        where purchase_date_key between ? and ?
          and (? = 'all' or customer_state = ?)
          and (? = 'all' or order_status = ?)
        group by 1
    """, [month_bounds(kpi_months[0])[0], month_bounds(month)[1], state, state, status, status])
    empty = dict(orders=0, eligible_orders=0, early=0, on_date=0, late=0,
                 delivered_orders=0, delay_days=None, severe_orders=0,
                 actual_days=None, promised_days=None, p95_days=None)
    by_month = {row["month_key"]: row for row in cohorts}

    def with_otd(period):
        count = period["eligible_orders"]
        severity = [{"key": key, "label": label, "orders": period.get(key, 0),
                     "severe": lower >= SEVERE_DELAY_DAYS}
                    for key, label, lower, _ in DELAY_BANDS]
        return {**period, "severity": severity,
                "otd": 100 * (period["early"] + period["on_date"]) / count if count else None}

    current = with_otd(by_month.get(month, empty))
    previous = with_otd(by_month.get(previous_month, empty))
    kpi_history = [
        {**with_otd(by_month.get(key, empty)), "month_key": key}
        for key in kpi_months if key in valid["months"]
    ]
    comparable = (month in valid["complete_months"] and previous_month in valid["complete_months"]
                  and previous["orders"] > 0)
    changes = {}
    for key in ("orders", "otd", "actual_days", "late", "p95_days"):
        now, before = current[key], previous[key]
        change = None
        if comparable and now is not None and before is not None:
            if key in ("orders", "late"):
                change = 100 * (now / before - 1) if before else None
            else:
                change = now - before
        changes[key] = change
    ranked = sorted((row for row in states if row["late_orders"] > 0),
                    key=lambda row: (-row["late_orders"], row["label"]))
    return {"month": month, "previous_month": previous_month, "current": current,
            "previous": previous, "mom": changes, "trend": trend, "states": ranked,
            "kpi_history": kpi_history, "severe_delay_days": SEVERE_DELAY_DAYS}


def logistics_orders(connection, filters, outcome):
    bands = {key for key, _, _, _ in DELAY_BANDS}
    if outcome not in {"all", "early", "on_date", "late"} | bands:
        raise ValueError("Unknown delivery outcome")
    month, state, status = filters
    order_by = "delay_days desc" if outcome in bands else "actual_delivery_days desc"
    matches = rows(connection, f"""
        select order_id, customer_state, purchase_date_key, delivered_date_key,
               actual_delivery_days, estimated_delivery_days, outcome, delay_days, count(*) over () as total
        from (
            select *, {DELIVERY_OUTCOME} as outcome, {DELAY_BAND_CASE} as delay_band,
                   {CALENDAR_DELAY} as delay_days from gold.dashboard_order_base
            where purchase_date_key between ? and ? and is_delivery_label_eligible
              and (? = 'all' or customer_state = ?) and (? = 'all' or order_status = ?)
        )
        where (? = 'all' or outcome = ? or (outcome = 'late' and delay_band = ?))
        order by {order_by}, order_id
        limit 50
    """, [*month_bounds(month), state, state, status, status, outcome, outcome, outcome])
    total = matches[0]["total"] if matches else 0
    for row in matches:
        del row["total"]
    return {"orders": matches, "total": total}


def customer_experience_data(connection: duckdb.DuckDBPyConnection,
                             filters: tuple[int, str, str]) -> dict:
    month, state, status = filters
    start, end = month_bounds(month)
    previous_start, previous_end = month_bounds(shift_month(month, -1))
    first_trend_month = shift_month(month, -11)
    where = "purchase_date_key between ? and ? and (? = 'all' or customer_state = ?) and (? = 'all' or order_status = ?)"
    def parameters(first: int, last: int) -> list:
        return [first, last, state, state, status, status]
    def totals(first: int, last: int) -> dict:
        return rows(connection, f"""
            select count(*) as orders,
                   count(distinct customer_key) as buyers,
                   count(distinct customer_key) filter (
                       where first_observed_purchase_date_key < ?
                   ) as previously_observed_buyers,
                   count(*) filter (where observed_order_number > 1) as subsequent_orders,
                   count(*) filter (where order_status = 'delivered') as delivered_orders,
                   count(*) filter (
                       where order_status = 'delivered' and review_score_mean is not null
                   ) as delivered_reviewed_orders,
                   count(review_score_mean) as reviewed_orders,
                   coalesce(sum(review_score_mean), 0) as review_score_sum,
                   count(*) filter (where review_score_mean <= 2) as low_review_orders
            from gold.dashboard_customer_order_base where {where}
        """, [first, *parameters(first, last)])[0]
    current, previous = totals(start, end), totals(previous_start, previous_end)
    def ratio(total: dict, numerator: str, denominator: str) -> float | None:
        return total[numerator] / total[denominator] if total[denominator] else None
    def mean(total: dict) -> float | None:
        return float(total["review_score_sum"]) / total["reviewed_orders"] if total["reviewed_orders"] else None
    def percent_change(numerator: str) -> float | None:
        return (current[numerator] / previous[numerator] - 1) * 100 if previous[numerator] else None
    current_rates = {
        "returning_buyer_share": ratio(current, "previously_observed_buyers", "buyers"),
        "review_coverage": ratio(current, "delivered_reviewed_orders", "delivered_orders"),
        "low_review_share": ratio(current, "low_review_orders", "reviewed_orders"),
        "review_score": mean(current),
    }
    previous_rates = {
        "returning_buyer_share": ratio(previous, "previously_observed_buyers", "buyers"),
        "review_coverage": ratio(previous, "delivered_reviewed_orders", "delivered_orders"),
        "low_review_share": ratio(previous, "low_review_orders", "reviewed_orders"),
        "review_score": mean(previous),
    }
    changes = {
        "buyers_percent": percent_change("buyers"),
        "previously_observed_buyers_percent": percent_change("previously_observed_buyers"),
    }
    for name in current_rates:
        now, before = current_rates[name], previous_rates[name]
        changes[name + "_difference"] = (now - before) * (1 if name == "review_score" else 100) if now is not None and before is not None else None
    trend = rows(connection, """
        select floor(purchase_date_key / 100)::integer as month_key,
               count(distinct customer_key) as buyers,
               count(distinct customer_key) filter (
                   where first_observed_purchase_date_key < floor(purchase_date_key / 100)::integer * 100 + 1
               ) as previously_observed_buyers,
               count(review_score_mean) as reviewed_orders,
               coalesce(sum(review_score_mean), 0) as review_score_sum,
               count(*) filter (where review_score_mean <= 2) as low_review_orders
        from gold.dashboard_customer_order_base
        where floor(purchase_date_key / 100)::integer between ? and ?
          and (? = 'all' or customer_state = ?)
          and (? = 'all' or order_status = ?)
        group by 1 order by 1
    """, [first_trend_month, month, state, state, status, status])
    segments = rows(connection, f"""
        select case when observed_order_number = 1 then 'first' else 'subsequent' end as segment,
               count(*) as orders, count(distinct customer_key) as buyers,
               sum(item_price_total) as ordered_item_value,
               count(*) filter (where is_delivery_label_eligible) as eligible_orders,
               count(*) filter (where is_delayed_calendar_day) as late_orders,
               count(review_score_mean) as reviewed_orders,
               coalesce(sum(review_score_mean), 0) as review_score_sum,
               count(*) filter (where review_score_mean <= 2) as low_review_orders
        from gold.dashboard_customer_order_base where {where}
        group by 1 order by 1
    """, parameters(start, end))
    delivery_reviews = rows(connection, f"""
        select case when is_delayed_calendar_day then 'late' else 'on_time' end as delivery_group,
               count(*) as eligible_orders,
               count(review_score_mean) as reviewed_orders,
               coalesce(sum(review_score_mean), 0) as review_score_sum,
               count(*) filter (where review_score_mean <= 2) as low_review_orders
        from gold.dashboard_customer_order_base
        where {where} and is_delivery_label_eligible
        group by 1 order by 1
    """, parameters(start, end))
    breakdowns = {}
    for dimension in EXPERIENCE_DIMENSIONS:
        breakdowns[dimension] = rows(connection, f"""
            select {dimension} as label, count(*) as orders,
                   count(review_score_mean) as reviewed_orders,
                   coalesce(sum(review_score_mean), 0) as review_score_sum,
                   count(*) filter (where review_score_mean <= 2) as low_review_orders,
                   count(*) filter (where order_status = 'delivered') as delivered_orders,
                   count(*) filter (where order_status = 'delivered' and review_score_mean is not null) as delivered_reviewed_orders,
                   count(*) filter (where is_delivery_label_eligible) as eligible_orders,
                   count(*) filter (where is_delayed_calendar_day) as late_orders
            from gold.dashboard_customer_order_base where {where}
            group by 1 order by orders desc, label
        """, parameters(start, end))
    return {"comparison": {"current": current, "previous": previous,
                            "current_rates": current_rates, "previous_rates": previous_rates,
                            "mom": changes},
            "trend": trend, "segments": segments,
            "delivery_reviews": delivery_reviews, "breakdowns": breakdowns}


def prediction_data(connection: duckdb.DuckDBPyConnection,
                    raw: dict[str, list[str]],
                    metadata_path: Path = DEMO_PREDICTION_METADATA) -> dict:
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    months = [row["month_key"] for row in rows(connection, """
        select distinct strftime(prediction_cutoff_ts, '%Y%m') as month_key
        from gold.fact_delivery_predictions order by 1
    """)]
    states = [row["customer_state"] for row in rows(connection, """
        select distinct customer_state from gold.fact_delivery_predictions order by 1
    """)]
    month = raw.get("month", ["all"])[0]
    state = raw.get("state", ["all"])[0]
    order_id = raw.get("order_id", [""])[0].strip().lower()
    action = raw.get("action", ["all"])[0]
    if month != "all" and month not in months:
        raise ValueError("Prediction month is outside the historical demo cohort")
    if state != "all" and state not in states:
        raise ValueError("Unknown prediction customer state")
    if order_id and (len(order_id) != 32 or any(char not in "0123456789abcdef" for char in order_id)):
        raise ValueError("Order ID must contain 32 hexadecimal characters")
    if action not in ("all", "manual_call", "automated_message", "none"):
        raise ValueError("Unknown operational action filter")
    where = "(? = 'all' or strftime(prediction_cutoff_ts, '%Y%m') = ?) and (? = 'all' or customer_state = ?) and (? = '' or order_id = ?)"
    parameters = [month, month, state, state, order_id, order_id]
    summary = rows(connection, f"""
        select count(*) as orders,
               count(*) filter (where alert_10pct_frozen_threshold) as frozen_alerts,
               count(*) filter (where predicted_delivery_days < 0) as invalid_regression_outputs,
               count(*) filter (where recommended_action = 'manual_call') as manual_calls,
               count(*) filter (where recommended_action = 'automated_message') as automated_messages,
               count(*) filter (where recommended_action = 'none') as monitor_only,
               avg(predicted_delivery_days) filter (where predicted_delivery_days >= 0) as mean_predicted_days,
               avg(delay_risk_score) as mean_risk_score
        from gold.fact_delivery_predictions where {where}
    """, parameters)[0]
    distribution = rows(connection, f"""
        select least(floor(delay_risk_score * 10)::integer, 9) as score_bin,
               count(*) as orders
        from gold.fact_delivery_predictions where {where}
        group by 1 order by 1
    """, parameters)
    weekly = rows(connection, f"""
        select strftime(date_trunc('week', prediction_cutoff_ts), '%d/%m') as week_start,
               count(*) as orders,
               count(*) filter (where recommended_action = 'manual_call') as manual_calls,
               count(*) filter (where recommended_action = 'automated_message') as automated_messages
        from gold.fact_delivery_predictions where {where}
        group by 1, date_trunc('week', prediction_cutoff_ts)
        order by date_trunc('week', prediction_cutoff_ts)
    """, parameters)
    hotspots = rows(connection, f"""
        select customer_state, count(*) as orders,
               count(*) filter (where recommended_action = 'manual_call') as manual_calls,
               count(*) filter (where recommended_action = 'automated_message') as automated_messages,
               avg(predicted_delivery_days) filter (where predicted_delivery_days >= 0) as mean_predicted_days
        from gold.fact_delivery_predictions where {where}
        group by customer_state
        order by manual_calls desc, automated_messages desc, orders desc limit 8
    """, parameters)
    examples = rows(connection, f"""
        select order_id, strftime(prediction_cutoff_ts, '%Y-%m-%d %H:%M') as purchase_timestamp, customer_state,
               promised_delivery_days, predicted_delivery_days, delay_risk_score as delay_score,
               alert_10pct_frozen_threshold as frozen_alert,
               risk_zone, recommended_action as action,
               strftime(decision_available_at, '%Y-%m-%d %H:%M') as decision_available_at
        from gold.fact_delivery_predictions where {where} and (? = 'all' or recommended_action = ?)
        order by case recommended_action when 'manual_call' then 0 when 'automated_message' then 1 else 2 end,
                 delay_risk_score desc, order_id limit 30
    """, [*parameters, action, action])
    return {
        "filters": {"month": month, "state": state, "order_id": order_id, "action": action},
        "options": {"months": months, "states": states},
        "metadata": metadata,
        "summary": summary,
        "distribution": distribution,
        "weekly": weekly,
        "hotspots": hotspots,
        "orders": examples,
    }


def dashboard_data(connection: duckdb.DuckDBPyConnection, filters: tuple[int, str, str],
                   valid: dict) -> dict:
    month, state, status = filters
    previous_month = shift_month(month, -1)
    start, end = month_bounds(month)
    previous_start, previous_end = month_bounds(previous_month)
    where = "purchase_date_key between ? and ? and (? = 'all' or customer_state = ?) and (? = 'all' or order_status = ?)"
    def parameters(first: int, last: int) -> list:
        return [first, last, state, state, status, status]

    def totals_for(first: int, last: int) -> dict:
        return rows(connection, f"""
        select coalesce(sum(order_count), 0) as orders,
               coalesce(sum(delivered_status_order_count), 0) as delivered_orders,
               coalesce(sum(eligible_delivery_order_count), 0) as eligible_orders,
               coalesce(sum(delayed_calendar_day_order_count), 0) as late_orders,
               coalesce(sum(actual_delivery_days_sum), 0) as delivery_days_sum,
               coalesce(sum(reviewed_order_count), 0) as reviewed_orders,
               coalesce(sum(review_score_sum), 0) as review_score_sum,
               coalesce(sum(ordered_item_value), 0) as ordered_item_value,
               coalesce(sum(ordered_freight_value), 0) as ordered_freight_value
        from gold.dashboard_order_daily where {where}
    """, parameters(first, last))[0]

    current = totals_for(start, end)
    previous = totals_for(previous_start, previous_end)
    def rate(total: dict) -> float | None:
        return float(total["late_orders"]) / total["eligible_orders"] if total["eligible_orders"] else None
    def days(total: dict) -> float | None:
        return float(total["delivery_days_sum"]) / total["eligible_orders"] if total["eligible_orders"] else None
    def relative(name: str) -> float | None:
        old = float(previous[name])
        return (float(current[name]) / old - 1) * 100 if old else None
    def aov(total: dict) -> float | None:
        return float(total["ordered_item_value"]) / total["orders"] if total["orders"] else None
    def review_score(total: dict) -> float | None:
        return float(total["review_score_sum"]) / total["reviewed_orders"] if total["reviewed_orders"] else None
    current_rate, previous_rate = rate(current), rate(previous)
    current_days, previous_days = days(current), days(previous)
    current_aov, previous_aov = aov(current), aov(previous)
    current_review_score, previous_review_score = review_score(current), review_score(previous)
    mom = {
        "orders_percent": relative("orders"),
        "late_orders_percent": relative("late_orders"),
        "late_rate_percentage_points": (current_rate - previous_rate) * 100 if current_rate is not None and previous_rate is not None else None,
        "delivery_days_difference": current_days - previous_days if current_days is not None and previous_days is not None else None,
        "ordered_item_value_percent": relative("ordered_item_value"),
        "aov_percent": (current_aov / previous_aov - 1) * 100 if current_aov is not None and previous_aov else None,
        "review_score_difference": current_review_score - previous_review_score if current_review_score is not None and previous_review_score is not None else None,
    }
    first_trend_month = shift_month(month, -11)
    trend = rows(connection, f"""
        select floor(purchase_date_key / 100)::integer as month_key,
               sum(order_count) as orders,
               sum(eligible_delivery_order_count) as eligible_orders,
               sum(delayed_calendar_day_order_count) as late_orders,
               sum(ordered_item_value) as ordered_item_value,
               sum(reviewed_order_count) as reviewed_orders,
               sum(review_score_sum) as review_score_sum
        from gold.dashboard_order_daily
        where floor(purchase_date_key / 100)::integer between ? and ?
          and (? = 'all' or customer_state = ?)
          and (? = 'all' or order_status = ?)
        group by 1 order by 1
    """, [first_trend_month, month, state, state, status, status])
    overview_states = rows(connection, """
        select customer_state as label,
               coalesce(sum(order_count) filter (where purchase_date_key between ? and ?), 0) as orders,
               coalesce(sum(eligible_delivery_order_count) filter (where purchase_date_key between ? and ?), 0) as eligible_orders,
               coalesce(sum(delayed_calendar_day_order_count) filter (where purchase_date_key between ? and ?), 0) as late_orders,
               coalesce(sum(order_count) filter (where purchase_date_key between ? and ?), 0) as previous_orders,
               coalesce(sum(eligible_delivery_order_count) filter (where purchase_date_key between ? and ?), 0) as previous_eligible_orders,
               coalesce(sum(delayed_calendar_day_order_count) filter (where purchase_date_key between ? and ?), 0) as previous_late_orders
        from gold.dashboard_order_daily
        where purchase_date_key between ? and ?
          and (? = 'all' or customer_state = ?)
          and (? = 'all' or order_status = ?)
        group by 1 order by eligible_orders desc, orders desc, label
    """, [start, end, start, end, start, end,
          previous_start, previous_end, previous_start, previous_end,
          previous_start, previous_end, previous_start, end,
          state, state, status, status])
    dimension_where = "purchase_date_key between ? and ? and (? = 'all' or customer_state = ?) and (? = 'all' or order_status = ?)"
    breakdowns = {}
    for name, column in BREAKDOWN_DIMENSIONS.items():
        breakdowns[name] = rows(connection, f"""
            select {column} as label, count(*) as orders,
                   count(*) filter (where is_delivery_label_eligible) as eligible_orders,
                   count(*) filter (where is_delayed_calendar_day) as late_orders,
                   coalesce(sum(actual_delivery_days) filter (where is_delivery_label_eligible), 0) as delivery_days_sum,
                   sum(item_price_total) as ordered_item_value
            from gold.dashboard_order_base where {dimension_where}
            group by 1 order by orders desc, label
        """, parameters(start, end))
    delivery_stages = rows(connection, f"""
        select case
                   when grouping(is_delayed_calendar_day) = 1 then 'all'
                   when is_delayed_calendar_day then 'late'
                   else 'on_time'
               end as delivery_group,
               count(*) as eligible_orders,
               count(approval_days) as approval_count,
               avg(approval_days) as approval_days,
               count(seller_preparation_days) as preparation_count,
               avg(seller_preparation_days) as preparation_days,
               count(carrier_transit_days) as transit_count,
               avg(carrier_transit_days) as transit_days,
               avg(actual_delivery_days) as actual_days,
               avg(estimated_delivery_days) as promised_days,
               avg(delivery_delay_days) filter (where is_delayed_calendar_day) as late_delay_days
        from gold.dashboard_order_base
        where {dimension_where} and is_delivery_label_eligible
        group by rollup(is_delayed_calendar_day)
    """, parameters(start, end))
    delivery_matrix = {}
    for column in MATRIX_DIMENSIONS:
        delivery_matrix[column] = rows(connection, f"""
            select {column} as label, promise_window_band,
                   count(*) filter (where is_delivery_label_eligible) as eligible_orders,
                   count(*) filter (where is_delayed_calendar_day) as late_orders
            from gold.dashboard_order_base where {dimension_where}
            group by 1, 2 order by 1, 2
        """, parameters(start, end))
    category_where = "(? = 'all' or customer_state = ?) and (? = 'all' or order_status = ?)"
    categories = rows(connection, f"""
        select category_name,
               coalesce(sum(order_item_count) filter (where purchase_date_key between ? and ?), 0) as item_lines,
               coalesce(sum(orders_with_category) filter (where purchase_date_key between ? and ?), 0) as orders_with_category,
               coalesce(sum(ordered_item_value) filter (where purchase_date_key between ? and ?), 0) as ordered_item_value,
               coalesce(sum(ordered_item_value) filter (where purchase_date_key between ? and ?), 0) as previous_item_value
        from gold.dashboard_category_daily
        where purchase_date_key between ? and ? and {category_where}
        group by 1 having item_lines > 0
        order by ordered_item_value desc, category_name
    """, [start, end, start, end, start, end, previous_start, previous_end,
          previous_start, end, state, state, status, status])
    category_trend = rows(connection, f"""
        select floor(purchase_date_key / 100)::integer as month_key, category_name,
               sum(order_item_count) as item_lines,
               sum(ordered_item_value) as ordered_item_value
        from gold.dashboard_category_daily
        where floor(purchase_date_key / 100)::integer between ? and ?
          and {category_where}
        group by 1, 2 order by 1, 2
    """, [first_trend_month, month, state, state, status, status])
    seller_states = rows(connection, f"""
        select seller_state, count(distinct seller_key) as active_sellers,
               sum(order_item_count) as item_lines,
               sum(ordered_item_value) as ordered_item_value
        from gold.dashboard_seller_daily where {where}
        group by 1 order by ordered_item_value desc, seller_state
    """, parameters(start, end))
    sellers = rows(connection, f"""
        select seller_id, seller_city, seller_state,
               coalesce(sum(order_item_count) filter (where purchase_date_key between ? and ?), 0) as item_lines,
               coalesce(sum(orders_with_seller) filter (where purchase_date_key between ? and ?), 0) as orders_with_seller,
               coalesce(sum(ordered_item_value) filter (where purchase_date_key between ? and ?), 0) as ordered_item_value,
               coalesce(sum(ordered_item_value) filter (where purchase_date_key between ? and ?), 0) as previous_item_value
        from gold.dashboard_seller_daily
        where purchase_date_key between ? and ? and {category_where}
        group by 1, 2, 3 having item_lines > 0
        order by ordered_item_value desc, seller_id limit 20
    """, [start, end, start, end, start, end, previous_start, previous_end,
          previous_start, end, state, state, status, status])
    previous_category_summary = rows(connection, f"""
        select coalesce(sum(order_item_count), 0) as item_lines,
               count(distinct category_name) as active_categories
        from gold.dashboard_category_daily where {where}
    """, parameters(previous_start, previous_end))[0]
    previous_seller_summary = rows(connection, f"""
        select count(distinct seller_key) as active_sellers
        from gold.dashboard_seller_daily where {where}
    """, parameters(previous_start, previous_end))[0]
    product_summary = {
        "item_lines": sum(row["item_lines"] for row in categories),
        "previous_item_lines": previous_category_summary["item_lines"],
        "active_categories": len(categories),
        "previous_active_categories": previous_category_summary["active_categories"],
        "active_sellers": sum(row["active_sellers"] for row in seller_states),
        "previous_active_sellers": previous_seller_summary["active_sellers"],
        "top_five_category_share": (
            sum(float(row["ordered_item_value"]) for row in categories[:5])
            / float(current["ordered_item_value"])
            if current["ordered_item_value"] else None
        ),
        "top_ten_seller_share": (
            sum(float(row["ordered_item_value"]) for row in sellers[:10])
            / float(current["ordered_item_value"])
            if current["ordered_item_value"] else None
        ),
    }
    month_is_partial = month not in valid["complete_months"]
    return {
        "filters": {"month": month, "state": state, "status": status},
        "comparison": {
            "month": month, "previous_month": previous_month,
            "current": current, "previous": previous, "mom": mom,
            "current_late_rate": current_rate, "previous_late_rate": previous_rate,
            "current_delivery_days": current_days, "previous_delivery_days": previous_days,
            "current_aov": current_aov, "previous_aov": previous_aov,
            "current_review_score": current_review_score,
            "previous_review_score": previous_review_score,
            "month_is_partial": month_is_partial,
        },
        "trend": trend,
        "overview_states": overview_states,
        "logistics_overview": logistics_overview(connection, filters, trend, overview_states, valid),
        "breakdowns": breakdowns,
        "delivery_stages": delivery_stages,
        "delivery_matrix": delivery_matrix,
        "categories": categories,
        "category_trend": category_trend,
        "seller_states": seller_states,
        "sellers": sellers,
        "product_summary": product_summary,
        "customer": customer_experience_data(connection, filters),
        "definition": "Purchase-date cohort; late = actual delivery calendar date after estimated date; late-rate denominator = eligible delivered orders.",
    }
