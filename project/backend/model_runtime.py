"""Lazy, serialized access to the local DocQAPipeline."""

from __future__ import annotations

import importlib.util
import os
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable


PROJECT_ROOT = Path(__file__).resolve().parents[2]
PIPELINE_SOURCE = PROJECT_ROOT / "project" / "model" / "distill_pipeline.py"
DEFAULT_PIPELINE_PATH = PROJECT_ROOT / "model" / "docqa_pipeline.pkl"
DEFAULT_BASE_MODEL_PATH = PROJECT_ROOT / "model_cache" / "qwen3-vl-4b-instruct"
EXTRACTION_MAX_NEW_TOKENS = 512
TABLE_EXTRACTION_MAX_NEW_TOKENS = 1024
JSON_EXTRACTION_SYSTEM_PROMPT = (
    "You extract financial document data. Return only one valid JSON object matching "
    "the requested schema. Copy values exactly as shown. Never infer, calculate, or "
    "invent unreadable or absent values; use null for values that cannot be read. "
    "Preserve signs, decimal points, currency and units."
)
TABLE_EXTRACTION_SYSTEM_PROMPT = (
    "You extract financial tables from document pages. Return only one valid JSON "
    "object with headers, rows, units and missing_cells. Preserve row and column "
    "order, signs, decimal points and units exactly. Use null for unreadable cells; "
    "never infer or invent values."
)
EXTRACTION_SCHEMA = (
    '{"vendor": null, "date": null, "invoice_number": null, "currency": null, '
    '"subtotal": null, "tax": null, "total": null, '
    '"line_items": [{"description": null, "quantity": null, "unit_price": null, "amount": null}]}'
)

PipelineLoader = Callable[[], Any]


def _set_offline_environment() -> None:
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ["WANDB_DISABLED"] = "true"
    os.environ["DO_NOT_TRACK"] = "1"
    os.environ["TOKENIZERS_PARALLELISM"] = "false"


def _import_pipeline_module(source: Path = PIPELINE_SOURCE) -> Any:
    module_name = "distill_pipeline"
    source = source.resolve()
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_path = Path(getattr(existing, "__file__", "")).resolve()
        if existing_path != source:
            raise RuntimeError(
                f"'{module_name}' is already loaded from {existing_path}; "
                f"expected {source}"
            )
        return existing

    spec = importlib.util.spec_from_file_location(module_name, source)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load DocQAPipeline source at {source}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(module_name, None)
        raise
    return module


def load_serialized_pipeline(
    pipeline_path: Path = DEFAULT_PIPELINE_PATH,
    base_model_path: Path = DEFAULT_BASE_MODEL_PATH,
    pipeline_source: Path = PIPELINE_SOURCE,
) -> Any:
    """Load the checksum-verified pickle using its expected module path."""
    pipeline_path = Path(pipeline_path)
    base_model_path = Path(base_model_path)
    if not pipeline_path.is_file():
        raise FileNotFoundError(
            f"Model pipeline not found at {pipeline_path}; run "
            "`python project/model/download_model.py` first."
        )
    if not base_model_path.is_dir():
        raise FileNotFoundError(
            f"Offline base model not found at {base_model_path}; run "
            "`python project/model/download_model.py` first."
        )
    _set_offline_environment()
    module = _import_pipeline_module(Path(pipeline_source))
    pipeline = module.DocQAPipeline.load_pickle(str(pipeline_path))
    if not isinstance(pipeline, module.DocQAPipeline):
        raise TypeError("Pickle did not contain the expected DocQAPipeline object")
    # The release pickle stores LOCAL_BASE_MODEL as a portable placeholder.
    pipeline.base_id = str(base_model_path.resolve())
    return pipeline


class ModelRuntime:
    """Loads once on first use and allows only one inference at a time."""

    def __init__(
        self,
        pipeline_path: Path = DEFAULT_PIPELINE_PATH,
        base_model_path: Path = DEFAULT_BASE_MODEL_PATH,
        pipeline_loader: PipelineLoader | None = None,
    ) -> None:
        self.pipeline_path = Path(pipeline_path)
        self.base_model_path = Path(base_model_path)
        self._pipeline_loader = pipeline_loader
        self._pipeline: Any | None = None
        self._load_lock = threading.Lock()
        self._inference_lock = threading.Lock()
        self.max_new_tokens = 128
        self.max_pixels = 1280 * 32 * 32

    def configure(self, *, max_new_tokens: int, max_pixels: int) -> None:
        with self._inference_lock:
            self.max_new_tokens = max_new_tokens
            self.max_pixels = max_pixels
            if self._pipeline is not None:
                self._pipeline.max_pixels = max_pixels
                processor = getattr(self._pipeline, "_processor", None)
                image_processor = getattr(processor, "image_processor", None)
                if image_processor is not None:
                    image_processor.size = {
                        "shortest_edge": 256 * 32 * 32,
                        "longest_edge": max_pixels,
                    }

    def _get_pipeline(self) -> Any:
        if self._pipeline is None:
            with self._load_lock:
                if self._pipeline is None:
                    loader = self._pipeline_loader or (
                        lambda: load_serialized_pipeline(
                            self.pipeline_path, self.base_model_path
                        )
                    )
                    self._pipeline = loader()
                    self._pipeline.max_pixels = self.max_pixels
        return self._pipeline

    @staticmethod
    def _current_rss_mb() -> float | None:
        status_path = Path("/proc/self/status")
        if not status_path.is_file():
            return None
        for line in status_path.read_text(encoding="ascii").splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) / 1024
        return None

    def _run_inference(self, operation: Callable[[], Any]) -> tuple[Any, dict[str, float | None]]:
        start = time.perf_counter()
        with self._inference_lock:
            stop_sampling = threading.Event()
            peak_ram = [self._current_rss_mb()]

            def sample_rss() -> None:
                while not stop_sampling.wait(0.01):
                    current = self._current_rss_mb()
                    if current is not None:
                        peak_ram[0] = max(peak_ram[0] or current, current)

            sampler = (
                threading.Thread(target=sample_rss, daemon=True)
                if peak_ram[0] is not None
                else None
            )
            cuda = None
            try:
                import torch

                if torch.cuda.is_available():
                    torch.cuda.reset_peak_memory_stats()
                    cuda = torch
            except ImportError:
                pass

            if sampler is not None:
                sampler.start()
            try:
                result = operation()
            finally:
                stop_sampling.set()
                if sampler is not None:
                    sampler.join()
                current = self._current_rss_mb()
                if current is not None:
                    peak_ram[0] = max(peak_ram[0] or current, current)

            peak_vram = None
            if cuda is not None:
                cuda.cuda.synchronize()
                peak_vram = cuda.cuda.max_memory_allocated() / (1024 * 1024)
            return result, {
                "response_time_seconds": time.perf_counter() - start,
                "peak_ram_mb": peak_ram[0],
                "peak_vram_mb": peak_vram,
            }

    def answer(self, images: Any, question: str, use_adapter: bool = True) -> dict[str, Any]:
        answer, measurements = self._run_inference(
            lambda: self._get_pipeline().answer(
                images,
                question,
                use_adapter=use_adapter,
                max_new_tokens=self.max_new_tokens,
            )
        )
        return {
            "answer": answer,
            **measurements,
            "use_adapter": use_adapter,
        }

    def extract_json(self, images: Any, use_adapter: bool = True) -> dict[str, Any]:
        prompt = (
            "Extract vendor, date, invoice number, currency, subtotal, tax, total and "
            f"line items. Use this JSON schema exactly: {EXTRACTION_SCHEMA}"
        )
        raw, measurements = self._run_inference(
            lambda: self._get_pipeline().answer(
                images,
                prompt,
                use_adapter=use_adapter,
                system_prompt=JSON_EXTRACTION_SYSTEM_PROMPT,
                max_new_tokens=EXTRACTION_MAX_NEW_TOKENS,
            )
        )
        return {
            "raw_json": raw,
            **measurements,
            "use_adapter": use_adapter,
        }

    def compare_extraction(self, images: Any) -> dict[str, Any]:
        """Measure the same extraction request with adapter off and on."""
        base = self.extract_json(images, use_adapter=False)
        adapted = self.extract_json(images, use_adapter=True)
        return {"base": base, "adapter": adapted}

    def extract_table_json(self, images: Any, use_adapter: bool = True) -> dict[str, Any]:
        prompt = (
            'Extract the financial table as JSON using {"headers": [], "rows": [], '
            '"units": null, "missing_cells": []}. Preserve values exactly; use null '
            "for unreadable cells."
        )
        raw, measurements = self._run_inference(
            lambda: self._get_pipeline().answer(
                images,
                prompt,
                use_adapter=use_adapter,
                system_prompt=TABLE_EXTRACTION_SYSTEM_PROMPT,
                max_new_tokens=TABLE_EXTRACTION_MAX_NEW_TOKENS,
            )
        )
        return {
            "raw_json": raw,
            **measurements,
            "use_adapter": use_adapter,
        }
