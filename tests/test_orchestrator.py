from datetime import date, timedelta
from pathlib import Path
import sys
import unittest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "code"))

from rollover_engine.orchestrator import build_report_in_memory


HISTORY_DATES = [
    "2026-03-30",
    "2026-04-28",
    "2026-05-26",
    "2026-06-30",
    "2026-07-28",
    "2026-08-25",
]

EXCEPTIONS = {
    ("2026-04-28", "VEDL", "ROLLOVER"),
    ("2026-04-28", "VEDL", "ROLLOVER_COST"),
}

LABELS = {
    "current_rollover": "ROLLOVER_SEP_2026",
    "average_rollover": "AVG_ROLL_6M",
    "current_rollover_cost": "ROLLOVER_COST_SEP_2026",
    "average_rollover_cost": "AVG_COST_6M",
    "previous_rollover": "ROLLOVER_AUG_2026",
    "previous_rollover_cost": "ROLLOVER_COST_AUG_2026",
}


def make_fo_records(symbol, trade_date, oi_values):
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
            oi_values,
            [100.0, 102.0, 104.0],
        )
    ]


def make_synthetic_batch(symbol_settings):
    current_date = "2026-09-29"
    previous_date = "2026-08-25"

    current_cm = []
    previous_cm = []
    current_fo = []
    historical_fo = {}

    for symbol, settings in symbol_settings.items():

        isin = settings["isin"]

        current_cm.append({
            "trade_date": current_date,
            "isin": isin,
            "symbol": symbol,
            "close": 110.0,
        })

        previous_cm.append({
            "trade_date": previous_date,
            "isin": isin,
            "symbol": settings.get(
                "previous_symbol",
                symbol,
            ),
            "close": 100.0,
        })

        current_fo.extend(
            make_fo_records(
                symbol,
                current_date,
                settings["current_oi"],
            )
        )

    for trade_date in HISTORY_DATES:
        historical_fo[trade_date] = []

        for symbol, settings in symbol_settings.items():
            oi_values = settings.get(
                "historical_oi",
                [100, 200, 700],
            )

            historical_fo[trade_date].extend(
                make_fo_records(
                    symbol,
                    trade_date,
                    oi_values,
                )
            )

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
            "historical_fo": historical_fo,
            "previous_month_fo": historical_fo[previous_date],
        },
    }


class TestCalculationOrchestrator(unittest.TestCase):

    def test_report_has_thirteen_columns_and_correct_universe(self):
        batch = make_synthetic_batch({
            "AAA": {
                "isin": "INE000A01001",
                "current_oi": [100, 200, 700],
            },
            "BBB": {
                "isin": "INE000B01001",
                "current_oi": [300, 200, 500],
            },
        })

        result = build_report_in_memory(
            batch,
            exceptions=EXCEPTIONS,
        )

        self.assertEqual(len(result["columns"]), 13)
        self.assertEqual(len(result["rows"]), 2)

        self.assertEqual(
            [row["SYMBOL"] for row in result["rows"]],
            ["AAA", "BBB"],
        )

        self.assertEqual(
            result["summary"]["status"],
            "CALCULATED_IN_MEMORY",
        )

        self.assertEqual(
            result["summary"]["files_written"],
            0,
        )

    def test_main_financial_formulas(self):
        batch = make_synthetic_batch({
            "AAA": {
                "isin": "INE000A01001",
                "current_oi": [100, 200, 700],
                "historical_oi": [100, 200, 700],
            },
        })

        result = build_report_in_memory(
            batch,
            exceptions=EXCEPTIONS,
        )

        row = result["rows"][0]

        self.assertAlmostEqual(row["SPOT"], 110.0)
        self.assertAlmostEqual(row["M_O_M"], 10.0)
        self.assertAlmostEqual(row["FUTURE_PRICE"], 100.0)
        self.assertAlmostEqual(row["BASIS"], -10.0)
        self.assertAlmostEqual(row["ROLLOVER_SEP_2026"], 90.0)
        self.assertAlmostEqual(row["AVG_ROLL_6M"], 90.0)
        self.assertAlmostEqual(row["ROLLOVER_COST_SEP_2026"], 2.0)
        self.assertAlmostEqual(row["AVG_COST_6M"], 2.0)
        self.assertAlmostEqual(row["ROLLOVER_AUG_2026"], 90.0)
        self.assertAlmostEqual(row["ROLLOVER_COST_AUG_2026"], 2.0)
        self.assertAlmostEqual(row["DIFF"], 0.0)
        self.assertEqual(row["RANK"], 1)

    def test_isin_match_allows_previous_symbol_rename(self):
        batch = make_synthetic_batch({
            "AAA": {
                "isin": "INE000A01001",
                "previous_symbol": "OLD_AAA",
                "current_oi": [100, 200, 700],
            },
        })

        result = build_report_in_memory(
            batch,
            exceptions=EXCEPTIONS,
        )

        self.assertAlmostEqual(
            result["rows"][0]["M_O_M"],
            10.0,
        )

        self.assertEqual(
            result["diagnostics"]["AAA"]["mom_status"],
            "VALID",
        )

    def test_vedl_april_exception_blocks_six_month_average(self):
        batch = make_synthetic_batch({
            "VEDL": {
                "isin": "INE205A01025",
                "current_oi": [100, 200, 700],
                "historical_oi": [100, 200, 700],
            },
        })

        result = build_report_in_memory(
            batch,
            exceptions=EXCEPTIONS,
        )

        row = result["rows"][0]
        diagnostic = result["diagnostics"]["VEDL"]

        self.assertEqual(
            diagnostic["historical_rollover_statuses"][1],
            "CORPORATE_ACTION_EXCLUDED",
        )

        self.assertEqual(
            diagnostic["historical_cost_statuses"][1],
            "CORPORATE_ACTION_EXCLUDED",
        )

        self.assertIsNone(row["AVG_ROLL_6M"])
        self.assertIsNone(row["AVG_COST_6M"])
        self.assertIsNone(row["DIFF"])
        self.assertIsNone(row["RANK"])

    def test_rank_uses_descending_diff_and_min_ties(self):
        batch = make_synthetic_batch({
            "AAA": {
                "isin": "INE000A01001",
                "current_oi": [100, 200, 700],
                "historical_oi": [200, 200, 600],
            },
            "BBB": {
                "isin": "INE000B01001",
                "current_oi": [100, 200, 700],
                "historical_oi": [200, 200, 600],
            },
            "CCC": {
                "isin": "INE000C01001",
                "current_oi": [300, 200, 500],
                "historical_oi": [100, 200, 700],
            },
        })

        result = build_report_in_memory(
            batch,
            exceptions=EXCEPTIONS,
        )

        rows = {
            row["SYMBOL"]: row for row in result["rows"]
        }

        self.assertEqual(rows["AAA"]["RANK"], 1)
        self.assertEqual(rows["BBB"]["RANK"], 1)
        self.assertEqual(rows["CCC"]["RANK"], 3)

        self.assertAlmostEqual(rows["AAA"]["DIFF"], 10.0)
        self.assertAlmostEqual(rows["BBB"]["DIFF"], 10.0)
        self.assertAlmostEqual(rows["CCC"]["DIFF"], -20.0)

    def test_missing_current_cash_symbol_rejected(self):
        batch = make_synthetic_batch({
            "AAA": {
                "isin": "INE000A01001",
                "current_oi": [100, 200, 700],
            },
        })

        batch["inputs"]["current_cm"] = []

        with self.assertRaises(ValueError):
            build_report_in_memory(
                batch,
                exceptions=EXCEPTIONS,
            )

    def test_final_report_universe_is_complete(self):
        batch = make_synthetic_batch({
            "AAA": {
                "isin": "INE000A01001",
                "current_oi": [100, 200, 700],
            },
            "BBB": {
                "isin": "INE000B01001",
                "current_oi": [100, 200, 700],
            },
            "CCC": {
                "isin": "INE000C01001",
                "current_oi": [100, 200, 700],
            },
        })

        result = build_report_in_memory(
            batch,
            exceptions=EXCEPTIONS,
        )

        self.assertEqual(
            result["summary"]["symbol_count"],
            3,
        )

        self.assertEqual(
            result["summary"]["report_row_count"],
            3,
        )

        self.assertEqual(
            {row["SYMBOL"] for row in result["rows"]},
            {"AAA", "BBB", "CCC"},
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
