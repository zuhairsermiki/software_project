"""Local document/history persistence with ChromaDB metadata only."""

from __future__ import annotations

import json
import os
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID

from PIL import Image

from project.backend.documents import DocumentPage, ImportedDocument


def default_data_dir() -> Path:
    override = os.environ.get("LOCAL_FINANCE_DATA_DIR")
    if override:
        return Path(override).expanduser().resolve()
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "LocalFinanceDocumentAssistant" / "data"
    return Path.home() / ".local" / "share" / "local-finance-document-assistant"


class HistoryStore:
    """Persists original files and review records locally; Chroma stores only metadata."""

    def __init__(self, data_dir: Path | None = None) -> None:
        self.data_dir = Path(data_dir or default_data_dir()).expanduser().resolve()
        self.uploads_dir = self.data_dir / "uploads"
        self.exports_dir = self.data_dir / "exports"
        self.chroma_dir = self.data_dir / "chroma"
        self._collection = None
        self._client = None
        self._lock = threading.RLock()

    def _get_collection(self):
        if self._collection is None:
            os.environ["ANONYMIZED_TELEMETRY"] = "False"
            os.environ["CHROMA_TELEMETRY"] = "FALSE"
            self.chroma_dir.mkdir(parents=True, exist_ok=True)
            try:
                import chromadb
                from chromadb.config import Settings
            except ImportError as exc:
                raise RuntimeError(
                    "ChromaDB is required for history; install project/requirements.txt"
                ) from exc
            client = chromadb.PersistentClient(
                path=str(self.chroma_dir),
                settings=Settings(anonymized_telemetry=False),
            )
            self._collection = client.get_or_create_collection(
                name="local_documents",
                embedding_function=None,
                metadata={"hnsw:space": "cosine"},
            )
            self._client = client
        return self._collection

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    def _write_json(path: Path, value: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(
            json.dumps(value, ensure_ascii=True, indent=2), encoding="utf-8"
        )
        os.replace(temporary, path)

    def save_document(self, document: ImportedDocument, original: bytes) -> dict[str, Any]:
        with self._lock:
            folder = self.uploads_dir / document.id
            folder.mkdir(parents=True, exist_ok=True)
            extension = Path(document.filename).suffix.lower()
            source_path = folder / f"original{extension}"
            source_path.write_bytes(original)
            page_dir = folder / "pages"
            page_dir.mkdir(parents=True, exist_ok=True)
            for number, page in document.pages.items():
                page.image.save(page_dir / f"page-{number:04d}.png", format="PNG")
                page.preview.save(page_dir / f"preview-{number:04d}.png", format="PNG")
            record = {
                "document_id": document.id,
                "filename": document.filename,
                "page_count": document.page_count,
                "active_pages": document.active_pages,
                "source_path": str(source_path),
                "status": "imported",
                "created_at": self._now(),
                "updated_at": self._now(),
                "fields": None,
                "table": None,
                "review": None,
                "table_review": None,
                "qa_history": [],
            }
            self._write_json(folder / "record.json", record)
            self._upsert_metadata(record)
            return record

    def _record_path(self, document_id: str) -> Path:
        try:
            document_id = str(UUID(document_id))
        except ValueError as exc:
            raise FileNotFoundError("Invalid document identifier") from exc
        return self.uploads_dir / document_id / "record.json"

    def _read_record(self, document_id: str) -> dict[str, Any]:
        path = self._record_path(document_id)
        if not path.is_file():
            raise FileNotFoundError(f"History record not found for document {document_id}")
        return json.loads(path.read_text(encoding="utf-8"))

    def _upsert_metadata(self, record: dict[str, Any]) -> None:
        collection = self._get_collection()
        collection.upsert(
            ids=[record["document_id"]],
            documents=[record["filename"]],
            metadatas=[
                {
                    "filename": record["filename"],
                    "status": record["status"],
                    "updated_at": record["updated_at"],
                    "source_path": record["source_path"],
                }
            ],
            embeddings=[[0.0]],
        )

    def get_record(self, document_id: str) -> dict[str, Any]:
        with self._lock:
            record = self._read_record(document_id)
            self._get_collection().get(
                ids=[document_id], include=["metadatas", "documents"]
            )
            return record

    def list_documents(self) -> list[dict[str, Any]]:
        with self._lock:
            response = self._get_collection().get(include=["metadatas", "documents"])
            records = []
            for document_id in response["ids"]:
                record = self._read_record(document_id)
                records.append(record)
            return sorted(records, key=lambda row: row["updated_at"], reverse=True)

    def load_document(self, document_id: str) -> ImportedDocument:
        with self._lock:
            record = self.get_record(document_id)
            folder = self.uploads_dir / document_id / "pages"
            pages = {}
            for number in record["active_pages"]:
                image_path = folder / f"page-{number:04d}.png"
                preview_path = folder / f"preview-{number:04d}.png"
                if not image_path.is_file() or not preview_path.is_file():
                    raise FileNotFoundError(
                        f"Stored page images are missing for document {document_id}"
                    )
                with Image.open(image_path) as image:
                    processed = image.convert("RGB")
                with Image.open(preview_path) as image:
                    preview = image.convert("RGB")
                pages[number] = DocumentPage(number, processed, preview)
            return ImportedDocument(
                id=document_id,
                filename=record["filename"],
                page_count=record["page_count"],
                active_pages=record["active_pages"],
                pages=pages,
            )

    def save_extraction(
        self,
        document_id: str,
        fields: dict[str, Any],
        flags: list[dict[str, str]],
    ) -> dict[str, Any]:
        from project.backend.review import begin_review

        with self._lock:
            record = self._read_record(document_id)
            record["fields"] = fields
            record["review"] = begin_review(fields, flags)
            record["status"] = "needs_review"
            record["updated_at"] = self._now()
            self._write_json(self._record_path(document_id), record)
            self._upsert_metadata(record)
            return record

    def save_table(
        self, document_id: str, table: dict[str, Any], flags: list[dict[str, str]]
    ) -> dict[str, Any]:
        from project.backend.review import begin_table_review

        with self._lock:
            record = self._read_record(document_id)
            record["table"] = {"values": table, "flags": flags}
            record["table_review"] = begin_table_review(table, flags)
            record["status"] = "needs_review"
            record["updated_at"] = self._now()
            self._write_json(self._record_path(document_id), record)
            self._upsert_metadata(record)
            return record

    def replace_page_selection(self, document: ImportedDocument) -> dict[str, Any]:
        with self._lock:
            record = self._read_record(document.id)
            page_dir = self.uploads_dir / document.id / "pages"
            page_dir.mkdir(parents=True, exist_ok=True)
            for entry in page_dir.iterdir():
                if (
                    entry.is_file()
                    and entry.suffix == ".png"
                    and (entry.name.startswith("page-") or entry.name.startswith("preview-"))
                ):
                    entry.unlink()
            for number, page in document.pages.items():
                page.image.save(page_dir / f"page-{number:04d}.png", format="PNG")
                page.preview.save(page_dir / f"preview-{number:04d}.png", format="PNG")
            record["page_count"] = document.page_count
            record["active_pages"] = document.active_pages
            record["status"] = "imported"
            record["fields"] = None
            record["table"] = None
            record["review"] = None
            record["table_review"] = None
            record["current_flags"] = []
            record["updated_at"] = self._now()
            self._write_json(self._record_path(document.id), record)
            self._upsert_metadata(record)
            return record

    def save_answer(
        self,
        document_id: str,
        *,
        question: str,
        answer: str,
        page_number: int,
        response_time_seconds: float,
        use_adapter: bool,
    ) -> dict[str, Any]:
        with self._lock:
            record = self._read_record(document_id)
            entry = {
                "answer_id": str(uuid.uuid4()),
                "question": question,
                "answer": answer,
                "page_number": page_number,
                "response_time_seconds": response_time_seconds,
                "use_adapter": use_adapter,
                "flagged_for_review": False,
                "created_at": self._now(),
            }
            record.setdefault("qa_history", []).append(entry)
            record["updated_at"] = self._now()
            self._write_json(self._record_path(document_id), record)
            self._upsert_metadata(record)
            return entry

    def flag_answer(self, document_id: str, answer_id: str) -> dict[str, Any]:
        with self._lock:
            record = self._read_record(document_id)
            for answer in record.get("qa_history", []):
                if answer["answer_id"] == answer_id:
                    answer["flagged_for_review"] = True
                    record["updated_at"] = self._now()
                    self._write_json(self._record_path(document_id), record)
                    self._upsert_metadata(record)
                    return answer
            raise FileNotFoundError(f"Answer not found: {answer_id}")

    def update_record(self, document_id: str, record: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            record["updated_at"] = self._now()
            self._write_json(self._record_path(document_id), record)
            self._upsert_metadata(record)
            return record

    def write_export(self, document_id: str, extension: str, content: str) -> Path:
        if extension not in {".json", ".csv"}:
            raise ValueError("Unsupported export format")
        self.exports_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        path = self.exports_dir / f"{document_id}-{timestamp}{extension}"
        path.write_text(content, encoding="utf-8")
        return path

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None
            self._collection = None
