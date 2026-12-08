
"""Order-grain tactical analytics and a shared details grid."""

from calendar import monthrange
from datetime import date, timedelta
from functools import lru_cache
from hashlib import file_digest
import json

from src.api.db_queries import (CALENDAR_DELAY, COMPLETE_CYCLE, DELAY_BANDS, DELAY_BAND_CASE, SEVERE_DELAY_DAYS,
                                month_bounds, rows, shift_month)
from src.api.logistics_slicers import TREND_GRAINS, iso_key, order_context
from src.api.time_intelligence import kpi_comparison_rows, reference_month_period
from src.utils.paths import PROJECT_ROOT


RAW = PROJECT_ROOT / "data/raw"
DIMENSIONS = {"customer_state": "customer_state", "seller_state": "seller_state",
              "seller": "seller_id", "category": "category"}
STAGES = {"approval": "approval_days", "processing": "seller_preparation_days", "transit": "carrier_transit_days"}
LATE_STATS = f"""
    count(*) as orders,
    count(*) filter (where is_delivery_label_eligible) as delivered,
    count(*) filter (where is_delayed_calendar_day) as late,
    avg(delay_days) filter (where is_delayed_calendar_day) as delay,
    count(*) filter (where delay_days >= {SEVERE_DELAY_DAYS} and is_delayed_calendar_day) as severe,
    100.0 * count(*) filter (where is_delayed_calendar_day)
        / nullif(count(*) filter (where is_delivery_label_eligible), 0) as late_rate
"""
REVIEW_STATS = """
    avg(review_score_mean) as score, count(review_score_mean) as reviewed,
    count(*) filter (where review_score_mean <= 2) as low,
    100.0 * count(*) filter (where review_score_mean <= 2) / nullif(count(review_score_mean), 0) as low_rate
"""
FULFILLMENT_STATS = """
    avg(actual_delivery_days) filter (where complete_cycle) as cycle,
    avg(approval_days) filter (where complete_cycle) as approval,
    avg(seller_preparation_days) filter (where complete_cycle) as processing,
    avg(carrier_transit_days) filter (where complete_cycle) as transit,
    avg(dispatch_on_time::int) * 100 as dispatch_rate
"""
CUSTOMER_STATS = f"""{REVIEW_STATS},
    avg(review_score_mean) filter (where delivery_outcome = 'on_time') as on_time,
    avg(review_score_mean) filter (where delivery_outcome = 'late') as late
"""
RISK_STATS = """
    count(*) as scored,
    count(*) filter (where risk_zone = 'red') as high,
    count(*) filter (where risk_zone = 'yellow') as yellow,
    count(*) filter (where recommended_action = 'manual_call') as manual,
    count(*) filter (where recommended_action = 'automated_message') as automated
"""
WORKLOAD_GRAINS = (*TREND_GRAINS, "week")
DELAY_KEYS = {key for key, _, _, _ in DELAY_BANDS}
DISPATCH_ON_TIME = """
    case when o.order_delivered_carrier_date >= o.order_purchase_timestamp
              and dispatch.deadline >= o.order_purchase_timestamp
              and (o.order_approved_at is null or o.order_delivered_carrier_date >= o.order_approved_at)
              and (o.order_delivered_customer_date is null
                   or o.order_delivered_carrier_date <= o.order_delivered_customer_date)
         then o.order_delivered_carrier_date <= dispatch.deadline end
"""


def choice(query, name, choices, default):
    value = query.get(name, [default])[0]
    if value not in choices:
        raise ValueError(f"Unknown {name}")
    return value


def prepare_orders(connection, filters, query, distance=False, comments=False):
    start, end = (date.fromisoformat(filters[key]) for key in ("start", "end"))
    cohort, params = order_context(connection, filters, start, end)
    seller_search = query.get("seller_search", [""])[0].strip()
    review_join = """left join (
            select order_id, review_comment_message as comment from read_csv_auto(?)
            where nullif(trim(review_comment_message), '') is not null
            qualify row_number() over (partition by order_id order by review_answer_timestamp desc nulls last, review_id, review_comment_message)=1
        ) reviews using (order_id)""" if comments else ""
    source = f"""
        with cohort as ({cohort}),
        items as (
            select i.order_id, i.order_item_id, i.seller_id, s.seller_state,
                   coalesce(t.product_category_name_english, p.product_category_name, '<missing>') as category,
                   try_cast(i.shipping_limit_date as timestamp) as shipping_limit
            from cohort c join read_csv_auto(?) i using (order_id)
            left join read_csv_auto(?) s using (seller_id)
            left join read_csv_auto(?) p using (product_id)
            left join read_csv_auto(?) t using (product_category_name)
        ), dispatch as (
            select order_id, min(shipping_limit) as deadline
            from items group by 1 having count(shipping_limit) = count(*)
        ), attribution as (
            select order_id, seller_id, seller_state, category from items
            where (? = '' or contains(lower(seller_id), lower(?)))
            and (not ? or seller_state in (select unnest(?::varchar[])))
            and (not ? or category in (select unnest(?::varchar[])))
            qualify row_number() over (partition by order_id order by order_item_id, seller_id, category)=1
        )
        select c.*, a.seller_id, a.seller_state, a.category,
            cast(o.order_purchase_timestamp as date) as purchase_date,
            cast(o.order_estimated_delivery_date as date) as promised_date,
            cast(o.order_delivered_customer_date as date) as delivered_date,
            {CALENDAR_DELAY} as delay_days, {DELAY_BAND_CASE} as delay_band,
            case when is_delivery_label_eligible and is_delayed_calendar_day then 'late'
                 when is_delivery_label_eligible then 'on_time' end as delivery_outcome,
            {DISPATCH_ON_TIME} as dispatch_on_time,
            {COMPLETE_CYCLE} as complete_cycle
            {", coalesce(geo.average_distance_km, null) as distance_km" if distance else ""}
            {", reviews.comment" if comments else ""}
        from cohort c join read_csv_auto(?) o using (order_id)
        left join dispatch using (order_id)
        left join attribution a using (order_id)
        {"left join (select order_id, average_distance_km from read_csv_auto(?)) geo using (order_id)" if distance else ""}
        {review_join}
        where (? = '' or a.seller_id is not null)
    """
    params += [str(RAW / name) for name in ("olist_order_items_dataset.csv", "olist_sellers_dataset.csv",
                "olist_products_dataset.csv", "product_category_name_translation.csv")]
    params += [seller_search, seller_search, bool(filters["seller_states"]), filters["seller_states"],
               bool(filters["categories"]), filters["categories"], str(RAW / "olist_orders_dataset.csv")]
    if distance:
        params.append(str(PROJECT_ROOT / "reports/tables/chapter2/du_lieu_do_tre_va_khoang_cach_dia_ly.csv"))
    if comments:
        params.append(str(RAW / "olist_order_reviews_dataset.csv"))
    params.append(seller_search)
    connection.execute("create temp table tactical_orders as " + source, params)


def fulfillment(connection, query, scope="page"):
    stage = choice(query, "stage", STAGES, "processing")
    column = STAGES[stage]
    agg = choice(query, "aggregation", ("avg", "median"), "avg")
    segment = choice(query, "dimension", ("seller_state", "seller", "category"), "seller_state")
    dimension = DIMENSIONS[segment]
    grain = choice(query, "grain", TREND_GRAINS, "month")
    data = {}
    if scope in ("page", "stage-trend"):
        month_key = ", month_key" if grain == "month" else ""
        data["trend"] = rows(connection, f"""
            select date_trunc('{grain}', purchase_date)::date::varchar as period {month_key},
                   {agg}(approval_days) as approval, {agg}(seller_preparation_days) as processing,
                   {agg}(carrier_transit_days) as transit
            from tactical_orders where complete_cycle group by all order by 1
        """)
    if scope in ("page", "stage"):
        data["distribution"] = rows(connection, f"""
            select case when {column} < 1 then 0 when {column} < 3 then 1
                        when {column} < 7 then 2 when {column} < 14 then 3 else 4 end as bin,
                   count(*) as orders from tactical_orders where complete_cycle group by 1 order by 1
        """)
    if scope in ("page", "stage", "stage-ranking"):
        data["segments"] = rows(connection, f"""
            select coalesce({dimension}, '<missing>') as label, {agg}({column}) as value,
                   count(*) as orders from tactical_orders where complete_cycle
            group by 1 order by value desc, orders desc, label limit 10
        """)
    if scope == "page":
        data["kpis"] = rows(connection, f"select {FULFILLMENT_STATS} from tactical_orders")[0]
        data["matrix"] = rows(connection, """
            select dispatch_on_time, delivery_outcome, count(*) as orders from tactical_orders
            where dispatch_on_time is not null and delivery_outcome is not null group by 1, 2
        """)
    return data


def delivery(connection, query, scope="page"):
    segment = choice(query, "dimension", DIMENSIONS, "customer_state")
    dimension = DIMENSIONS[segment]
    segments = rows(connection, f"""
        select coalesce({dimension}, '<missing>') as label, {LATE_STATS},
               {', '.join(f"count(*) filter (where delay_band = '{key}' and is_delayed_calendar_day) as {key}" for key, _, _, _ in DELAY_BANDS)}
        from tactical_orders group by 1 having delivered > 0 order by late desc, label
    """)
    if scope == "analysis":
        return {"segments": segments}
    origins = rows(connection, f"""
        select seller_state as origin, customer_state as destination, {LATE_STATS}
        from tactical_orders where seller_state is not null group by 1, 2
        having delivered > 0 order by late desc, origin, destination
    """)
    distances = rows(connection, f"""
        select case when distance_km < 100 then 0 when distance_km < 300 then 1
                    when distance_km < 600 then 2 when distance_km < 1000 then 3 else 4 end as bin,
               {LATE_STATS}, avg(actual_delivery_days) filter (where is_delivery_label_eligible) as lead
        from tactical_orders where distance_km is not null group by 1 order by 1
    """)
    return {"kpis": rows(connection, f"select {LATE_STATS} from tactical_orders")[0],
            "segments": segments, "origins": origins, "distances": distances}


def customers(connection, query, scope="page"):
    segment = choice(query, "dimension", ("customer_state", "category"), "customer_state")
    dimension = DIMENSIONS[segment]
    grain = choice(query, "grain", TREND_GRAINS, "month")
    data = {}
    if scope in ("page", "review-trend"):
        month_key = ", month_key" if grain == "month" else ""
        data["trend"] = rows(connection, f"""
            select date_trunc('{grain}', purchase_date)::date::varchar as period {month_key}, delivery_outcome, {REVIEW_STATS}
            from tactical_orders where delivery_outcome is not null and review_score_mean is not null
            group by all order by period,delivery_outcome
        """)
    if scope in ("page", "review-ranking"):
        data["segments"] = rows(connection, f"""
            select coalesce({dimension}, '<missing>') as label, {REVIEW_STATS}
            from tactical_orders where delivery_outcome = 'late'
            group by 1 having low > 0 order by low desc, label
        """)
    if scope != "page":
        return data
    kpis = rows(connection, f"""
        select {CUSTOMER_STATS},
               count(review_score_mean) filter (where delivery_outcome = 'on_time') as reviewed_on_time,
               count(review_score_mean) filter (where delivery_outcome = 'late') as reviewed_late
        from tactical_orders
    """)[0]
    distribution = rows(connection, """
        select delivery_outcome, ceil(review_score_mean)::integer as rating, count(*) as orders
        from tactical_orders where delivery_outcome is not null and review_score_mean is not null group by 1,2
    """)
    severity = rows(connection, f"""
        select case when delivery_outcome = 'on_time' then 'on_time' else delay_band end as label,
               {REVIEW_STATS} from tactical_orders where delivery_outcome is not null group by 1
    """)
    return {**data, "kpis": kpis, "distribution": distribution, "severity": severity}



def prepare_risk(connection, filters):
    start, end = filters["start"], filters["end"]
    connection.execute("""
        create temp table tactical_risk as
        select r.*, item.category, delay_risk_score as delay_score,
               cast(prediction_cutoff_ts as date) as purchase_date,
               promised_delivery_days - predicted_delivery_days as predicted_buffer
        from gold.fact_delivery_predictions r
        left join (
            select i.order_id, coalesce(t.product_category_name_english, p.product_category_name, '<missing>') as category
            from read_csv_auto(?) i
            left join read_csv_auto(?) p using (product_id)
            left join read_csv_auto(?) t using (product_category_name)
            qualify row_number() over (partition by i.order_id order by i.order_item_id, i.product_id) = 1
        ) item using (order_id)
        where cast(prediction_cutoff_ts as date) between ?::date and ?::date
        and (not ? or customer_state in (select unnest(?::varchar[])))
    """, [*[str(RAW / name) for name in ("olist_order_items_dataset.csv", "olist_products_dataset.csv",
            "product_category_name_translation.csv")],
          start, end, bool(filters["customer_states"]), filters["customer_states"]])


def risk_period(connection):
    present = connection.execute("""
        select count(*) from information_schema.tables
        where table_schema = 'gold' and table_name = 'fact_delivery_predictions'
    """).fetchone()[0]
    if not present:
        return None
    return rows(connection, """
        select min(prediction_cutoff_ts::date)::varchar as start,
               max(prediction_cutoff_ts::date)::varchar as end from gold.fact_delivery_predictions
    """)[0]


@lru_cache(maxsize=4)
def verified_shap_artifact(summary, file_state, expected):
    with summary.open("rb") as handle:
        return file_digest(handle, "sha256").hexdigest() == expected


def risk_shap(connection, prediction_metadata):
    if not prediction_metadata or not prediction_metadata.is_file():
        return []
    summary = prediction_metadata.with_name("dashboard_shap_magnitudes.parquet")
    provenance = prediction_metadata.with_name("dashboard_shap_metadata.json")
    if not summary.is_file() or not provenance.is_file():
        return []
    active = json.loads(prediction_metadata.read_text(encoding="utf-8"))
    manifest = json.loads(provenance.read_text(encoding="utf-8"))
    file_state = summary.stat()
    if (manifest["prediction_sha256"] != active["output_sha256"]
            or not verified_shap_artifact(summary, (file_state.st_size, file_state.st_mtime_ns),
                                          manifest["artifact_sha256"])):
        return []
    return rows(connection, """
        select feature as label, avg(magnitude) as value
        from (
            unpivot (
                select a.* from read_parquet(?) a join tactical_risk using (order_id)
            ) on columns(* exclude (order_id)) into name feature value magnitude
        )
        group by 1 order by value desc, label limit 7
    """, [str(summary)])


def risk_workload(connection, grain):
    return rows(connection, f"""
        select date_trunc('{grain}', decision_available_at)::date::varchar as period,
               recommended_action as label, count(*) as orders
        from tactical_risk where decision_available_at is not null
        group by 1, 2 order by 1, 2
    """)


def risk(connection, prediction_metadata=None, zone="all", grain="week"):
    zones = rows(connection, """
        select risk_zone as label, count(*) as orders,
               list(distinct recommended_action order by recommended_action) as actions
        from tactical_risk group by 1
    """)
    observed = rows(connection, """
        select r.risk_zone as label, count(*) as scored,
               count(*) filter (where a.is_delivery_label_eligible and a.is_delayed_calendar_day is not null) as labeled,
               count(*) filter (where a.is_delivery_label_eligible and a.is_delayed_calendar_day) as late
        from tactical_risk r left join gold.dashboard_order_base a using (order_id)
        group by 1 order by 1
    """)
    if zone != "all":
        connection.execute("delete from tactical_risk where risk_zone <> ?", [zone])
    kpis = rows(connection, f"select {RISK_STATS} from tactical_risk")[0]
    weekly = rows(connection, """
        select strftime(date_trunc('week', decision_available_at), '%Y-%m-%d') as week,
               recommended_action as label, count(*) as orders
        from tactical_risk where decision_available_at is not null
        group by date_trunc('week', decision_available_at), 1,2 order by date_trunc('week', decision_available_at)
    """)
    buffer = rows(connection, """
        select case when predicted_buffer < -7 then 0 when predicted_buffer < 0 then 1
                    when predicted_buffer < 7 then 2 when predicted_buffer < 14 then 3 else 4 end as bin,
               count(*) as orders from tactical_risk where predicted_delivery_days >= 0 and predicted_buffer is not null
        group by 1 order by 1
    """)
    def priorities(column):
        return rows(connection, f"""
            select coalesce({column}, '<missing>') as label, count(*) as orders,
                   count(*) filter (where risk_zone = 'red') as high,
                   count(*) filter (where recommended_action = 'manual_call') as manual,
                   count(*) filter (where recommended_action <> 'none') as review
            from tactical_risk group by 1 order by high desc, label
        """)
    return {"kpis": kpis, "zones": zones, "weekly": weekly, "workload": risk_workload(connection, grain), "buffer": buffer, "observed": observed,
            "segments": priorities("customer_state"), "categories": priorities("category"),
            "shap": risk_shap(connection, prediction_metadata)}


DETAIL_FIELDS = {
    "delivery": ("order_id", "customer_state", "purchase_date", "promised_date", "delivered_date",
                 "actual_delivery_days", "delay_days", "delivery_outcome"),
    "fulfillment": ("order_id", "seller_id", "approval_days", "seller_preparation_days",
                    "carrier_transit_days", "dispatch_on_time"),
    "customers": ("order_id", "delivery_outcome", "delay_days", "review_score_mean", "comment"),
    "risk": ("order_id", "delay_score", "risk_zone", "predicted_delivery_days", "recommended_action"),
}


def order_details(connection, filters, query, view):
    fields = DETAIL_FIELDS[view]
    if view == "risk":
        prepare_risk(connection, filters)
    else:
        prepare_orders(connection, filters, query, comments=view == "customers")
    table = "tactical_risk" if view == "risk" else "tactical_orders"
    conditions = ["contains(lower(order_id), lower(?))"]
    params = [query.get("search", [""])[0].strip()]
    status_fields = {"risk": "risk_zone", "fulfillment": "cast(dispatch_on_time as varchar)",
                     "customers": "delivery_outcome", "delivery": "delivery_outcome"}
    for key in ("detail_status", "scope_status"):
        status = query.get(key, ["all"])[0]
        if status != "all":
            conditions.append(status_fields[view] + " = ?")
            params.append(status)
    if view != "risk":
        band = choice(query, "band", DELAY_KEYS | {"all", "on_time"}, "all")
        if band != "all":
            conditions.append("delivery_outcome = 'on_time'" if band == "on_time" else
                              "is_delayed_calendar_day and delay_band = ?")
            if band != "on_time":
                params.append(band)
    dimension = choice(query, "dimension", DIMENSIONS, "customer_state")
    segment = query.get("segment", [""])[0]
    if segment:
        factor = ("category" if dimension == "category" else "customer_state") if view == "risk" else DIMENSIONS[dimension]
        conditions.append(f"coalesce({factor}, '<missing>') = ?")
        params.append(segment)
    if view == "customers" and query.get("low", ["0"])[0] == "1":
        conditions.append("review_score_mean <= 2")
    if view == "customers":
        if "rating" in query:
            rating = int(query["rating"][0])
            if rating not in range(1, 6):
                raise ValueError("Unknown rating band")
            conditions.append("ceil(review_score_mean) = ?")
            params.append(rating)
        if "band" in query:
            conditions.append("review_score_mean is not null")
    if view == "delivery":
        for key, column in (("origin", "seller_state"), ("destination", "customer_state")):
            if key in query:
                conditions.append(f"{column} = ?")
                params.append(query[key][0])
        if query.get("observed", ["0"])[0] == "1":
            conditions.append("is_delivery_label_eligible")
    if view == "risk":
        if "action" in query:
            conditions.append("recommended_action = ?")
            params.append(choice(query, "action", ("none", "manual_call", "automated_message"), "none"))
        if query.get("review", ["0"])[0] == "1":
            conditions.append("recommended_action <> 'none'")
        if "workload_period" in query:
            grain = choice(query, "workload_grain", WORKLOAD_GRAINS, "month")
            conditions.append(f"date_trunc('{grain}', decision_available_at)::date = ?::date")
            params.append(date.fromisoformat(query["workload_period"][0]).isoformat())
        if "week" in query:
            conditions.append("date_trunc('week', decision_available_at)::date = ?::date")
            params.append(date.fromisoformat(query["week"][0]).isoformat())
    if view == "fulfillment" and "delivery_outcome" in query:
        outcome = choice(query, "delivery_outcome", ("on_time", "late"), "on_time")
        conditions.append("delivery_outcome = ?")
        params.append(outcome)
    if view == "fulfillment" and "complete_cycle" in query:
        conditions.append("complete_cycle")
    if view == "fulfillment" and "stage_bin" in query:
        stage = choice(query, "stage", STAGES, "processing")
        bin_index = int(query["stage_bin"][0])
        if bin_index not in range(5):
            raise ValueError("Unknown stage duration interval")
        column = STAGES[stage]
        limits = [0, 1, 3, 7, 14]
        conditions.append(f"complete_cycle and {column} >= ?")
        params.append(limits[bin_index])
        if bin_index < 4:
            conditions.append(f"{column} < ?")
            params.append(limits[bin_index + 1])
    sort = choice(query, "sort", fields, "order_id")
    direction = choice(query, "direction", ("asc", "desc"), "asc")
    page = max(1, int(query.get("page_index", ["1"])[0]))
    condition = " and ".join(conditions)
    total = rows(connection, f"select count(*) as total from {table} where {condition}", params)[0]["total"]
    limit = "" if query.get("export", ["0"])[0] == "1" else " limit 25 offset ?"
    projection = [f"cast({field} as varchar) as {field}" if field.endswith("_date") else field for field in fields]
    result = rows(connection, f"""
        select {', '.join(projection)} from {table} where {condition}
        order by {sort} {direction} nulls last, order_id{limit}
    """, params if not limit else [*params, (page - 1) * 25])
    return {"columns": fields, "rows": result, "total": total, "page_size": 25}


def operations_page(connection, filters, query, page, prediction_metadata=None):
    scopes = {"fulfillment": ("stage", "stage-ranking", "stage-trend"), "delivery": ("analysis",),
              "customers": ("review-trend", "review-ranking"), "risk": ("workload",)}
    scope = choice(query, "scope", ("page", *scopes[page]), "page")
    if page == "risk":
        prepare_risk(connection, filters)
        zone = choice(query, "zone", ("all", "green", "yellow", "red"), "all")
        grain = choice(query, "grain", WORKLOAD_GRAINS, "week")
        if scope == "workload":
            if zone != "all":
                connection.execute("delete from tactical_risk where risk_zone <> ?", [zone])
            return {"workload": risk_workload(connection, grain)}
        payload = risk(connection, prediction_metadata, zone, grain)
    else:
        prepare_orders(connection, filters, query, distance=page == "delivery" and scope == "page")
        payload = {"fulfillment": fulfillment, "delivery": delivery, "customers": customers}[page](connection, query, scope)
    return {**payload, **kpi_timeline(connection, filters, page, query)} if scope == "page" else payload


def kpi_timeline(connection, filters, page, query):
    if page == "risk":
        return risk_kpi_timeline(connection, filters, query)
    start, end = (date.fromisoformat(filters[key]) for key in ("start", "end"))
    first, last = start.year * 100 + start.month, end.year * 100 + end.month
    metrics = {"fulfillment": FULFILLMENT_STATS, "delivery": LATE_STATS, "customers": CUSTOMER_STATS}[page]
    records = rows(connection, f"select month_key as month, {metrics} from tactical_orders group by 1")
    available = {row["month"]: row for row in records}
    months = [shift_month(last, offset) for offset in range(-5, 1) if shift_month(last, offset) >= first]
    history = [available.get(month, {"month": month}) for month in months]
    mini_trend = {"grain": "month", "points": history}
    if first == last and page in ("delivery", "customers"):
        weekly = rows(connection, f"""
            select date_trunc('week', purchase_date)::date::varchar as week, {metrics}
            from tactical_orders group by 1
        """)
        available = {row["week"]: row for row in weekly}
        week = start - timedelta(days=start.weekday())
        points = []
        while week <= end:
            key = week.isoformat()
            points.append(available.get(key, {"week": key}))
            week += timedelta(days=7)
        mini_trend = {"grain": "week", "points": points}
    bounds = rows(connection, """
        select min(purchase_date_key) as first_day,max(purchase_date_key) as last_day
        from gold.dashboard_order_daily
    """)[0]
    coverage = [iso_key(bounds[key]) if bounds[key] is not None else None for key in ("first_day", "last_day")]
    period = reference_month_period(filters["end"], *coverage)
    comparison = None
    if not period.get("reason"):
        selected_periods = {**filters, "start": period["previous"]["start"], "end": period["current"]["end"]}
        connection.execute("drop table tactical_orders")
        prepare_orders(connection, selected_periods, query)
        comparison = kpi_comparison_rows(connection, period, "select * from tactical_orders", [], "purchase_date", metrics)
    return {"kpi_history": history, "kpi_mini_trend": mini_trend,
            "kpi_comparison": comparison, "kpi_period": period}


def risk_kpi_timeline(connection, filters, query):
    start, end = (date.fromisoformat(filters[key]) for key in ("start", "end"))
    first, last = start.year * 100 + start.month, end.year * 100 + end.month
    group = "strftime(purchase_date, '%Y%m')::int"
    history = rows(connection, f"select {group} as month, {RISK_STATS} from tactical_risk group by 1 order by 1")
    bounds = risk_period(connection)
    comparison = None
    if (history and bounds and bounds["end"] and filters["end"] <= bounds["end"]
            and first == last and start.day == 1 and end.day == monthrange(end.year, end.month)[1]):
        previous_start, previous_end = map(iso_key, month_bounds(shift_month(last, -1)))
        if bounds["start"] and bounds["start"] <= previous_start:
            connection.execute("drop table tactical_risk")
            prepare_risk(connection, {**filters, "start": previous_start, "end": previous_end})
            zone = query.get("zone", ["all"])[0]
            if zone != "all":
                connection.execute("delete from tactical_risk where risk_zone <> ?", [zone])
            prior = rows(connection, f"select {group} as month, {RISK_STATS} from tactical_risk group by 1")
            if prior:
                comparison = [prior[0], history[-1]]
    available = {row["month"]: row for row in history}
    months = [shift_month(last, offset) for offset in range(-5, 1) if shift_month(last, offset) >= first]
    return {"kpi_history": [available.get(month, {"month": month}) for month in months],
            "kpi_comparison": comparison}
