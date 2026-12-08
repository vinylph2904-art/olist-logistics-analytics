import unittest

import duckdb

from src.api.db_queries import dashboard_data, logistics_orders, month_bounds, options, parse_filters
from src.api.logistics_slicers import orders_for_range, overview_for_range, overview_trends, parse_slicers, slicer_options
from src.api.operations import operations_page
from src.utils.paths import DASHBOARD_DB, PROJECT_ROOT


@unittest.skipUnless(DASHBOARD_DB.exists(), "Gold dashboard demo is unavailable")
class LogisticsOverviewTests(unittest.TestCase):
    def test_grain_rolls_up_filtered_orders_and_eligible_outcomes(self):
        with duckdb.connect(str(DASHBOARD_DB), read_only=True) as connection:
            filters = parse_slicers({"start": ["2017-12-15"], "end": ["2018-05-10"],
                                     "customer_state": ["SP"]}, options(connection), connection)
            monthly = overview_trends(connection, filters, "month")["trend"]
            quarterly = overview_trends(connection, filters, "quarter")["trend"]
            yearly = overview_trends(connection, filters, "year")["trend"]
            self.assertEqual([row["period"] for row in quarterly], ["2017-10-01", "2018-01-01", "2018-04-01"])
            self.assertEqual([row["period"] for row in yearly], ["2017-01-01", "2018-01-01"])
            for metric in ("orders", "eligible_orders", "late_orders"):
                self.assertEqual(sum(row[metric] for row in monthly), sum(row[metric] for row in quarterly))
                self.assertEqual(sum(row[metric] for row in monthly), sum(row[metric] for row in yearly))

    def test_overview_grain_cycle_and_monthly_comparison(self):
        with duckdb.connect(str(DASHBOARD_DB), read_only=True) as connection:
            valid = options(connection)
            filters = parse_slicers({"start": ["2018-07-01"], "end": ["2018-08-31"],
                                     "customer_state": ["SP"]}, valid, connection)
            monthly = overview_for_range(connection, filters, valid)["logistics_overview"]
            self.assertEqual(monthly["kpi_period"], {
                "kind": "full_month", "reference_date": "2018-08-31",
                "current": {"start": "2018-08-01", "end": "2018-08-31"},
                "previous": {"start": "2018-07-01", "end": "2018-07-31"},
            })
            prior_count, prior_late = connection.execute("""
                select count(*), count(*) filter (where is_delayed_calendar_day)
                from gold.dashboard_order_base
                where customer_state = 'SP' and purchase_date_key between 20180701 and 20180731
            """).fetchone()
            self.assertEqual((monthly["kpi_comparison"][0]["orders"], monthly["kpi_comparison"][0]["late"]),
                             (prior_count, prior_late))
            self.assertLess(monthly["kpi_comparison"][1]["orders"], monthly["current"]["orders"])
            current = monthly["current"]
            self.assertEqual(current["early"] + current["on_date"] + current["late"], current["eligible_orders"])
            expected_histogram = connection.execute("""
                select least(floor(actual_delivery_days / 7)::integer, 4), count(*)
                from gold.dashboard_order_base
                where customer_state = 'SP' and purchase_date_key between 20180701 and 20180831
                  and is_delivery_label_eligible and approval_days >= 0 and seller_preparation_days >= 0
                  and carrier_transit_days >= 0
                  and abs(approval_days + seller_preparation_days + carrier_transit_days - actual_delivery_days) < 0.00001
                group by 1 order by 1
            """).fetchall()
            self.assertEqual([(row["bin"], row["orders"]) for row in monthly["cycle_histogram"]], expected_histogram)
            for grain, periods in [("week", 10), ("day", 62)]:
                result = overview_for_range(connection, filters, valid, grain)["logistics_overview"]
                self.assertEqual(result["kpi_period"], monthly["kpi_period"])
                self.assertEqual(len(result["trend"]), periods)
                self.assertEqual(sum(row["orders"] for row in result["trend"]), monthly["current"]["orders"])
            fulfillment = operations_page(connection, filters, {}, "fulfillment")
            self.assertAlmostEqual(monthly["current"]["cycle_days"], fulfillment["kpis"]["cycle"])
            self.assertEqual(fulfillment["kpi_period"], monthly["kpi_period"])
            self.assertAlmostEqual(fulfillment["kpi_comparison"][0]["cycle"],
                                   monthly["kpi_comparison"][0]["cycle_days"])
            self.assertAlmostEqual(fulfillment["kpi_comparison"][1]["cycle"], monthly["kpi_comparison"][1]["cycle_days"])
            single = {**filters, "start": "2018-08-01"}
            comparison = overview_for_range(connection, single, valid)["logistics_overview"]["kpi_comparison"]
            for actual, baseline in zip(comparison, monthly["kpi_comparison"]):
                for metric, value in actual.items():
                    self.assertAlmostEqual(value, baseline[metric])
            partial = {**filters, "start": "2018-08-09", "end": "2018-08-15"}
            result = overview_for_range(connection, partial, valid)["logistics_overview"]
            self.assertEqual(result["kpi_period"]["kind"], "mtd")
            self.assertEqual(result["kpi_period"]["current"], {"start": "2018-08-01", "end": "2018-08-15"})
            self.assertEqual(result["kpi_period"]["previous"], {"start": "2018-07-01", "end": "2018-07-15"})
            self.assertGreater(result["kpi_comparison"][1]["orders"], result["current"]["orders"])
            first_day = slicer_options(connection, valid)["first_date"]
            no_prior = overview_for_range(connection, {**filters, "start": first_day, "end": first_day}, valid)
            self.assertIsNone(no_prior["logistics_overview"]["kpi_comparison"])
            self.assertIn("cover", no_prior["logistics_overview"]["kpi_period"]["reason"])

    def test_all_time_compares_reference_month_instead_of_selected_range(self):
        with duckdb.connect(str(DASHBOARD_DB), read_only=True) as connection:
            valid = options(connection)
            bounds = slicer_options(connection, valid)
            full = parse_slicers({"start": [bounds["first_date"]], "end": [bounds["last_date"]]}, valid, connection)
            result = overview_for_range(connection, full, valid)["logistics_overview"]
            period = result["kpi_period"]
            self.assertEqual(period["reference_date"], bounds["last_date"])
            self.assertNotEqual(period["current"]["start"], full["start"])
            count = connection.execute("select count(*) from gold.dashboard_order_base").fetchone()[0]
            self.assertEqual(result["current"]["orders"], count)

    def test_range_slicers_match_items_without_counting_an_order_twice(self):
        raw = PROJECT_ROOT / "data/raw"
        with duckdb.connect(str(DASHBOARD_DB), read_only=True) as connection:
            valid = options(connection)
            choices = slicer_options(connection, valid)
            self.assertIn("SP", choices["seller_states"])
            filters = parse_slicers({"start": ["2017-11-20"], "end": ["2017-11-30"],
                "customer_state": ["SP", "RJ"], "seller_state": ["SP", "RJ"],
                "category": ["electronics"]}, valid, connection)
            overview = overview_for_range(connection, filters, valid)["logistics_overview"]
            expected = connection.execute("""
                select count(distinct base.order_id),
                       count(distinct base.order_id) filter (where is_delayed_calendar_day)
                from gold.dashboard_order_base base
                join read_csv_auto(?) items using (order_id)
                join read_csv_auto(?) sellers using (seller_id)
                join read_csv_auto(?) products using (product_id)
                join read_csv_auto(?) categories using (product_category_name)
                where purchase_date_key between 20171120 and 20171130
                  and base.customer_state in ('SP', 'RJ') and sellers.seller_state in ('SP', 'RJ')
                  and product_category_name_english = 'electronics'
            """, [str(raw / name) for name in ("olist_order_items_dataset.csv", "olist_sellers_dataset.csv",
                  "olist_products_dataset.csv", "product_category_name_translation.csv")]).fetchone()
            self.assertGreater(expected[0], 0)
            self.assertEqual((overview["current"]["orders"], overview["current"]["late"]), expected)
            prior, reference = overview["kpi_comparison"]
            self.assertEqual(overview["kpi_period"]["current"]["start"], "2017-11-01")
            self.assertAlmostEqual(overview["mom"]["otd"], reference["otd"] - prior["otd"])
            self.assertEqual(orders_for_range(connection, filters, "late")["total"], expected[1])
            with self.assertRaises(ValueError):
                parse_slicers({"start": ["2017-11-30"], "end": ["2017-11-20"]}, valid, connection)

    def test_kpis_and_drill_through_reconcile_to_order_dates(self):
        raw_orders = PROJECT_ROOT / "data/raw/olist_orders_dataset.csv"
        if not raw_orders.exists():
            self.skipTest("Olist order dates are unavailable")
        with duckdb.connect(str(DASHBOARD_DB), read_only=True) as connection:
            valid = options(connection)
            filters = parse_filters({"state": ["SP"]}, valid)
            overview = dashboard_data(connection, filters, valid)["logistics_overview"]
            expected = connection.execute("""
                select count(*),
                       count(*) filter (where is_delivery_label_eligible),
                       count(*) filter (where is_delivery_label_eligible and delivered < promised),
                       count(*) filter (where is_delivery_label_eligible and delivered = promised),
                       count(*) filter (where is_delivery_label_eligible and delivered > promised),
                       avg(actual_delivery_days) filter (where is_delivery_label_eligible),
                       avg(estimated_delivery_days) filter (where is_delivery_label_eligible),
                       quantile_cont(actual_delivery_days, 0.95)
                           filter (where is_delivery_label_eligible),
                       count(*) filter (where order_status = 'delivered'),
                       avg(date_diff('day', promised, delivered))
                           filter (where is_delivery_label_eligible and delivered > promised),
                       count(*) filter (where is_delivery_label_eligible
                           and date_diff('day', promised, delivered) >= 7)
                from gold.dashboard_order_base
                join (
                    select order_id, order_delivered_customer_date::date as delivered,
                           order_estimated_delivery_date::date as promised
                    from read_csv_auto(?)
                ) using (order_id)
                where purchase_date_key between ? and ? and customer_state = 'SP'
            """, [str(raw_orders), *month_bounds(filters[0])]).fetchone()
            current = overview["current"]
            history = overview["kpi_history"]
            self.assertEqual(len(history), 6)
            self.assertEqual(history[-1]["month_key"], filters[0])
            for key in ("orders", "otd", "actual_days", "late", "p95_days"):
                self.assertEqual(history[-1][key], current[key])
            keys = ("orders", "eligible_orders", "early", "on_date", "late")
            self.assertEqual(tuple(current[key] for key in keys), expected[:5])
            for key, value in zip(("actual_days", "promised_days", "p95_days"), expected[5:8]):
                self.assertAlmostEqual(current[key], value)
            self.assertEqual(current["delivered_orders"], expected[8])
            self.assertAlmostEqual(current["delay_days"], expected[9])
            self.assertEqual(current["severe_orders"], expected[10])
            self.assertEqual(sum(band["orders"] for band in current["severity"]), current["late"])
            self.assertEqual(sum(band["orders"] for band in current["severity"] if band["severe"]),
                             current["severe_orders"])
            for band, (lower, upper) in zip(current["severity"], ((1, 2), (3, 6), (7, 13), (14, None))):
                detail = logistics_orders(connection, filters, band["key"])
                self.assertEqual(detail["total"], band["orders"])
                delays = [row["delay_days"] for row in detail["orders"]]
                self.assertEqual(delays, sorted(delays, reverse=True))
                self.assertTrue(all(delay >= lower and (upper is None or delay <= upper) for delay in delays))
            self.assertAlmostEqual(current["otd"], 100 * (expected[2] + expected[3]) / expected[1])
            self.assertEqual(current["eligible_orders"], sum(current[key] for key in keys[2:]))
            for outcome in keys[2:]:
                detail = logistics_orders(connection, filters, outcome)
                self.assertEqual(detail["total"], current[outcome])
                self.assertEqual(len(detail["orders"]), min(50, current[outcome]))
                self.assertTrue(all(row["outcome"] == outcome and row["customer_state"] == "SP"
                                    for row in detail["orders"]))

    def test_incomplete_month_and_unlabeled_cohort(self):
        with duckdb.connect(str(DASHBOARD_DB), read_only=True) as connection:
            valid = options(connection)
            filters = parse_filters({"month": [str(valid["months"][-1])]}, valid)
            overview = dashboard_data(connection, filters, valid)["logistics_overview"]
            self.assertTrue(all(delta is None for delta in overview["mom"].values()))
            filters = parse_filters({"month": ["201808"], "status": ["canceled"]}, valid)
            overview = dashboard_data(connection, filters, valid)["logistics_overview"]
            self.assertIsNone(overview["current"]["otd"])
            self.assertIsNone(overview["current"]["p95_days"])
            self.assertIsNone(overview["current"]["delay_days"])
            self.assertEqual(logistics_orders(connection, filters, "late"), {"orders": [], "total": 0})
