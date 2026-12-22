from math import isfinite

from .calculations import rank_diffs


FIXED_COLUMNS = [
    "SYMBOL",
    "SPOT",
    "M_O_M",
    "FUTURE_PRICE",
    "BASIS",
]


def _is_finite_number(value):
    if isinstance(value, bool) or value is None:
        return False

    try:
        return isfinite(float(value))
    except (TypeError, ValueError, OverflowError):
        return False


def validate_report(
    report,
    expected_symbols,
    labels,
    rounding_decimals=2,
):
    """Independently validate an in-memory rollover report.

    Returns:
        {
            "valid": bool,
            "checks_passed": int,
            "errors": list[str],
        }

    Does not write or modify any files.
    """

    errors = []
    checks_passed = 0

    def check(condition, message):
        nonlocal checks_passed

        if condition:
            checks_passed += 1
        else:
            errors.append(message)

    if not isinstance(report, dict):
        return {
            "valid": False,
            "checks_passed": 0,
            "errors": ["Report must be a dictionary"],
        }

    required_label_keys = [
        "current_rollover",
        "average_rollover",
        "current_rollover_cost",
        "average_rollover_cost",
        "previous_rollover",
        "previous_rollover_cost",
    ]

    if not isinstance(labels, dict):
        return {
            "valid": False,
            "checks_passed": 0,
            "errors": ["Labels must be a dictionary"],
        }

    if any(
        not isinstance(labels.get(key), str)
        or not labels[key].strip()
        for key in required_label_keys
    ):
        return {
            "valid": False,
            "checks_passed": 0,
            "errors": ["Required report labels are missing or invalid"],
        }

    dynamic_labels = [
        labels[key] for key in required_label_keys
    ]

    expected_columns = (
        FIXED_COLUMNS
        + [
            labels["current_rollover"],
            labels["average_rollover"],
            labels["current_rollover_cost"],
            labels["average_rollover_cost"],
            "RANK",
            "DIFF",
            labels["previous_rollover"],
            labels["previous_rollover_cost"],
        ]
    )

    check(
        len(expected_columns) == len(set(expected_columns)),
        "Expected report columns contain duplicates",
    )

    if not isinstance(rounding_decimals, int) or isinstance(
        rounding_decimals, bool
    ) or rounding_decimals < 0 or rounding_decimals > 8:
        return {
            "valid": False,
            "checks_passed": checks_passed,
            "errors": errors + ["Invalid rounding_decimals"],
        }

    columns = report.get("columns")
    rows = report.get("rows")
    diagnostics = report.get("diagnostics")
    summary = report.get("summary")

    check(
        columns == expected_columns,
        "Report column names or order are incorrect",
    )

    check(
        isinstance(rows, list),
        "Report rows must be a list",
    )

    check(
        isinstance(diagnostics, dict),
        "Report diagnostics must be a dictionary",
    )

    check(
        isinstance(summary, dict),
        "Report summary must be a dictionary",
    )

    if not isinstance(rows, list):
        return {
            "valid": False,
            "checks_passed": checks_passed,
            "errors": errors,
        }

    if not isinstance(diagnostics, dict):
        return {
            "valid": False,
            "checks_passed": checks_passed,
            "errors": errors,
        }

    if not isinstance(summary, dict):
        return {
            "valid": False,
            "checks_passed": checks_passed,
            "errors": errors,
        }

    symbols = [
        row.get("SYMBOL")
        for row in rows
        if isinstance(row, dict)
    ]

    expected_symbols = list(expected_symbols)

    check(
        len(symbols) == len(rows),
        "One or more report rows are not dictionaries",
    )

    check(
        len(symbols) == len(set(symbols)),
        "Duplicate symbols found in report",
    )

    check(
        len(rows) == len(expected_symbols)
        and set(symbols) == set(expected_symbols),
        "Report symbol universe differs from expected universe",
    )

    check(
        set(diagnostics) == set(expected_symbols),
        "Diagnostic symbol universe differs from expected universe",
    )

    numeric_columns = [
        "SPOT",
        "M_O_M",
        "FUTURE_PRICE",
        "BASIS",
        labels["current_rollover"],
        labels["average_rollover"],
        labels["current_rollover_cost"],
        labels["average_rollover_cost"],
        "DIFF",
        labels["previous_rollover"],
        labels["previous_rollover_cost"],
    ]

    # Check report shape and numeric values.
    shape_valid = True
    numeric_valid = True

    for index, row in enumerate(rows):

        if not isinstance(row, dict):
            shape_valid = False
            numeric_valid = False
            continue

        if list(row.keys()) != expected_columns:
            shape_valid = False

        for column in numeric_columns:
            value = row.get(column)

            if value is not None and not _is_finite_number(value):
                numeric_valid = False

    check(shape_valid, "One or more report rows have incorrect column order")
    check(numeric_valid, "Non-finite numeric report value detected")

    raw_diffs = {}
    row_by_symbol = {
        row["SYMBOL"]: row for row in rows
        if isinstance(row, dict) and "SYMBOL" in row
    }

    # Validate every symbol's status/value relationships.
    for symbol in expected_symbols:

        if symbol not in row_by_symbol or symbol not in diagnostics:
            continue

        row = row_by_symbol[symbol]
        diagnostic = diagnostics[symbol]

        if not isinstance(diagnostic, dict):
            errors.append(f"{symbol}: invalid diagnostic record")
            continue

        # M_O_M status parity.
        mom_value = row.get("M_O_M")
        mom_status = diagnostic.get("mom_status")

        check(
            (
                mom_status == "VALID"
                and _is_finite_number(mom_value)
            )
            or (
                mom_status != "VALID"
                and mom_value is None
            ),
            f"{symbol}: M_O_M status/value mismatch",
        )

        # Basis requires both future price and basis, or neither.
        basis_status = diagnostic.get("basis_status")
        future_price = row.get("FUTURE_PRICE")
        basis = row.get("BASIS")

        check(
            (
                basis_status == "VALID"
                and _is_finite_number(future_price)
                and _is_finite_number(basis)
            )
            or (
                basis_status != "VALID"
                and future_price is None
                and basis is None
            ),
            f"{symbol}: basis/future-price status mismatch",
        )

        # Current rollover status/value.
        current_rollover = row.get(labels["current_rollover"])

        check(
            (
                diagnostic.get("current_rollover_status") == "VALID"
                and _is_finite_number(current_rollover)
            )
            or (
                diagnostic.get("current_rollover_status") != "VALID"
                and current_rollover is None
            ),
            f"{symbol}: current rollover status/value mismatch",
        )

        # Current rollover cost status/value.
        current_cost = row.get(labels["current_rollover_cost"])

        check(
            (
                diagnostic.get("current_cost_status") == "VALID"
                and _is_finite_number(current_cost)
            )
            or (
                diagnostic.get("current_cost_status") != "VALID"
                and current_cost is None
            ),
            f"{symbol}: current cost status/value mismatch",
        )

        # Strict six-month average: only VALID_6M may produce a value.
        average_rollover = row.get(labels["average_rollover"])

        check(
            (
                diagnostic.get("average_rollover_status") == "VALID_6M"
                and _is_finite_number(average_rollover)
            )
            or (
                diagnostic.get("average_rollover_status") != "VALID_6M"
                and average_rollover is None
            ),
            f"{symbol}: six-month rollover average status/value mismatch",
        )

        average_cost = row.get(labels["average_rollover_cost"])

        check(
            (
                diagnostic.get("average_cost_status") == "VALID_6M"
                and _is_finite_number(average_cost)
            )
            or (
                diagnostic.get("average_cost_status") != "VALID_6M"
                and average_cost is None
            ),
            f"{symbol}: six-month cost average status/value mismatch",
        )

        # Previous-month metric parity.
        previous_rollover = row.get(labels["previous_rollover"])

        check(
            (
                diagnostic.get("previous_rollover_status") == "VALID"
                and _is_finite_number(previous_rollover)
            )
            or (
                diagnostic.get("previous_rollover_status") != "VALID"
                and previous_rollover is None
            ),
            f"{symbol}: previous rollover status/value mismatch",
        )

        previous_cost = row.get(labels["previous_rollover_cost"])

        check(
            (
                diagnostic.get("previous_cost_status") == "VALID"
                and _is_finite_number(previous_cost)
            )
            or (
                diagnostic.get("previous_cost_status") != "VALID"
                and previous_cost is None
            ),
            f"{symbol}: previous cost status/value mismatch",
        )

        # DIFF must exist only when the current rollover and the
        # strict six-month average are both valid.
        raw_diff = diagnostic.get("raw_diff")
        displayed_diff = row.get("DIFF")
        displayed_rank = row.get("RANK")

        eligible_for_diff = (
            diagnostic.get("current_rollover_status") == "VALID"
            and diagnostic.get("average_rollover_status") == "VALID_6M"
        )

        if raw_diff is None:
            check(
                displayed_diff is None and displayed_rank is None,
                f"{symbol}: DIFF/rank must be blank without a valid DIFF",
            )

            check(
                not eligible_for_diff,
                f"{symbol}: valid inputs unexpectedly have no raw DIFF",
            )

        elif not _is_finite_number(raw_diff):
            check(False, f"{symbol}: raw DIFF is not finite")

        else:
            check(
                eligible_for_diff,
                f"{symbol}: raw DIFF exists without valid inputs",
            )

            expected_display_diff = round(
                float(raw_diff),
                rounding_decimals,
            )

            check(
                displayed_diff == expected_display_diff,
                f"{symbol}: displayed DIFF does not match rounded raw DIFF",
            )

            raw_diffs[symbol] = float(raw_diff)

    # Independently recalculate ranks from unrounded DIFF values.
    expected_ranks = rank_diffs(raw_diffs)

    for symbol in expected_symbols:

        if symbol not in row_by_symbol or symbol not in diagnostics:
            continue

        expected_rank = expected_ranks.get(symbol)
        actual_rank = row_by_symbol[symbol].get("RANK")
        diagnostic_rank = diagnostics[symbol].get("rank")

        check(
            actual_rank == expected_rank,
            f"{symbol}: report rank does not match raw DIFF ranking",
        )

        check(
            diagnostic_rank == expected_rank,
            f"{symbol}: diagnostic rank does not match raw DIFF ranking",
        )

    # Summary checks.
    check(
        summary.get("status") == "CALCULATED_IN_MEMORY",
        "Unexpected report calculation status",
    )

    check(
        summary.get("files_written") == 0,
        "Report indicates files were written",
    )

    check(
        summary.get("symbol_count") == len(expected_symbols),
        "Summary symbol_count mismatch",
    )

    check(
        summary.get("report_row_count") == len(rows),
        "Summary report_row_count mismatch",
    )

    check(
        summary.get("ranked_symbol_count") == len(expected_ranks),
        "Summary ranked_symbol_count mismatch",
    )

    check(
        summary.get("valid_current_rollover_count") == sum(
            d.get("current_rollover_status") == "VALID"
            for d in diagnostics.values()
            if isinstance(d, dict)
        ),
        "Summary current rollover count mismatch",
    )

    check(
        summary.get("valid_average_rollover_count") == sum(
            d.get("average_rollover_status") == "VALID_6M"
            for d in diagnostics.values()
            if isinstance(d, dict)
        ),
        "Summary average rollover count mismatch",
    )

    check(
        summary.get("valid_current_cost_count") == sum(
            d.get("current_cost_status") == "VALID"
            for d in diagnostics.values()
            if isinstance(d, dict)
        ),
        "Summary current cost count mismatch",
    )

    check(
        summary.get("valid_average_cost_count") == sum(
            d.get("average_cost_status") == "VALID_6M"
            for d in diagnostics.values()
            if isinstance(d, dict)
        ),
        "Summary average cost count mismatch",
    )

    return {
        "valid": len(errors) == 0,
        "checks_passed": checks_passed,
        "errors": errors,
    }
