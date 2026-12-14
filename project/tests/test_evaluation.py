import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from project.backend.evaluation_store import EvaluationStore
from project.backend.documents import import_document
from project.backend.validation import validate_fields
from project.evaluation.evaluate import _aggregate_configuration
from project.evaluation.generate_synthetic_dataset import generate_dataset
from project.evaluation.metrics import (
    amount_match,
    anls,
    date_match,
    score_fields,
    score_table,
)


class SyntheticDatasetTests(unittest.TestCase):
    def test_generates_thirty_labelled_documents_across_supported_formats(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = generate_dataset(root)
            entries = manifest["documents"]
            self.assertTrue(manifest["synthetic"])
            self.assertEqual(30, len(entries))
            self.assertEqual(
                {"docx": 6, "jpg": 6, "pdf": 6, "png": 6, "txt": 6},
                {
                    extension: sum(
                        entry["format"].lower() == extension for entry in entries
                    )
                    for extension in ("docx", "jpg", "pdf", "png", "txt")
                },
            )
            self.assertEqual(30, sum(len(entry["questions"]) for entry in entries))
            self.assertTrue(all(entry["fields"]["vendor"] for entry in entries))
            self.assertTrue(
                all((root / "documents" / entry["filename"]).is_file() for entry in entries)
            )
            docx = root / "documents" / "synthetic-004.docx"
            with zipfile.ZipFile(docx) as archive:
                self.assertIsNone(archive.testzip())
                self.assertIn("word/document.xml", archive.namelist())
            for entry in entries[:3]:
                document_path = root / "documents" / entry["filename"]
                imported = import_document(
                    entry["filename"],
                    document_path.read_bytes(),
                    max_pages=4,
                )
                self.assertEqual(1, imported.page_count)
                self.assertEqual([1], imported.active_pages)
            self.assertEqual(
                manifest,
                json.loads((root / "manifest.json").read_text(encoding="utf-8")),
            )

    def test_seeded_failure_cases_are_labelled(self):
        with tempfile.TemporaryDirectory() as directory:
            manifest = generate_dataset(Path(directory))
        failure_cases = {
            failure
            for entry in manifest["documents"]
            for failure in entry["failure_cases"]
        }
        self.assertEqual(
            {
                "subtotal_does_not_match_line_items",
                "tax_not_shown",
                "date_unreadable",
            },
            failure_cases,
        )

    def test_deterministic_validation_detects_each_seeded_failure_in_gold_labels(self):
        expected_fields = {
            "subtotal_does_not_match_line_items": "line_items",
            "tax_not_shown": "tax",
            "date_unreadable": "date",
        }
        with tempfile.TemporaryDirectory() as directory:
            manifest = generate_dataset(Path(directory))
        for entry in manifest["documents"]:
            flags = validate_fields(entry["fields"])
            flagged_fields = {flag["field"] for flag in flags}
            for case in entry["failure_cases"]:
                self.assertIn(expected_fields[case], flagged_fields)


class EvaluationMetricTests(unittest.TestCase):
    def test_scores_fields_amounts_dates_and_tables_deterministically(self):
        expected_fields = {
            "vendor": "Northstar Office Supply",
            "date": "2025-01-02",
            "subtotal": "10.00",
            "tax": "0.80",
            "total": "10.80",
            "line_items": [
                {
                    "description": "Copy paper",
                    "quantity": "2",
                    "unit_price": "5.00",
                    "amount": "10.00",
                }
            ],
        }
        predicted_fields = {
            **expected_fields,
            "date": "01/02/2025",
            "total": "USD 10.80",
        }
        field_score = score_fields(expected_fields, predicted_fields)
        self.assertTrue(field_score["date_correct"])
        self.assertEqual(5, field_score["amounts"]["correct"])
        self.assertEqual(5, field_score["amounts"]["total"])

        table = {
            "headers": ["Description", "Quantity"],
            "rows": [["Copy paper", "2"]],
        }
        table_score = score_table(table, table)
        self.assertEqual(1.0, table_score["rows"]["accuracy"])
        self.assertEqual(1.0, table_score["columns"]["accuracy"])
        self.assertEqual(1.0, table_score["cells"]["accuracy"])

    def test_unreadable_values_and_partial_qa_are_not_counted_as_exact(self):
        self.assertFalse(date_match("2025-01-02", None))
        self.assertTrue(amount_match("(1,234.50)", "-1234.50"))
        self.assertEqual(0.0, anls("unrelated answer", "invoice total"))
        self.assertGreaterEqual(anls("invoice 123", "invoice 124"), 0.5)

    def test_aggregates_latency_memory_and_seeded_validation_detection(self):
        counts = {"correct": 1, "total": 1, "accuracy": 1.0}
        document = {
            "field_score": {
                "per_field": {"vendor": True},
                "amounts": counts,
                "date_correct": True,
            },
            "table_score": {"rows": counts, "columns": counts, "cells": counts},
            "question_scores": [{"type": "count", "exact_match": True, "anls": 1.0}],
            "failure_cases": ["date_unreadable"],
            "validation_case_results": {"date_unreadable": True},
            "document_inference_seconds": 0.5,
            "question_times": [0.2],
            "ram_peaks_mb": [100.0],
            "vram_peaks_mb": [500.0],
        }

        report = _aggregate_configuration([document])

        self.assertEqual(0.5, report["latency"]["median_document_seconds"])
        self.assertEqual(100.0, report["memory"]["peak_ram_mb"])
        self.assertEqual(500.0, report["memory"]["peak_vram_mb"])
        self.assertEqual(
            1.0,
            report["failure_cases"]["date_unreadable"]["validation_detection"][
                "accuracy"
            ],
        )


class EvaluationStoreTests(unittest.TestCase):
    def test_persists_latest_report_atomically_in_local_data(self):
        with tempfile.TemporaryDirectory() as directory:
            store = EvaluationStore(Path(directory))
            report = {"schema_version": 1, "configurations": {"base": {}, "adapter": {}}}

            self.assertIsNone(store.get_latest())
            store.save(report)

            self.assertEqual(report, store.get_latest())

    def test_rejects_report_without_both_configurations(self):
        with tempfile.TemporaryDirectory() as directory:
            store = EvaluationStore(Path(directory))
            with self.assertRaisesRegex(ValueError, "base and adapter"):
                store.save({"schema_version": 1, "configurations": {"base": {}}})


if __name__ == "__main__":
    unittest.main()
