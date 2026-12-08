"""Date and order-item filters for Logistics Overview."""

from datetime import date, timedelta

from src.api.db_queries import (
    CALENDAR_DELAY, COMPLETE_CYCLE, DELAY_BANDS, DELAY_BAND_CASE, DELIVERY_OUTCOME,
    SEVERE_DELAY_DAYS, month_bounds, rows, shift_month,
)
from src.utils.paths import PROJECT_ROOT
from src.api.time_intelligence import kpi_comparison_rows, reference_month_period

TREND_GRAINS = ("day", "month", "quarter", "year")


CATEGORY_GROUPS = {
    "home": ("Home and furniture", ("furniture", "bed_bath", "housewares", "home_", "garden", "air_conditioning", "small_appliances", "la_cuisine", "moveis", "portateis")),
    "electronics": ("Electronics and computers", ("electronic", "computer", "telephony", "audio", "tablets", "consoles", "cine_photo", "pc_gamer")),
    "fashion": ("Fashion and accessories", ("fashion", "fashio", "luggage", "watches")),
    "personal": ("Personal and family care", ("beauty", "perfumery", "baby", "diapers", "pet_shop")),
    "leisure": ("Leisure and office", ("sports", "toys", "books", "music", "stationery", "craft", "art", "party", "christmas", "flowers", "dvd")),
    "industry": ("Automotive and industrial", ("auto", "construction", "costruction", "industry", "security")),
    "food": ("Food and drinks", ("food", "drinks")),
    "other": ("Other and uncategorized", ()),
}


def order_items_source(connection):
    gold = connection.execute("""
        select count(*) from information_schema.tables
        where table_schema = 'gold' and table_name in ('fact_order_item', 'dim_seller', 'dim_product')
    """).fetchone()[0]
    if gold == 3:
        return """
            select i.order_id, s.seller_state, coalesce(p.category_name, '<missing>') as category
            from gold.fact_order_item i
            left join gold.dim_seller s using (seller_key)
            left join gold.dim_product p using (product_key)
        """, []
    raw = PROJECT_ROOT / "data/raw"
    return """
        select i.order_id, s.seller_state,
               coalesce(t.product_category_name_english, p.product_category_name, '<missing>') as category
        from read_csv_auto(?) i
        left join read_csv_auto(?) s using (seller_id)
        left join read_csv_auto(?) p using (product_id)
        left join read_csv_auto(?) t using (product_category_name)
    """, [str(raw / name) for name in (
        "olist_order_items_dataset.csv", "olist_sellers_dataset.csv", "olist_products_dataset.csv",
        "product_category_name_translation.csv")]


def date_key(value):
    return value.year * 10000 + value.month * 100 + value.day


def iso_key(key):
    value = str(key)
    return f"{value[:4]}-{value[4:6]}-{value[6:]}"


def slicer_options(connection, valid):
    sql, parameters = order_items_source(connection)
    attributes = rows(connection, f"select distinct seller_state, category from ({sql})", parameters)
    groups = {key: {"key": key, "label": label, "categories": []}
              for key, (label, _) in CATEGORY_GROUPS.items()}
    for category in sorted({row["category"] for row in attributes}):
        group = next((key for key, (_, hints) in CATEGORY_GROUPS.items()
                      if any(hint in category for hint in hints)), "other")
        groups[group]["categories"].append(category)
    month = valid["default_month"]
    return {
        "first_date": iso_key(valid["first_date"]), "last_date": iso_key(valid["last_date"]),
        "start": iso_key(max(month_bounds(shift_month(month, -5))[0], int(valid["first_date"]))),
        "end": iso_key(min(month_bounds(month)[1], int(valid["last_date"]))),
        "customer_states": valid["states"],
        "seller_states": sorted({row["seller_state"] for row in attributes if row["seller_state"]}),
        "category_groups": [group for group in groups.values() if group["categories"]],
    }


def parse_slicers(raw, valid, connection):
    try:
        start = date.fromisoformat(raw["start"][0])
        end = date.fromisoformat(raw["end"][0])
    except (KeyError, ValueError) as error:
        raise ValueError("Choose valid start and end dates") from error
    if not int(valid["first_date"]) <= date_key(start) <= date_key(end) <= int(valid["last_date"]):
        raise ValueError("Date range is outside the available Olist dates")
    customers = sorted(set(raw.get("customer_state", [])))
    sellers = sorted(set(raw.get("seller_state", [])))
    category = raw.get("category", ["all"])[0]
    if any(state not in valid["states"] for state in customers):
        raise ValueError("Unknown customer state")
    categories = []
    if sellers or category != "all":
        choices = slicer_options(connection, valid)
        if any(state not in choices["seller_states"] for state in sellers):
            raise ValueError("Unknown seller state")
        if category != "all":
            for group in choices["category_groups"]:
                if category == "group:" + group["key"]:
                    categories = group["categories"]
                    break
                if category in group["categories"]:
                    categories = [category]
                    break
            if not categories:
                raise ValueError("Unknown product category")
    return {"start": start.isoformat(), "end": end.isoformat(),
            "customer_states": customers, "seller_states": sellers,
            "category": category, "categories": categories}


def order_context(connection, filters, start, end):
    sql = """
        select *, floor(purchase_date_key / 100)::integer as month_key
        from gold.dashboard_order_base orders
        where purchase_date_key between ? and ?
    """
    parameters = [date_key(start), date_key(end)]
    if filters["customer_states"]:
        sql += " and customer_state in (select unnest(?))"
        parameters.append(filters["customer_states"])
    if filters["seller_states"] or filters["categories"]:
        items, item_parameters = order_items_source(connection)
        sql += f" and order_id in (select order_id from ({items}) item where true"
        parameters.extend(item_parameters)
        if filters["seller_states"]:
            sql += " and seller_state in (select unnest(?))"
            parameters.append(filters["seller_states"])
        if filters["categories"]:
            sql += " and category in (select unnest(?))"
            parameters.append(filters["categories"])
        sql += ")"
    return sql, parameters


def overview_trends(connection, filters, grain):
    if grain not in (*TREND_GRAINS, "week"):
        raise ValueError("Unknown trend grain")
    start, end = (date.fromisoformat(filters[key]) for key in ("start", "end"))
    sql, parameters = order_context(connection, filters, start, end)
    trend = rows(connection, f"""
        with calendar as (
            select distinct date_trunc('{grain}', day)::date as period
            from generate_series(?::date, ?::date, interval 1 day) as days(day)
        ), metrics as (
            select date_trunc('{grain}', strptime(purchase_date_key::varchar, '%Y%m%d'))::date as period,
                   count(*) as orders,
                   count(*) filter (where is_delivery_label_eligible) as eligible_orders,
                   count(*) filter (where is_delayed_calendar_day) as late_orders,
                   avg(actual_delivery_days) filter (where is_delivery_label_eligible) as actual_days,
                   avg(estimated_delivery_days) filter (where is_delivery_label_eligible) as promised_days
            from ({sql}) group by 1
        )
        select period::varchar as period, coalesce(orders, 0) as orders,
               coalesce(eligible_orders, 0) as eligible_orders, coalesce(late_orders, 0) as late_orders,
               actual_days, promised_days
        from calendar left join metrics using (period) order by period
    """, [start, end, *parameters])
    return {"trend": trend, "lead_history": trend, "grain": grain}


def overview_for_range(connection, filters, valid, grain="month"):
    start, end = (date.fromisoformat(filters[key]) for key in ("start", "end"))
    first, last = date_key(start) // 100, date_key(end) // 100
    months = [shift_month(first, offset)
              for offset in range((end.year - start.year) * 12 + end.month - start.month + 1)]
    sql, parameters = order_context(connection, filters, start, end)
    band_counts = ", ".join(
        f"count(*) filter (where is_delayed_calendar_day and delay_band = '{key}') as {key}"
        for key, _, _, _ in DELAY_BANDS
    )
    aggregates = rows(connection, f"""
        select month_key, count(*) as orders,
               count(*) filter (where order_status = 'delivered') as delivered_orders,
               count(*) filter (where is_delivery_label_eligible) as eligible_orders,
               count(*) filter (where is_delivery_label_eligible and outcome = 'early') as early,
               count(*) filter (where is_delivery_label_eligible and outcome = 'on_date') as on_date,
               count(*) filter (where is_delayed_calendar_day) as late,
               avg(actual_delivery_days) filter (where is_delivery_label_eligible) as actual_days,
               avg(actual_delivery_days) filter (where {COMPLETE_CYCLE}) as cycle_days,
               avg(estimated_delivery_days) filter (where is_delivery_label_eligible) as promised_days,
               avg({CALENDAR_DELAY}) filter (where is_delayed_calendar_day) as delay_days,
               count(*) filter (where is_delayed_calendar_day and {CALENDAR_DELAY} >= {SEVERE_DELAY_DAYS}) as severe_orders,
               {band_counts}
        from (select *, {DELIVERY_OUTCOME} as outcome, {DELAY_BAND_CASE} as delay_band from ({sql}))
        group by grouping sets ((month_key), ())
    """, parameters)
    current = next(row for row in aggregates if row["month_key"] is None)
    empty = {key: None if key.endswith("_days") else 0 for key in current}
    by_month = {row["month_key"]: row for row in aggregates}
    history = [{**by_month.get(month, empty), "month_key": month} for month in months]
    for row in [current, *history]:
        count = row["eligible_orders"]
        row["otd"] = 100 * (count - row["late"]) / count if count else None
    current["severity"] = [{"key": key, "label": label, "orders": current[key],
                            "severe": lower >= SEVERE_DELAY_DAYS} for key, label, lower, _ in DELAY_BANDS]
    cycle_histogram = rows(connection, f"""
        select least(floor(actual_delivery_days / 7)::integer, 4) as bin,
               count(*) as orders
        from ({sql}) where {COMPLETE_CYCLE}
        group by 1 order by 1
    """, parameters)
    states = rows(connection, f"""
        select customer_state as label,
               count(*) filter (where is_delivery_label_eligible) as eligible_orders,
               count(*) filter (where is_delayed_calendar_day) as late_orders
        from ({sql}) group by 1 having late_orders > 0 order by late_orders desc, label
    """, parameters)
    period = reference_month_period(filters["end"], iso_key(valid["first_date"]), iso_key(valid["last_date"]))
    kpi_comparison = None
    if not period.get("reason"):
        comparison_sql, comparison_params = order_context(connection, filters, date.fromisoformat(period["previous"]["start"]),
                                                          date.fromisoformat(period["current"]["end"]))
        kpi_comparison = kpi_comparison_rows(
            connection, period, comparison_sql, comparison_params, "strptime(purchase_date_key::varchar, '%Y%m%d')", f"""
            count(*) as orders,
            count(*) filter (where is_delayed_calendar_day) as late,
            100.0 * (1 - count(*) filter (where is_delayed_calendar_day)
                / nullif(count(*) filter (where is_delivery_label_eligible), 0)) as otd,
            avg(actual_delivery_days) filter (where {COMPLETE_CYCLE}) as cycle_days,
            avg({CALENDAR_DELAY}) filter (where is_delayed_calendar_day) as delay_days
        """)
    comparison = None
    if period.get("kind") == "full_month" and kpi_comparison and all(row["otd"] is not None for row in kpi_comparison):
        comparison = kpi_comparison[1]["otd"] - kpi_comparison[0]["otd"]
    if grain == "month":
        monthly = [{**row, "period": iso_key(month_bounds(row["month_key"])[0])} for row in history]
        trends = {"grain": grain, "lead_history": monthly,
                  "trend": [{**row, "late_orders": row["late"]} for row in monthly]}
    else:
        trends = overview_trends(connection, filters, grain)
        for row in trends["trend"]:
            row["late"] = row["late_orders"]
    return {"filters": {key: value for key, value in filters.items() if key != "categories"},
            "logistics_overview": {"month": last, "current": current, "mom": {"otd": comparison},
                "comparison_label": "MoM" if comparison is not None else None,
                "severe_delay_days": SEVERE_DELAY_DAYS, "states": states,
                "kpi_history": history[-6:], "cycle_histogram": cycle_histogram,
                **trends, "kpi_comparison": kpi_comparison, "kpi_period": period}}


def orders_for_range(connection, filters, outcome):
    bands = {key for key, _, _, _ in DELAY_BANDS}
    if outcome != "late" and outcome not in bands:
        raise ValueError("Unknown delivery outcome")
    start, end = (date.fromisoformat(filters[key]) for key in ("start", "end"))
    sql, parameters = order_context(connection, filters, start, end)
    orders = rows(connection, f"""
        select order_id, customer_state, purchase_date_key, delivered_date_key,
               actual_delivery_days, estimated_delivery_days, {DELIVERY_OUTCOME} as outcome,
               {CALENDAR_DELAY} as delay_days, count(*) over () as total
        from ({sql})
        where is_delayed_calendar_day and (? = 'late' or {DELAY_BAND_CASE} = ?)
        order by delay_days desc, order_id limit 50
    """, [*parameters, outcome, outcome])
    total = orders[0]["total"] if orders else 0
    for row in orders:
        del row["total"]
    return {"orders": orders, "total": total}
