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

- Windows 10/11 with Docker Desktop using its WSL2 Linux-container backend,
  or Linux with Docker Engine and Compose v2.30 or later.
- A 64-bit x86 CPU with AVX2 support. No NVIDIA GPU, CUDA toolkit, or Linux
  host installation is required.
- 16 GB RAM or more is recommended for CPU inference; actual peak memory and
  response time have not been measured.
- Internet access for the initial image build and model download. Runtime
  application containers have no outbound network access.

## Run locally on Windows

Install Docker Desktop, enable its WSL2 backend, and open PowerShell. Clone the
repository if it is not already on your PC:

```powershell
git clone https://github.com/zuhairsermiki/software_project.git
Set-Location software_project
```

Build the CPU-only backend and frontend images. This installs CPU PyTorch,
bitsandbytes' CPU backend, and LibreOffice inside the backend image; it does
not download model weights:

```powershell
docker compose build
```

Check that the backend container is using CPU PyTorch:

```powershell
docker compose run --rm --no-deps backend python -c "import torch; assert not torch.cuda.is_available(); print('CPU runtime ready; threads:', torch.get_num_threads())"
```

Download and verify the release adapter and base model. This is a one-time,
large download; model files are stored in persistent Docker volumes:

```powershell
docker compose --profile download run --rm downloader
```

The downloader calls `project/model/download_model.py`; the release pipeline
is checked against its pinned SHA-256 before it is saved. Then start the app:

```powershell
docker compose up -d
docker compose ps
Invoke-RestMethod http://127.0.0.1:8000/api/health
```

Open the UI at <http://127.0.0.1:5173>. The API is at
<http://127.0.0.1:8000>. Only the downloader profile joins an ordinary
outbound-capable bridge. The frontend and backend use an `internal: true`
network, and the backend sets Hugging Face/Transformers offline flags and
disables telemetry. ChromaDB uses local persistence without an embedding
download.

The same Qwen model and 4-bit NF4/double-quantization/float16 configuration
are used on CPU; the pipeline selects CPU when CUDA is unavailable. CPU
inference may be very slow. Docker Desktop runs the Linux containers through
WSL2, so neither Linux nor LibreOffice needs to be installed directly on
Windows.

`finance_data`, `model_artifacts` and `model_cache` are persistent Docker
volumes. `docker compose down` stops containers but preserves these volumes.
Uploaded files, history, reviews, exports and evaluation reports stay in the
local `finance_data` volume.

## Verify CPU inference and evaluate

The first command verifies CPU-only operation. A one-document evaluation
exercises real inference with the adapter off and on; it may take a long time
on CPU:

```powershell
docker compose exec backend python -c "import torch; assert not torch.cuda.is_available(); print('CPU:', torch.get_num_threads(), 'threads')"
docker compose exec backend python -m project.evaluation.evaluate --limit 1
```

A full labelled-set run (also slow on CPU) is:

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
zero; CPU runs report no CUDA VRAM. The harness does not itself prove network
isolation; the Docker network configuration is the isolation mechanism.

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

Docker builds install LibreOffice and CPU PyTorch in the image. No runtime
package installation is performed by the application.

## Privacy and limitations

Local processing does not protect documents on an infected, compromised or
shared device. Keep the host account and storage secure. The evaluation set is
fabricated; its scores do not establish accuracy on private or real financial
documents. No real-model inference has been verified in this Codespace; CPU
speed and peak memory are not measured yet. Training, Gemini and cloud
inference are not used; the training notebook was not read or modified.

See [the requirements checklist](project/docs/requirements-checklist.md) and
[documented deviations](project/docs/deviations.md).