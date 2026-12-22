from pathlib import Path
import sys
import unittest

PROJECT_CODE = Path(__file__).resolve().parents[1] / "code"
sys.path.insert(0, str(PROJECT_CODE))

from rollover_engine.calculations import (
    calculate_mom,
    eligible_contracts,
    calculate_basis,
    calculate_rollover,
    calculate_rollover_cost,
    calculate_six_month_average,
    calculate_diff,
    rank_diffs,
    values_consistent,
    validate_universe,
)


# Synthetic exception registry used only by tests.
VEDL_TEST_EXCEPTIONS = {
    ("2026-04-28", "VEDL", "ROLLOVER"),
    ("2026-04-28", "VEDL", "ROLLOVER_COST"),
}


class TestRolloverChronicleEngine(unittest.TestCase):

    def test_mom_calculation(self):
        result = calculate_mom(
            110, 100, "ISIN001", "ISIN001", "ABC", "ABC"
        )
        self.assertEqual(result["status"], "VALID")
        self.assertAlmostEqual(result["value"], 10.0)

    def test_mom_same_isin_symbol_changed(self):
        result = calculate_mom(
            110, 100, "ISIN001", "ISIN001", "NEW", "OLD"
        )
        self.assertEqual(result["status"], "VALID")
        self.assertAlmostEqual(result["value"], 10.0)

    def test_mom_same_symbol_different_isin_rejected(self):
        result = calculate_mom(
            110, 100, "ISIN002", "ISIN001", "ABC", "ABC"
        )
        self.assertEqual(result["status"], "IDENTITY_MISMATCH")
        self.assertIsNone(result["value"])

    def test_basis_uses_nearest_eligible_original_expiry(self):
        records = [
            {"original_expiry": "2026-10-27", "close": 112},
            {"original_expiry": "2026-09-29", "close": 105},
            {"original_expiry": "2026-08-25", "close": 99},
        ]
        result = calculate_basis(records, "2026-09-29", 100)
        self.assertEqual(result["status"], "VALID")
        self.assertAlmostEqual(result["value"], 5.0)
        self.assertEqual(result["selected_expiry"], "2026-09-29")

    def test_basis_requires_only_one_eligible_contract(self):
        records = [
            {"original_expiry": "2026-10-27", "close": 105}
        ]
        result = calculate_basis(records, "2026-09-29", 100)
        self.assertEqual(result["status"], "VALID")
        self.assertAlmostEqual(result["value"], 5.0)

    def test_rollover_formula(self):
        records = [
            {"symbol": "ABC", "original_expiry": "2026-09-29", "oi": 100},
            {"symbol": "ABC", "original_expiry": "2026-10-27", "oi": 200},
            {"symbol": "ABC", "original_expiry": "2026-11-24", "oi": 700},
        ]
        result = calculate_rollover(records, "ABC", "2026-09-29")
        self.assertEqual(result["status"], "VALID")
        self.assertAlmostEqual(result["value"], 90.0)

    def test_rollover_insufficient_expiries(self):
        records = [
            {"symbol": "ABC", "original_expiry": "2026-09-29", "oi": 100},
            {"symbol": "ABC", "original_expiry": "2026-10-27", "oi": 200},
        ]
        result = calculate_rollover(records, "ABC", "2026-09-29")
        self.assertEqual(result["status"], "INSUFFICIENT_EXPIRIES")
        self.assertIsNone(result["value"])

    def test_rollover_missing_oi_rejected(self):
        records = [
            {"symbol": "ABC", "original_expiry": "2026-09-29", "oi": 100},
            {"symbol": "ABC", "original_expiry": "2026-10-27", "oi": None},
            {"symbol": "ABC", "original_expiry": "2026-11-24", "oi": 700},
        ]
        result = calculate_rollover(records, "ABC", "2026-09-29")
        self.assertEqual(result["status"], "INVALID_OI")

    def test_rollover_negative_oi_rejected(self):
        records = [
            {"symbol": "ABC", "original_expiry": "2026-09-29", "oi": 100},
            {"symbol": "ABC", "original_expiry": "2026-10-27", "oi": -5},
            {"symbol": "ABC", "original_expiry": "2026-11-24", "oi": 700},
        ]
        result = calculate_rollover(records, "ABC", "2026-09-29")
        self.assertEqual(result["status"], "INVALID_OI")

    def test_rollover_zero_total_oi_rejected(self):
        records = [
            {"symbol": "ABC", "original_expiry": "2026-09-29", "oi": 0},
            {"symbol": "ABC", "original_expiry": "2026-10-27", "oi": 0},
            {"symbol": "ABC", "original_expiry": "2026-11-24", "oi": 0},
        ]
        result = calculate_rollover(records, "ABC", "2026-09-29")
        self.assertEqual(result["status"], "ZERO_TOTAL_OI")

    def test_rollover_cost_formula(self):
        records = [
            {"symbol": "ABC", "original_expiry": "2026-09-29", "close": 100},
            {"symbol": "ABC", "original_expiry": "2026-10-27", "close": 102},
        ]
        result = calculate_rollover_cost(records, "ABC", "2026-09-29")
        self.assertEqual(result["status"], "VALID")
        self.assertAlmostEqual(result["value"], 2.0)

    def test_vedl_april_rollover_excluded(self):
        records = [
            {"symbol": "VEDL", "original_expiry": "2026-04-28", "oi": 100},
            {"symbol": "VEDL", "original_expiry": "2026-05-26", "oi": 200},
            {"symbol": "VEDL", "original_expiry": "2026-06-30", "oi": 700},
        ]
        result = calculate_rollover(
            records, "VEDL", "2026-04-28",
            exceptions=VEDL_TEST_EXCEPTIONS,
        )
        self.assertEqual(result["status"], "CORPORATE_ACTION_EXCLUDED")
        self.assertIsNone(result["value"])

    def test_vedl_april_rollover_cost_excluded(self):
        records = [
            {"symbol": "VEDL", "original_expiry": "2026-04-28", "close": 100},
            {"symbol": "VEDL", "original_expiry": "2026-05-26", "close": 102},
        ]
        result = calculate_rollover_cost(
            records, "VEDL", "2026-04-28",
            exceptions=VEDL_TEST_EXCEPTIONS,
        )
        self.assertEqual(result["status"], "CORPORATE_ACTION_EXCLUDED")
        self.assertIsNone(result["value"])

    def test_vedl_september_is_not_excluded(self):
        records = [
            {"symbol": "VEDL", "original_expiry": "2026-09-29", "oi": 100},
            {"symbol": "VEDL", "original_expiry": "2026-10-27", "oi": 200},
            {"symbol": "VEDL", "original_expiry": "2026-11-24", "oi": 700},
        ]
        result = calculate_rollover(
            records, "VEDL", "2026-09-29",
            exceptions=VEDL_TEST_EXCEPTIONS,
        )
        self.assertEqual(result["status"], "VALID")

    def test_original_expiries_remain_separate(self):
        records = [
            {
                "symbol": "VEDL",
                "original_expiry": "2026-04-28",
                "actual_expiry": "2026-04-28",
                "oi": 100,
            },
            {
                "symbol": "VEDL",
                "original_expiry": "2026-05-26",
                "actual_expiry": "2026-04-29",
                "oi": 200,
            },
            {
                "symbol": "VEDL",
                "original_expiry": "2026-06-30",
                "actual_expiry": "2026-04-29",
                "oi": 700,
            },
        ]
        selected = eligible_contracts(records, "2026-04-28")
        self.assertEqual(len(selected), 3)
        self.assertEqual(
            [row["original_expiry"] for row in selected],
            ["2026-04-28", "2026-05-26", "2026-06-30"],
        )

    def test_six_month_average_requires_six_valid_observations(self):
        result = calculate_six_month_average([10, 20, 30, 40, 50, 60])
        self.assertEqual(result["status"], "VALID_6M")
        self.assertAlmostEqual(result["average_6m"], 35.0)
        self.assertEqual(result["valid_month_count"], 6)

    def test_five_month_average_is_diagnostic_only(self):
        result = calculate_six_month_average([10, 20, 30, 40, 50, None])
        self.assertEqual(result["status"], "INCOMPLETE_HISTORY")
        self.assertIsNone(result["average_6m"])
        self.assertAlmostEqual(result["available_average"], 30.0)
        self.assertEqual(result["valid_month_count"], 5)

    def test_diff_requires_six_valid_months(self):
        incomplete = calculate_six_month_average(
            [10, 20, 30, 40, 50, None]
        )
        self.assertIsNone(calculate_diff(40, incomplete))

    def test_diff_formula(self):
        average = calculate_six_month_average([10, 20, 30, 40, 50, 60])
        self.assertAlmostEqual(calculate_diff(45, average), 10.0)

    def test_rank_min_ties(self):
        ranks = rank_diffs({"AAA": 10, "BBB": 10, "CCC": 5})
        self.assertEqual(ranks, {"AAA": 1, "BBB": 1, "CCC": 3})

    def test_null_parity(self):
        self.assertTrue(values_consistent(None, None))
        self.assertFalse(values_consistent(None, 10))
        self.assertFalse(values_consistent(10, None))
        self.assertTrue(values_consistent(10, 10.005))
        self.assertFalse(values_consistent(10, 10.02))

    def test_configurable_universe_validation(self):
        self.assertTrue(
            validate_universe(
                ["AAA", "BBB", "CCC"],
                ["AAA", "BBB", "CCC"],
            )
        )
        self.assertFalse(
            validate_universe(
                ["AAA", "BBB", "CCC"],
                ["AAA", "BBB"],
            )
        )
        self.assertFalse(
            validate_universe(
                ["AAA", "BBB", "CCC"],
                ["AAA", "BBB", "BBB"],
            )
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
