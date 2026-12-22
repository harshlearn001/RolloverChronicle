from copy import deepcopy
from datetime import date, timedelta
from pathlib import Path
import sys
import unittest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "code"))

from rollover_engine.orchestrator import build_report_in_memory
from rollover_engine.report_validation import validate_report


LABELS = {
    "current_rollover": "ROLLOVER_SEP_2026",
    "average_rollover": "AVG_ROLL_6M",
    "current_rollover_cost": "ROLLOVER_COST_SEP_2026",
    "average_rollover_cost": "AVG_COST_6M",
    "previous_rollover": "ROLLOVER_AUG_2026",
    "previous_rollover_cost": "ROLLOVER_COST_AUG_2026",
}

HISTORY_DATES = [
    "2026-03-30",
    "2026-04-28",
    "2026-05-26",
    "2026-06-30",
    "2026-07-28",
    "2026-08-25",
]


def make_records(symbol, trade_date):
    trade = date.fromisoformat(trade_date)

    expiries = [
        trade,
        trade + timedelta(days=28),
        trade + timedelta(days=56),
    ]

    return [
        {
            "trade_date": trade_date,
            "instrument": "FUTSTK",
            "symbol": symbol,
            "instrument_id": None,
            "original_expiry": expiry.isoformat(),
            "actual_expiry": None,
            "close": close,
            "oi": oi,
            "expiry_status": "LEGACY_ORIGINAL_ONLY_UNVERIFIED",
        }
        for expiry, oi, close in zip(
            expiries,
            [100, 200, 700],
            [100.0, 102.0, 104.0],
        )
    ]


def make_batch():
    current_date = "2026-09-29"
    previous_date = "2026-08-25"

    current_cm = [{
        "trade_date": current_date,
        "isin": "INE000A01001",
        "symbol": "ABC",
        "close": 110.0,
    }]

    previous_cm = [{
        "trade_date": previous_date,
        "isin": "INE000A01001",
        "symbol": "ABC",
        "close": 100.0,
    }]

    current_fo = make_records("ABC", current_date)

    history = {
        trade_date: make_records("ABC", trade_date)
        for trade_date in HISTORY_DATES
    }

    return {
        "batch": {
            "batch_id": current_date,
            "report_trade_date": current_date,
            "previous_expiry_trade_date": previous_date,
        },
        "rules": {
            "required_history_months": 6,
            "rounding_decimals": 2,
        },
        "final_column_labels": LABELS,
        "inputs": {
            "current_cm": current_cm,
            "previous_cm": previous_cm,
            "current_fo": current_fo,
            "historical_fo": history,
            "previous_month_fo": history[previous_date],
        },
    }


class TestReportValidation(unittest.TestCase):

    def setUp(self):
        batch = make_batch()

        self.report = build_report_in_memory(
            batch,
            exceptions=set(),
        )

        self.expected_symbols = ["ABC"]

    def validate(self, report=None):
        return validate_report(
            report if report is not None else self.report,
            self.expected_symbols,
            LABELS,
            rounding_decimals=2,
        )

    def test_valid_report_passes(self):
        result = self.validate()

        self.assertTrue(
            result["valid"],
            result["errors"],
        )

    def test_missing_report_row_rejected(self):
        report = deepcopy(self.report)
        report["rows"] = []

        self.assertFalse(self.validate(report)["valid"])

    def test_duplicate_symbol_rejected(self):
        report = deepcopy(self.report)
        report["rows"].append(deepcopy(report["rows"][0]))

        self.assertFalse(self.validate(report)["valid"])

    def test_wrong_column_order_rejected(self):
        report = deepcopy(self.report)
        report["columns"] = list(reversed(report["columns"]))

        self.assertFalse(self.validate(report)["valid"])

    def test_nonfinite_numeric_value_rejected(self):
        report = deepcopy(self.report)
        report["rows"][0]["SPOT"] = float("nan")

        self.assertFalse(self.validate(report)["valid"])

    def test_wrong_diff_value_rejected(self):
        report = deepcopy(self.report)
        report["rows"][0]["DIFF"] = 10.0

        self.assertFalse(self.validate(report)["valid"])

    def test_missing_diff_with_valid_raw_diff_rejected(self):
        report = deepcopy(self.report)
        report["rows"][0]["DIFF"] = None

        self.assertFalse(self.validate(report)["valid"])

    def test_incorrect_rank_rejected(self):
        report = deepcopy(self.report)
        report["rows"][0]["RANK"] = 9

        self.assertFalse(self.validate(report)["valid"])

    def test_missing_six_month_average_rejected(self):
        report = deepcopy(self.report)
        report["rows"][0]["AVG_ROLL_6M"] = None

        self.assertFalse(self.validate(report)["valid"])

    def test_basis_null_mismatch_rejected(self):
        report = deepcopy(self.report)
        report["rows"][0]["FUTURE_PRICE"] = None

        self.assertFalse(self.validate(report)["valid"])

    def test_summary_row_count_mismatch_rejected(self):
        report = deepcopy(self.report)
        report["summary"]["report_row_count"] = 99

        self.assertFalse(self.validate(report)["valid"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
