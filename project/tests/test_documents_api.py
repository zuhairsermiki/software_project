import copy
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image

from project.backend.app import create_app
from project.backend.documents import import_document
from project.backend.review import begin_review, begin_table_review


def png_bytes(width=128, height=96):
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), color=(235, 235, 235)).save(buffer, format="PNG")
    return buffer.getvalue()


def multipage_pdf_bytes(count=5):
    images = [Image.new("RGB", (72, 72), color=(index * 30, 50, 80)) for index in range(count)]
    buffer = io.BytesIO()
    images[0].save(buffer, format="PDF", save_all=True, append_images=images[1:])
    return buffer.getvalue()


class FakeModelRuntime:
    """Test double; never loads or calls the real model."""

    def __init__(self):
        self.extraction_raw = '{"vendor":"Example","total":"12.00"}'
        self.settings = {}
        self.questions = []

    def configure(self, **settings):
        self.settings = settings

    def answer(self, images, question, use_adapter=True):
        self.questions.append(question)
        return {
            "answer": "fake answer",
            "response_time_seconds": 0.01,
            "use_adapter": use_adapter,
        }

    def extract_json(self, images, use_adapter=True):
        return {
            "raw_json": self.extraction_raw,
            "response_time_seconds": 0.02,
            "use_adapter": use_adapter,
        }

    def extract_table_json(self, images, use_adapter=True):
        return {
            "raw_json": '{"headers":["Item","Amount"],"rows":[["A","12.00"]]}',
            "response_time_seconds": 0.03,
            "use_adapter": use_adapter,
        }


class FakeHistoryStore:
    """Test double for route tests; no Chroma process or network access."""

    def __init__(self, data_dir):
        self.data_dir = Path(data_dir)
        self.records = {}

    def save_document(self, document, original):
        source_path = (
            self.data_dir / "uploads" / document.id / document.filename
        )
        source_path.parent.mkdir(parents=True, exist_ok=True)
        source_path.write_bytes(original)
        record = {
            "document_id": document.id,
            "filename": document.filename,
            "page_count": document.page_count,
            "active_pages": document.active_pages,
            "source_path": str(source_path),
            "status": "imported",
            "created_at": "2026-01-01T00:00:00+00:00",
            "updated_at": "2026-01-01T00:00:00+00:00",
            "fields": None,
            "table": None,
            "review": None,
            "table_review": None,
            "qa_history": [],
        }
        self.records[document.id] = record
        return record

    def replace_page_selection(self, document):
        record = self.records[document.id]
        record["page_count"] = document.page_count
        record["active_pages"] = document.active_pages
        record["status"] = "imported"
        record["fields"] = None
        record["table"] = None
        record["review"] = None
        record["table_review"] = None
        return record

    def get_record(self, document_id):
        return copy.deepcopy(self.records[document_id])

    def list_documents(self):
        return [copy.deepcopy(value) for value in self.records.values()]

    def save_extraction(self, document_id, fields, flags):
        record = self.records[document_id]
        record["fields"] = fields
        record["review"] = begin_review(fields, flags)
        record["status"] = "needs_review"
        return copy.deepcopy(record)

    def save_answer(self, document_id, **answer):
        item = {
            "answer_id": "fake-answer-id",
            "created_at": "2026-01-01T00:00:00+00:00",
            **answer,
            "flagged_for_review": False,
        }
        self.records[document_id]["qa_history"].append(item)
        return item

    def flag_answer(self, document_id, answer_id):
        for answer in self.records[document_id]["qa_history"]:
            if answer["answer_id"] == answer_id:
                answer["flagged_for_review"] = True
                return answer
        raise FileNotFoundError(answer_id)

    def save_table(self, document_id, table, flags):
        record = self.records[document_id]
        record["table"] = {"values": table, "flags": flags}
        record["table_review"] = begin_table_review(table, flags)
        record["status"] = "needs_review"

    def update_record(self, document_id, record):
        self.records[document_id] = copy.deepcopy(record)
        return copy.deepcopy(record)

    def write_export(self, document_id, extension, content):
        path = self.data_dir / "exports" / f"{document_id}{extension}"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path


class DocumentImportTests(unittest.TestCase):
    def test_imports_image_and_caps_active_pages(self):
        document = import_document("invoice.png", png_bytes())

        self.assertEqual(1, document.page_count)
        self.assertEqual([1], document.active_pages)
        self.assertEqual((128, 96), document.pages[1].image.size)

    def test_image_is_fitted_to_max_pixels(self):
        document = import_document("invoice.png", png_bytes(1000, 1000), max_pixels=10_000)
        self.assertLessEqual(
            document.pages[1].image.width * document.pages[1].image.height,
            10_000,
        )

    def test_pdf_defaults_to_four_pages_and_requires_explicit_override(self):
        data = multipage_pdf_bytes()

        document = import_document("statement.pdf", data)
        self.assertEqual(5, document.page_count)
        self.assertEqual([1, 2, 3, 4], document.active_pages)
        self.assertEqual(set(document.active_pages), set(document.pages))

        with self.assertRaisesRegex(ValueError, "override_page_cap"):
            import_document(
                "statement.pdf",
                data,
                selected_pages=[1, 2, 3, 4, 5],
            )

        overridden = import_document(
            "statement.pdf",
            data,
            selected_pages=[5, 1, 3, 3],
            override_page_cap=True,
        )
        self.assertEqual([5, 1, 3], overridden.active_pages)

    def test_preview_uses_200_dpi_and_processing_image_uses_150_dpi(self):
        document = import_document("statement.pdf", multipage_pdf_bytes(count=1))
        processing = document.pages[1].image
        preview = document.pages[1].preview

        self.assertGreater(preview.width, processing.width)
        self.assertGreater(preview.height, processing.height)

    def test_rejects_unsupported_and_corrupt_files(self):
        with self.assertRaisesRegex(ValueError, "Unsupported file type"):
            import_document("invoice.csv", b"a,b")
        with self.assertRaisesRegex(ValueError, "could not be decoded"):
            import_document("invoice.png", b"not an image")

    def test_office_conversion_requires_image_bundled_libreoffice(self):
        with patch("project.backend.documents.shutil.which", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "Install it in the application image"):
                import_document("invoice.docx", b"not a real document")


class DocumentApiTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.runtime = FakeModelRuntime()
        history = FakeHistoryStore(self.temporary_directory.name)
        self.client = TestClient(
            create_app(model_runtime=self.runtime, history_store=history)
        )
        response = self.client.post(
            "/api/documents",
            files={"file": ("invoice.png", png_bytes(), "image/png")},
        )
        self.assertEqual(200, response.status_code, response.text)
        self.document_id = response.json()["document_id"]

    def tearDown(self):
        self.client.close()
        self.temporary_directory.cleanup()

    def test_upload_and_preview_are_local(self):
        upload = self.client.get("/api/health")
        preview = self.client.get(
            f"/api/documents/{self.document_id}/pages/1/preview"
        )

        self.assertEqual("local", upload.json()["processing"])
        self.assertEqual(200, preview.status_code)
        self.assertEqual("image/png", preview.headers["content-type"])

    def test_question_and_field_and_table_routes(self):
        question = self.client.post(
            f"/api/documents/{self.document_id}/questions",
            json={"page_number": 1, "question": "What is the total?"},
        )
        fields = self.client.post(
            f"/api/documents/{self.document_id}/extract",
            json={"page_number": 1},
        )
        table = self.client.post(
            f"/api/documents/{self.document_id}/tables/extract",
            json={"page_number": 1},
        )

        self.assertEqual("fake answer", question.json()["answer"])
        self.assertEqual(1, question.json()["page_number"])
        answer_id = question.json()["answer_id"]
        history = self.client.get(f"/api/history/{self.document_id}").json()
        self.assertEqual("What is the total?", history["qa_history"][0]["question"])
        flagged = self.client.post(
            f"/api/documents/{self.document_id}/questions/flag",
            json={"answer_id": answer_id},
        )
        self.assertTrue(flagged.json()["flagged_for_review"])
        updated_history = self.client.get(
            f"/api/history/{self.document_id}"
        ).json()
        self.assertTrue(updated_history["qa_history"][0]["flagged_for_review"])
        self.assertEqual("Example", fields.json()["fields"]["vendor"])
        self.assertIsNone(fields.json()["fields"]["tax"])
        self.assertEqual([], fields.json()["fields"]["line_items"])
        self.assertEqual([["A", "12.00"]], table.json()["table"]["rows"])

    def test_conversation_history_endpoint_lists_saved_answers_for_the_hub(self):
        question = "What is the total?"
        self.client.post(
            f"/api/documents/{self.document_id}/questions",
            json={"page_number": 1, "question": question},
        )

        response = self.client.get("/api/history/conversations")

        self.assertEqual(200, response.status_code)
        self.assertEqual(
            [
                {
                    "answer_id": "fake-answer-id",
                    "created_at": "2026-01-01T00:00:00+00:00",
                    "question": question,
                    "answer": "fake answer",
                    "page_number": 1,
                    "response_time_seconds": 0.01,
                    "use_adapter": True,
                    "flagged_for_review": False,
                    "document_id": self.document_id,
                    "filename": "invoice.png",
                }
            ],
            response.json(),
        )

    def test_follow_up_questions_receive_recent_saved_conversation_context(self):
        first_question = "Who is the vendor?"
        follow_up = "What is its invoice number?"
        self.client.post(
            f"/api/documents/{self.document_id}/questions",
            json={"page_number": 1, "question": first_question},
        )
        self.client.post(
            f"/api/documents/{self.document_id}/questions",
            json={"page_number": 1, "question": follow_up},
        )

        model_question = self.runtime.questions[-1]
        self.assertIn(f"User (page 1): {first_question}", model_question)
        self.assertIn("Assistant: fake answer", model_question)
        self.assertIn(f"Current question: {follow_up}", model_question)
        stored = self.client.get(f"/api/history/{self.document_id}").json()
        self.assertEqual(
            [first_question, follow_up],
            [item["question"] for item in stored["qa_history"]],
        )

    def test_invalid_model_json_is_reported_as_failed_extraction(self):
        self.runtime.extraction_raw = "not json"
        response = self.client.post(
            f"/api/documents/{self.document_id}/extract",
            json={"page_number": 1},
        )

        self.assertEqual(502, response.status_code)
        self.assertIn("invalid JSON", response.json()["detail"])

    def test_review_blocks_verified_export_until_every_field_is_confirmed(self):
        self.client.post(
            f"/api/documents/{self.document_id}/extract",
            json={"page_number": 1},
        )
        blocked = self.client.post(
            f"/api/documents/{self.document_id}/export",
            json={"format": "json", "verified": True},
        )
        unverified = self.client.post(
            f"/api/documents/{self.document_id}/export",
            json={"format": "json", "verified": False},
        )
        history = self.client.get("/api/history").json()
        fields = self.client.get(f"/api/history/{self.document_id}").json()["fields"]
        actions = {
            key: (
                {"decision": "correct", "corrected_value": "13.00"}
                if key == "total"
                else {"decision": "confirm"}
            )
            for key in fields
        }
        reviewed = self.client.post(
            f"/api/documents/{self.document_id}/review",
            json={"actions": actions},
        )
        exported = self.client.post(
            f"/api/documents/{self.document_id}/export",
            json={"format": "json", "verified": True},
        )
        csv_export = self.client.post(
            f"/api/documents/{self.document_id}/export",
            json={"format": "csv", "verified": True},
        )

        self.assertEqual(409, blocked.status_code)
        self.assertEqual("false", unverified.headers["x-verified"])
        self.assertFalse(json.loads(unverified.content)["verified"])
        self.assertEqual("needs_review", history[0]["status"])
        self.assertTrue(reviewed.json()["verified"])
        self.assertEqual(200, exported.status_code)
        self.assertEqual("true", exported.headers["x-verified"])
        payload = json.loads(exported.content)
        self.assertTrue(payload["verified"])
        self.assertEqual("12.00", payload["original_values"]["total"])
        self.assertEqual("13.00", payload["corrected_values"]["total"])
        self.assertIn('"12.00"', csv_export.text)
        self.assertIn('"13.00"', csv_export.text)

    def test_table_export_requires_cell_review_and_preserves_original_values(self):
        self.client.post(
            f"/api/documents/{self.document_id}/tables/extract",
            json={"page_number": 1},
        )
        blocked = self.client.post(
            f"/api/documents/{self.document_id}/tables/export",
            json={"format": "csv", "verified": True},
        )
        record = self.client.get(f"/api/history/{self.document_id}").json()
        original = record["table_review"]["original_values"]
        actions = {key: {"decision": "confirm"} for key in original}
        reviewed = self.client.post(
            f"/api/documents/{self.document_id}/review",
            json={"table_actions": actions},
        )
        exported = self.client.post(
            f"/api/documents/{self.document_id}/tables/export",
            json={"format": "csv", "verified": True},
        )

        self.assertEqual(409, blocked.status_code)
        self.assertTrue(reviewed.json()["verified"])
        self.assertEqual("true", exported.headers["x-verified"])
        self.assertIn("Item,Amount", exported.text)

    def test_selected_pages_and_cap_override(self):
        data = multipage_pdf_bytes()
        denied = self.client.post(
            "/api/documents",
            data={"selected_pages": "1,2,3,4,5"},
            files={"file": ("statement.pdf", data, "application/pdf")},
        )
        allowed = self.client.post(
            "/api/documents",
            data={
                "selected_pages": "1,2,3,4,5",
                "override_page_cap": "true",
            },
            files={"file": ("statement.pdf", data, "application/pdf")},
        )

        self.assertEqual(422, denied.status_code)
        self.assertEqual([1, 2, 3, 4, 5], allowed.json()["active_pages"])

    def test_page_selection_persists_and_invalidates_old_results(self):
        response = self.client.post(
            "/api/documents",
            files={"file": ("statement.pdf", multipage_pdf_bytes(), "application/pdf")},
        )
        document_id = response.json()["document_id"]
        question = self.client.post(
            f"/api/documents/{document_id}/questions",
            json={"page_number": 1, "question": "What is shown on page one?"},
        )
        selected = self.client.post(
            f"/api/documents/{document_id}/pages/select",
            json={"selected_pages": [5, 2], "override_page_cap": False},
        )
        record = self.client.get(f"/api/history/{document_id}").json()

        self.assertEqual([5, 2], selected.json()["active_pages"])
        self.assertEqual("imported", record["status"])
        self.assertIsNone(record["fields"])
        self.assertEqual(
            question.json()["answer_id"], record["qa_history"][0]["answer_id"]
        )

    def test_settings_are_local_and_persisted_through_the_api(self):
        response = self.client.put(
            "/api/config",
            json={"use_adapter": False, "max_new_tokens": 160, "max_pages": 6},
        )
        self.assertEqual(200, response.status_code)
        self.assertFalse(response.json()["use_adapter"])
        self.assertEqual(160, response.json()["max_new_tokens"])
        self.assertEqual("local", response.json()["processing"])
        self.assertEqual({"max_new_tokens": 160, "max_pixels": 1_310_720}, self.runtime.settings)

    def test_latest_evaluation_api_persists_base_and_adapter_report(self):
        initial = self.client.get("/api/evaluations/latest")
        self.assertEqual({"available": False, "report": None}, initial.json())
        report = {
            "schema_version": 1,
            "generated_at": "2026-01-01T00:00:00+00:00",
            "dataset": {"name": "synthetic test"},
            "model": {"id": "Qwen/Qwen3-VL-4B-Instruct"},
            "offline_network_verification": "not performed",
            "configurations": {"base": {}, "adapter": {}},
            "documents": {"base": [], "adapter": []},
        }
        saved = self.client.post("/api/evaluations", json=report)
        latest = self.client.get("/api/evaluations/latest")

        self.assertEqual(200, saved.status_code)
        self.assertTrue(latest.json()["available"])
        self.assertEqual(report, latest.json()["report"])


if __name__ == "__main__":
    unittest.main()
