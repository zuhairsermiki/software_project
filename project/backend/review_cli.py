"""Required command-line human review workflow."""

from __future__ import annotations

import argparse
import json
from typing import Callable

from project.backend.history import HistoryStore, default_data_dir
from project.backend.review import apply_review_actions, update_table_values
from project.backend.validation import validate_fields, validate_table


def _collect_actions(review, label, input_fn, output_fn):
    actions = {}
    flag_reasons = {flag["field"]: flag["reason"] for flag in review["flags"]}
    for field, value in review["corrected_values"].items():
        output_fn(f"{label}{field}: current={value!r}")
        if field in flag_reasons:
            output_fn(f"  Flag: {flag_reasons[field]}")
        decision = input_fn("Confirm [y], correct [e], or skip [s]? ").strip().lower()
        if decision == "y":
            actions[field] = {"decision": "confirm"}
        elif decision == "e":
            corrected = input_fn("Corrected value: ")
            if isinstance(value, (dict, list)):
                try:
                    corrected = json.loads(corrected)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"{field} correction must be valid JSON") from exc
            actions[field] = {"decision": "correct", "corrected_value": corrected}
        elif decision not in {"", "s"}:
            raise ValueError(f"Unknown review choice for {field}")
    return actions


def review_document(
    store: HistoryStore,
    document_id: str,
    *,
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
) -> bool:
    record = store.get_record(document_id)
    review = record.get("review")
    table_review = record.get("table_review")
    if review is None and table_review is None:
        raise ValueError("This document has no extracted fields to review")

    if review is not None:
        review = apply_review_actions(
            review, _collect_actions(review, "", input_fn, output_fn)
        )
        record["review"] = review
        record["fields"] = review["corrected_values"]
        record["current_flags"] = validate_fields(review["corrected_values"])
    if table_review is not None:
        table_review = apply_review_actions(
            table_review,
            _collect_actions(table_review, "table ", input_fn, output_fn),
        )
        record["table_review"] = table_review
        record["table"]["values"] = update_table_values(
            record["table"]["values"], table_review["corrected_values"]
        )
        record["table"]["flags"] = validate_table(record["table"]["values"])
    review_groups = [
        group for group in (review, table_review) if group is not None
    ]
    verified = all(group["verified"] for group in review_groups)
    record["status"] = "verified" if verified else "needs_review"
    store.update_record(document_id, record)
    output_fn(
        "Review complete; record verified."
        if verified
        else "Review incomplete; record remains unverified."
    )
    return verified


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("document_id", help="Document ID shown in local history")
    parser.add_argument(
        "--data-dir",
        default=str(default_data_dir()),
        help="Local data folder (defaults to LOCAL_FINANCE_DATA_DIR or app data)",
    )
    args = parser.parse_args()
    review_document(HistoryStore(args.data_dir), args.document_id)


if __name__ == "__main__":
    main()
