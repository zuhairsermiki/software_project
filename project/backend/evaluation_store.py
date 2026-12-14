"""Persist the latest measured evaluation report under the local data directory."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


MAX_REPORT_BYTES = 10 * 1024 * 1024


class EvaluationStore:
    def __init__(self, data_dir: Path) -> None:
        self.path = Path(data_dir) / "evaluations" / "latest.json"

    def get_latest(self) -> dict[str, Any] | None:
        if not self.path.is_file():
            return None
        report = json.loads(self.path.read_text(encoding="utf-8"))
        if not isinstance(report, dict) or report.get("schema_version") != 1:
            raise ValueError(f"Invalid evaluation report at {self.path}")
        return report

    def save(self, report: dict[str, Any]) -> None:
        if report.get("schema_version") != 1:
            raise ValueError("Unsupported evaluation report schema_version")
        if not {"base", "adapter"} <= set(report.get("configurations", {})):
            raise ValueError("Evaluation report must include base and adapter results")
        content = json.dumps(report, indent=2, ensure_ascii=True) + "\n"
        if len(content.encode("utf-8")) > MAX_REPORT_BYTES:
            raise ValueError("Evaluation report exceeds the 10 MiB size limit")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".json.tmp")
        temporary.write_text(content, encoding="utf-8")
        os.replace(temporary, self.path)
