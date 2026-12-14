# Local Finance Document Assistant

Local, single-user invoice and financial-document review. The recommended
Windows setup runs the React/Vite UI and FastAPI service directly on the PC;
Docker is not required. Services bind only to `127.0.0.1`. The application has
no accounts or hosted service.

The fixed model is `Qwen/Qwen3-VL-4B-Instruct` in 4-bit NF4 with double
quantization and float16 compute, plus the packed adapter from release v1.0.
The app loads it lazily, reuses it and serializes inference. Do not retrain or
substitute the model.

## Run natively on Windows

Use 64-bit Windows 10/11 and install these prerequisites in PowerShell:

```powershell
winget install --exact --id Python.Python.3.11
winget install --exact --id OpenJS.NodeJS.LTS
winget install --exact --id TheDocumentFoundation.LibreOffice
```

Reopen PowerShell after installation. Python 3.11, Node.js 22 or later, and
LibreOffice are needed. A 64-bit x86 CPU with AVX2 is required; 16 GB RAM or
more is recommended. CPU inference can be very slow, and peak memory and
response time have not been measured. No GPU or Docker installation is needed.

Clone the repository if it is not already on your PC, then install the CPU-only
Python dependencies and frontend:

```powershell
git clone https://github.com/zuhairsermiki/software_project.git
Set-Location software_project
.\scripts\setup_windows.ps1
```

Download and checksum-verify the release pipeline and base model once, while
online. This is a large download; weights remain on your PC and are not
committed:

```powershell
.\scripts\setup_windows.ps1 -DownloadModel
```

The setup uses CPU PyTorch with the fixed Qwen NF4 configuration. Start the
local services and open the UI:

```powershell
.\scripts\start_windows.ps1
```

The UI is at <http://127.0.0.1:5173> and the API is at
<http://127.0.0.1:8000>. To stop both services:

```powershell
.\scripts\stop_windows.ps1
```

If PowerShell blocks the scripts due to execution policy, run them with
`powershell -ExecutionPolicy Bypass -File .\scripts\setup_windows.ps1` (and
substitute `start_windows.ps1` or `stop_windows.ps1` as needed). The start
script logs to
`%LOCALAPPDATA%\LocalFinanceDocumentAssistant\data\logs`. Imported documents,
review state, and Q&A history are stored under
`%LOCALAPPDATA%\LocalFinanceDocumentAssistant\data` and remain on that Windows
user account between launches.

For DOCX/TXT import, LibreOffice must be installed. If you skip it, image and
PDF workflows can still be used, but DOCX/TXT conversion will not be available.

## Saved Q&A and follow-up context

Each document's questions and answers are saved locally. Hub shows the saved
conversation history across documents; selecting an entry opens that document's
complete transcript in Ask QA, including page, timestamp, response time, and
whether the adapter was used. The frontend loads this list from
`GET /api/history/conversations`. Selecting pages again does not erase the
Q&A transcript.

Follow-up questions currently receive up to the four most recent saved
question/answer pairs for that same document. This is recency-based context,
not semantic search: ChromaDB is not selecting relevant past turns by
similarity, and the app does not download or use a separate embedding model.
The original current question is saved unchanged.

## Verify the local CPU setup

Confirm that the installed runtime is CPU-only:

```powershell
.\.venv\Scripts\python.exe -c "import torch; assert not torch.cuda.is_available(); print('CPU runtime ready; threads:', torch.get_num_threads())"
```

After the one-time model download, run one real document evaluation with the
adapter off and on. It may take a long time on CPU:

```powershell
.\.venv\Scripts\python.exe -m project.evaluation.evaluate --limit 1
```

Run the full labelled-set evaluation with:

```powershell
.\.venv\Scripts\python.exe -m project.evaluation.evaluate
```

The 30-document synthetic ground truth is in
[`project/evaluation/synthetic_dataset/manifest.json`](project/evaluation/synthetic_dataset/manifest.json).
Regenerate it deterministically with
`.\.venv\Scripts\python.exe -m project.evaluation.generate_synthetic_dataset`.
Evaluation reports measured scores only. The harness reports process RAM
sampled during inference and PyTorch allocated VRAM peaks; `null` means a
measurement was unavailable, not zero. CPU runs have no CUDA VRAM measurement.

## Human review

Extracted fields and table cells remain unverified until individually
confirmed or corrected. The original extraction and each correction are
retained; verified exports are gated on human review. Review is available in
the Pages screen and through the required CLI:

```powershell
.\.venv\Scripts\python.exe -m project.backend.review_cli --help
.\.venv\Scripts\python.exe -m project.backend.review_cli DOCUMENT_ID
```

Get document IDs from `Invoke-RestMethod http://127.0.0.1:8000/api/history`.
Never use an unreviewed extraction as authoritative bookkeeping data.

## Development checks

From the repository root:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s project/tests -v
Push-Location project/frontend
npm ci
npm run build
Pop-Location
```

## Optional Docker deployment

Docker Compose remains available as an alternative. It runs CPU-only and
installs LibreOffice in the backend image; the application does not install
system packages at runtime. Start it with:

```powershell
docker compose build
docker compose --profile download run --rm downloader
docker compose up -d
```

The Docker UI/API use the same local-only ports, and named volumes persist
documents and model files. Docker network isolation is configured for the
application containers; the downloader alone needs outbound access for the
first model download.

## Privacy and limitations

Local processing does not protect documents on an infected, compromised or
shared device. Keep the host account and storage secure. The evaluation set is
fabricated; its scores do not establish accuracy on private or real financial
documents. No real-model inference or native Windows execution has been
verified in this Codespace; CPU speed and peak memory are not measured yet.
Training, Gemini and cloud inference are not used; the training notebook was
not read or modified.

See [the requirements checklist](project/docs/requirements-checklist.md) and
[documented deviations](project/docs/deviations.md).
