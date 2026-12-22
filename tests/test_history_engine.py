from datetime import date, timedelta
from pathlib import Path
import sys
import unittest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "code"))

from rollover_engine.history import calculate_historical_metric
from rollover_engine.exceptions import load_exception_registry


REGISTRY_PATH = (
    PROJECT_ROOT
    / "data"
    / "reference"
    / "corporate_action_exceptions.json"
)

HISTORY_DATES = [
    "2026-03-30",
    "2026-04-28",
    "2026-05-26",
    "2026-06-30",
    "2026-07-28",
    "2026-08-25",
]


def make_synthetic_records(symbol, trade_date):
    """Create three synthetic expiries for one symbol and date."""

    trade_date = date.fromisoformat(trade_date)

    expiries = [
        trade_date,
        trade_date + timedelta(days=28),
        trade_date + timedelta(days=56),
    ]

    open_interest = [100, 200, 700]
    close_prices = [100, 102, 104]

    return [
        {
            "symbol": symbol,
            "original_expiry": expiry.isoformat(),
            "actual_expiry": expiry.isoformat(),
            "oi": oi,
            "close": close,
        }
        for expiry, oi, close in zip(
            expiries,
            open_interest,
            close_prices,
        )
    ]


def make_synthetic_snapshots(symbol, dates):
    return {
        trade_date: make_synthetic_records(symbol, trade_date)
        for trade_date in dates
    }


class TestHistoricalEngine(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.exceptions = load_exception_registry(REGISTRY_PATH)

    def test_six_month_rollover_average(self):
        snapshots = make_synthetic_snapshots(
            "ABC",
            HISTORY_DATES,
        )

        result = calculate_historical_metric(
            "ABC",
            snapshots,
            HISTORY_DATES,
            "ROLLOVER",
        )

        self.assertEqual(
            result["average"]["status"],
            "VALID_6M",
        )
        self.assertEqual(
            result["average"]["valid_month_count"],
            6,
        )
        self.assertAlmostEqual(
            result["average"]["average_6m"],
            90.0,
        )

    def test_six_month_rollover_cost_average(self):
        snapshots = make_synthetic_snapshots(
            "ABC",
            HISTORY_DATES,
        )

        result = calculate_historical_metric(
            "ABC",
            snapshots,
            HISTORY_DATES,
            "ROLLOVER_COST",
        )

        self.assertEqual(
            result["average"]["status"],
            "VALID_6M",
        )
        self.assertEqual(
            result["average"]["valid_month_count"],
            6,
        )
        self.assertAlmostEqual(
            result["average"]["average_6m"],
            2.0,
        )

    def test_vedl_april_exclusion_leaves_five_rollover_observations(self):
        snapshots = make_synthetic_snapshots(
            "VEDL",
            HISTORY_DATES,
        )

        result = calculate_historical_metric(
            "VEDL",
            snapshots,
            HISTORY_DATES,
            "ROLLOVER",
            exceptions=self.exceptions,
        )

        april_result = next(
            item for item in result["monthly_results"]
            if item["trade_date"] == "2026-04-28"
        )

        self.assertEqual(
            april_result["status"],
            "CORPORATE_ACTION_EXCLUDED",
        )

        self.assertIsNone(april_result["value"])

        self.assertEqual(
            result["average"]["valid_month_count"],
            5,
        )

        self.assertEqual(
            result["average"]["status"],
            "INCOMPLETE_HISTORY",
        )

        self.assertIsNone(
            result["average"]["average_6m"]
        )

        self.assertAlmostEqual(
            result["average"]["available_average"],
            90.0,
        )

    def test_vedl_april_exclusion_leaves_five_cost_observations(self):
        snapshots = make_synthetic_snapshots(
            "VEDL",
            HISTORY_DATES,
        )

        result = calculate_historical_metric(
            "VEDL",
            snapshots,
            HISTORY_DATES,
            "ROLLOVER_COST",
            exceptions=self.exceptions,
        )

        april_result = next(
            item for item in result["monthly_results"]
            if item["trade_date"] == "2026-04-28"
        )

        self.assertEqual(
            april_result["status"],
            "CORPORATE_ACTION_EXCLUDED",
        )

        self.assertIsNone(april_result["value"])

        self.assertEqual(
            result["average"]["valid_month_count"],
            5,
        )

        self.assertEqual(
            result["average"]["status"],
            "INCOMPLETE_HISTORY",
        )

        self.assertIsNone(
            result["average"]["average_6m"]
        )

        self.assertAlmostEqual(
            result["average"]["available_average"],
            2.0,
        )

    def test_missing_historical_snapshot_prevents_six_month_average(self):
        snapshots = make_synthetic_snapshots(
            "ABC",
            HISTORY_DATES,
        )

        del snapshots["2026-06-30"]

        result = calculate_historical_metric(
            "ABC",
            snapshots,
            HISTORY_DATES,
            "ROLLOVER",
        )

        missing_result = next(
            item for item in result["monthly_results"]
            if item["trade_date"] == "2026-06-30"
        )

        self.assertEqual(
            missing_result["status"],
            "MISSING_SNAPSHOT",
        )

        self.assertEqual(
            result["average"]["valid_month_count"],
            5,
        )

        self.assertIsNone(
            result["average"]["average_6m"]
        )

    def test_symbol_absent_from_all_history_snapshots(self):
        snapshots = make_synthetic_snapshots(
            "ABC",
            HISTORY_DATES,
        )

        result = calculate_historical_metric(
            "XYZ",
            snapshots,
            HISTORY_DATES,
            "ROLLOVER",
        )

        self.assertEqual(
            result["average"]["valid_month_count"],
            0,
        )

        self.assertEqual(
            result["average"]["status"],
            "INCOMPLETE_HISTORY",
        )

        self.assertIsNone(
            result["average"]["average_6m"]
        )

        self.assertTrue(
            all(
                item["status"] == "NOT_IN_SNAPSHOT"
                for item in result["monthly_results"]
            )
        )

        self.assertTrue(
            all(
                item["value"] is None
                for item in result["monthly_results"]
            )
        )

    def test_wrong_number_of_history_dates_rejected(self):
        snapshots = make_synthetic_snapshots(
            "ABC",
            HISTORY_DATES,
        )

        with self.assertRaises(ValueError):
            calculate_historical_metric(
                "ABC",
                snapshots,
                HISTORY_DATES[:5],
                "ROLLOVER",
            )

    def test_duplicate_history_dates_rejected(self):
        invalid_dates = HISTORY_DATES.copy()
        invalid_dates[5] = invalid_dates[4]

        snapshots = make_synthetic_snapshots(
            "ABC",
            HISTORY_DATES,
        )

        with self.assertRaises(ValueError):
            calculate_historical_metric(
                "ABC",
                snapshots,
                invalid_dates,
                "ROLLOVER",
            )

    def test_non_chronological_history_dates_rejected(self):
        invalid_dates = HISTORY_DATES.copy()
        invalid_dates[0], invalid_dates[1] = (
            invalid_dates[1],
            invalid_dates[0],
        )

        snapshots = make_synthetic_snapshots(
            "ABC",
            HISTORY_DATES,
        )

        with self.assertRaises(ValueError):
            calculate_historical_metric(
                "ABC",
                snapshots,
                invalid_dates,
                "ROLLOVER",
            )

    def test_unsupported_metric_rejected(self):
        snapshots = make_synthetic_snapshots(
            "ABC",
            HISTORY_DATES,
        )

        with self.assertRaises(ValueError):
            calculate_historical_metric(
                "ABC",
                snapshots,
                HISTORY_DATES,
                "UNKNOWN_METRIC",
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
