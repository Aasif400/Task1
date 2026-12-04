import tempfile
import unittest
from pathlib import Path

from app import filtered_records, load_records, summarize


DATA = Path(__file__).parent / "data" / "service-usage.json"


class UsageDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows, cls.quality = load_records(DATA)

    def test_real_dataset_rough_edges_are_handled(self):
        self.assertEqual(len(self.rows), 240)
        self.assertEqual(self.quality["duplicates_removed"], 1)
        self.assertEqual(self.quality["service_names_normalized"], 1)
        self.assertEqual(self.quality["missing_latency"], 2)
        self.assertEqual(self.quality["negative_cost_rows"], 1)
        self.assertEqual(len({r["service"] for r in self.rows}), 8)
        self.assertTrue(all(r["service"] != "Payments-API" for r in self.rows))

    def test_cost_outlier_is_flagged_and_excluded_from_spend(self):
        negative = [r for r in self.rows if r["cost_anomaly"]]
        self.assertEqual(len(negative), 1)
        self.assertEqual(negative[0]["service"], "search")
        result = summarize(self.rows)
        expected = round(sum(r["cost_usd"] for r in self.rows if r["cost_usd"] > 0), 2)
        self.assertEqual(result["spend"], expected)

    def test_service_and_date_filters_are_applied(self):
        rows = filtered_records(self.rows, {"service": ["PAYMENTS-API"],
                                            "start": ["2026-10-12"], "end": ["2026-10-12"]})
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["service"], "payments-api")

    def test_invalid_date_range_is_rejected(self):
        with self.assertRaises(ValueError):
            filtered_records(self.rows, {"start": ["2026-10-20"], "end": ["2026-10-10"]})

    def test_missing_latency_does_not_break_aggregate(self):
        result = summarize(self.rows)
        self.assertIsNotNone(result["p95_ms"])
        self.assertEqual(result["latency_samples"], 238)


if __name__ == "__main__":
    unittest.main()
