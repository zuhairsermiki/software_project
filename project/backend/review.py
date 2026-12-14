"""Human review state and safe JSON/CSV export helpers."""

from __future__ import annotations

import csv
import io
import json
from copy import deepcopy
from typing import Any


def begin_review(fields: dict[str, Any], flags: list[dict[str, str]]) -> dict[str, Any]:
    original = deepcopy(fields)
    return {
        "original_values": original,
        "corrected_values": deepcopy(original),
        "flags": deepcopy(flags),
        "field_reviews": {},
        "verified": False,
    }


def flatten_table(table: dict[str, Any]) -> dict[str, Any]:
    flat = {}
    for index, value in enumerate(table.get("headers", [])):
        flat[f"headers.{index}"] = value
    for row_index, row in enumerate(table.get("rows", [])):
        for column_index, value in enumerate(row):
            flat[f"rows.{row_index}.{column_index}"] = value
    if "units" in table:
        flat["units"] = table["units"]
    return flat


def begin_table_review(
    table: dict[str, Any], flags: list[dict[str, str]]
) -> dict[str, Any]:
    return begin_review(flatten_table(table), flags)


def apply_review_actions(
    review: dict[str, Any], actions: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    updated = deepcopy(review)
    original = updated["original_values"]
    corrected = updated["corrected_values"]
    field_reviews = updated["field_reviews"]
    for field, action in actions.items():
        if field not in original:
            raise ValueError(f"Unknown review field: {field}")
        if not isinstance(action, dict):
            raise ValueError(f"Review action for {field} must be an object")
        decision = action.get("decision")
        if decision == "confirm":
            value = corrected[field]
        elif decision == "correct" and "corrected_value" in action:
            value = action["corrected_value"]
            corrected[field] = value
        else:
            raise ValueError(
                f"Review action for {field} must confirm or include a corrected_value"
            )
        field_reviews[field] = {
            "original_value": original[field],
            "corrected_value": value,
            "decision": decision,
            "verified": True,
        }
    updated["verified"] = set(field_reviews) == set(original)
    return updated


def update_table_values(
    table: dict[str, Any], corrected_values: dict[str, Any]
) -> dict[str, Any]:
    corrected = deepcopy(table)
    for path, value in corrected_values.items():
        parts = path.split(".")
        if parts[0] == "units" and len(parts) == 1:
            corrected["units"] = value
            continue
        if len(parts) == 2 and parts[0] == "headers":
            corrected["headers"][int(parts[1])] = value
            continue
        if len(parts) == 3 and parts[0] == "rows":
            corrected["rows"][int(parts[1])][int(parts[2])] = value
            continue
        raise ValueError(f"Invalid table review path: {path}")
    return corrected


def export_payload(
    record: dict[str, Any], *, verified_only: bool
) -> dict[str, Any]:
    review = record.get("review")
    verified = bool(review and review.get("verified"))
    if verified_only and not verified:
        raise PermissionError("Human review is incomplete; verified export is blocked")
    if review is None:
        raise ValueError("No field extraction is available to export")
    return {
        "document_id": record["document_id"],
        "filename": record["filename"],
        "verified": verified,
        "original_values": review["original_values"],
        "corrected_values": review["corrected_values"],
        "field_reviews": review["field_reviews"],
        "flags": review["flags"],
    }


def fields_to_csv(payload: dict[str, Any]) -> str:
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(
        ["field", "original_value", "corrected_value", "verified", "decision", "reason"]
    )
    reviews = payload["field_reviews"]
    reasons = {flag["field"]: flag["reason"] for flag in payload["flags"]}
    for field, original in payload["original_values"].items():
        review = reviews.get(field, {})
        writer.writerow(
            [
                field,
                json.dumps(original, ensure_ascii=True),
                json.dumps(payload["corrected_values"].get(field), ensure_ascii=True),
                str(review.get("verified", False)).lower(),
                review.get("decision", ""),
                reasons.get(field, ""),
            ]
        )
    return output.getvalue()


def table_export_payload(record: dict[str, Any], *, verified_only: bool) -> dict[str, Any]:
    table = record.get("table")
    review = record.get("table_review")
    if table is None or review is None:
        raise ValueError("No table extraction is available to export")
    verified = bool(review.get("verified"))
    if verified_only and not verified:
        raise PermissionError("Table review is incomplete; verified export is blocked")
    return {
        "document_id": record["document_id"],
        "filename": record["filename"],
        "verified": verified,
        "original_values": table["values"],
        "corrected_values": update_table_values(
            table["values"], review["corrected_values"]
        ),
        "cell_reviews": review["field_reviews"],
        "flags": review["flags"],
    }


def table_to_csv(payload: dict[str, Any]) -> str:
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    table = payload["corrected_values"]
    writer.writerow(table.get("headers", []))
    for row in table.get("rows", []):
        writer.writerow(row)
    writer.writerow([])
    writer.writerow(["Review details"])
    writer.writerow(
        ["cell", "original_value", "corrected_value", "verified", "reason"]
    )
    reasons = {flag["field"]: flag["reason"] for flag in payload["flags"]}
    original_values = flatten_table(payload["original_values"])
    corrected_values = flatten_table(payload["corrected_values"])
    for cell, original in original_values.items():
        review = payload["cell_reviews"].get(cell, {})
        writer.writerow(
            [
                cell,
                json.dumps(original, ensure_ascii=True),
                json.dumps(corrected_values.get(cell), ensure_ascii=True),
                str(review.get("verified", False)).lower(),
                reasons.get(cell, ""),
            ]
        )
    writer.writerow(["document_verified", str(payload["verified"]).lower()])
    return output.getvalue()
