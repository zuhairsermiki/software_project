"""Deterministic evaluation metrics for extraction, tables and document QA."""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any


AMOUNT_FIELDS = ("subtotal", "tax", "total")
DATE_FORMATS = (
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%m/%d/%Y",
    "%d/%m/%Y",
    "%m-%d-%Y",
    "%d-%m-%Y",
    "%b %d, %Y",
    "%B %d, %Y",
)


def normalize_text(value: Any) -> str:
    if value is None:
        return ""
    text = unicodedata.normalize("NFKC", str(value)).casefold()
    text = re.sub(r"[^\w]+", " ", text, flags=re.UNICODE)
    return " ".join(text.split())


def _canonical(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _canonical(value[key]) for key in sorted(value)}
    if isinstance(value, list):
        return [_canonical(item) for item in value]
    if value is None:
        return None
    return normalize_text(value)


def exact_match(prediction: Any, expected: Any) -> bool:
    return _canonical(prediction) == _canonical(expected)


def _decimal(value: Any) -> Decimal | None:
    if value is None:
        return None
    text = str(value).strip().replace(",", "")
    parenthesized_negative = text.startswith("(") and text.endswith(")")
    match = re.search(r"-?\d+(?:\.\d+)?", text)
    if match is None:
        return None
    try:
        amount = Decimal(match.group())
        return -abs(amount) if parenthesized_negative else amount
    except InvalidOperation:
        return None


def amount_match(prediction: Any, expected: Any) -> bool:
    if expected is None:
        return prediction is None or normalize_text(prediction) in {"", "null", "none"}
    predicted_amount = _decimal(prediction)
    expected_amount = _decimal(expected)
    return predicted_amount is not None and predicted_amount == expected_amount


def _date(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    for date_format in DATE_FORMATS:
        try:
            return datetime.strptime(text, date_format).date().isoformat()
        except ValueError:
            continue
    return None


def date_match(prediction: Any, expected: Any) -> bool:
    if expected is None:
        return prediction is None or normalize_text(prediction) in {"", "null", "none"}
    predicted_date = _date(prediction)
    expected_date = _date(expected)
    return predicted_date is not None and predicted_date == expected_date


def ratio(correct: int, total: int) -> dict[str, int | float | None]:
    return {
        "correct": correct,
        "total": total,
        "accuracy": correct / total if total else None,
    }


def score_fields(
    expected: dict[str, Any], prediction: dict[str, Any]
) -> dict[str, Any]:
    per_field = {}
    for key, expected_value in expected.items():
        per_field[key] = exact_match(prediction.get(key), expected_value)

    monetary_pairs = [
        (prediction.get(field), expected.get(field)) for field in AMOUNT_FIELDS
    ]
    expected_items = expected.get("line_items", [])
    predicted_items = prediction.get("line_items", [])
    if not isinstance(expected_items, list):
        expected_items = []
    if not isinstance(predicted_items, list):
        predicted_items = []
    for index, expected_item in enumerate(expected_items):
        predicted_item = (
            predicted_items[index]
            if index < len(predicted_items) and isinstance(predicted_items[index], dict)
            else {}
        )
        for field in ("unit_price", "amount"):
            monetary_pairs.append(
                (predicted_item.get(field), expected_item.get(field))
            )

    amount_correct = sum(amount_match(actual, gold) for actual, gold in monetary_pairs)
    return {
        "per_field": per_field,
        "amounts": ratio(amount_correct, len(monetary_pairs)),
        "date_correct": date_match(prediction.get("date"), expected.get("date")),
    }


def score_table(expected: dict[str, Any], prediction: dict[str, Any]) -> dict[str, Any]:
    expected_headers = expected.get("headers", [])
    predicted_headers = prediction.get("headers", [])
    expected_rows = expected.get("rows", [])
    predicted_rows = prediction.get("rows", [])
    if not isinstance(expected_headers, list):
        expected_headers = []
    if not isinstance(predicted_headers, list):
        predicted_headers = []
    if not isinstance(expected_rows, list):
        expected_rows = []
    if not isinstance(predicted_rows, list):
        predicted_rows = []

    matched_columns = sum(
        index < len(predicted_headers)
        and exact_match(predicted_headers[index], header)
        for index, header in enumerate(expected_headers)
    )
    matched_cells = 0
    expected_cells = 0
    matched_rows = 0
    for row_index, expected_row in enumerate(expected_rows):
        if not isinstance(expected_row, list):
            continue
        predicted_row = (
            predicted_rows[row_index]
            if row_index < len(predicted_rows)
            and isinstance(predicted_rows[row_index], list)
            else []
        )
        row_matches = len(predicted_row) >= len(expected_row)
        for column_index, expected_cell in enumerate(expected_row):
            expected_cells += 1
            actual = (
                predicted_row[column_index]
                if column_index < len(predicted_row)
                else None
            )
            header = (
                normalize_text(expected_headers[column_index])
                if column_index < len(expected_headers)
                else ""
            )
            matches = (
                amount_match(actual, expected_cell)
                if header in {"unit price", "amount", "subtotal", "tax", "total"}
                else exact_match(actual, expected_cell)
            )
            matched_cells += matches
            row_matches = row_matches and matches
        matched_rows += row_matches
    return {
        "rows": ratio(matched_rows, len(expected_rows)),
        "columns": ratio(matched_columns, len(expected_headers)),
        "cells": ratio(matched_cells, expected_cells),
    }


def anls(prediction: Any, expected: Any) -> float:
    left = normalize_text(prediction)
    right = normalize_text(expected)
    if not left and not right:
        return 1.0
    if not left or not right:
        return 0.0

    previous = list(range(len(right) + 1))
    for row_index, left_char in enumerate(left, start=1):
        current = [row_index]
        for column_index, right_char in enumerate(right, start=1):
            current.append(
                min(
                    current[column_index - 1] + 1,
                    previous[column_index] + 1,
                    previous[column_index - 1] + (left_char != right_char),
                )
            )
        previous = current
    similarity = 1 - previous[-1] / max(len(left), len(right))
    return similarity if similarity >= 0.5 else 0.0
