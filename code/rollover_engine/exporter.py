import csv
import hashlib
import io
import json
import os
import platform
import sys
import tempfile
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .exceptions import load_exception_registry
from .runner import run_batch_preview


def _resolve_project_path(project_root, relative_path, field_name):
    if (
        not isinstance(relative_path, str)
        or not relative_path.strip()
    ):
        raise ValueError(
            f"{field_name} must be a non-empty relative path"
        )

    root = Path(project_root).resolve()
    path = (root / relative_path).resolve()

    try:
        path.relative_to(root)
    except ValueError as exc:
        raise ValueError(
            f"{field_name} escapes project directory: {relative_path}"
        ) from exc

    return path


def _relative_path(path, project_root):
    try:
        return path.resolve().relative_to(
            Path(project_root).resolve()
        ).as_posix().replace("/", "\\")
    except ValueError as exc:
        raise ValueError(
            f"Path is outside project root: {path}"
        ) from exc


def _sha256(path):
    digest = hashlib.sha256()

    with Path(path).open("rb") as handle:
        for chunk in iter(
            lambda: handle.read(1024 * 1024),
            b"",
        ):
            digest.update(chunk)

    return digest.hexdigest()


def _file_metadata(path, project_root):
    path = Path(path)

    if not path.is_file():
        raise FileNotFoundError(path)

    return {
        "path": _relative_path(path, project_root),
        "size_bytes": path.stat().st_size,
        "sha256": _sha256(path),
    }


def _validate_test_evidence(test_evidence):
    if not isinstance(test_evidence, dict):
        raise ValueError(
            "Explicit passing test_evidence is required"
        )

    framework = test_evidence.get("framework")
    result = test_evidence.get("last_observed_suite_result")
    count = test_evidence.get("last_observed_test_count")
    note = test_evidence.get("note")

    if not isinstance(framework, str) or not framework.strip():
        raise ValueError("Test evidence framework is required")

    if result != "PASS":
        raise ValueError(
            "Exporter requires last_observed_suite_result='PASS'"
        )

    if (
        isinstance(count, bool)
        or not isinstance(count, int)
        or count <= 0
    ):
        raise ValueError(
            "Test evidence must contain a positive integer test count"
        )

    if not isinstance(note, str) or not note.strip():
        raise ValueError("Test evidence note is required")

    return {
        "framework": framework,
        "last_observed_suite_result": result,
        "last_observed_test_count": count,
        "note": note,
    }


def _format_csv_value(value, column, rounding_decimals):
    if value is None or value == "":
        return ""

    if column == "SYMBOL":
        return str(value)

    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return str(value)

    if not number.is_finite():
        raise ValueError(
            f"Non-finite report value in column {column}: {value}"
        )

    if column == "RANK":
        if number != number.to_integral_value():
            raise ValueError(
                f"RANK must be an integer: {value}"
            )
        return str(int(number))

    return format(number, f".{rounding_decimals}f")


def _build_csv_bytes(report, rounding_decimals):
    columns = report.get("columns")
    rows = report.get("rows")

    if (
        not isinstance(columns, list)
        or not columns
        or len(columns) != len(set(columns))
    ):
        raise ValueError("Report columns are missing or invalid")

    if not isinstance(rows, list) or not rows:
        raise ValueError("Report rows are missing or empty")

    if "SYMBOL" not in columns:
        raise ValueError("Report must contain SYMBOL")

    buffer = io.StringIO(newline="")

    writer = csv.DictWriter(
        buffer,
        fieldnames=columns,
        extrasaction="raise",
        lineterminator="\n",
    )

    writer.writeheader()

    expected_rows = []

    for row_number, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            raise ValueError(
                f"Report row {row_number} is not an object"
            )

        if set(row.keys()) != set(columns):
            raise ValueError(
                f"Report row {row_number} has a column mismatch"
            )

        formatted = {
            column: _format_csv_value(
                row[column],
                column,
                rounding_decimals,
            )
            for column in columns
        }

        if not formatted["SYMBOL"]:
            raise ValueError(
                f"Report row {row_number} has an empty SYMBOL"
            )

        writer.writerow(formatted)
        expected_rows.append(formatted)

    csv_bytes = buffer.getvalue().encode("utf-8-sig")

    # Independently read the serialized bytes back.
    readback = csv.DictReader(
        io.StringIO(csv_bytes.decode("utf-8-sig"), newline="")
    )

    if readback.fieldnames != columns:
        raise ValueError("CSV read-back column order mismatch")

    actual_rows = list(readback)

    if actual_rows != expected_rows:
        raise ValueError("CSV read-back content mismatch")

    return csv_bytes, columns, expected_rows


def _json_safe(value):
    if isinstance(value, dict):
        return {
            str(key): _json_safe(item)
            for key, item in value.items()
        }

    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]

    if isinstance(value, Decimal):
        return str(value)

    if isinstance(value, Path):
        return str(value)

    if isinstance(value, (str, int, float, bool)) or value is None:
        return value

    return str(value)


def _collect_source_files(config, config_path, registry_path, root):
    candidates = [config_path]

    inputs = config.get("inputs", {})

    if not isinstance(inputs, dict):
        raise ValueError("Invalid inputs configuration")

    for value in inputs.values():
        if isinstance(value, str):
            candidates.append(
                _resolve_project_path(root, value, "inputs")
            )

    history = config.get("historical_fo_snapshots", [])

    if not isinstance(history, list):
        raise ValueError("Invalid historical_fo_snapshots")

    for item in history:
        if not isinstance(item, dict):
            raise ValueError("Invalid historical snapshot entry")

        candidates.append(
            _resolve_project_path(
                root,
                item.get("file"),
                "historical_fo_snapshots.file",
            )
        )

    candidates.append(registry_path)

    unique = {}

    for path in candidates:
        path = Path(path).resolve()
        unique[str(path).casefold()] = path

    return [
        _file_metadata(path, root)
        for path in sorted(
            unique.values(),
            key=lambda item: str(item).casefold(),
        )
    ]


def _collect_python_files(directory, root):
    directory = Path(directory)

    if not directory.is_dir():
        raise FileNotFoundError(directory)

    files = sorted(
        (
            path for path in directory.glob("*.py")
            if path.is_file()
        ),
        key=lambda item: item.name.casefold(),
    )

    return [
        _file_metadata(path, root)
        for path in files
    ]


def _build_manifest(
    config,
    config_path,
    registry_path,
    root,
    preview,
    test_evidence,
    report_path,
    manifest_path,
    csv_bytes,
    columns,
    serialized_rows,
    source_files,
):
    report = preview["report"]
    audit = preview["input_audit"]
    validation = preview["validation"]

    exceptions = load_exception_registry(registry_path)

    exception_keys = [
        list(key) for key in sorted(exceptions)
    ]

    ranked = sum(
        1 for row in report["rows"]
        if row.get("RANK") is not None
        and row.get("RANK") != ""
    )

    row_count = len(serialized_rows)
    unique_symbols = len({
        row["SYMBOL"] for row in serialized_rows
    })

    if unique_symbols != row_count:
        raise ValueError(
            "Report contains duplicate SYMBOL rows"
        )

    rounding_decimals = config["calculation_rules"][
        "rounding_decimals"
    ]

    batch = config["batch"]

    return {
        "manifest_schema_version": 1,
        "project": config.get("project", "RolloverChronicle"),
        "created_at": datetime.now().astimezone().isoformat(),
        "batch": _json_safe(batch),
        "configuration": {
            "path": _relative_path(config_path, root),
            "sha256": _sha256(config_path),
            "declared_input_status": config.get("input_status"),
            "rounding_decimals": rounding_decimals,
            "required_history_months": config[
                "calculation_rules"
            ]["required_history_months"],
            "rollover_expiries": config[
                "calculation_rules"
            ]["rollover_expiries"],
            "rank_method": config[
                "calculation_rules"
            ]["rank_method"],
            "report_column_labels": _json_safe(
                config["final_column_labels"]
            ),
        },
        "input_audit": {
            "status": "PASS",
            "current_cm_rows": audit.get("current_cm_rows"),
            "previous_cm_rows": audit.get("previous_cm_rows"),
            "current_fo_rows": audit.get("current_fo_rows"),
            "current_fo_symbols": audit.get("current_fo_symbols"),
            "historical_snapshot_count": audit.get(
                "historical_snapshots"
            ),
            "historical_fo_rows": audit.get("historical_fo_rows"),
            "previous_month_isin_matches": audit.get(
                "previous_isin_matches"
            ),
            "missing_current_cash_symbols": audit.get(
                "current_fo_missing_from_current_cm"
            ),
            "missing_previous_identity_symbols": audit.get(
                "missing_previous_identity_count"
            ),
            "symbol_rename_count": audit.get(
                "symbol_rename_count"
            ),
        },
        "corporate_action_registry": {
            "path": _relative_path(registry_path, root),
            "sha256": _sha256(registry_path),
            "exception_keys": exception_keys,
        },
        "source_files": source_files,
        "engine_files": _collect_python_files(
            root / "code" / "rollover_engine",
            root,
        ),
        "test_files": _collect_python_files(
            root / "tests",
            root,
        ),
        "test_evidence": test_evidence,
        "calculation_audit": {
            "status": "PASS",
            "execution_mode": "IN_MEMORY_BEFORE_CSV_EXPORT",
            "report_validator_checks_passed": validation[
                "checks_passed"
            ],
            "report_validator_errors": len(validation["errors"]),
            "independent_pre_export_checks": (
                "NOT_REPORTED_BY_MONTHLY_RUNNER"
            ),
            "symbol_count": unique_symbols,
            "report_row_count": row_count,
            "report_column_count": len(columns),
            "ranked_symbol_count": ranked,
            "unranked_symbol_count": row_count - ranked,
            "preview_input_audit_status": audit.get("status"),
        },
        "output_report": {
            "path": _relative_path(report_path, root),
            "format": "CSV",
            "sha256": hashlib.sha256(csv_bytes).hexdigest(),
            "size_bytes": len(csv_bytes),
            "row_count": row_count,
            "column_count": len(columns),
            "ranked_count": ranked,
            "unranked_count": row_count - ranked,
            "unique_symbol_count": unique_symbols,
            "read_back_verification": "PASS",
        },
        "output_manifest": {
            "path": _relative_path(manifest_path, root),
            "format": "JSON",
            "sha256_note": (
                "The manifest does not contain its own hash."
            ),
        },
        "runtime": {
            "python_version": sys.version,
            "python_executable": sys.executable,
            "platform": platform.platform(),
        },
        "integrity_policy": {
            "original_sources_modified": False,
            "batch_configuration_modified": False,
            "calculation_output_overwritten": False,
            "manifest_overwrite_allowed": False,
            "hash_algorithm": "SHA256",
            "publication_method": (
                "CREATE_ONLY_HARD_LINK_WITH_ROLLBACK"
            ),
        },
    }


def _rollback_published_files(published):
    errors = []

    for staged_path, final_path in reversed(published):
        try:
            if (
                final_path.exists()
                and staged_path.exists()
                and os.path.samefile(staged_path, final_path)
            ):
                final_path.unlink()
        except OSError as exc:
            errors.append(
                f"{final_path}: {exc}"
            )

    return errors


def export_batch_report(
    config_path,
    project_root=None,
    exception_registry_path=None,
    test_evidence=None,
):
    """
    Export a freshly validated monthly report and its manifest.

    SAFETY:
      - Requires explicit passing test evidence.
      - Runs a fresh in-memory batch preview.
      - Requires successful independent report validation.
      - Rejects paths outside the project.
      - Refuses to overwrite either output.
      - Stages both artifacts before publishing.
      - Publishes using create-only hard links.
      - Attempts rollback if the two-file publication fails.
    """

    config_path = Path(config_path).resolve()

    if not config_path.is_file():
        raise FileNotFoundError(config_path)

    if project_root is None:
        if len(config_path.parents) < 4:
            raise ValueError(
                "Cannot infer project root from config path"
            )
        project_root = config_path.parents[3]

    root = Path(project_root).resolve()

    try:
        config_path.relative_to(root)
    except ValueError as exc:
        raise ValueError(
            "Batch config must be inside the project directory"
        ) from exc

    test_evidence = _validate_test_evidence(test_evidence)

    try:
        config = json.loads(
            config_path.read_text(encoding="utf-8-sig")
        )
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"Invalid batch JSON: {config_path}"
        ) from exc

    if not isinstance(config, dict):
        raise ValueError(
            "Batch configuration root must be an object"
        )

    batch = config.get("batch")

    if not isinstance(batch, dict):
        raise ValueError("Missing batch configuration")

    batch_id = batch.get("batch_id")

    if (
        not isinstance(batch_id, str)
        or not batch_id.strip()
        or any(char not in "0123456789-" for char in batch_id)
    ):
        raise ValueError("Invalid batch_id")

    outputs = config.get("outputs")

    if not isinstance(outputs, dict):
        raise ValueError("Missing outputs configuration")

    features_dir = _resolve_project_path(
        root,
        outputs.get("features_dir"),
        "outputs.features_dir",
    )

    report_path = _resolve_project_path(
        root,
        outputs.get("final_report"),
        "outputs.final_report",
    )

    if report_path.parent != features_dir:
        raise ValueError(
            "Final report must be directly inside outputs.features_dir"
        )

    manifest_path = features_dir / (
        f"run_manifest_{batch_id.replace('-', '')}.json"
    )

    if exception_registry_path is None:
        exception_registry_path = (
            root / "data" / "reference"
            / "corporate_action_exceptions.json"
        )

    registry_path = Path(exception_registry_path).resolve()

    try:
        registry_path.relative_to(root)
    except ValueError as exc:
        raise ValueError(
            "Exception registry must be inside project directory"
        ) from exc

    if not registry_path.is_file():
        raise FileNotFoundError(registry_path)

    if report_path.exists():
        raise FileExistsError(
            f"Refusing to overwrite report: {report_path}"
        )

    if manifest_path.exists():
        raise FileExistsError(
            f"Refusing to overwrite manifest: {manifest_path}"
        )

    # Capture input fingerprints before calculation.
    source_files_before = _collect_source_files(
        config,
        config_path,
        registry_path,
        root,
    )

    # Fresh in-memory run. No report or manifest is written here.
    preview = run_batch_preview(
        config_path,
        project_root=root,
        exception_registry_path=registry_path,
    )

    if preview.get("status") != "PREVIEW_VALIDATED":
        raise ValueError(
            f"Batch preview is not valid: {preview.get('status')}"
        )

    validation = preview.get("validation", {})

    if (
        validation.get("valid") is not True
        or validation.get("errors") != []
        or not isinstance(validation.get("checks_passed"), int)
        or validation["checks_passed"] <= 0
    ):
        raise ValueError(
            "Independent report validation did not pass"
        )

    if preview.get("files_written") != 0:
        raise ValueError(
            "Preview unexpectedly reports file writes"
        )

    if preview.get("output_exists"):
        raise FileExistsError(
            "Preview detected an existing report destination"
        )

    if Path(preview["output_path"]).resolve() != report_path:
        raise ValueError(
            "Preview output path differs from exporter destination"
        )

    if report_path.exists() or manifest_path.exists():
        raise FileExistsError(
            "An output appeared during preview; refusing publication"
        )

    rounding_decimals = config["calculation_rules"][
        "rounding_decimals"
    ]

    csv_bytes, columns, serialized_rows = _build_csv_bytes(
        preview["report"],
        rounding_decimals,
    )

    # Validate every configured source before creating output folders.
    # Recheck every source after calculation.
    source_files = _collect_source_files(
        config,
        config_path,
        registry_path,
        root,
    )

    if source_files != source_files_before:
        raise RuntimeError(
            "An input source changed during report calculation. "
            "Publication is blocked."
        )

    if not source_files:
        raise ValueError("No source files were recorded")

    # No file output happens before all preview and data checks pass.
    features_dir.mkdir(parents=True, exist_ok=True)

    if report_path.exists() or manifest_path.exists():
        raise FileExistsError(
            "Output destination appeared before staging"
        )

    published = []

    with tempfile.TemporaryDirectory(
        prefix=".rollover_export_",
        dir=str(features_dir),
    ) as temporary_directory:

        temp_dir = Path(temporary_directory)
        staged_csv = temp_dir / "staged_report.csv"
        staged_manifest = temp_dir / "staged_manifest.json"

        staged_csv.write_bytes(csv_bytes)

        staged_manifest_document = _build_manifest(
            config=config,
            config_path=config_path,
            registry_path=registry_path,
            root=root,
            preview=preview,
            test_evidence=test_evidence,
            report_path=report_path,
            manifest_path=manifest_path,
            csv_bytes=csv_bytes,
            columns=columns,
            serialized_rows=serialized_rows,
            source_files=source_files,
        )

        manifest_bytes = (
            json.dumps(
                _json_safe(staged_manifest_document),
                indent=2,
                ensure_ascii=False,
            ) + "\n"
        ).encode("utf-8")

        staged_manifest.write_bytes(manifest_bytes)

        # Final staging verification.
        if staged_csv.read_bytes() != csv_bytes:
            raise ValueError("Staged CSV byte verification failed")

        json.loads(
            staged_manifest.read_text(encoding="utf-8")
        )

        if report_path.exists() or manifest_path.exists():
            raise FileExistsError(
                "Destination appeared before publication"
            )

        try:
            # os.link creates the destination only if it does not exist.
            # Both staged files are in the same directory/volume.
            os.link(str(staged_csv), str(report_path))
            published.append((staged_csv, report_path))

            os.link(str(staged_manifest), str(manifest_path))
            published.append((staged_manifest, manifest_path))

            if _sha256(report_path) != hashlib.sha256(
                csv_bytes
            ).hexdigest():
                raise ValueError(
                    "Published CSV checksum verification failed"
                )

            if manifest_path.read_bytes() != manifest_bytes:
                raise ValueError(
                    "Published manifest read-back verification failed"
                )

        except Exception as exc:
            rollback_errors = _rollback_published_files(published)

            if rollback_errors:
                raise RuntimeError(
                    "Publication failed and rollback was incomplete: "
                    + "; ".join(rollback_errors)
                ) from exc

            raise

    return {
        "status": "EXPORTED",
        "batch_id": batch_id,
        "report_path": str(report_path),
        "manifest_path": str(manifest_path),
        "report_sha256": _sha256(report_path),
        "manifest_sha256": _sha256(manifest_path),
        "row_count": len(serialized_rows),
        "column_count": len(columns),
        "files_written": 2,
        "preview_validation": validation,
    }
