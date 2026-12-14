# Requirements deviations and verification notes

| SRS area | Fixed implementation | Deviation / status |
|---|---|---|
| Application platform | React, Vite and TypeScript served locally, with a FastAPI API | The SRS describes a local Python desktop UI. This project uses a local web UI with persistent navigation and binds host ports only to `127.0.0.1`. |
| Model runtime | Transformers loads the required serialized pipeline lazily | The SRS names Ollama or llama.cpp. The fixed adapter/pipeline is reused through Transformers; the model is not substituted or retrained. |
| Inference hardware | CPU-only bitsandbytes NF4 is used when CUDA is unavailable | The same Qwen3-VL-4B model, NF4 double quantization, and float16 compute settings are retained. A synthetic CPU NF4 operation passed; Windows Docker Desktop/WSL2 model inference, response time and peak RAM remain unverified. |
| History | ChromaDB persistent local metadata plus local filesystem documents and records | The SRS does not prescribe ChromaDB. No embedding model is configured or downloaded. |
| Hosting/network | Docker Compose with a private internal application network | There is no cloud hosting or account system. The model downloader is an opt-in profile on an outbound-capable bridge; runtime frontend/backend services have no outbound route. |
| Model comparison | Base Qwen model versus the fixed v1.0 adapter | Two model/quantization variants are not provided because the fixed decision prohibits substituting the model; REQ-CMP-01 remains blocked. |
| Voice input | Not included | Excluded by user decision; REQ-QA-07 is out of scope. |
| Training/Gemini | Not run or invoked | The user prohibited retraining and Gemini. The training notebook was not read, copied, used or changed; detailed F11 code audit remains not verified. |
| Model verification | Fake model is used only in automated tests | No real model was loaded in this Codespace. CPU/GPU inference, runtime resource measurements and numerical model scores remain not verified. |
| Offline verification | Compose runtime services use an internal Docker network and offline environment flags | Backend/frontend communication passed on an internal Docker network. Outbound denial and network-disabled inference were not verified in this Codespace; REQ-EVL-06 remains not verified. |
| Office conversion | LibreOffice is installed in the backend image at build time | DOCX/TXT conversion and PDF rendering passed a smoke test in the built backend image. |
| Licensing | Fixed Qwen base model and release v1.0 adapter are selected | Verify upstream model/adapter license terms and attribution before distribution or academic use; this was not independently audited. |

The evaluation dataset is synthetic and contains no customer documents. Its
labels are committed for review; no model accuracy result is included until the
evaluation harness is run against the real model.
