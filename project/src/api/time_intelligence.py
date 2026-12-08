"""Reference-month windows and order-grain KPI aggregation."""

from calendar import monthrange
from datetime import date, timedelta

from src.api.db_queries import rows


def reference_month_period(selected_end, coverage_start, coverage_end):
    """Build comparable calendar windows from the selection's end date."""
    if not coverage_start or not coverage_end:
        return {"reason": "No source dates are available for comparison."}
    start, end, selected = map(date.fromisoformat, (coverage_start, coverage_end, selected_end))
    reference = min(selected, end)
    current_start = reference.replace(day=1)
    previous_month_end = current_start - timedelta(days=1)
    previous_start = previous_month_end.replace(day=1)
    full_month = reference.day == monthrange(reference.year, reference.month)[1]
    days = reference.day if full_month else min(reference.day, previous_month_end.day)
    period = {
        "kind": "full_month" if full_month else "mtd",
        "reference_date": reference.isoformat(),
        "current": {"start": current_start.isoformat(), "end": reference.replace(day=days).isoformat()},
        "previous": {"start": previous_start.isoformat(),
                     "end": previous_month_end.replace(day=previous_month_end.day if full_month else days).isoformat()},
    }
    if reference < start or current_start < start:
        period["reason"] = "Source data does not cover the start of the reference month."
    elif previous_start < start:
        period["reason"] = "Source data does not cover the previous comparison period."
    return period


def kpi_comparison_rows(connection, period, source, parameters, date_column, metrics):
    """Recompute each metric over its underlying rows, independently per window."""
    windows = [period[key] for key in ("previous", "current")]
    comparison = rows(connection, f"""
        with comparison_orders as materialized ({source})
        select 0 as period_index, count(*) as comparison_orders, {metrics}
        from comparison_orders where {date_column} between ?::date and ?::date
        union all
        select 1 as period_index, count(*) as comparison_orders, {metrics}
        from comparison_orders where {date_column} between ?::date and ?::date
        order by period_index
    """, [*parameters, *(window[bound] for window in windows for bound in ("start", "end"))])
    if not comparison[0]["comparison_orders"]:
        period["reason"] = "No data in the previous period for the selected filters."
    elif not comparison[1]["comparison_orders"]:
        period["reason"] = "No data in the reference period for the selected filters."
    if period.get("reason"):
        return None
    for row in comparison:
        del row["period_index"], row["comparison_orders"]
    return comparison
