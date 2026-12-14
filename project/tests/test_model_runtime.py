import hashlib
import io
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from project.backend.model_runtime import (
    EXTRACTION_MAX_NEW_TOKENS,
    JSON_EXTRACTION_SYSTEM_PROMPT,
    ModelRuntime,
)
from project.model.download_model import download_release_pipeline


class FakePipeline:
    """Test double; never loads or calls the real model."""

    def __init__(self):
        self.calls = []
        self.active = 0
        self.max_active = 0
        self.guard = threading.Lock()

    def answer(self, images, question, **kwargs):
        with self.guard:
            self.active += 1
            self.max_active = max(self.max_active, self.active)
        try:
            time.sleep(0.02)
            self.calls.append((question, kwargs))
            return f"fake answer {len(self.calls)}"
        finally:
            with self.guard:
                self.active -= 1


class ModelRuntimeTests(unittest.TestCase):
    def test_loads_lazily_once_and_passes_through_qa(self):
        pipeline = FakePipeline()
        loads = []
        runtime = ModelRuntime(pipeline_loader=lambda: (loads.append(True), pipeline)[1])

        self.assertEqual([], loads)
        result = runtime.answer(["fake image"], "What is the total?")

        self.assertEqual([True], loads)
        self.assertIn("answer", result)
        self.assertGreaterEqual(result["response_time_seconds"], 0)
        self.assertIn("peak_ram_mb", result)
        self.assertIn("peak_vram_mb", result)
        self.assertEqual(
            (
                "What is the total?",
                {"use_adapter": True, "max_new_tokens": 128},
            ),
            pipeline.calls[0],
        )

    def test_serializes_concurrent_inference(self):
        pipeline = FakePipeline()
        runtime = ModelRuntime(pipeline_loader=lambda: pipeline)

        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda n: runtime.answer([], f"Q{n}"), range(8)))

        self.assertEqual(1, pipeline.max_active)

    def test_json_extraction_uses_own_prompt_and_larger_token_limit(self):
        pipeline = FakePipeline()
        runtime = ModelRuntime(pipeline_loader=lambda: pipeline)

        result = runtime.extract_json(["fake image"], use_adapter=False)

        self.assertIn("fake answer", result["raw_json"])
        question, kwargs = pipeline.calls[0]
        self.assertIn("JSON schema", question)
        self.assertEqual(JSON_EXTRACTION_SYSTEM_PROMPT, kwargs["system_prompt"])
        self.assertGreater(EXTRACTION_MAX_NEW_TOKENS, 64)
        self.assertEqual(EXTRACTION_MAX_NEW_TOKENS, kwargs["max_new_tokens"])
        self.assertFalse(kwargs["use_adapter"])

    def test_comparison_measures_adapter_off_and_on(self):
        pipeline = FakePipeline()
        runtime = ModelRuntime(pipeline_loader=lambda: pipeline)

        comparison = runtime.compare_extraction(["fake image"])

        self.assertEqual({"base", "adapter"}, set(comparison))
        self.assertFalse(comparison["base"]["use_adapter"])
        self.assertTrue(comparison["adapter"]["use_adapter"])
        self.assertEqual(2, len(pipeline.calls))

    def test_table_extraction_has_separate_prompt_and_token_limit(self):
        pipeline = FakePipeline()
        runtime = ModelRuntime(pipeline_loader=lambda: pipeline)

        runtime.extract_table_json(["fake image"])

        question, kwargs = pipeline.calls[0]
        self.assertIn('"headers"', question)
        self.assertIn("financial tables", kwargs["system_prompt"])
        self.assertEqual(1024, kwargs["max_new_tokens"])


class ReleaseDownloadTests(unittest.TestCase):
    class Response(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *_):
            self.close()

    def test_downloads_only_after_checksum_matches(self):
        payload = b"test pipeline bytes"
        expected = hashlib.sha256(payload).hexdigest()

        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "docqa_pipeline.pkl"
            download_release_pipeline(
                output=output,
                url="https://invalid.example/release",
                expected_sha256=expected,
                opener=lambda *_args, **_kwargs: self.Response(payload),
            )
            self.assertEqual(payload, output.read_bytes())
            self.assertEqual([output], list(Path(directory).glob("docqa_pipeline.pkl")))

    def test_checksum_mismatch_does_not_replace_existing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "docqa_pipeline.pkl"
            output.write_bytes(b"keep")
            with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                download_release_pipeline(
                    output=output,
                    url="https://invalid.example/release",
                    expected_sha256="0" * 64,
                    opener=lambda *_args, **_kwargs: self.Response(b"wrong"),
                )
            self.assertEqual(b"keep", output.read_bytes())
            self.assertEqual([output], list(Path(directory).glob("docqa_pipeline.pkl")))


if __name__ == "__main__":
    unittest.main()
