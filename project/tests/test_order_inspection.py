from decimal import Decimal
import unittest

import duckdb

from src.api.order_inspection import RAW, order_inspection
from src.utils.paths import DASHBOARD_DB


@unittest.skipUnless(DASHBOARD_DB.exists(), "Dashboard demo is unavailable")
class OrderInspectionTest(unittest.TestCase):
    def setUp(self):
        self.connection = duckdb.connect(str(DASHBOARD_DB), read_only=True)
        self.addCleanup(self.connection.close)

    def test_multiple_sellers_and_payment_methods_reconcile_independently(self):
        source = self.connection.execute("""
            with items as (
                select order_id, count(*) as units, sum(price::decimal(18,2)) as merchandise,
                       sum(freight_value::decimal(18,2)) as freight, count(distinct seller_id) as sellers
                from read_csv_auto(?) group by 1 having sellers > 1
            ), payments as (
                select order_id, count(*) as entries, sum(payment_value::decimal(18,2)) as paid
                from read_csv_auto(?) group by 1 having count(distinct payment_type) > 1
            )
            select order_id, units, merchandise, freight, paid, sellers, entries
            from items join payments using (order_id)
            order by abs(paid - merchandise - freight) desc, order_id limit 1
        """, [str(RAW / "olist_order_items_dataset.csv"), str(RAW / "olist_order_payments_dataset.csv")]).fetchone()
        order_id, units, merchandise, freight, paid, sellers, entries = source
        detail = order_inspection(self.connection, order_id)
        self.assertEqual(detail["summary"], {
            "total_items": units, "merchandise_value": merchandise, "freight_value": freight, "total_paid": paid,
            "merchandise_plus_freight": merchandise + freight, "payment_difference": paid - merchandise - freight,
        })
        self.assertEqual(sum(item["quantity"] for item in detail["items"]), units)
        self.assertEqual(len(detail["sellers"]), sellers)
        self.assertEqual(len(detail["payments"]), entries)
        self.assertEqual(sum((entry["payment_amount"] for entry in detail["payments"]), Decimal(0)), paid)

    def test_unknown_order_invalid_id_and_saved_risk(self):
        self.assertIsNone(order_inspection(self.connection, "0" * 32))
        with self.assertRaises(ValueError):
            order_inspection(self.connection, "invalid")
        order_id, score, zone = self.connection.execute("""
            select order_id, delay_risk_score, risk_zone from gold.fact_delivery_predictions limit 1
        """).fetchone()
        risk = order_inspection(self.connection, order_id.upper())["risk"]
        self.assertEqual((risk["delay_score"], risk["risk_zone"]), (score, zone))
