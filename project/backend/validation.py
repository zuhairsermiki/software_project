"""Deterministic checks for extracted financial values and tables."""

from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any


AMOUNT_FIELDS = ("subtotal", "tax", "total")
DATE_FORMATS = (
    "%Y-%m-%d",
    "%m/%d/%Y",
    "%d/%m/%Y",
    "%m-%d-%Y",
    "%d-%m-%Y",
    "%Y/%m/%d",
)


def parse_amount(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    text = str(value).strip()
    if not text:
        return None
    negative = text.startswith("(") and text.endswith(")")
    text = text.strip("()").replace(",", "")
    text = re.sub(r"[^0-9.+-]", "", text)
    if not text or text in {"+", "-", ".", "+.", "-."}:
        return None
    try:
        amount = Decimal(text)
    except InvalidOperation:
        return None
    if not amount.is_finite():
        return None
    return -amount if negative else amount


def _valid_date(value: Any) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    return any(
        _date_matches(value.strip(), date_format)
        for date_format in DATE_FORMATS
    )


def _date_matches(value: str, date_format: str) -> bool:
    try:
        datetime.strptime(value, date_format)
        return True
    except ValueError:
        return False


def validate_fields(fields: dict[str, Any], tolerance: Decimal = Decimal("0.01")) -> list[dict[str, str]]:
    flags: list[dict[str, str]] = []

    def flag(field: str, reason: str) -> None:
        flags.append({"field": field, "reason": reason})

    for field in ("vendor", "date", "invoice_number", "currency", *AMOUNT_FIELDS):
        value = fields.get(field)
        if value is None or value == "":
            flag(field, "Value is missing; a person must review it.")
        elif field == "date" and not _valid_date(value):
            flag(field, "Date is malformed; use a recognizable calendar date.")
        elif field in AMOUNT_FIELDS and parse_amount(value) is None:
            flag(field, "Amount is malformed or unreadable; verify it against the page.")

    subtotal = parse_amount(fields.get("subtotal"))
    tax = parse_amount(fields.get("tax"))
    total = parse_amount(fields.get("total"))
    line_items = fields.get("line_items", [])
    line_amounts: list[Decimal] = []
    malformed_line_items = False
    if not isinstance(line_items, list):
        flag("line_items", "Line items are not a list and cannot be validated.")
    else:
        for index, item in enumerate(line_items):
            amount = parse_amount(item.get("amount")) if isinstance(item, dict) else None
            if amount is None:
                flag(
                    f"line_items.{index}.amount",
                    "Line-item amount is missing or malformed.",
                )
                malformed_line_items = True
            else:
                line_amounts.append(amount)

    if line_items and not malformed_line_items and subtotal is not None:
        line_sum = sum(line_amounts, Decimal(0))
        if abs(line_sum - subtotal) > tolerance:
            flag(
                "line_items",
                f"Line-item sum ({line_sum}) does not match subtotal ({subtotal}).",
            )
        if total is not None and abs(line_sum - total) > tolerance:
            flag(
                "line_items",
                f"Line-item sum ({line_sum}) does not match total ({total}).",
            )
    if subtotal is not None and tax is not None and total is not None:
        if abs(subtotal + tax - total) > tolerance:
            flag(
                "total",
                f"Subtotal plus tax ({subtotal + tax}) does not equal total ({total}).",
            )
    return flags


def validate_table(table: dict[str, Any]) -> list[dict[str, str]]:
    headers = table.get("headers")
    rows = table.get("rows")
    flags: list[dict[str, str]] = []
    if not isinstance(headers, list) or not headers:
        return [{"field": "headers", "reason": "Table headers are missing or malformed."}]
    if not isinstance(rows, list):
        return [{"field": "rows", "reason": "Table rows are missing or malformed."}]
    for row_index, row in enumerate(rows):
        if not isinstance(row, list):
            flags.append(
                {"field": f"rows.{row_index}", "reason": "Table row is malformed."}
            )
            continue
        if len(row) != len(headers):
            flags.append(
                {
                    "field": f"rows.{row_index}",
                    "reason": f"Row has {len(row)} cells; expected {len(headers)}.",
                }
            )
        for column_index, value in enumerate(row):
            if value is None or value == "":
                flags.append(
                    {
                        "field": f"rows.{row_index}.{column_index}",
                        "reason": "Table cell is missing or unreadable.",
                    }
                )
    for cell in table.get("missing_cells", []):
        flags.append(
            {
                "field": str(cell),
                "reason": "Model marked this table cell as missing or unreadable.",
            }
        )
    return flags
