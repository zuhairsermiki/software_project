import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from project.backend.documents import DocumentPage, ImportedDocument
from project.backend.history import HistoryStore, default_data_dir
from project.backend.review_cli import review_document
from project.backend.review import (
    apply_review_actions,
    begin_review,
    export_payload,
    fields_to_csv,
)
from project.backend.validation import parse_amount, validate_fields, validate_table


class ValidationTests(unittest.TestCase):
    def test_amount_parser_handles_currency_and_parentheses(self):
        self.assertEqual("-1234.50", str(parse_amount("($1,234.50)")))
        self.assertIsNone(parse_amount("not a number"))

    def test_flags_missing_malformed_and_arithmetic_values_with_reasons(self):
        flags = validate_fields(
            {
                "vendor": "Example",
                "date": "2026-02-31",
                "invoice_number": "A-10",
                "currency": "USD",
                "subtotal": "10.00",
                "tax": "2.00",
                "total": "15.00",
                "line_items": [{"description": "Widget", "amount": "11.00"}],
            }
        )

        flagged_fields = {flag["field"] for flag in flags}
        self.assertIn("date", flagged_fields)
        self.assertIn("line_items", flagged_fields)
        self.assertIn("total", flagged_fields)
        self.assertTrue(all(flag["reason"] for flag in flags))

    def test_table_validator_flags_ragged_and_empty_cells(self):
        flags = validate_table(
            {"headers": ["Date", "Amount"], "rows": [["2026-01-01"], ["", "4.00"]]}
        )
        self.assertEqual(
            {"rows.0", "rows.1.0"},
            {flag["field"] for flag in flags},
        )
        self.assertTrue(all(flag["reason"] for flag in flags))


class ReviewTests(unittest.TestCase):
    def test_verification_requires_confirmation_of_every_field(self):
        fields = {"vendor": "Example", "total": "12.00"}
        review = begin_review(fields, [{"field": "total", "reason": "Check total"}])
        review = apply_review_actions(review, {"total": {"decision": "confirm"}})
        self.assertFalse(review["verified"])

        review = apply_review_actions(
            review, {"vendor": {"decision": "correct", "corrected_value": "Example Ltd"}}
        )
        self.assertTrue(review["verified"])
        self.assertEqual("Example", review["original_values"]["vendor"])
        self.assertEqual("Example Ltd", review["corrected_values"]["vendor"])
        self.assertEqual("12.00", review["original_values"]["total"])

    def test_verified_export_is_blocked_until_review_finishes(self):
        record = {
            "document_id": "id",
            "filename": "invoice.png",
            "review": begin_review({"total": "12.00"}, []),
        }
        with self.assertRaises(PermissionError):
            export_payload(record, verified_only=True)
        payload = export_payload(record, verified_only=False)
        self.assertFalse(payload["verified"])
        self.assertIn("original_value", fields_to_csv(payload))

    def test_command_line_review_requires_explicit_human_answers(self):
        record = {
            "document_id": "id",
            "fields": {"vendor": "Example", "total": "12.00"},
            "review": begin_review(
                {"vendor": "Example", "total": "12.00"},
                [{"field": "total", "reason": "Check total"}],
            ),
            "status": "needs_review",
        }

        class FakeStore:
            def get_record(self, _document_id):
                return record

            def update_record(self, _document_id, updated):
                record.update(updated)
                return record

        answers = iter(["y", "e", "13.00"])
        verified = review_document(
            FakeStore(),
            "id",
            input_fn=lambda _prompt: next(answers),
            output_fn=lambda _line: None,
        )

        self.assertTrue(verified)
        self.assertEqual("12.00", record["review"]["original_values"]["total"])
        self.assertEqual("13.00", record["review"]["corrected_values"]["total"])


class HistoryTests(unittest.TestCase):
    def test_windows_default_data_dir_uses_local_appdata(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(
                os.environ,
                {
                    "LOCAL_FINANCE_DATA_DIR": "",
                    "LOCALAPPDATA": directory,
                },
            ):
                self.assertEqual(
                    Path(directory) / "LocalFinanceDocumentAssistant" / "data",
                    default_data_dir(),
                )

    def test_history_persists_document_pages_and_extraction_without_embedding_model(self):
        with tempfile.TemporaryDirectory() as directory:
            store = HistoryStore(Path(directory))
            image = Image.new("RGB", (32, 24), color=(200, 200, 200))
            document = ImportedDocument(
                id="6232d0a2-4e16-46e9-a40e-f6188eafbe07",
                filename="invoice.png",
                page_count=1,
                active_pages=[1],
                pages={1: DocumentPage(1, image, image.copy())},
            )
            store.save_document(document, b"original-file")
            fields = {
                "vendor": "Example",
                "date": None,
                "invoice_number": None,
                "currency": "USD",
                "subtotal": "12.00",
                "tax": "0.00",
                "total": "12.00",
                "line_items": [],
            }
            store.save_extraction(
                document.id,
                fields,
                [{"field": "date", "reason": "Value is missing"}],
            )
            store.save_answer(
                document.id,
                question="What is the total?",
                answer="12.00",
                page_number=1,
                response_time_seconds=0.25,
                use_adapter=True,
            )

            restored = HistoryStore(Path(directory))
            record = restored.get_record(document.id)
            loaded = restored.load_document(document.id)

            self.assertEqual("needs_review", record["status"])
            self.assertEqual(fields, record["review"]["original_values"])
            self.assertEqual("12.00", record["qa_history"][0]["answer"])
            self.assertEqual([document.id], [item["document_id"] for item in restored.list_documents()])
            self.assertEqual((32, 24), loaded.pages[1].image.size)
            store.close()
            restored.close()


if __name__ == "__main__":
    unittest.main()
