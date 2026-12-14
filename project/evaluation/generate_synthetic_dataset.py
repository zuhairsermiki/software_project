"""Generate a deterministic, fully synthetic invoice set for evaluation."""

from __future__ import annotations

import argparse
import html
import json
import random
import zipfile
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont


DEFAULT_DATASET_DIR = Path(__file__).resolve().parent / "synthetic_dataset"
FORMATS = ("png", "jpg", "pdf", "docx", "txt")
VENDORS = (
    "Synthetic Vendor Alpha",
    "Synthetic Vendor Bravo",
    "Synthetic Vendor Charlie",
    "Synthetic Vendor Delta",
    "Synthetic Vendor Echo",
    "Synthetic Vendor Foxtrot",
)
ITEMS = (
    "Copy paper",
    "Document folders",
    "Ink cartridge",
    "Shipping labels",
    "Desk notebooks",
    "Archive boxes",
    "Binder clips",
    "Printer toner",
)
CURRENCIES = ("USD", "CAD", "EUR", "GBP")


def _money(cents: int) -> str:
    return f"{cents // 100}.{cents % 100:02d}"


def _make_document(index: int) -> dict[str, Any]:
    rng = random.Random(4800 + index)
    currency = CURRENCIES[(index - 1) % len(CURRENCIES)]
    vendor = VENDORS[(index - 1) % len(VENDORS)]
    invoice_number = f"SYN-{2025 + (index - 1) // 12}-{index:04d}"
    date = f"2025-{(index - 1) % 12 + 1:02d}-{(index * 3 - 1) % 27 + 1:02d}"
    items = []
    for row in range(3):
        quantity = (index + row) % 3 + 1
        unit_cents = 325 + rng.randrange(0, 9000)
        amount_cents = quantity * unit_cents
        items.append(
            {
                "description": ITEMS[(index + row - 1) % len(ITEMS)],
                "quantity": str(quantity),
                "unit_price": _money(unit_cents),
                "amount": _money(amount_cents),
                "_amount_cents": amount_cents,
            }
        )

    calculated_subtotal = sum(item["_amount_cents"] for item in items)
    failure_cases = []
    if index % 10 == 1:
        subtotal_cents = calculated_subtotal + 100
        failure_cases.append("subtotal_does_not_match_line_items")
    else:
        subtotal_cents = calculated_subtotal
    tax_cents = (subtotal_cents * 8 + 50) // 100
    tax_is_missing = index % 10 == 0
    date_is_unreadable = index % 10 == 2
    if tax_is_missing:
        tax_cents = 0
        failure_cases.append("tax_not_shown")
    if date_is_unreadable:
        failure_cases.append("date_unreadable")
    total_cents = subtotal_cents + tax_cents

    public_items = [
        {key: value for key, value in item.items() if not key.startswith("_")}
        for item in items
    ]
    qa_types = ("span", "multi-span", "count", "arithmetic")
    question_type = qa_types[(index - 1) % len(qa_types)]
    if question_type == "span":
        question, answer = "What is the invoice number?", invoice_number
    elif question_type == "multi-span":
        question = "Which vendor and invoice date are shown?"
        answer = f"{vendor} | {'unreadable' if date_is_unreadable else date}"
    elif question_type == "count":
        question, answer = "How many line items are listed?", "3"
    else:
        question = "What is the total amount due?"
        answer = f"{currency} {_money(total_cents)}"

    labels = {
        "vendor": vendor,
        "date": None if date_is_unreadable else date,
        "invoice_number": invoice_number,
        "currency": currency,
        "subtotal": _money(subtotal_cents),
        "tax": None if tax_is_missing else _money(tax_cents),
        "total": _money(total_cents),
        "line_items": public_items,
    }
    return {
        "document_id": f"synthetic-{index:03d}",
        "format": FORMATS[(index - 1) % len(FORMATS)],
        "fields": labels,
        "table": {
            "headers": ["Description", "Quantity", "Unit Price", "Amount"],
            "rows": [
                [
                    item["description"],
                    item["quantity"],
                    item["unit_price"],
                    item["amount"],
                ]
                for item in public_items
            ],
        },
        "questions": [
            {
                "type": question_type,
                "question": question,
                "answer": answer,
            }
        ],
        "failure_cases": failure_cases,
        "_render": {
            "vendor": vendor,
            "invoice_number": invoice_number,
            "date_text": "unreadable" if date_is_unreadable else date,
            "currency": currency,
            "subtotal": _money(subtotal_cents),
            "tax_text": "not separately shown" if tax_is_missing else _money(tax_cents),
            "total": _money(total_cents),
            "items": public_items,
        },
    }


def _document_text(record: dict[str, Any]) -> str:
    render = record["_render"]
    lines = [
        "SYNTHETIC TEST DOCUMENT - NOT FOR PAYMENT",
        "INVOICE",
        render["vendor"],
        "1 Example Way, Sample City",
        f"Invoice number: {render['invoice_number']}",
        f"Date: {render['date_text']}",
        f"Currency: {render['currency']}",
        "",
        "DESCRIPTION | QTY | UNIT PRICE | AMOUNT",
    ]
    for item in render["items"]:
        lines.append(
            f"{item['description']} | {item['quantity']} | "
            f"{item['unit_price']} | {item['amount']}"
        )
    lines.extend(
        [
            "",
            f"Subtotal: {render['currency']} {render['subtotal']}",
            f"Tax: {render['tax_text']}",
            f"TOTAL DUE: {render['currency']} {render['total']}",
            "Synthetic evaluation sample; no real supplier or transaction.",
        ]
    )
    return "\n".join(lines)


def _write_docx(path: Path, text: str) -> None:
    paragraphs = "".join(
        "<w:p><w:r><w:t xml:space=\"preserve\">"
        f"{html.escape(line)}"
        "</w:t></w:r></w:p>"
        for line in text.splitlines()
    )
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{paragraphs}<w:sectPr/></w:body></w:document>"
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        "</Types>"
    )
    relationships = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="word/document.xml"/>'
        "</Relationships>"
    )
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", relationships)
        archive.writestr("word/document.xml", document)


def _write_image(path: Path, text: str, image_format: str) -> None:
    image = Image.new("RGB", (1600, 2200), "white")
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.load_default(size=34)
    except TypeError:
        bundled_font = Path(ImageFont.__file__).parent / "fonts" / "DejaVuSans.ttf"
        if not bundled_font.is_file():
            raise RuntimeError("Pillow needs a scalable font to create synthetic pages")
        font = ImageFont.truetype(str(bundled_font), size=34)
    y = 110
    for line in text.splitlines():
        draw.text((100, y), line, fill="#172b3a", font=font)
        y += 86 if line else 46
    if image_format == "PNG":
        image.save(path, format="PNG", dpi=(150, 150), optimize=True)
    elif image_format == "JPEG":
        image.save(path, format="JPEG", dpi=(150, 150), quality=94, optimize=True)
    else:
        image.save(path, format="PDF", resolution=150.0)


def generate_dataset(output_dir: Path = DEFAULT_DATASET_DIR) -> dict[str, Any]:
    output_dir = Path(output_dir)
    documents_dir = output_dir / "documents"
    documents_dir.mkdir(parents=True, exist_ok=True)
    entries = []
    for index in range(1, 31):
        record = _make_document(index)
        extension = record["format"]
        filename = f"{record['document_id']}.{extension}"
        text = _document_text(record)
        target = documents_dir / filename
        if extension == "txt":
            target.write_text(text + "\n", encoding="utf-8")
        elif extension == "docx":
            _write_docx(target, text)
        else:
            image_format = {"png": "PNG", "jpg": "JPEG", "pdf": "PDF"}[extension]
            _write_image(target, text, image_format)
        entries.append(
            {
                key: value
                for key, value in record.items()
                if key not in {"_render", "format"}
            }
            | {"filename": filename, "format": extension.upper()}
        )

    manifest = {
        "dataset_name": "Local Finance Synthetic Invoice Set",
        "dataset_version": 1,
        "synthetic": True,
        "description": (
            "Thirty deterministic synthetic invoices. All suppliers, addresses, "
            "identifiers, dates and amounts are fabricated for evaluation."
        ),
        "supported_formats": list(FORMATS),
        "documents": entries,
    }
    (output_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=True) + "\n",
        encoding="utf-8",
    )
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_DATASET_DIR)
    args = parser.parse_args()
    manifest = generate_dataset(args.output_dir)
    print(
        f"Generated {len(manifest['documents'])} labelled synthetic documents "
        f"under {args.output_dir}"
    )


if __name__ == "__main__":
    main()
