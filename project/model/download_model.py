"""Download the pinned release pipeline and local base model for offline use."""

from __future__ import annotations

import argparse
import hashlib
import os
import tempfile
import urllib.request
from pathlib import Path
from typing import BinaryIO


ROOT = Path(__file__).resolve().parents[2]
RELEASE_URL = (
    "https://github.com/zuhairsermiki/software_project/releases/download/"
    "v1.0/docqa_pipeline.pkl"
)
RELEASE_SHA256 = "031b06fa52a9c975ac5c7532fb38f4445ebd062915ba3693fa2aa86e1b14e664"
BASE_MODEL_ID = "Qwen/Qwen3-VL-4B-Instruct"
DEFAULT_PIPELINE = ROOT / "model" / "docqa_pipeline.pkl"
DEFAULT_BASE_MODEL = ROOT / "model_cache" / "qwen3-vl-4b-instruct"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download_release_pipeline(
    output: Path = DEFAULT_PIPELINE,
    url: str = RELEASE_URL,
    expected_sha256: str = RELEASE_SHA256,
    opener=urllib.request.urlopen,
) -> Path:
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.is_file() and sha256_file(output) == expected_sha256:
        print(f"Verified existing pipeline: {output}")
        return output

    digest = hashlib.sha256()
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb", prefix=f".{output.name}.", suffix=".part",
            dir=output.parent, delete=False
        ) as target:
            temp_path = Path(target.name)
            with opener(url, timeout=60) as response:
                _copy_and_hash(response, target, digest)
            target.flush()
            os.fsync(target.fileno())

        actual = digest.hexdigest()
        if actual != expected_sha256:
            raise ValueError(
                f"Release pipeline checksum mismatch: expected {expected_sha256}, "
                f"received {actual}"
            )
        os.replace(temp_path, output)
        temp_path = None
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
    print(f"Downloaded and verified pipeline: {output}")
    return output


def _copy_and_hash(source: BinaryIO, target: BinaryIO, digest) -> None:
    while chunk := source.read(1024 * 1024):
        target.write(chunk)
        digest.update(chunk)


def download_base_model(output_dir: Path = DEFAULT_BASE_MODEL) -> Path:
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ["DO_NOT_TRACK"] = "1"
    os.environ["TOKENIZERS_PARALLELISM"] = "false"
    try:
        from huggingface_hub import snapshot_download
    except ImportError as exc:
        raise RuntimeError(
            "Install project/model/requirements.txt before downloading the base model"
        ) from exc
    output_dir = Path(output_dir)
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    if (output_dir / "config.json").is_file():
        return output_dir
    snapshot_download(repo_id=BASE_MODEL_ID, local_dir=str(output_dir))
    return output_dir


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pipeline", type=Path, default=DEFAULT_PIPELINE)
    parser.add_argument("--base-model", type=Path, default=DEFAULT_BASE_MODEL)
    parser.add_argument(
        "--skip-base-model",
        action="store_true",
        help="Download and verify only the GitHub release pipeline",
    )
    args = parser.parse_args()

    download_release_pipeline(args.pipeline)
    if not args.skip_base_model:
        download_base_model(args.base_model)


if __name__ == "__main__":
    main()
