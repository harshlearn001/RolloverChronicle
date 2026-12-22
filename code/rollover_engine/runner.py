import json
from pathlib import Path

from .batch_loader import load_batch_inputs
from .exceptions import load_exception_registry
from .orchestrator import build_report_in_memory
from .report_validation import validate_report


def _resolve_project_path(project_root, relative_path, field_name):
    """Resolve a configured path without allowing project-root escape."""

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


def _load_config_document(config_path, project_root):
    """Read the batch JSON for output-path metadata."""

    config_path = Path(config_path).resolve()
    root = Path(project_root).resolve()

    try:
        config_path.relative_to(root)
    except ValueError as exc:
        raise ValueError(
            "Batch config must be inside the project directory"
        ) from exc

    try:
        config = json.loads(
            config_path.read_text(encoding="utf-8-sig")
        )
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"Invalid batch JSON: {config_path}"
        ) from exc

    if not isinstance(config, dict):
        raise ValueError("Batch configuration root must be an object")

    return config


def run_batch_preview(
    config_path,
    project_root=None,
    exception_registry_path=None,
):
    """
    Load, calculate and independently validate one monthly batch.

    SAFETY:
      - Does not create directories.
      - Does not write CSV, JSON or other files.
      - Does not modify input data.
      - Does not overwrite existing reports.

    Returns the in-memory report, input audit, validation result
    and intended output-path information.
    """

    config_path = Path(config_path).resolve()

    if not config_path.is_file():
        raise FileNotFoundError(
            f"Batch config not found: {config_path}"
        )

    if project_root is None:
        if len(config_path.parents) < 4:
            raise ValueError(
                "Cannot infer project root from config path"
            )

        project_root = config_path.parents[3]

    project_root = Path(project_root).resolve()

    config = _load_config_document(
        config_path,
        project_root,
    )

    outputs = config.get("outputs")

    if not isinstance(outputs, dict):
        raise ValueError("Missing or invalid outputs configuration")

    output_path = _resolve_project_path(
        project_root,
        outputs.get("final_report"),
        "outputs.final_report",
    )

    if exception_registry_path is None:
        exception_registry_path = (
            project_root
            / "data"
            / "reference"
            / "corporate_action_exceptions.json"
        )

    exception_registry_path = Path(
        exception_registry_path
    ).resolve()

    if not exception_registry_path.is_file():
        raise FileNotFoundError(
            "Corporate-action exception registry not found: "
            f"{exception_registry_path}"
        )

    # Step 1: Load and validate batch inputs.
    batch_result = load_batch_inputs(
        config_path,
        project_root=project_root,
    )

    # Step 2: Load the shared corporate-action exceptions.
    exceptions = load_exception_registry(
        exception_registry_path
    )

    # Step 3: Calculate the report entirely in memory.
    report = build_report_in_memory(
        batch_result,
        exceptions=exceptions,
    )

    # Step 4: Determine the exact expected symbol universe.
    expected_symbols = sorted({
        row["symbol"]
        for row in batch_result["inputs"]["current_fo"]
    })

    # Step 5: Independently validate the report.
    labels = batch_result["final_column_labels"]
    rounding_decimals = batch_result["rules"]["rounding_decimals"]

    validation = validate_report(
        report,
        expected_symbols,
        labels,
        rounding_decimals=rounding_decimals,
    )

    status = (
        "PREVIEW_VALIDATED"
        if validation["valid"]
        else "VALIDATION_FAILED"
    )

    return {
        "status": status,
        "batch_id": batch_result["batch"]["batch_id"],
        "report_date": batch_result["batch"]["report_trade_date"],
        "input_audit": batch_result["audit"],
        "report": report,
        "validation": validation,
        "output_path": str(output_path),
        "output_exists": output_path.exists(),
        "files_written": 0,
        "exception_registry_path": str(exception_registry_path),
        "exception_count": len(exceptions),
    }
