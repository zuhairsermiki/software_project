# Local Finance Document Assistant

Local, single-user invoice and financial-document review. The React UI and
FastAPI service run in Docker on the same machine; host ports are published
only on `127.0.0.1`. The application has no accounts, hosted service, or
document cloud route.

The fixed model is `Qwen/Qwen3-VL-4B-Instruct` in 4-bit NF4 with double
quantization and float16 compute, plus the packed adapter from release v1.0.
The app loads it lazily, reuses it and serializes inference. Do not retrain or
substitute the model.

## Requirements

- Docker Engine with Docker Compose v2.30 or later.
- NVIDIA driver and NVIDIA Container Toolkit configured for Docker.
- A CUDA-capable GPU with sufficient memory for the fixed model.
- Internet access only for the initial image build and model download. Runtime
  application containers have no outbound network access.

## First-time setup and offline runtime

Build the application images first. Image building installs Python/Node
dependencies and LibreOffice; it does not download the model or include model
artifacts:

```bash
docker compose build
```

Download and verify the release adapter and download the base model into
persistent Docker volumes:

```bash
docker compose --profile download run --rm downloader
```

The downloader calls `project/model/download_model.py`; the release pipeline
is checked against its pinned SHA-256 before it is saved. Then start the app:

```bash
docker compose up -d
docker compose ps
curl --fail http://127.0.0.1:8000/api/health
```

Open the UI at <http://127.0.0.1:5173>. The API is at
<http://127.0.0.1:8000>. Only the downloader profile joins an ordinary
outbound-capable bridge. The frontend and backend use an `internal: true`
network, and the backend sets Hugging Face/Transformers offline flags and
disables telemetry. ChromaDB uses local persistence without an embedding
download.

The backend and frontend images were built and smoke-tested in this Codespace.
The backend health endpoint and frontend-to-backend proxy responded on an
internal Docker network, and DOCX/TXT conversion and PDF rendering succeeded
with the image's LibreOffice. GPU inference and denied outbound connectivity
from the running application containers remain not verified here.

`finance_data`, `model_artifacts` and `model_cache` are persistent Docker
volumes. `docker compose down` stops containers but preserves these volumes.
Uploaded files, history, reviews, exports and evaluation reports stay in the
local `finance_data` volume.

## Verify GPU inference and evaluate

These commands are for the GPU machine after initial setup; they were not run
in the no-GPU Codespace:

```bash
docker compose exec backend python -c "import torch; assert torch.cuda.is_available(); print(torch.cuda.get_device_name(0))"
docker compose exec backend python -m project.evaluation.evaluate --limit 20
```

The first command checks the container can see its GPU. The second runs field,
table and QA inference with the adapter off and on across all five supported
formats. A full labelled-set run is:

```bash
docker compose exec backend python -m project.evaluation.evaluate
```

Results contain measured scores only and are stored under the local data
volume; the Metrics and labelled Compare screens read the latest report. The
30-document ground truth is in
[`project/evaluation/synthetic_dataset/manifest.json`](project/evaluation/synthetic_dataset/manifest.json).
Regenerate it deterministically with
`python -m project.evaluation.generate_synthetic_dataset`.

The evaluation harness reports process RAM sampled during inference and
PyTorch allocated VRAM peaks. `null` means a measurement was unavailable, not
zero. The harness does not itself prove network isolation; the Docker network
configuration is the isolation mechanism.

## Human review

Extracted fields and table cells remain unverified until individually
confirmed or corrected. The original extraction and each correction are
retained; verified exports are gated on human review. Review is available in
the Pages screen and via the CLI:

```bash
docker compose exec backend python -m project.backend.review_cli --help
docker compose exec backend python -m project.backend.review_cli DOCUMENT_ID --data-dir /data
```

Get document IDs from `curl http://127.0.0.1:8000/api/history`. Never use an
unreviewed extraction as authoritative bookkeeping data.

## Development checks

```bash
.venv/bin/python -m unittest discover -s project/tests -v
cd project/frontend && npm ci && npm run build
```

Docker builds install LibreOffice in the image. No runtime `apt-get` or
network-based package installation is performed by the application.

## Privacy and limitations

Local processing does not protect documents on an infected, compromised or
shared device. Keep the host account and storage secure. The evaluation set is
fabricated; its scores do not establish accuracy on private or real financial
documents. No real-model inference or GPU evaluation has been verified in
this Codespace. Training, Gemini and cloud inference are not used; the training
notebook was not read or modified.

See [the requirements checklist](project/docs/requirements-checklist.md) and
[documented deviations](project/docs/deviations.md).