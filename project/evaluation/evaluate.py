"""Run the labelled synthetic set through the local model and report measurements."""

from __future__ import annotations

import argparse
import json
import math
import statistics
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from project.backend.documents import DEFAULT_MAX_PIXELS, import_document
from project.backend.evaluation_store import EvaluationStore
from project.backend.history import HistoryStore
from project.backend.model_runtime import ModelRuntime
from project.backend.validation import validate_fields
from project.evaluation.generate_synthetic_dataset import DEFAULT_DATASET_DIR
from project.evaluation.metrics import (
    anls,
    exact_match,
    ratio,
    score_fields,
    score_table,
)


def parse_model_object(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, str):
        raise ValueError("model output was not text")
    text = raw.strip()
    if text.startswith("```") and text.endswith("```"):
        first_newline = text.find("\n")
        text = text[first_newline + 1 : -3].strip() if first_newline >= 0 else ""
    value = json.loads(text)
    if not isinstance(value, dict):
        raise ValueError("model output was not a JSON object")
    return value


def _required_time(result: dict[str, Any]) -> float:
    value = result.get("response_time_seconds")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("runtime did not report response_time_seconds")
    if not math.isfinite(value) or value < 0:
        raise ValueError("runtime reported an invalid response time")
    return float(value)


def _memory_value(result: dict[str, Any], key: str) -> float | None:
    value = result.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"runtime reported an invalid {key}")
    if not math.isfinite(value) or value < 0:
        raise ValueError(f"runtime reported an invalid {key}")
    return float(value)


def _sum_counts(counter: dict[str, int]) -> dict[str, int | float | None]:
    return ratio(counter.get("correct", 0), counter.get("total", 0))


def _aggregate_configuration(
    document_results: list[dict[str, Any]],
) -> dict[str, Any]:
    fields: dict[str, dict[str, int]] = defaultdict(
        lambda: {"correct": 0, "total": 0}
    )
    amounts = {"correct": 0, "total": 0}
    dates = {"correct": 0, "total": 0}
    table_counts = {
        name: {"correct": 0, "total": 0} for name in ("rows", "columns", "cells")
    }
    questions: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"correct": 0, "total": 0, "anls_sum": 0.0}
    )
    failure_counts: dict[str, dict[str, int]] = defaultdict(
        lambda: {
            "documents": 0,
            "field_values_correct": 0,
            "field_values_total": 0,
            "questions_correct": 0,
            "questions_total": 0,
            "validation_detected": 0,
            "validation_total": 0,
        }
    )
    document_times = []
    question_times = []
    ram_peaks = []
    vram_peaks = []

    for result in document_results:
        field_result = result["field_score"]
        for field, correct in field_result["per_field"].items():
            fields[field]["correct"] += int(correct)
            fields[field]["total"] += 1
        amounts["correct"] += field_result["amounts"]["correct"]
        amounts["total"] += field_result["amounts"]["total"]
        dates["correct"] += int(field_result["date_correct"])
        dates["total"] += 1

        for metric, score in result["table_score"].items():
            table_counts[metric]["correct"] += score["correct"]
            table_counts[metric]["total"] += score["total"]

        for question in result["question_scores"]:
            group = questions[question["type"]]
            group["correct"] += int(question["exact_match"])
            group["total"] += 1
            group["anls_sum"] += question["anls"]

        document_times.append(result["document_inference_seconds"])
        question_times.extend(result["question_times"])
        ram_peaks.extend(
            value for value in result["ram_peaks_mb"] if value is not None
        )
        vram_peaks.extend(
            value for value in result["vram_peaks_mb"] if value is not None
        )
        for failure_case in result["failure_cases"]:
            counts = failure_counts[failure_case]
            counts["documents"] += 1
            counts["field_values_correct"] += sum(
                int(value) for value in field_result["per_field"].values()
            )
            counts["field_values_total"] += len(field_result["per_field"])
            counts["questions_correct"] += sum(
                int(question["exact_match"])
                for question in result["question_scores"]
            )
            counts["questions_total"] += len(result["question_scores"])
            counts["validation_detected"] += int(
                result["validation_case_results"].get(failure_case, False)
            )
            counts["validation_total"] += 1

    field_overall = {
        "correct": sum(group["correct"] for group in fields.values()),
        "total": sum(group["total"] for group in fields.values()),
    }
    question_overall = {
        "correct": sum(group["correct"] for group in questions.values()),
        "total": sum(group["total"] for group in questions.values()),
    }
    question_total = question_overall["total"]
    question_anls_sum = sum(group["anls_sum"] for group in questions.values())

    return {
        "field_exact_match": {
            "overall": _sum_counts(field_overall),
            "per_field": {
                name: _sum_counts(group) for name, group in sorted(fields.items())
            },
        },
        "monetary_amount_accuracy": _sum_counts(amounts),
        "date_accuracy": _sum_counts(dates),
        "table_completeness": {
            name: _sum_counts(group) for name, group in table_counts.items()
        },
        "qa": {
            "exact_match": _sum_counts(question_overall),
            "anls_mean": question_anls_sum / question_total if question_total else None,
            "by_type": {
                name: {
                    "exact_match": _sum_counts(group),
                    "anls_mean": (
                        group["anls_sum"] / group["total"]
                        if group["total"]
                        else None
                    ),
                }
                for name, group in sorted(questions.items())
            },
        },
        "latency": {
            "median_document_seconds": statistics.median(document_times)
            if document_times
            else None,
            "median_question_seconds": statistics.median(question_times)
            if question_times
            else None,
        },
        "memory": {
            "peak_ram_mb": max(ram_peaks) if ram_peaks else None,
            "peak_vram_mb": max(vram_peaks) if vram_peaks else None,
            "ram_samples": len(ram_peaks),
            "vram_samples": len(vram_peaks),
            "ram_method": "Linux VmRSS sampled every 10 ms",
            "vram_method": "PyTorch max_memory_allocated",
        },
        "failure_cases": {
            name: {
                "documents": values["documents"],
                "field_exact_match": ratio(
                    values["field_values_correct"], values["field_values_total"]
                ),
                "qa_exact_match": ratio(
                    values["questions_correct"], values["questions_total"]
                ),
                "validation_detection": ratio(
                    values["validation_detected"], values["validation_total"]
                ),
            }
            for name, values in sorted(failure_counts.items())
        },
    }


def run_evaluation(
    manifest_path: Path,
    documents_dir: Path,
    runtime: ModelRuntime,
    limit: int | None = None,
) -> dict[str, Any]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("synthetic") is not True:
        raise ValueError("Evaluation manifest must identify its data as synthetic")
    entries = manifest.get("documents")
    if not isinstance(entries, list) or len(entries) < 30:
        raise ValueError("Evaluation requires at least 30 labelled documents")
    if not {"png", "jpg", "pdf", "docx", "txt"} <= {
        item.get("format", "").lower() for item in entries
    }:
        raise ValueError("Evaluation set must cover PNG, JPG, PDF, DOCX and TXT")
    if limit is not None:
        if limit < 1:
            raise ValueError("limit must be positive")
        entries = entries[:limit]
    question_count = sum(len(item.get("questions", [])) for item in entries)
    if limit is None and question_count < 20:
        raise ValueError("Evaluation requires at least 20 labelled QA questions")

    configurations = {
        "base": {"use_adapter": False, "documents": []},
        "adapter": {"use_adapter": True, "documents": []},
    }
    for entry in entries:
        source = documents_dir / entry["filename"]
        if not source.is_file():
            raise FileNotFoundError(f"Dataset document is missing: {source}")
        imported = import_document(
            source.name,
            source.read_bytes(),
            max_pages=4,
            max_pixels=DEFAULT_MAX_PIXELS,
        )
        page = imported.pages[imported.active_pages[0]]

        for configuration in configurations.values():
            use_adapter = configuration["use_adapter"]
            fields_result = runtime.extract_json(
                [page.image], use_adapter=use_adapter
            )
            table_result = runtime.extract_table_json(
                [page.image], use_adapter=use_adapter
            )
            try:
                predicted_fields = parse_model_object(fields_result["raw_json"])
                field_error = None
            except (KeyError, ValueError, json.JSONDecodeError) as error:
                predicted_fields = {}
                field_error = str(error)
            try:
                predicted_table = parse_model_object(table_result["raw_json"])
                table_error = None
            except (KeyError, ValueError, json.JSONDecodeError) as error:
                predicted_table = {}
                table_error = str(error)

            question_scores = []
            question_predictions = []
            question_times = []
            ram_peaks = [
                _memory_value(fields_result, "peak_ram_mb"),
                _memory_value(table_result, "peak_ram_mb"),
            ]
            vram_peaks = [
                _memory_value(fields_result, "peak_vram_mb"),
                _memory_value(table_result, "peak_vram_mb"),
            ]
            for question in entry["questions"]:
                answer_result = runtime.answer(
                    [page.image],
                    question["question"],
                    use_adapter=use_adapter,
                )
                prediction = answer_result.get("answer")
                question_scores.append(
                    {
                        "type": question["type"],
                        "exact_match": exact_match(prediction, question["answer"]),
                        "anls": anls(prediction, question["answer"]),
                    }
                )
                question_predictions.append(
                    {
                        "question": question["question"],
                        "expected": question["answer"],
                        "predicted": prediction,
                        "type": question["type"],
                    }
                )
                question_times.append(_required_time(answer_result))
                ram_peaks.append(_memory_value(answer_result, "peak_ram_mb"))
                vram_peaks.append(_memory_value(answer_result, "peak_vram_mb"))

            field_score = score_fields(entry["fields"], predicted_fields)
            table_score = score_table(entry["table"], predicted_table)
            validation_flags = validate_fields(predicted_fields)
            expected_flag_fields = {
                "subtotal_does_not_match_line_items": "line_items",
                "tax_not_shown": "tax",
                "date_unreadable": "date",
            }
            validation_case_results = {
                failure_case: any(
                    flag["field"] == expected_flag_fields[failure_case]
                    for flag in validation_flags
                )
                for failure_case in entry.get("failure_cases", [])
                if failure_case in expected_flag_fields
            }
            document_times = [
                _required_time(fields_result),
                _required_time(table_result),
            ]
            configuration["documents"].append(
                {
                    "document_id": entry["document_id"],
                    "filename": entry["filename"],
                    "failure_cases": entry.get("failure_cases", []),
                    "validation_flags": validation_flags,
                    "validation_case_results": validation_case_results,
                    "field_score": field_score,
                    "table_score": table_score,
                    "question_scores": question_scores,
                    "field_error": field_error,
                    "table_error": table_error,
                    "predictions": {
                        "fields": predicted_fields,
                        "table": predicted_table,
                        "questions": question_predictions,
                    },
                    "document_inference_seconds": sum(document_times),
                    "question_times": question_times,
                    "ram_peaks_mb": ram_peaks,
                    "vram_peaks_mb": vram_peaks,
                }
            )

    summaries = {
        name: _aggregate_configuration(configuration["documents"])
        for name, configuration in configurations.items()
    }
    return {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset": {
            "name": manifest["dataset_name"],
            "synthetic": True,
            "documents_available": len(manifest["documents"]),
            "documents_evaluated": len(entries),
            "qa_questions_evaluated": question_count,
            "formats": sorted({entry["format"].lower() for entry in entries}),
        },
        "model": {
            "id": "Qwen/Qwen3-VL-4B-Instruct",
            "quantization": "4-bit NF4, double quantization, float16",
            "adapter_release": "v1.0",
        },
        "offline_network_verification": "not performed by this harness",
        "configurations": summaries,
        "documents": {
            name: configuration["documents"]
            for name, configuration in configurations.items()
        },
    }


def write_report(path: Path, report: dict[str, Any]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(report, indent=2, ensure_ascii=True) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_DATASET_DIR / "manifest.json")
    parser.add_argument("--documents-dir", type=Path, default=DEFAULT_DATASET_DIR / "documents")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()

    latest_path = HistoryStore().data_dir / "evaluations" / "latest.json"
    output = args.output or latest_path
    runtime = ModelRuntime()
    runtime.configure(max_new_tokens=128, max_pixels=DEFAULT_MAX_PIXELS)
    report = run_evaluation(
        args.manifest,
        args.documents_dir,
        runtime,
        limit=args.limit,
    )
    write_report(output, report)
    if output.resolve() != latest_path.resolve():
        EvaluationStore(latest_path.parents[1]).save(report)
    print(f"Saved measured evaluation report to {output}")
    for name, configuration in report["configurations"].items():
        print(
            f"{name}: QA exact match "
            f"{configuration['qa']['exact_match']['accuracy']}; "
            f"median QA seconds {configuration['latency']['median_question_seconds']}; "
            f"peak RAM MB {configuration['memory']['peak_ram_mb']}; "
            f"peak VRAM MB {configuration['memory']['peak_vram_mb']}"
        )


if __name__ == "__main__":
    main()
