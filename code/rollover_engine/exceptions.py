import json
from datetime import date
from pathlib import Path


SUPPORTED_METRICS = {
    "ROLLOVER",
    "ROLLOVER_COST",
}

EXPECTED_EXCEPTION_STATUS = "CORPORATE_ACTION_EXCLUDED"


def _validate_iso_date(value, field_name):
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be an ISO date string")

    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(
            f"Invalid date in {field_name}: {value}"
        ) from exc

    if parsed.isoformat() != value:
        raise ValueError(
            f"{field_name} must use YYYY-MM-DD format: {value}"
        )


def parse_exception_registry(data):
    """Validate registry content and return exception lookup keys.

    Returned key format:
        (trade_date, symbol, metric)
    """
    if not isinstance(data, dict):
        raise ValueError("Registry root must be a JSON object")

    if data.get("schema_version") != 1:
        raise ValueError("Unsupported exception registry schema_version")

    records = data.get("records")

    if not isinstance(records, list) or not records:
        raise ValueError("Registry records must be a non-empty list")

    exception_keys = set()
    record_ids = set()

    for index, record in enumerate(records):
        if not isinstance(record, dict):
            raise ValueError(f"Record {index} must be an object")

        record_id = record.get("record_id")

        if not isinstance(record_id, str) or not record_id.strip():
            raise ValueError(f"Record {index} has no valid record_id")

        if record_id in record_ids:
            raise ValueError(f"Duplicate record_id: {record_id}")

        record_ids.add(record_id)

        symbol = record.get("symbol")

        if (
            not isinstance(symbol, str)
            or not symbol.strip()
            or symbol != symbol.strip()
            or symbol != symbol.upper()
        ):
            raise ValueError(
                f"Invalid uppercase symbol in record {record_id}"
            )

        trade_date = record.get("trade_date")
        _validate_iso_date(trade_date, "trade_date")

        status = record.get("status")

        if status != EXPECTED_EXCEPTION_STATUS:
            raise ValueError(
                f"Unsupported exception status in {record_id}: {status}"
            )

        reason = record.get("reason")

        if not isinstance(reason, str) or not reason.strip():
            raise ValueError(
                f"Record {record_id} must contain a reason"
            )

        metrics = record.get("affected_metrics")

        if not isinstance(metrics, list) or not metrics:
            raise ValueError(
                f"Record {record_id} must contain affected_metrics"
            )

        if len(metrics) != len(set(metrics)):
            raise ValueError(
                f"Duplicate metrics in record {record_id}"
            )

        for metric in metrics:
            if metric not in SUPPORTED_METRICS:
                raise ValueError(
                    f"Unsupported metric in {record_id}: {metric}"
                )

            key = (trade_date, symbol, metric)

            if key in exception_keys:
                raise ValueError(
                    f"Duplicate exception key: {key}"
                )

            exception_keys.add(key)

        documents = record.get("source_documents")

        if not isinstance(documents, list) or not documents:
            raise ValueError(
                f"Record {record_id} must contain source_documents"
            )

        for document in documents:
            if not isinstance(document, dict):
                raise ValueError(
                    f"Invalid source document in {record_id}"
                )

            for field in ("issuer", "document_number"):
                value = document.get(field)

                if not isinstance(value, str) or not value.strip():
                    raise ValueError(
                        f"Missing {field} in source document for {record_id}"
                    )

            _validate_iso_date(
                document.get("published_date"),
                "source_document.published_date",
            )

    return exception_keys


def load_exception_registry(path):
    """Read, validate and load an exception registry JSON file."""
    path = Path(path)

    if not path.is_file():
        raise FileNotFoundError(
            f"Exception registry not found: {path}"
        )

    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"Invalid JSON in exception registry: {path}"
        ) from exc

    return parse_exception_registry(data)
