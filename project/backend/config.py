"""Persisted, local-only pipeline settings."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

from project.backend.documents import DEFAULT_MAX_PAGES, DEFAULT_MAX_PIXELS


DEFAULT_SETTINGS: dict[str, Any] = {
    "use_adapter": True,
    "max_new_tokens": 128,
    "max_pixels": DEFAULT_MAX_PIXELS,
    "max_pages": DEFAULT_MAX_PAGES,
}
MAX_NEW_TOKENS = 256
MAX_PAGES = 100
MAX_PIXELS = 20_000_000


class SettingsStore:
    def __init__(self, data_dir: Path) -> None:
        self.path = Path(data_dir) / "settings.json"
        self._lock = threading.RLock()
        self._settings = dict(DEFAULT_SETTINGS)
        if self.path.is_file():
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            self._settings.update(self._validate(saved))

    def get(self) -> dict[str, Any]:
        with self._lock:
            return {
                **self._settings,
                "model_id": "Qwen/Qwen3-VL-4B-Instruct",
                "quantization": "4-bit NF4, double quantization, float16",
                "processing": "local",
                "data_directory": str(self.path.parent),
                "teacher_cache": "disabled; no training or cloud calls",
            }

    @staticmethod
    def _validate(settings: dict[str, Any]) -> dict[str, Any]:
        allowed = set(DEFAULT_SETTINGS)
        unknown = set(settings) - allowed
        if unknown:
            raise ValueError(f"Unknown settings: {', '.join(sorted(unknown))}")
        values = {key: DEFAULT_SETTINGS[key] for key in allowed}
        values.update(settings)
        if not isinstance(values["use_adapter"], bool):
            raise ValueError("use_adapter must be a boolean")
        for key, low, high in (
            ("max_new_tokens", 16, MAX_NEW_TOKENS),
            ("max_pages", 1, MAX_PAGES),
            ("max_pixels", 1, MAX_PIXELS),
        ):
            value = values[key]
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValueError(f"{key} must be an integer")
            if not low <= value <= high:
                raise ValueError(f"{key} must be between {low} and {high}")
        return values

    def update(self, patch: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            updated = self._validate({**self._settings, **patch})
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.path.with_suffix(".json.tmp")
            temporary.write_text(
                json.dumps(updated, indent=2), encoding="utf-8"
            )
            os.replace(temporary, self.path)
            self._settings = updated
            return self.get()
