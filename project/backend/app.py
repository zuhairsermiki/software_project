"""FastAPI application for the local finance document assistant."""

from __future__ import annotations

import io
import json
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel, Field

from project.backend.documents import (
    DEFAULT_MAX_PAGES,
    DEFAULT_MAX_PIXELS,
    MAX_CONFIGURABLE_PAGES,
    MAX_CONFIGURABLE_PIXELS,
    MAX_UPLOAD_BYTES,
    ImportedDocument,
    import_document,
)
from project.backend.model_runtime import ModelRuntime


class QuestionRequest(BaseModel):
    page_number: int = Field(ge=1)
    question: str = Field(min_length=1, max_length=4000)
    use_adapter: bool = True


class CompareQuestionRequest(BaseModel):
    page_number: int = Field(ge=1)
    question: str = Field(min_length=1, max_length=4000)


class ExtractionRequest(BaseModel):
    page_number: int = Field(ge=1)
    use_adapter: bool = True


class TableExtractionRequest(BaseModel):
    page_number: int = Field(ge=1)
    use_adapter: bool = True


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
) -> FastAPI:
    app = FastAPI(title="Local Finance Document Assistant", version="1.0.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT"],
        allow_headers=["Content-Type"],
    )
    app.state.documents = {}
    app.state.model_runtime = model_runtime or ModelRuntime()

    @app.get("/api/health")
    def health():
        return {"status": "ok", "processing": "local"}

    @app.post("/api/documents")
    async def upload_document(
        file: UploadFile = File(...),
        max_pages: int = Form(
            DEFAULT_MAX_PAGES, ge=1, le=MAX_CONFIGURABLE_PAGES
        ),
        max_pixels: int = Form(
            DEFAULT_MAX_PIXELS, ge=1, le=MAX_CONFIGURABLE_PIXELS
        ),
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
                max_pages=max_pages,
                override_page_cap=override_page_cap,
                max_pixels=max_pixels,
            )
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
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
            raise HTTPException(status_code=404, detail="Document not found")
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

    @app.post("/api/documents/{document_id}/questions")
    def ask_question(document_id: str, request: QuestionRequest):
        _, page = get_page(document_id, request.page_number)
        result = app.state.model_runtime.answer(
            [page.image], request.question, use_adapter=request.use_adapter
        )
        return {**result, "page_number": request.page_number, "processing": "local"}

    @app.post("/api/documents/{document_id}/questions/compare")
    def compare_question(document_id: str, request: CompareQuestionRequest):
        _, page = get_page(document_id, request.page_number)
        base = app.state.model_runtime.answer(
            [page.image], request.question, use_adapter=False
        )
        adapter = app.state.model_runtime.answer(
            [page.image], request.question, use_adapter=True
        )
        return {
            "base": base,
            "adapter": adapter,
            "page_number": request.page_number,
            "processing": "local",
        }

    @app.post("/api/documents/{document_id}/extract")
    def extract_fields(document_id: str, request: ExtractionRequest):
        _, page = get_page(document_id, request.page_number)
        result = app.state.model_runtime.extract_json(
            [page.image], use_adapter=request.use_adapter
        )
        try:
            fields = _normalise_fields(_parse_json_object(result["raw_json"]))
        except (KeyError, ValueError) as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        return {
            **result,
            "fields": fields,
            "page_number": request.page_number,
            "processing": "local",
        }

    @app.post("/api/documents/{document_id}/tables/extract")
    def extract_table(document_id: str, request: TableExtractionRequest):
        _, page = get_page(document_id, request.page_number)
        result = app.state.model_runtime.extract_table_json(
            [page.image], use_adapter=request.use_adapter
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
        return {
            **result,
            "table": table,
            "page_number": request.page_number,
            "processing": "local",
        }

    return app


app = create_app()
