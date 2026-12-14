"""Local document import and page rendering."""

from __future__ import annotations

import io
import os
import shutil
import subprocess
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence


SUPPORTED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".pdf", ".docx", ".txt"}
DEFAULT_MAX_PAGES = 4
DEFAULT_MAX_PIXELS = 1280 * 32 * 32
MAX_UPLOAD_BYTES = 50 * 1024 * 1024
MAX_CONFIGURABLE_PAGES = 100
MAX_CONFIGURABLE_PIXELS = 20_000_000
PROCESSING_DPI = 150
PREVIEW_DPI = 200


@dataclass(frozen=True)
class DocumentPage:
    number: int
    image: object
    preview: object


@dataclass
class ImportedDocument:
    id: str
    filename: str
    page_count: int
    active_pages: list[int]
    pages: dict[int, DocumentPage]


def resize_to_max_pixels(image, max_pixels: int):
    from PIL import Image

    image = image.convert("RGB")
    if max_pixels <= 0:
        raise ValueError("max_pixels must be greater than zero")
    pixel_count = image.width * image.height
    if pixel_count > max_pixels:
        scale = (max_pixels / pixel_count) ** 0.5
        image = image.resize(
            (max(1, int(image.width * scale)), max(1, int(image.height * scale))),
            Image.Resampling.LANCZOS,
        )
    return image


def _convert_office_document(data: bytes, filename: str) -> bytes:
    soffice = shutil.which("soffice")
    if soffice is None:
        raise RuntimeError(
            "LibreOffice is required to import DOCX/TXT files. Install it in the "
            "application image; runtime installation is disabled."
        )
    suffix = Path(filename).suffix.lower()
    with tempfile.TemporaryDirectory(prefix="local-finance-convert-") as directory:
        source = Path(directory) / f"source{suffix}"
        source.write_bytes(data)
        try:
            result = subprocess.run(
                [
                    soffice,
                    "--headless",
                    "--convert-to",
                    "pdf",
                    "--outdir",
                    directory,
                    str(source),
                ],
                check=False,
                capture_output=True,
                timeout=120,
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError("LibreOffice conversion exceeded 120 seconds") from exc
        output = Path(directory) / "source.pdf"
        if result.returncode != 0 or not output.is_file():
            detail = result.stderr.decode("utf-8", errors="replace").strip()
            raise RuntimeError(f"LibreOffice conversion failed: {detail or 'no PDF produced'}")
        return output.read_bytes()


def _read_image(data: bytes):
    from PIL import Image, UnidentifiedImageError

    try:
        with Image.open(io.BytesIO(data)) as image:
            image.load()
            return image.convert("RGB")
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError("The uploaded image could not be decoded") from exc


def _render_pdf_pages(
    pdf_bytes: bytes, page_numbers: Sequence[int], max_pixels: int
) -> dict[int, DocumentPage]:
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(pdf_bytes)
    pages: dict[int, DocumentPage] = {}
    try:
        for number in page_numbers:
            page = pdf[number - 1]
            try:
                processed = resize_to_max_pixels(
                    page.render(scale=PROCESSING_DPI / 72).to_pil(), max_pixels
                )
                preview = resize_to_max_pixels(
                    page.render(scale=PREVIEW_DPI / 72).to_pil(), max_pixels
                )
                pages[number] = DocumentPage(number, processed, preview)
            finally:
                page.close()
    finally:
        pdf.close()
    return pages


def import_document(
    filename: str,
    data: bytes,
    *,
    selected_pages: Sequence[int] | None = None,
    max_pages: int = DEFAULT_MAX_PAGES,
    override_page_cap: bool = False,
    max_pixels: int = DEFAULT_MAX_PIXELS,
) -> ImportedDocument:
    suffix = Path(filename).suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        supported = ", ".join(sorted(SUPPORTED_EXTENSIONS))
        raise ValueError(f"Unsupported file type '{suffix or '(none)'}'; use {supported}")
    if not data:
        raise ValueError("The uploaded file is empty")
    if len(data) > MAX_UPLOAD_BYTES:
        raise ValueError(f"File exceeds the {MAX_UPLOAD_BYTES // (1024 * 1024)} MB upload limit")
    if max_pages < 1:
        raise ValueError("max_pages must be at least one")
    if max_pages > MAX_CONFIGURABLE_PAGES:
        raise ValueError(f"max_pages cannot exceed {MAX_CONFIGURABLE_PAGES}")
    if max_pixels < 1 or max_pixels > MAX_CONFIGURABLE_PIXELS:
        raise ValueError(
            f"max_pixels must be between 1 and {MAX_CONFIGURABLE_PIXELS}"
        )

    if suffix in {".png", ".jpg", ".jpeg"}:
        pages_total = 1
        render_pdf = None
        source_image = _read_image(data)
    else:
        pdf_bytes = _convert_office_document(data, filename) if suffix in {".docx", ".txt"} else data
        import pypdfium2 as pdfium

        pdf = None
        try:
            pdf = pdfium.PdfDocument(pdf_bytes)
            pages_total = len(pdf)
        except Exception as exc:
            raise ValueError("The uploaded document is not a readable PDF") from exc
        finally:
            if pdf is not None:
                pdf.close()
        if pages_total < 1:
            raise ValueError("The document contains no pages")
        render_pdf = pdf_bytes
        source_image = None

    if selected_pages is None:
        active = list(range(1, min(pages_total, max_pages) + 1))
    else:
        active = list(dict.fromkeys(selected_pages))
        if not active:
            raise ValueError("Select at least one page")
        if any(not isinstance(page, int) or page < 1 or page > pages_total for page in active):
            raise ValueError(f"Selected pages must be between 1 and {pages_total}")
        if len(active) > max_pages and not override_page_cap:
            raise ValueError(
                f"Selected {len(active)} pages, exceeding the {max_pages}-page cap; "
                "set override_page_cap to true to proceed"
            )

    if render_pdf is None:
        image = resize_to_max_pixels(source_image, max_pixels)
        page_map = {1: DocumentPage(1, image, image.copy())}
    else:
        page_map = _render_pdf_pages(render_pdf, active, max_pixels)

    safe_filename = os.path.basename(filename)
    return ImportedDocument(
        id=str(uuid.uuid4()),
        filename=safe_filename,
        page_count=pages_total,
        active_pages=active,
        pages=page_map,
    )
