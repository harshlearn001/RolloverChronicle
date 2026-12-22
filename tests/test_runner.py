import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "code"))

from rollover_engine import runner


class TestMonthlyRunner(unittest.TestCase):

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

        self.batch_result = {
            "batch": {
                "batch_id": "2099-01-27",
                "report_trade_date": "2099-01-27",
            },
            "rules": {
                "rounding_decimals": 2,
            },
            "inputs": {
                "current_fo": [
                    {"symbol": "ABC"},
                    {"symbol": "XYZ"},
                ],
            },
            "audit": {
                "status": "INPUTS_VALIDATED",
            },
            "final_column_labels": {
                "current_rollover": "CURRENT",
            },
        }

        self.report = {
            "columns": ["SYMBOL"],
            "rows": [{"SYMBOL": "ABC"}, {"SYMBOL": "XYZ"}],
        }

        self.valid_validation = {
            "valid": True,
            "checks_passed": 10,
            "errors": [],
        }

        self.invalid_validation = {
            "valid": False,
            "checks_passed": 8,
            "errors": ["Synthetic validation failure"],
        }

    def tearDown(self):
        self.temp_dir.cleanup()

    def write_config(self, output_path):
        self.config_path.write_text(
            json.dumps({
                "outputs": {
                    "final_report": output_path,
                }
            }),
            encoding="utf-8",
        )

    def run_with_mocks(self, validation_result):
        with patch.object(
            runner,
            "load_batch_inputs",
            return_value=self.batch_result,
        ) as mock_loader:

            with patch.object(
                runner,
                "load_exception_registry",
                return_value={
                    ("2099-01-27", "ABC", "ROLLOVER"),
                },
            ) as mock_exceptions:

                with patch.object(
                    runner,
                    "build_report_in_memory",
                    return_value=self.report,
                ) as mock_builder:

                    with patch.object(
                        runner,
                        "validate_report",
                        return_value=validation_result,
                    ) as mock_validator:

                        result = runner.run_batch_preview(
                            self.config_path,
                            project_root=self.root,
                            exception_registry_path=self.registry_path,
                        )

        return (
            result,
            mock_loader,
            mock_exceptions,
            mock_builder,
            mock_validator,
        )

    def test_valid_preview_writes_no_files(self):
        self.write_config("reports/monthly/report.csv")

        result, loader, exceptions, builder, validator = (
            self.run_with_mocks(self.valid_validation)
        )

        expected_output = self.root / "reports" / "monthly" / "report.csv"

        self.assertEqual(result["status"], "PREVIEW_VALIDATED")
        self.assertTrue(result["validation"]["valid"])
        self.assertEqual(result["files_written"], 0)
        self.assertFalse(result["output_exists"])
        self.assertFalse(expected_output.exists())
        self.assertFalse(expected_output.parent.exists())

        loader.assert_called_once()
        exceptions.assert_called_once()
        builder.assert_called_once()
        validator.assert_called_once()

        self.assertEqual(result["exception_count"], 1)
        self.assertEqual(
            result["input_audit"]["status"],
            "INPUTS_VALIDATED",
        )

    def test_failed_validation_writes_no_files(self):
        self.write_config("reports/monthly/failed.csv")

        result, _, _, _, _ = self.run_with_mocks(
            self.invalid_validation
        )

        expected_output = self.root / "reports" / "monthly" / "failed.csv"

        self.assertEqual(result["status"], "VALIDATION_FAILED")
        self.assertFalse(result["validation"]["valid"])
        self.assertEqual(result["files_written"], 0)
        self.assertFalse(expected_output.exists())
        self.assertFalse(expected_output.parent.exists())

    def test_output_path_escape_is_rejected(self):
        self.write_config("../outside/report.csv")

        with self.assertRaisesRegex(
            ValueError,
            "escapes project directory",
        ):
            runner.run_batch_preview(
                self.config_path,
                project_root=self.root,
                exception_registry_path=self.registry_path,
            )

    def test_existing_output_is_detected_and_preserved(self):
        self.write_config("reports/monthly/existing.csv")

        expected_output = self.root / "reports" / "monthly" / "existing.csv"
        expected_output.parent.mkdir(parents=True)
        expected_output.write_bytes(b"ORIGINAL_CONTENT")

        result, _, _, _, _ = self.run_with_mocks(
            self.valid_validation
        )

        self.assertTrue(result["output_exists"])
        self.assertEqual(result["files_written"], 0)
        self.assertEqual(
            expected_output.read_bytes(),
            b"ORIGINAL_CONTENT",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
