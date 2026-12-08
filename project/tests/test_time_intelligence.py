import unittest

import duckdb

from src.api.time_intelligence import kpi_comparison_rows, reference_month_period


class TimeIntelligenceTests(unittest.TestCase):
    def test_complete_month_at_year_boundary(self):
        period = reference_month_period("2024-01-31", "2023-11-01", "2024-04-03")
        self.assertEqual(period["kind"], "full_month")
        self.assertEqual(period["current"], {"start": "2024-01-01", "end": "2024-01-31"})
        self.assertEqual(period["previous"], {"start": "2023-12-01", "end": "2023-12-31"})

    def test_partial_month_uses_equal_days_after_coverage_cap(self):
        period = reference_month_period("2024-04-05", "2023-11-01", "2024-03-30")
        self.assertEqual(period["kind"], "mtd")
        self.assertEqual(period["reference_date"], "2024-03-30")
        self.assertEqual(period["current"]["end"], "2024-03-29")
        self.assertEqual(period["previous"]["end"], "2024-02-29")

    def test_partial_prior_month_is_unavailable(self):
        period = reference_month_period("2024-03-31", "2024-02-04", "2024-03-31")
        self.assertIn("previous", period["reason"])

    def test_empty_filtered_prior_period_is_not_zero(self):
        period = reference_month_period("2024-03-15", "2024-01-01", "2024-03-31")
        with duckdb.connect() as connection:
            comparison = kpi_comparison_rows(connection, period,
                "select date '2024-03-05' as day, 1 as outcome", [], "day", "avg(outcome) as rate")
        self.assertIsNone(comparison)
        self.assertIn("previous period", period["reason"])
