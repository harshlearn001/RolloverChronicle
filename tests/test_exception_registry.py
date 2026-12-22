from pathlib import Path
import sys
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROJECT_CODE = PROJECT_ROOT / "code"
sys.path.insert(0, str(PROJECT_CODE))

from rollover_engine.calculations import (
    calculate_rollover,
    calculate_rollover_cost,
)

from rollover_engine.exceptions import (
    load_exception_registry,
    parse_exception_registry,
)


REGISTRY_PATH = (
    PROJECT_ROOT
    / "data"
    / "reference"
    / "corporate_action_exceptions.json"
)


class TestExceptionRegistry(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.exceptions = load_exception_registry(REGISTRY_PATH)

    def test_registry_contains_both_vedl_metrics(self):
        self.assertIn(
            ("2026-04-28", "VEDL", "ROLLOVER"),
            self.exceptions,
        )
        self.assertIn(
            ("2026-04-28", "VEDL", "ROLLOVER_COST"),
            self.exceptions,
        )

    def test_vedl_april_rollover_is_excluded_by_registry(self):
        records = [
            {"symbol": "VEDL", "original_expiry": "2026-04-28", "oi": 100},
            {"symbol": "VEDL", "original_expiry": "2026-05-26", "oi": 200},
            {"symbol": "VEDL", "original_expiry": "2026-06-30", "oi": 700},
        ]

        result = calculate_rollover(
            records,
            "VEDL",
            "2026-04-28",
            exceptions=self.exceptions,
        )

        self.assertEqual(
            result["status"],
            "CORPORATE_ACTION_EXCLUDED",
        )
        self.assertIsNone(result["value"])

    def test_vedl_april_rollover_cost_is_excluded_by_registry(self):
        records = [
            {"symbol": "VEDL", "original_expiry": "2026-04-28", "close": 100},
            {"symbol": "VEDL", "original_expiry": "2026-05-26", "close": 102},
        ]

        result = calculate_rollover_cost(
            records,
            "VEDL",
            "2026-04-28",
            exceptions=self.exceptions,
        )

        self.assertEqual(
            result["status"],
            "CORPORATE_ACTION_EXCLUDED",
        )
        self.assertIsNone(result["value"])

    def test_vedl_september_is_not_excluded(self):
        records = [
            {"symbol": "VEDL", "original_expiry": "2026-09-29", "oi": 100},
            {"symbol": "VEDL", "original_expiry": "2026-10-27", "oi": 200},
            {"symbol": "VEDL", "original_expiry": "2026-11-24", "oi": 700},
        ]

        result = calculate_rollover(
            records,
            "VEDL",
            "2026-09-29",
            exceptions=self.exceptions,
        )

        self.assertEqual(result["status"], "VALID")

    def test_registry_rejects_unsupported_metric(self):
        invalid_data = {
            "schema_version": 1,
            "records": [{
                "record_id": "TEST_001",
                "symbol": "ABC",
                "trade_date": "2026-04-28",
                "affected_metrics": ["UNKNOWN_METRIC"],
                "status": "CORPORATE_ACTION_EXCLUDED",
                "reason": "Synthetic test",
                "source_documents": [{
                    "issuer": "Test",
                    "document_number": "TEST",
                    "published_date": "2026-04-22",
                }],
            }],
        }

        with self.assertRaises(ValueError):
            parse_exception_registry(invalid_data)

    def test_registry_rejects_duplicate_record_id(self):
        record = {
            "record_id": "TEST_001",
            "symbol": "ABC",
            "trade_date": "2026-04-28",
            "affected_metrics": ["ROLLOVER"],
            "status": "CORPORATE_ACTION_EXCLUDED",
            "reason": "Synthetic test",
            "source_documents": [{
                "issuer": "Test",
                "document_number": "TEST",
                "published_date": "2026-04-22",
            }],
        }

        invalid_data = {
            "schema_version": 1,
            "records": [record, dict(record)],
        }

        with self.assertRaises(ValueError):
            parse_exception_registry(invalid_data)

    def test_registry_rejects_missing_source_documents(self):
        invalid_data = {
            "schema_version": 1,
            "records": [{
                "record_id": "TEST_002",
                "symbol": "ABC",
                "trade_date": "2026-04-28",
                "affected_metrics": ["ROLLOVER"],
                "status": "CORPORATE_ACTION_EXCLUDED",
                "reason": "Synthetic test",
                "source_documents": [],
            }],
        }

        with self.assertRaises(ValueError):
            parse_exception_registry(invalid_data)


if __name__ == "__main__":
    unittest.main(verbosity=2)
