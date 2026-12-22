import json
from pathlib import Path
from datetime import date

from .cm_adapter import load_cm_snapshot_csv
from .fo_adapter import load_fo_snapshot_csv


def _validate_date(value, field):
    if not isinstance(value, str):
        raise ValueError(f"{field} must be a date string")

    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"Invalid {field}: {value}") from exc

    if parsed.isoformat() != value:
        raise ValueError(f"{field} must use YYYY-MM-DD")

    return value


def _resolve_input_path(project_root, relative_path):
    if not isinstance(relative_path, str) or not relative_path.strip():
        raise ValueError("Input file path must be a non-empty string")

    root = project_root.resolve()
    path = (root / relative_path).resolve()

    # Reject paths escaping the project directory.
    try:
        path.relative_to(root)
    except ValueError as exc:
        raise ValueError(
            f"Input path escapes project directory: {relative_path}"
        ) from exc

    if not path.is_file():
        raise FileNotFoundError(
            f"Configured input file not found: {path}"
        )

    return path


def load_batch_inputs(config_path, project_root=None):
    """Load and validate all inputs described by a batch JSON.

    This function performs no calculations and writes no files.

    Returns:
        batch: batch configuration
        inputs: normalized CM and FO records
        audit: input validation and identity summary
    """

    config_path = Path(config_path).resolve()

    if not config_path.is_file():
        raise FileNotFoundError(
            f"Batch config not found: {config_path}"
        )

    if project_root is None:
        # Expected layout:
        # project/code/config/batches/batch.json
        if len(config_path.parents) < 4:
            raise ValueError(
                "Cannot infer project root from config path. "
                "Supply project_root explicitly."
            )

        project_root = config_path.parents[3]

    project_root = Path(project_root).resolve()

    try:
        config_path.relative_to(project_root)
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

    if config.get("schema_version") != 1:
        raise ValueError("Unsupported batch config schema_version")

    if config.get("project") != "RolloverChronicle":
        raise ValueError("Unexpected project name in batch config")

    batch = config.get("batch")
    rules = config.get("calculation_rules")
    input_config = config.get("inputs")
    history_config = config.get("historical_fo_snapshots")
    previous_snapshot = config.get("previous_month_snapshot")

    if not all(isinstance(x, dict) for x in [
        batch, rules, input_config, previous_snapshot
    ]):
        raise ValueError("Missing or invalid batch configuration sections")

    final_column_labels = config.get("final_column_labels")

    required_label_keys = {
        "current_rollover",
        "average_rollover",
        "current_rollover_cost",
        "average_rollover_cost",
        "previous_rollover",
        "previous_rollover_cost",
    }

    if not isinstance(final_column_labels, dict):
        raise ValueError("Missing final_column_labels configuration")

    if not required_label_keys.issubset(final_column_labels):
        raise ValueError("Incomplete final_column_labels configuration")

    label_values = [
        final_column_labels[key]
        for key in required_label_keys
    ]

    if any(
        not isinstance(value, str) or not value.strip()
        for value in label_values
    ):
        raise ValueError("Report labels must be non-empty strings")

    if len(label_values) != len(set(label_values)):
        raise ValueError("Duplicate final report labels")

    batch_id = batch.get("batch_id")
    report_date = _validate_date(
        batch.get("report_trade_date"),
        "report_trade_date",
    )
    previous_date = _validate_date(
        batch.get("previous_expiry_trade_date"),
        "previous_expiry_trade_date",
    )

    if batch_id != report_date:
        raise ValueError(
            "batch_id must match report_trade_date"
        )

    if previous_date >= report_date:
        raise ValueError(
            "Previous trade date must precede report trade date"
        )

    required_months = rules.get("required_history_months")

    if (
        not isinstance(required_months, int)
        or isinstance(required_months, bool)
        or required_months != 6
    ):
        raise ValueError(
            "This engine version requires exactly six history months"
        )

    if rules.get("instrument") != "FUTSTK":
        raise ValueError("Unsupported calculation instrument")

    if rules.get("rollover_expiries") != 3:
        raise ValueError("Rollover calculation requires three expiries")

    if rules.get("rank_method") != "min":
        raise ValueError("Unsupported rank method")

    if history_config is None or not isinstance(history_config, list):
        raise ValueError("historical_fo_snapshots must be a list")

    if len(history_config) != required_months:
        raise ValueError(
            f"Expected {required_months} historical snapshots; "
            f"received {len(history_config)}"
        )

    # --------------------------------------------------------
    # Validate historical configuration before loading files.
    # --------------------------------------------------------

    normalized_history = []
    seen_dates = set()
    seen_months = set()

    for index, entry in enumerate(history_config):

        if not isinstance(entry, dict):
            raise ValueError(
                f"Historical snapshot {index} must be an object"
            )

        trade_date = _validate_date(
            entry.get("trade_date"),
            f"historical snapshot {index} trade_date",
        )

        month = entry.get("month")

        if month != trade_date[:7]:
            raise ValueError(
                f"Historical month does not match date: {trade_date}"
            )

        if trade_date in seen_dates:
            raise ValueError(
                f"Duplicate historical trade date: {trade_date}"
            )

        if month in seen_months:
            raise ValueError(
                f"Duplicate historical month: {month}"
            )

        seen_dates.add(trade_date)
        seen_months.add(month)

        normalized_history.append({
            "month": month,
            "trade_date": trade_date,
            "path": _resolve_input_path(
                project_root,
                entry.get("file"),
            ),
        })

    history_dates = [
        entry["trade_date"] for entry in normalized_history
    ]

    if history_dates != sorted(history_dates):
        raise ValueError(
            "Historical snapshots must be in chronological order"
        )

    # --------------------------------------------------------
    # Validate the previous-month FO reference.
    # It must refer to one of the six loaded history snapshots.
    # --------------------------------------------------------

    previous_snapshot_date = _validate_date(
        previous_snapshot.get("trade_date"),
        "previous_month_snapshot.trade_date",
    )

    if previous_snapshot_date != previous_date:
        raise ValueError(
            "Previous-month snapshot trade date does not match batch"
        )

    if previous_snapshot.get("month") != previous_snapshot_date[:7]:
        raise ValueError(
            "Previous-month snapshot month and date disagree"
        )

    previous_snapshot_path = _resolve_input_path(
        project_root,
        previous_snapshot.get("file"),
    )

    matching_history = [
        entry for entry in normalized_history
        if entry["trade_date"] == previous_snapshot_date
    ]

    if len(matching_history) != 1:
        raise ValueError(
            "Previous-month snapshot must match exactly one "
            "historical FO snapshot"
        )

    if matching_history[0]["path"] != previous_snapshot_path:
        raise ValueError(
            "Previous-month snapshot path does not match "
            "its historical snapshot entry"
        )

    # --------------------------------------------------------
    # Resolve and load CM inputs.
    # --------------------------------------------------------

    current_cm_path = _resolve_input_path(
        project_root,
        input_config.get("current_cash"),
    )

    previous_cm_path = _resolve_input_path(
        project_root,
        input_config.get("previous_cash"),
    )

    current_fo_path = _resolve_input_path(
        project_root,
        input_config.get("current_futures"),
    )

    current_cm = load_cm_snapshot_csv(
        current_cm_path,
        expected_trade_date=report_date,
    )

    previous_cm = load_cm_snapshot_csv(
        previous_cm_path,
        expected_trade_date=previous_date,
    )

    current_fo = load_fo_snapshot_csv(
        current_fo_path,
        expected_trade_date=report_date,
    )

    # --------------------------------------------------------
    # Load all six historical FO snapshots.
    # --------------------------------------------------------

    historical_fo = {}

    for entry in normalized_history:

        historical_fo[entry["trade_date"]] = (
            load_fo_snapshot_csv(
                entry["path"],
                expected_trade_date=entry["trade_date"],
            )
        )

    # --------------------------------------------------------
    # Validate current FO universe against current CM.
    # --------------------------------------------------------

    current_cm_by_symbol = {
        row["symbol"]: row for row in current_cm
    }

    previous_cm_by_isin = {
        row["isin"]: row for row in previous_cm
    }

    current_fo_symbols = {
        row["symbol"] for row in current_fo
    }

    current_cm_symbols = set(current_cm_by_symbol)

    missing_current_cash = sorted(
        current_fo_symbols - current_cm_symbols
    )

    if missing_current_cash:
        raise ValueError(
            "Current FO symbols missing from current CM: "
            + ", ".join(missing_current_cash)
        )

    # Previous-month identity matching.
    identity_matches = []
    symbol_renames = []
    missing_previous_identity = []

    for symbol in sorted(current_fo_symbols):

        current_record = current_cm_by_symbol[symbol]
        isin = current_record["isin"]

        previous_record = previous_cm_by_isin.get(isin)

        if previous_record is None:
            missing_previous_identity.append(symbol)

        else:
            identity_matches.append(symbol)

            if previous_record["symbol"] != symbol:
                symbol_renames.append({
                    "current_symbol": symbol,
                    "previous_symbol": previous_record["symbol"],
                    "isin": isin,
                })

    # --------------------------------------------------------
    # Return read-only normalized inputs and audit information.
    # --------------------------------------------------------

    audit = {
        "batch_id": batch_id,
        "current_cm_rows": len(current_cm),
        "previous_cm_rows": len(previous_cm),
        "current_fo_rows": len(current_fo),
        "current_fo_symbols": len(current_fo_symbols),
        "historical_snapshots": len(historical_fo),
        "historical_fo_rows": sum(
            len(records) for records in historical_fo.values()
        ),
        "current_fo_missing_from_current_cm": 0,
        "previous_isin_matches": len(identity_matches),
        "symbol_rename_count": len(symbol_renames),
        "missing_previous_identity_count": len(
            missing_previous_identity
        ),
        "missing_previous_identity_symbols": missing_previous_identity,
        "symbol_renames": symbol_renames,
        "status": "INPUTS_VALIDATED",
    }

    inputs = {
        "current_cm": current_cm,
        "previous_cm": previous_cm,
        "current_fo": current_fo,
        "historical_fo": historical_fo,
        "previous_month_fo": historical_fo[previous_snapshot_date],
    }

    return {
        "batch": batch,
        "rules": rules,
        "inputs": inputs,
        "audit": audit,
        "final_column_labels": final_column_labels,
    }
