import unittest

import duckdb

from src.api.db_queries import options
from src.api.logistics_slicers import parse_slicers
from src.api.operations import operations_page, order_details
from src.utils.paths import DASHBOARD_DB, PROJECT_ROOT


@unittest.skipUnless(DASHBOARD_DB.exists(), "Dashboard demo is unavailable")
class TacticalPagesTests(unittest.TestCase):
    def setUp(self):
        self.connection = duckdb.connect(str(DASHBOARD_DB), read_only=True)
        self.addCleanup(self.connection.close)
        self.filters = parse_slicers({"start": ["2018-07-01"], "end": ["2018-08-31"],
                                     "customer_state": ["SP"]}, options(self.connection), self.connection)

    def test_fulfillment_kpis_reconcile_to_raw_milestones(self):
        result = operations_page(self.connection, self.filters, {}, "fulfillment")
        kpi = result["kpis"]
        self.assertAlmostEqual(kpi["cycle"], kpi["approval"] + kpi["processing"] + kpi["transit"])
        raw = PROJECT_ROOT / "data/raw"
        expected = self.connection.execute("""
            with deadlines as (
                select order_id, min(shipping_limit_date) as deadline from read_csv_auto(?)
                group by 1 having count(shipping_limit_date) = count(*)
            ), order_times as (
                select o.*, deadlines.deadline
                from read_csv_auto(?) o left join deadlines using (order_id)
                join read_csv_auto(?) c using (customer_id)
                where o.order_purchase_timestamp::date between date '2018-07-01' and date '2018-08-31'
                  and c.customer_state = 'SP'
            )
            select avg(case when deadline >= order_purchase_timestamp
                                 and order_delivered_carrier_date >= order_purchase_timestamp
                                 and (order_approved_at is null or order_delivered_carrier_date >= order_approved_at)
                                 and (order_delivered_customer_date is null
                                      or order_delivered_carrier_date <= order_delivered_customer_date)
                            then (order_delivered_carrier_date <= deadline)::int end) * 100,
                   avg(date_diff('second', order_purchase_timestamp, order_delivered_customer_date) / 86400.0)
                       filter (where order_status = 'delivered' and order_estimated_delivery_date is not null
                               and order_purchase_timestamp <= order_approved_at
                               and order_approved_at <= order_delivered_carrier_date
                               and order_delivered_carrier_date <= order_delivered_customer_date)
            from order_times
        """, [str(raw / filename) for filename in ("olist_order_items_dataset.csv",
              "olist_orders_dataset.csv", "olist_customers_dataset.csv")]).fetchone()
        self.assertAlmostEqual(kpi["dispatch_rate"], expected[0])
        self.assertAlmostEqual(kpi["cycle"], expected[1])

    def test_scoped_stage_trend_and_ranking_use_selected_cohort(self):
        trend = operations_page(self.connection, self.filters, {"scope": ["stage-trend"], "grain": ["quarter"]}, "fulfillment")
        self.assertEqual(set(trend), {"trend"})
        expected = self.connection.execute("select avg(carrier_transit_days) from tactical_orders where complete_cycle").fetchone()[0]
        self.assertEqual([row["period"] for row in trend["trend"]], ["2018-07-01"])
        self.assertAlmostEqual(trend["trend"][0]["transit"], expected)
        self.connection.execute("drop table tactical_orders")
        stage = operations_page(self.connection, self.filters, {"scope": ["stage"], "stage": ["transit"]}, "fulfillment")
        self.assertEqual(set(stage), {"distribution", "segments"})
        cohort_size = self.connection.execute("select count(*) from tactical_orders where complete_cycle").fetchone()[0]
        self.assertEqual(sum(row["orders"] for row in stage["distribution"]), cohort_size)
        expected = self.connection.execute("""
            select avg(carrier_transit_days) from tactical_orders
            where complete_cycle and coalesce(seller_state, '<missing>') = ?
        """, [stage["segments"][0]["label"]]).fetchone()[0]
        self.assertAlmostEqual(stage["segments"][0]["value"], expected)

    def test_scoped_review_rate_and_workload_drill_use_original_denominators(self):
        result = operations_page(self.connection, self.filters, {"scope": ["review-trend"], "grain": ["year"]}, "customers")
        self.assertEqual(set(result), {"trend"})
        for row in result["trend"]:
            self.assertEqual(row["period"], "2018-01-01")
            self.assertAlmostEqual(row["low_rate"], 100 * row["low"] / row["reviewed"])
        risk = operations_page(self.connection, self.filters, {"scope": ["workload"], "grain": ["quarter"], "zone": ["red"]}, "risk")
        self.assertEqual(set(risk), {"workload"})
        workload = risk["workload"][0]
        self.connection.execute("drop table tactical_risk")
        query = {"scope_status": ["red"], "workload_grain": ["quarter"],
                 "workload_period": [workload["period"]], "action": [workload["label"]]}
        self.assertEqual(order_details(self.connection, self.filters, query, "risk")["total"], workload["orders"])

    def test_delivery_groups_are_exclusive_and_rates_reconcile(self):
        result = operations_page(self.connection, self.filters, {"dimension": ["seller"]}, "delivery")
        expected = self.connection.execute("""
            select count(*) filter (where is_delivery_label_eligible),
                   count(*) filter (where is_delayed_calendar_day),
                   count(*) filter (where is_delayed_calendar_day and floor(delivery_delay_days) >= 7)
            from gold.dashboard_order_base
            where customer_state = 'SP' and purchase_date_key between 20180701 and 20180831
        """).fetchone()
        self.assertEqual((result["kpis"]["delivered"], result["kpis"]["late"],
                          result["kpis"]["severe"]), expected)
        self.assertEqual(sum(row["late"] for row in result["segments"]), expected[1])

    def test_review_kpis_reconcile_to_order_level_review_score(self):
        result = operations_page(self.connection, self.filters, {}, "customers")
        expected = self.connection.execute("""
            select avg(review_score_mean), count(*) filter (where review_score_mean <= 2),
                   count(review_score_mean)
            from gold.dashboard_order_base
            where customer_state = 'SP' and purchase_date_key between 20180701 and 20180831
        """).fetchone()
        self.assertAlmostEqual(result["kpis"]["score"], expected[0])
        self.assertEqual(result["kpis"]["low"], expected[1])
        self.assertAlmostEqual(result["kpis"]["low_rate"], 100 * expected[1] / expected[2])
        for outcome in ("on_time", "late"):
            self.assertEqual(result["kpis"]["reviewed_" + outcome], sum(
                row["orders"] for row in result["distribution"] if row["delivery_outcome"] == outcome))

    def test_mini_trends_use_selected_purchase_dates(self):
        filters = {**self.filters, "start": "2018-08-01"}
        result = operations_page(self.connection, filters, {}, "delivery")
        trend = result["kpi_mini_trend"]
        self.assertEqual(trend["grain"], "week")
        self.assertEqual(trend["points"][0]["week"], "2018-07-30")
        self.assertEqual(sum(row.get("late", 0) for row in trend["points"]), result["kpis"]["late"])
        self.assertEqual(sum(row.get("delivered", 0) for row in trend["points"]), result["kpis"]["delivered"])

    def test_risk_grid_preserves_policy_filters_and_pages(self):
        filters = {**self.filters, "customer_states": []}
        result = operations_page(self.connection, filters, {}, "risk")
        self.assertEqual(sum(row["orders"] for row in result["categories"]), result["kpis"]["scored"])
        self.assertEqual(sum(row["high"] for row in result["categories"]), result["kpis"]["high"])
        self.connection.execute("drop table tactical_risk")
        details = order_details(self.connection, filters, {"detail_status": ["red"], "page_index": ["2"]}, "risk")
        self.assertEqual(details["total"], result["kpis"]["high"])
        self.assertEqual(len(details["rows"]), 25)
        self.assertTrue(all(row["risk_zone"] == "red" for row in details["rows"]))

    def test_observed_risk_zone_rates_and_week_drill(self):
        filters = {**self.filters, "customer_states": []}
        result = operations_page(self.connection, filters, {"zone": ["red"]}, "risk")
        expected = self.connection.execute("""
            select r.risk_zone, count(*),
                   count(*) filter (where o.is_delivery_label_eligible and o.is_delayed_calendar_day is not null),
                   count(*) filter (where o.is_delivery_label_eligible and o.is_delayed_calendar_day)
            from gold.fact_delivery_predictions r
            left join gold.dashboard_order_base o using (order_id)
            where r.prediction_cutoff_ts::date between date '2018-07-01' and date '2018-08-31'
            group by 1 order by 1
        """).fetchall()
        self.assertEqual([tuple(row.values()) for row in result["observed"]], expected)
        self.assertTrue(all(row["labeled"] > 0 for row in result["observed"]))
        self.assertEqual(result["kpis"]["scored"], result["kpis"]["high"])
        week = result["weekly"][0]
        self.connection.execute("drop table tactical_risk")
        query = {"scope_status": ["red"], "week": [week["week"]], "action": [week["label"]]}
        grid = order_details(self.connection, filters, query, "risk")
        self.assertEqual(grid["total"], week["orders"])
        self.connection.execute("drop table tactical_risk")
        self.assertEqual(order_details(self.connection, filters, {**query, "detail_status": ["green"]},
                                       "risk")["total"], 0)

    def test_risk_preserves_scoring_comparison_policy(self):
        filters = {**self.filters, "start": "2018-08-01", "end": "2018-08-15"}
        result = operations_page(self.connection, filters, {"zone": ["green"]}, "risk")
        self.assertNotIn("kpi_period", result)
        self.assertIsNone(result["kpi_comparison"])
        expected = self.connection.execute("""
            select count(*) from gold.fact_delivery_predictions
            where prediction_cutoff_ts::date between ?::date and ?::date
              and customer_state = 'SP' and risk_zone = 'green'
        """, [filters["start"], filters["end"]]).fetchone()[0]
        self.assertEqual(result["kpis"]["scored"], expected)

    def test_risk_action_counts_and_weekly_workload_use_saved_decisions(self):
        result = operations_page(self.connection, self.filters, {}, "risk")
        expected = self.connection.execute("""
            select count(*) filter (where recommended_action = 'automated_message'),
                   count(*) filter (where risk_zone = 'yellow')
            from gold.fact_delivery_predictions where customer_state = 'SP'
              and prediction_cutoff_ts::date between date '2018-07-01' and date '2018-08-31'
        """).fetchone()
        self.assertEqual((result["kpis"]["automated"], result["kpis"]["yellow"]), expected)
        self.assertCountEqual(result["workload"], [{"period": row["week"], "label": row["label"], "orders": row["orders"]}
                                                  for row in result["weekly"]])
        self.assertIn("automated_message", next(row["actions"] for row in result["zones"] if row["label"] == "yellow"))
        week = result["workload"][0]
        self.connection.execute("drop table tactical_risk")
        drill = order_details(self.connection, self.filters, {"workload_grain": ["week"],
                              "workload_period": [week["period"]], "action": [week["label"]]}, "risk")
        self.assertEqual(drill["total"], week["orders"])

    def test_low_ratings_among_late_orders_reconcile_to_details(self):
        result = operations_page(self.connection, self.filters, {}, "customers")
        segment = result["segments"][0]
        self.connection.execute("drop table tactical_orders")
        grid = order_details(self.connection, self.filters,
                             {"low": ["1"], "scope_status": ["late"], "segment": [segment["label"]]},
                             "customers")
        self.assertEqual(grid["total"], segment["low"])
        self.assertTrue(all(row["delivery_outcome"] == "late" and row["review_score_mean"] <= 2
                            for row in grid["rows"]))
