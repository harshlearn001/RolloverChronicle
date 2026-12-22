import csv
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "code"))

from rollover_engine import exporter


class TestMonthlyExporter(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)

        self.config_path = (
            self.root / "code" / "config" / "batches" / "test.json"
        )
        self.config_path.parent.mkdir(parents=True)

        self.registry_path = (
            self.root / "data" / "reference"
            / "corporate_action_exceptions.json"
        )
        self.registry_path.parent.mkdir(parents=True)
        self.registry_path.write_text("{}", encoding="utf-8")

        self.engine_dir = self.root / "code" / "rollover_engine"
        self.engine_dir.mkdir(parents=True)
        (self.engine_dir / "sample.py").write_text(
            "# synthetic engine\n",
            encoding="utf-8",
        )

        self.tests_dir = self.root / "tests"
        self.tests_dir.mkdir(parents=True)
        (self.tests_dir / "sample_test.py").write_text(
            "# synthetic test\n",
            encoding="utf-8",
        )

        self.input_paths = [
            self.root / "data" / "current_cash.csv",
            self.root / "data" / "previous_cash.csv",
            self.root / "data" / "current_futures.csv",
            self.root / "data" / "history.csv",
        ]

        for index, path in enumerate(self.input_paths):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                f"SYNTHETIC_INPUT_{index}\n",
                encoding="utf-8",
            )

        self.config = {
            "schema_version": 1,
            "project": "RolloverChronicle",
            "batch": {
                "batch_id": "2099-01-27",
                "purpose": "TEST",
                "report_trade_date": "2099-01-27",
                "previous_expiry_trade_date": "2098-12-29",
                "report_month": "2099-01",
                "previous_month": "2098-12",
            },
            "calculation_rules": {
                "instrument": "FUTSTK",
                "required_history_months": 6,
                "rollover_expiries": 3,
                "rank_method": "min",
                "rounding_decimals": 2,
            },
            "inputs": {
                "current_cash": "data/current_cash.csv",
                "previous_cash": "data/previous_cash.csv",
                "current_futures": "data/current_futures.csv",
            },
            "historical_fo_snapshots": [
                {
                    "month": "2098-12",
                    "trade_date": "2098-12-29",
                    "file": "data/history.csv",
                }
            ],
            "outputs": {
                "features_dir": "reports/monthly",
                "final_report": "reports/monthly/report.csv",
            },
            "final_column_labels": {
                "current_rollover": "CURRENT",
                "average_rollover": "AVG_ROLL_6M",
            },
            "input_status": "TEST_INPUTS",
        }

        self.write_config()

        self.report = {
            "columns": ["SYMBOL", "VALUE", "RANK"],
            "rows": [
                {
                    "SYMBOL": "ABC",
                    "VALUE": 1.234,
                    "RANK": 1,
                },
                {
                    "SYMBOL": "XYZ",
                    "VALUE": None,
                    "RANK": None,
                },
            ],
            "summary": {},
            "diagnostics": {},
        }

        self.validation = {
            "valid": True,
            "checks_passed": 10,
            "errors": [],
        }

        self.audit = {
            "status": "INPUTS_VALIDATED",
            "current_cm_rows": 10,
            "previous_cm_rows": 9,
            "current_fo_rows": 2,
            "current_fo_symbols": 2,
            "historical_snapshots": 1,
            "historical_fo_rows": 2,
            "previous_isin_matches": 2,
            "current_fo_missing_from_current_cm": 0,
            "missing_previous_identity_count": 0,
            "symbol_rename_count": 0,
        }

        self.preview = self.make_preview()

        self.test_evidence = {
            "framework": "unittest",
            "last_observed_suite_result": "PASS",
            "last_observed_test_count": 100,
            "note": "Synthetic exporter unit-test fixture.",
        }

    def tearDown(self):
        self.temp_dir.cleanup()

    @property
    def report_path(self):
        return self.root / "reports" / "monthly" / "report.csv"

    @property
    def manifest_path(self):
        return (
            self.root / "reports" / "monthly"
            / "run_manifest_20990127.json"
        )

    def write_config(self):
        self.config_path.write_text(
            json.dumps(self.config, indent=2),
            encoding="utf-8",
        )

    def make_preview(self, validation=None, status="PREVIEW_VALIDATED"):
        return {
            "status": status,
            "batch_id": "2099-01-27",
            "report_date": "2099-01-27",
            "input_audit": dict(self.audit),
            "report": self.report,
            "validation": (
                validation if validation is not None
                else dict(self.validation)
            ),
            "output_path": str(self.report_path),
            "output_exists": False,
            "files_written": 0,
            "exception_registry_path": str(self.registry_path),
            "exception_count": 0,
        }

    def call_export(self, preview=None, test_evidence=None):
        actual_preview = (
            preview if preview is not None else self.make_preview()
        )

        evidence = (
            test_evidence
            if test_evidence is not None
            else self.test_evidence
        )

        with patch.object(
            exporter,
            "run_batch_preview",
            return_value=actual_preview,
        ) as preview_mock:

            with patch.object(
                exporter,
                "load_exception_registry",
                return_value=set(),
            ):
                result = exporter.export_batch_report(
                    self.config_path,
                    project_root=self.root,
                    exception_registry_path=self.registry_path,
                    test_evidence=evidence,
                )

        return result, preview_mock

    def test_successful_export_creates_csv_and_manifest(self):
        result, preview_mock = self.call_export()

        self.assertEqual(result["status"], "EXPORTED")
        self.assertEqual(result["files_written"], 2)
        self.assertTrue(self.report_path.is_file())
        self.assertTrue(self.manifest_path.is_file())
        preview_mock.assert_called_once()

        with self.report_path.open(
            "r",
            encoding="utf-8-sig",
            newline="",
        ) as handle:
            reader = csv.DictReader(handle)
            self.assertEqual(
                reader.fieldnames,
                ["SYMBOL", "VALUE", "RANK"],
            )
            rows = list(reader)

        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["VALUE"], "1.23")
        self.assertEqual(rows[0]["RANK"], "1")
        self.assertEqual(rows[1]["VALUE"], "")
        self.assertEqual(rows[1]["RANK"], "")

        manifest = json.loads(
            self.manifest_path.read_text(encoding="utf-8")
        )

        self.assertEqual(
            manifest["batch"]["batch_id"],
            "2099-01-27",
        )
        self.assertEqual(
            manifest["output_report"]["row_count"],
            2,
        )
        self.assertEqual(
            manifest["output_report"]["column_count"],
            3,
        )
        self.assertEqual(
            manifest["test_evidence"]["last_observed_test_count"],
            100,
        )
        self.assertEqual(
            manifest["output_report"]["sha256"],
            hashlib.sha256(self.report_path.read_bytes()).hexdigest(),
        )

    def test_missing_test_evidence_rejected(self):
        with patch.object(exporter, "run_batch_preview") as preview_mock:
            with self.assertRaisesRegex(ValueError, "test_evidence"):
                exporter.export_batch_report(
                    self.config_path,
                    project_root=self.root,
                    exception_registry_path=self.registry_path,
                )

        preview_mock.assert_not_called()
        self.assertFalse(self.report_path.exists())
        self.assertFalse(self.manifest_path.exists())

    def test_failed_test_evidence_rejected(self):
        evidence = dict(self.test_evidence)
        evidence["last_observed_suite_result"] = "FAIL"

        with patch.object(exporter, "run_batch_preview") as preview_mock:
            with self.assertRaisesRegex(ValueError, "PASS"):
                exporter.export_batch_report(
                    self.config_path,
                    project_root=self.root,
                    exception_registry_path=self.registry_path,
                    test_evidence=evidence,
                )

        preview_mock.assert_not_called()

    def test_invalid_test_count_rejected(self):
        evidence = dict(self.test_evidence)
        evidence["last_observed_test_count"] = 0

        with self.assertRaisesRegex(ValueError, "positive integer"):
            self.call_export(test_evidence=evidence)

        self.assertFalse(self.report_path.exists())

    def test_failed_report_validation_writes_nothing(self):
        invalid = {
            "valid": False,
            "checks_passed": 8,
            "errors": ["Synthetic validation failure"],
        }

        with patch.object(
            exporter,
            "run_batch_preview",
            return_value=self.make_preview(validation=invalid),
        ):
            with patch.object(
                exporter,
                "load_exception_registry",
                return_value=set(),
            ):
                with self.assertRaisesRegex(ValueError, "did not pass"):
                    exporter.export_batch_report(
                        self.config_path,
                        project_root=self.root,
                        exception_registry_path=self.registry_path,
                        test_evidence=self.test_evidence,
                    )

        self.assertFalse(self.report_path.exists())
        self.assertFalse(self.manifest_path.exists())
        self.assertFalse(self.report_path.parent.exists())

    def test_nonvalidated_preview_rejected(self):
        bad_preview = self.make_preview(
            status="VALIDATION_FAILED"
        )

        with self.assertRaisesRegex(ValueError, "not valid"):
            with patch.object(
                exporter,
                "run_batch_preview",
                return_value=bad_preview,
            ):
                with patch.object(
                    exporter,
                    "load_exception_registry",
                    return_value=set(),
                ):
                    exporter.export_batch_report(
                        self.config_path,
                        project_root=self.root,
                        exception_registry_path=self.registry_path,
                        test_evidence=self.test_evidence,
                    )

        self.assertFalse(self.report_path.exists())

    def test_existing_report_is_preserved(self):
        self.report_path.parent.mkdir(parents=True)
        self.report_path.write_bytes(b"ORIGINAL_REPORT")

        with patch.object(exporter, "run_batch_preview") as preview_mock:
            with self.assertRaises(FileExistsError):
                exporter.export_batch_report(
                    self.config_path,
                    project_root=self.root,
                    exception_registry_path=self.registry_path,
                    test_evidence=self.test_evidence,
                )

        preview_mock.assert_not_called()
        self.assertEqual(
            self.report_path.read_bytes(),
            b"ORIGINAL_REPORT",
        )

    def test_existing_manifest_is_preserved(self):
        self.manifest_path.parent.mkdir(parents=True)
        self.manifest_path.write_bytes(b"ORIGINAL_MANIFEST")

        with patch.object(exporter, "run_batch_preview") as preview_mock:
            with self.assertRaises(FileExistsError):
                exporter.export_batch_report(
                    self.config_path,
                    project_root=self.root,
                    exception_registry_path=self.registry_path,
                    test_evidence=self.test_evidence,
                )

        preview_mock.assert_not_called()
        self.assertEqual(
            self.manifest_path.read_bytes(),
            b"ORIGINAL_MANIFEST",
        )

    def test_output_path_escape_rejected(self):
        self.config["outputs"]["final_report"] = (
            "../outside/report.csv"
        )
        self.write_config()

        with patch.object(exporter, "run_batch_preview") as preview_mock:
            with self.assertRaisesRegex(ValueError, "escapes"):
                exporter.export_batch_report(
                    self.config_path,
                    project_root=self.root,
                    exception_registry_path=self.registry_path,
                    test_evidence=self.test_evidence,
                )

        preview_mock.assert_not_called()

    def test_source_change_during_preview_blocks_export(self):
        def mutate_source(*args, **kwargs):
            self.input_paths[0].write_text(
                "CHANGED_DURING_PREVIEW\n",
                encoding="utf-8",
            )
            return self.make_preview()

        with patch.object(
            exporter,
            "run_batch_preview",
            side_effect=mutate_source,
        ):
            with patch.object(
                exporter,
                "load_exception_registry",
                return_value=set(),
            ):
                with self.assertRaisesRegex(
                    RuntimeError,
                    "source changed",
                ):
                    exporter.export_batch_report(
                        self.config_path,
                        project_root=self.root,
                        exception_registry_path=self.registry_path,
                        test_evidence=self.test_evidence,
                    )

        self.assertFalse(self.report_path.exists())
        self.assertFalse(self.manifest_path.exists())

    def test_publication_failure_rolls_back_first_file(self):
        real_link = os.link
        calls = {"count": 0}

        def fail_second_link(source, destination):
            calls["count"] += 1

            if calls["count"] == 2:
                raise OSError("Synthetic second-publication failure")

            return real_link(source, destination)

        with patch.object(
            exporter.os,
            "link",
            side_effect=fail_second_link,
        ):
            with self.assertRaisesRegex(
                OSError,
                "second-publication failure",
            ):
                self.call_export()

        self.assertEqual(calls["count"], 2)
        self.assertFalse(self.report_path.exists())
        self.assertFalse(self.manifest_path.exists())

    def test_nonfinite_csv_value_is_rejected(self):
        report = {
            "columns": ["SYMBOL", "VALUE"],
            "rows": [
                {"SYMBOL": "ABC", "VALUE": float("nan")}
            ],
        }

        with self.assertRaisesRegex(ValueError, "Non-finite"):
            exporter._build_csv_bytes(report, 2)

    def test_duplicate_symbols_are_rejected(self):
        report = {
            "columns": ["SYMBOL", "VALUE", "RANK"],
            "rows": [
                {"SYMBOL": "ABC", "VALUE": 1.0, "RANK": 1},
                {"SYMBOL": "ABC", "VALUE": 2.0, "RANK": 2},
            ],
        }

        csv_bytes, columns, rows = exporter._build_csv_bytes(
            report,
            2,
        )

        self.assertEqual(len(rows), 2)

        with self.assertRaisesRegex(ValueError, "duplicate SYMBOL"):
            with patch.object(
                exporter,
                "run_batch_preview",
                return_value=self.make_preview(),
            ):
                with patch.object(
                    exporter,
                    "load_exception_registry",
                    return_value=set(),
                ):
                    self.report["rows"] = report["rows"]
                    exporter.export_batch_report(
                        self.config_path,
                        project_root=self.root,
                        exception_registry_path=self.registry_path,
                        test_evidence=self.test_evidence,
                    )


if __name__ == "__main__":
    unittest.main(verbosity=2)
