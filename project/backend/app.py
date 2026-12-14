"""FastAPI application for the local finance document assistant."""

from __future__ import annotations

import io
import json
from pathlib import Path
from contextlib import asynccontextmanager
from typing import Any, Literal

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from project.backend.documents import (
    MAX_CONFIGURABLE_PAGES,
    MAX_CONFIGURABLE_PIXELS,
    MAX_UPLOAD_BYTES,
    ImportedDocument,
    import_document,
)
from project.backend.config import SettingsStore
from project.backend.evaluation_store import EvaluationStore
from project.backend.history import HistoryStore
from project.backend.model_runtime import ModelRuntime
from project.backend.review import (
    apply_review_actions,
    export_payload,
    fields_to_csv,
    table_export_payload,
    table_to_csv,
    update_table_values,
)
from project.backend.validation import validate_fields, validate_table


class QuestionRequest(BaseModel):
    page_number: int = Field(ge=1)
    question: str = Field(min_length=1, max_length=4000)
    use_adapter: bool | None = None


class CompareQuestionRequest(BaseModel):
    page_number: int = Field(ge=1)
    question: str = Field(min_length=1, max_length=4000)


class ExtractionRequest(BaseModel):
    page_number: int = Field(ge=1)
    use_adapter: bool | None = None


class TableExtractionRequest(BaseModel):
    page_number: int = Field(ge=1)
    use_adapter: bool | None = None


class ReviewRequest(BaseModel):
    actions: dict[str, dict[str, Any]] = Field(default_factory=dict)
    table_actions: dict[str, dict[str, Any]] = Field(default_factory=dict)


class ExportRequest(BaseModel):
    format: str = Field(pattern="^(json|csv)$")
    verified: bool = True


class PageSelectionRequest(BaseModel):
    selected_pages: list[int]
    override_page_cap: bool = False


class FlagAnswerRequest(BaseModel):
    answer_id: str


class ConfigPatch(BaseModel):
    use_adapter: bool | None = None
    max_new_tokens: int | None = Field(default=None, ge=16, le=256)
    max_pixels: int | None = Field(default=None, ge=1, le=MAX_CONFIGURABLE_PIXELS)
    max_pages: int | None = Field(default=None, ge=1, le=MAX_CONFIGURABLE_PAGES)


class EvaluationReport(BaseModel):
    schema_version: Literal[1]
    generated_at: str
    dataset: dict[str, Any]
    model: dict[str, Any]
    offline_network_verification: str
    configurations: dict[str, dict[str, Any]]
    documents: dict[str, list[dict[str, Any]]]


def _question_with_recent_context(
    question: str, qa_history: list[dict[str, Any]]
) -> str:
    recent = qa_history[-4:]
    if not recent:
        return question
    turns = []
    for item in recent:
        turns.append(
            f"User (page {item['page_number']}): {item['question']}\n"
            f"Assistant: {item['answer']}"
        )
    return (
        "Previous conversation from this document, for follow-up context only:\n"
        + "\n\n".join(turns)
        + f"\n\nCurrent question: {question}"
    )


def _parse_json_object(raw: str) -> dict[str, Any]:
    if not isinstance(raw, str):
        raise ValueError("Model output was not text")
    text = raw.strip()
    if text.startswith("```") and text.endswith("```"):
        first_newline = text.find("\n")
        text = text[first_newline + 1 : -3].strip() if first_newline >= 0 else ""
    try:
        value = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError("Model returned invalid JSON") from exc
    if not isinstance(value, dict):
        raise ValueError("Model JSON must be an object")
    return value


def _normalise_fields(fields: dict[str, Any]) -> dict[str, Any]:
    required = (
        "vendor",
        "date",
        "invoice_number",
        "currency",
        "subtotal",
        "tax",
        "total",
    )
    result = {key: fields.get(key) for key in required}
    line_items = fields.get("line_items", [])
    if not isinstance(line_items, list):
        raise ValueError("Model JSON line_items must be an array")
    result["line_items"] = line_items
    for item in result["line_items"]:
        if not isinstance(item, dict):
            raise ValueError("Each line item must be a JSON object")
        for key in ("description", "quantity", "unit_price", "amount"):
            item.setdefault(key, None)
    return result


def create_app(
    model_runtime: ModelRuntime | None = None,
    history_store: HistoryStore | None = None,
) -> FastAPI:
    store = history_store or HistoryStore()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield
        close_history = getattr(store, "close", None)
        if close_history is not None:
            close_history()

    app = FastAPI(
        title="Local Finance Document Assistant", version="1.0.0", lifespan=lifespan
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT"],
        allow_headers=["Content-Type"],
    )
    app.state.documents = {}
    runtime = model_runtime or ModelRuntime()
    settings_store = SettingsStore(store.data_dir)
    initial_settings = settings_store.get()
    runtime.configure(
        max_new_tokens=initial_settings["max_new_tokens"],
        max_pixels=initial_settings["max_pixels"],
    )
    app.state.model_runtime = runtime
    app.state.history_store = store
    app.state.settings_store = settings_store
    app.state.evaluation_store = EvaluationStore(store.data_dir)

    @app.get("/api/health")
    def health():
        return {"status": "ok", "processing": "local"}

    @app.post("/api/documents")
    async def upload_document(
        file: UploadFile = File(...),
        max_pages: int | None = Form(None, ge=1, le=MAX_CONFIGURABLE_PAGES),
        max_pixels: int | None = Form(None, ge=1, le=MAX_CONFIGURABLE_PIXELS),
        selected_pages: str | None = Form(None),
        override_page_cap: bool = Form(False),
    ):
        data = await file.read(MAX_UPLOAD_BYTES + 1)
        try:
            selected = (
                [int(value) for value in selected_pages.split(",") if value.strip()]
                if selected_pages is not None
                else None
            )
            document = import_document(
                file.filename or "",
                data,
                selected_pages=selected,
                max_pages=max_pages or app.state.settings_store.get()["max_pages"],
                override_page_cap=override_page_cap,
                max_pixels=max_pixels or app.state.settings_store.get()["max_pixels"],
            )
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        app.state.history_store.save_document(document, data)
        app.state.documents[document.id] = document
        return {
            "document_id": document.id,
            "filename": document.filename,
            "page_count": document.page_count,
            "active_pages": document.active_pages,
            "processing": "local",
        }

    def get_page(document_id: str, page_number: int) -> tuple[ImportedDocument, Any]:
        document = app.state.documents.get(document_id)
        if document is None:
            try:
                document = app.state.history_store.load_document(document_id)
            except FileNotFoundError as exc:
                raise HTTPException(status_code=404, detail="Document not found") from exc
            app.state.documents[document_id] = document
        page = document.pages.get(page_number)
        if page is None:
            raise HTTPException(
                status_code=404,
                detail="Page is not active; re-import with the page selected",
            )
        return document, page

    @app.get("/api/documents/{document_id}/pages/{page_number}/preview")
    def page_preview(document_id: str, page_number: int):
        _, page = get_page(document_id, page_number)
        buffer = io.BytesIO()
        page.preview.save(buffer, format="PNG")
        return Response(content=buffer.getvalue(), media_type="image/png")

    @app.post("/api/documents/{document_id}/pages/select")
    def select_pages(document_id: str, request: PageSelectionRequest):
        try:
            record = app.state.history_store.get_record(document_id)
            source = Path(record["source_path"])
            if not source.is_file():
                raise FileNotFoundError(f"Original document is missing at {source}")
            document = import_document(
                record["filename"],
                source.read_bytes(),
                selected_pages=request.selected_pages,
                max_pages=app.state.settings_store.get()["max_pages"],
                override_page_cap=request.override_page_cap,
                max_pixels=app.state.settings_store.get()["max_pixels"],
            )
            document.id = document_id
            updated = app.state.history_store.replace_page_selection(document)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        app.state.documents[document_id] = document
        return {
            "document_id": document_id,
            "page_count": updated["page_count"],
            "active_pages": updated["active_pages"],
            "status": updated["status"],
        }

    @app.post("/api/documents/{document_id}/questions")
    def ask_question(document_id: str, request: QuestionRequest):
        _, page = get_page(document_id, request.page_number)
        history = app.state.history_store.get_record(document_id).get("qa_history", [])
        use_adapter = (
            request.use_adapter
            if request.use_adapter is not None
            else app.state.settings_store.get()["use_adapter"]
        )
        result = app.state.model_runtime.answer(
            [page.image],
            _question_with_recent_context(request.question, history),
            use_adapter=use_adapter,
        )
        entry = app.state.history_store.save_answer(
            document_id,
            question=request.question,
            answer=result["answer"],
            page_number=request.page_number,
            response_time_seconds=result["response_time_seconds"],
            use_adapter=use_adapter,
        )
        return {
            **result,
            "answer_id": entry["answer_id"],
            "page_number": request.page_number,
            "processing": "local",
        }

    @app.post("/api/documents/{document_id}/questions/compare")
    def compare_question(document_id: str, request: CompareQuestionRequest):
        _, page = get_page(document_id, request.page_number)
        history = app.state.history_store.get_record(document_id).get("qa_history", [])
        question = _question_with_recent_context(request.question, history)
        base = app.state.model_runtime.answer(
            [page.image], question, use_adapter=False
        )
        adapter = app.state.model_runtime.answer(
            [page.image], question, use_adapter=True
        )
        return {
            "base": base,
            "adapter": adapter,
            "page_number": request.page_number,
            "processing": "local",
        }

    @app.post("/api/documents/{document_id}/questions/flag")
    def flag_question_answer(document_id: str, request: FlagAnswerRequest):
        try:
            answer = app.state.history_store.flag_answer(
                document_id, request.answer_id
            )
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {"answer_id": request.answer_id, "flagged_for_review": True}

    @app.post("/api/documents/{document_id}/extract")
    def extract_fields(document_id: str, request: ExtractionRequest):
        _, page = get_page(document_id, request.page_number)
        use_adapter = (
            request.use_adapter
            if request.use_adapter is not None
            else app.state.settings_store.get()["use_adapter"]
        )
        result = app.state.model_runtime.extract_json(
            [page.image], use_adapter=use_adapter
        )
        try:
            fields = _normalise_fields(_parse_json_object(result["raw_json"]))
        except (KeyError, ValueError) as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        flags = validate_fields(fields)
        record = app.state.history_store.save_extraction(
            document_id, fields, flags
        )
        return {
            **result,
            "fields": fields,
            "flags": flags,
            "review_status": record["status"],
            "page_number": request.page_number,
            "processing": "local",
        }

    @app.post("/api/documents/{document_id}/tables/extract")
    def extract_table(document_id: str, request: TableExtractionRequest):
        _, page = get_page(document_id, request.page_number)
        use_adapter = (
            request.use_adapter
            if request.use_adapter is not None
            else app.state.settings_store.get()["use_adapter"]
        )
        result = app.state.model_runtime.extract_table_json(
            [page.image], use_adapter=use_adapter
        )
        try:
            table = _parse_json_object(result["raw_json"])
        except (KeyError, ValueError) as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        if not isinstance(table.get("headers"), list) or not isinstance(
            table.get("rows"), list
        ):
            raise HTTPException(status_code=502, detail="Model JSON lacks table headers or rows")
        if any(not isinstance(row, list) for row in table["rows"]):
            raise HTTPException(status_code=502, detail="Model table rows must be arrays")
        table.setdefault("units", None)
        table.setdefault("missing_cells", [])
        flags = validate_table(table)
        app.state.history_store.save_table(document_id, table, flags)
        return {
            **result,
            "table": table,
            "flags": flags,
            "page_number": request.page_number,
            "processing": "local",
        }

    @app.get("/api/history")
    def list_history():
        records = app.state.history_store.list_documents()
        return [
            {
                key: record[key]
                for key in (
                    "document_id",
                    "filename",
                    "page_count",
                    "active_pages",
                    "status",
                    "created_at",
                    "updated_at",
                )
            }
            for record in records
        ]

    @app.get("/api/history/conversations")
    def list_conversations():
        records = app.state.history_store.list_documents()
        conversations = [
            {
                **answer,
                "document_id": record["document_id"],
                "filename": record["filename"],
            }
            for record in records
            for answer in record.get("qa_history", [])
        ]
        return sorted(
            conversations,
            key=lambda answer: answer.get("created_at", ""),
            reverse=True,
        )

    @app.get("/api/history/{document_id}")
    def get_history(document_id: str):
        try:
            return app.state.history_store.get_record(document_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="History record not found") from exc

    @app.get("/api/config")
    def get_config():
        return app.state.settings_store.get()

    @app.put("/api/config")
    def update_config(request: ConfigPatch):
        try:
            settings = app.state.settings_store.update(
                request.model_dump(exclude_unset=True)
            )
            app.state.model_runtime.configure(
                max_new_tokens=settings["max_new_tokens"],
                max_pixels=settings["max_pixels"],
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return settings

    @app.get("/api/evaluations/latest")
    def latest_evaluation():
        report = app.state.evaluation_store.get_latest()
        return {"available": report is not None, "report": report}

    @app.post("/api/evaluations")
    def save_evaluation(request: EvaluationReport):
        try:
            app.state.evaluation_store.save(request.model_dump())
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"saved": True, "generated_at": request.generated_at}

    @app.post("/api/documents/{document_id}/review")
    def review_values(document_id: str, request: ReviewRequest):
        try:
            record = app.state.history_store.get_record(document_id)
            if record.get("review") is None and record.get("table_review") is None:
                raise FileNotFoundError("No extraction is available for review")
            if request.actions:
                if record.get("review") is None:
                    raise ValueError("No field extraction is available to review")
                record["review"] = apply_review_actions(
                    record["review"], request.actions
                )
                record["fields"] = record["review"]["corrected_values"]
                record["current_flags"] = validate_fields(record["fields"])
            if request.table_actions:
                if record.get("table_review") is None:
                    raise ValueError("No table extraction is available to review")
                record["table_review"] = apply_review_actions(
                    record["table_review"], request.table_actions
                )
                record["table"]["values"] = update_table_values(
                    record["table"]["values"],
                    record["table_review"]["corrected_values"],
                )
                record["table"]["flags"] = validate_table(record["table"]["values"])
            review_groups = [
                group
                for group in (record.get("review"), record.get("table_review"))
                if group is not None
            ]
            record["status"] = (
                "verified"
                if all(group["verified"] for group in review_groups)
                else "needs_review"
            )
            updated = app.state.history_store.update_record(document_id, record)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {
            "document_id": document_id,
            "status": updated["status"],
            "verified": updated["status"] == "verified",
            "corrected_values": (
                updated["review"]["corrected_values"]
                if updated.get("review")
                else None
            ),
            "corrected_table": (
                updated["table"]["values"] if updated.get("table") else None
            ),
        }

    @app.post("/api/documents/{document_id}/export")
    def export_document(document_id: str, request: ExportRequest):
        try:
            record = app.state.history_store.get_record(document_id)
            payload = export_payload(record, verified_only=request.verified)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="History record not found") from exc
        except PermissionError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

        extension = ".json" if request.format == "json" else ".csv"
        content = (
            json.dumps(payload, ensure_ascii=True, indent=2)
            if extension == ".json"
            else fields_to_csv(payload)
        )
        try:
            output_path = app.state.history_store.write_export(
                document_id, extension, content
            )
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=500, detail=f"Could not write export: {exc}") from exc
        return FileResponse(
            output_path,
            media_type="application/json" if extension == ".json" else "text/csv",
            filename=output_path.name,
            headers={"X-Verified": str(payload["verified"]).lower()},
        )

    @app.post("/api/documents/{document_id}/tables/export")
    def export_table(document_id: str, request: ExportRequest):
        try:
            record = app.state.history_store.get_record(document_id)
            payload = table_export_payload(record, verified_only=request.verified)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="History record not found") from exc
        except PermissionError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

        extension = ".json" if request.format == "json" else ".csv"
        content = (
            json.dumps(payload, ensure_ascii=True, indent=2)
            if extension == ".json"
            else table_to_csv(payload)
        )
        try:
            output_path = app.state.history_store.write_export(
                document_id, extension, content
            )
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=500, detail=f"Could not write export: {exc}") from exc
        return FileResponse(
            output_path,
            media_type="application/json" if extension == ".json" else "text/csv",
            filename=output_path.name,
            headers={"X-Verified": str(payload["verified"]).lower()},
        )

    return app


app = create_app()
