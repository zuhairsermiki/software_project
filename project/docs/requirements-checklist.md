# Requirements Checklist — Milestone 1

Source: `Local_Finance_Document_Assistant_Srs Final.docx`, version 1.0.
This checklist is updated as milestones are completed. A checked item has an
implementation and focused automated test where feasible; an explicit
“not verified” note means the real-model, CPU/GPU, offline, or other environment
check was not run.

## Functional requirements

### F1 — Document import and preprocessing (High / Must)

- [x] **REQ-IMP-01** Accept PNG/JPG images and PDF pages; import tests passed.
- [x] **REQ-IMP-02** Convert selected PDF pages to images with pypdfium2; import tests passed.
- [x] **REQ-IMP-03** Reject unsupported files with a readable error; tested.
- [x] **REQ-IMP-04** Enforce a configurable page cap (wireframe default 4) and show active-page count; tested.
- [x] **REQ-IMP-05** Allow page selection and explicit page-cap override; tested.
- [x] **REQ-IMP-06** Show a page preview at 200 DPI and limit image size with `max_pixels`; tested.
- [x] **REQ-IMP-07** Convert DOCX/TXT to PDF using headless LibreOffice; converter invocation/error tested, and DOCX/TXT conversion plus PDF rendering passed a smoke test in the built backend image.
- [x] **REQ-IMP-08** Render PDF pages to RGB at 150 DPI by default and fit to `max_pixels`; tested.
- [x] **REQ-IMP-09** Camera/scanner capture excluded by user’s explicit supported-format list.

### F2 — Local multimodal inference integration (High / Must)

- [ ] **REQ-INF-01** Run supported analysis through a same-machine local runtime (SRS names Ollama or llama.cpp; see conflict C1).
- [x] **REQ-INF-02** Runtime sets offline/telemetry-off flags and uses the downloaded local base path; real-model offline operation not verified.
- [x] **REQ-INF-03** Separate field/table JSON prompts and response parsing implemented; fake-model/API tests passed.
- [ ] **REQ-INF-04** Clearly report unsupported or unloadable runtime/model/quantisation.
- [ ] **REQ-INF-05** Support configurable `max_new_tokens` and greedy decoding.
- [x] **REQ-INF-06** Runtime exposes the adapter toggle; fake-model test passed, real-model state not verified.
- [ ] **REQ-INF-07** Record per-request time and peak RAM/VRAM per model configuration.
- [x] **REQ-INF-08** Pipeline specifies Qwen/Qwen3-VL-4B-Instruct in NF4 with double quantisation and float16 compute; CPU/GPU real-model loading not verified.
- [x] **REQ-INF-09** Load lazily on first use and reuse the model; fake-loader tests passed.
- [x] **REQ-INF-10** Loader registers the pickle’s expected `distill_pipeline.DocQAPipeline` module path; actual pickle deserialization not verified here.

### F3 — Structured field extraction (High / Must)

- [ ] **REQ-EXT-01** Extract vendor, date, invoice number, currency, subtotal, tax, total and line-item descriptions.
- [x] **REQ-EXT-02** Return fields in a defined JSON schema and support JSON/CSV export.
- [x] **REQ-EXT-03** Treat unparseable model output as failed extraction and show an error; tested.
- [x] **REQ-EXT-04** Leave unreadable values empty, flag them and never invent values; prompt and deterministic missing-value checks implemented.
- [ ] **REQ-EXT-05** Process every supported document type in the labelled test set end to end.

### F4 — Financial table extraction (High / Must)

- [x] **REQ-TBL-01** Table API returns JSON and exports CSV; measured coverage of both real table types not verified.
- [x] **REQ-TBL-02** Preserve table rows, columns, signs, decimals and units in extraction and review records; real-model output not verified.
- [ ] **REQ-TBL-03** Measure row, column and cell completeness against labelled ground truth.
- [x] **REQ-TBL-04** Flag missing or malformed cells; deterministic tests passed.

### F5 — Document-grounded question answering (High / Must)

- [ ] **REQ-QA-01** Answer only from information visible in the supplied document.
- [x] **REQ-QA-02** Show source page and response time with each answer; API test passed.
- [ ] **REQ-QA-03** Support span, multi-span, count and arithmetic question types.
- [x] **REQ-QA-04** Provide suggested questions and Copy, Flag and Compare Base actions; frontend build and flag persistence API test passed.
- [ ] **REQ-QA-05** Use deterministic arithmetic on extracted numbers where possible.
- [x] **REQ-QA-06** Include at least 20 scored questions in evaluation; the 30-document set has one labelled question per document and the full-run harness enforces the minimum.
- [ ] **REQ-QA-07** Voice question input is excluded by user decision; not implemented or verified.

### F6 — Deterministic validation and uncertainty flags (High / Must)

- [x] **REQ-VAL-01** Compare line-item sums with stated subtotal and total; deterministic tests passed.
- [x] **REQ-VAL-02** Check subtotal plus tax equals total; deterministic tests passed.
- [x] **REQ-VAL-03** Detect missing or malformed dates and amounts; deterministic tests passed.
- [x] **REQ-VAL-04** Show a reason for every flagged field; deterministic tests passed.
- [x] **REQ-VAL-05** Catch every deliberately seeded inconsistent total or missing field in the labelled test set; deterministic validation tests detect the seeded mismatch, missing tax and unreadable date.
- [x] **REQ-VAL-06** Keep validation decisions in deterministic code, not the language model.

### F7 — Human verification and export (High / Must)

- [x] **REQ-REV-01** Provide command-line review to confirm or correct values; fake-store workflow test passed.
- [x] **REQ-REV-02** Never label an export verified until all extracted fields/cells have human review; API tests passed.
- [x] **REQ-REV-03** Export reviewed fields as JSON/CSV and tables as JSON/CSV; API tests passed.
- [x] **REQ-REV-04** Retain original values, corrections and human verification state; API tests passed.
- [ ] **REQ-REV-05** Warn that extracted amounts require human review before bookkeeping.

### F8 — Evaluation harness and labelled set (High / Must)

- [x] **REQ-EVL-01** Provide at least 30 labelled synthetic documents covering PNG/JPG/PDF/DOCX/TXT; generator and file-count tests passed.
- [x] **REQ-EVL-02** Report per-field exact match; SRS’s 75% target is provisional, not a result.
- [x] **REQ-EVL-03** Report monetary amount and date correctness; metric tests passed.
- [x] **REQ-EVL-04** Report table completeness and QA correctness (exact match and ANLS); metric tests passed.
- [x] **REQ-EVL-05** Report median response time and peak RAM/VRAM per configuration; runtime instrumentation and aggregation are implemented, but real-model resource values are not verified.
- [ ] **REQ-EVL-06** Verify the demonstration works with networking disabled.
- [x] **REQ-EVL-07** Include seeded missing/inconsistent-value cases and their field, QA and deterministic-validation results in the report.
- [x] **REQ-EVL-08** Show summary metrics and accuracy by question type on Metrics/Eval screen; report persistence/API and frontend build passed.

### F9 — Comparison and A/B inspection (Medium / Should)

- [ ] **REQ-CMP-01** Blocked by user decision: keep the exact Qwen NF4 setup and compare base vs adapter only; not implemented or verified.
- [x] **REQ-CMP-02** Report accuracy, latency and memory trade-offs per configuration; actual measurements remain not verified until CPU/GPU evaluation is run.
- [x] **REQ-CMP-03** Show base and adapter answers, correctness and latency side by side or stacked for labelled evaluations.
- [x] **REQ-CMP-04** Filter comparison results by question type.

### F10 — GUI and configuration (Medium / Should)

- [x] **REQ-GUI-01** Provide persistent navigation for Hub, Pages, Ask QA, Compare, Metrics and Config; frontend production build passed.
- [x] **REQ-GUI-02** Hub lists documents, page counts/status and type filters.
- [x] **REQ-GUI-03** Show active model, quantisation and adapter state.
- [x] **REQ-GUI-04** Configure adapter use, token limit and pixel presets, then apply; settings API test passed.
- [ ] **REQ-GUI-05** Show student/LoRA specifications and teacher-cache status; the UI identifies the released adapter and cache status, but detailed LoRA hyperparameters remain not verified.
- [x] **REQ-GUI-06** Clearly indicate local processing.
- [x] **REQ-GUI-07** Display flagged values, allow correction and export; review/export API tests passed.

### F11 — Distillation/fine-tuning and optional cloud baseline (Low / Could)

- [ ] **REQ-OPT-01** Report any experiment only from measurements, or document it as a plan.
- [ ] **REQ-OPT-02** Quality-check teacher outputs and comply with applicable terms.
- [ ] **REQ-OPT-03** Cloud baseline off by default, capped and visibly labelled (user fixed decision: no cloud hosting/use).
- [ ] **REQ-OPT-04** Never silently route private documents to a cloud service.
- [ ] **REQ-OPT-05** Show training loss and teacher-cache status only if an experiment has run.
- [ ] **REQ-OPT-06** Distiller sends resized JPEGs to Gemini and parses JSON Q&A pairs (conflicts with no Gemini; C6).
- [ ] **REQ-OPT-07** Cache teacher records, skip cached images and pace requests by 7 seconds (C6).
- [ ] **REQ-OPT-08** Apply specified retry/backoff and model-fallback behavior for teacher HTTP errors (C6).
- [ ] **REQ-OPT-09** Filter records and require at least 40 distilled images before training (C6).
- [ ] **REQ-OPT-10** Train specified QLoRA adapter for 3 epochs on two GPUs (conflicts with no retraining; C6).
- [ ] **REQ-OPT-11** Resume from latest LoRA checkpoint (C6).
- [ ] **REQ-OPT-12** Evaluate zero-shot base and distilled student with ANLS/numeric-match (C6).

## Nonfunctional requirements

### Performance

- [x] **NFR-PERF-01** Report median per-document and per-question time for each configuration; numerical targets remain TBD and real-model timings are not verified.
- [ ] **NFR-PERF-02** Fit laptop RAM/VRAM limits and report peak usage.
- [ ] **NFR-PERF-03** Keep the GUI responsive during inference and show progress.
- [ ] **NFR-PERF-04** Bound pages and image pixels to manage memory.

### Safety

- [x] **NFR-SAF-01** Never export a monetary value as verified without human review; verified export gating tested.
- [x] **NFR-SAF-02** Never claim 100% accuracy or authority for extracted values; metrics are labelled as synthetic-set measurements and caveated in the UI.
- [ ] **NFR-SAF-03** Do not approve payments, file taxes, reconcile live accounts or give investment advice.

### Security and privacy

- [ ] **NFR-SEC-01** By default, no document or question leaves the device.
- [ ] **NFR-SEC-02** Any cloud use must be explicit, opted into and visibly labelled; fixed decision is local-only.
- [x] **NFR-SEC-03** Store documents and outputs under `LOCAL_FINANCE_DATA_DIR` (or the documented local default); local persistence tested.
- [ ] **NFR-SEC-04** Document that local processing does not secure an infected/shared device.

### Quality

- [ ] **NFR-QUA-01** Model/parsing failures show errors and do not corrupt saved files.
- [ ] **NFR-QUA-02** A new user can extract/export an invoice using the setup guide.
- [ ] **NFR-QUA-03** SRS portability target is Windows/macOS/Linux with Python; Docker/web approach is a deviation to document.
- [ ] **NFR-QUA-04** Model name, runtime and schema configurable without code changes.
- [ ] **NFR-QUA-05** Reported results reproducible using evaluation scripts.

## Business rules

- [ ] **BR-01** Use only academically licensed software/weights and retain notices/attribution.
- [ ] **BR-02** Use synthetic/public test documents; obtain permission for private documents.
- [ ] **BR-03** Always show whether processing is local or cloud.
- [ ] **BR-04** A person verifies extracted values before bookkeeping or decisions.
- [ ] **BR-05** Follow project change control and Week 4/Week 9 freeze dates.
- [ ] **BR-06** Follow GIKI academic-integrity policies.

## SRS TBD register and dispositions

| SRS item | SRS gap | Milestone-1 disposition |
|---|---|---|
| TBD-01 | Camera capture is shown only in a wireframe; DOCX/TXT conflict with older scope. | DOCX/TXT explicitly included by user. Camera excluded by the supported-format list. |
| TBD-02 | Four-page cap conflicts with single-page PDF scope. | User explicitly requires a 4-page cap; resolved. |
| TBD-03 | Voice input appears only in a wireframe. | User decision: exclude voice input; REQ-QA-07 is out of scope. |
| TBD-04 | SRS allows proof-of-concept model substitution. | Fixed Qwen3-VL-4B-Instruct NF4 model; resolved. |
| TBD-05 | Mobile-shaped wireframes conflict with desktop product scope. | User requires a normal desktop web layout; resolved. |
| TBD-06 | Wireframe accuracy figures are illustrative. | Use measured results only; label unmeasured outcomes not verified. |
| TBD-07 | Numerical performance targets await proof of concept. | Real CPU/GPU performance has not been measured; report only measured values and leave the target TBD. |
| TBD-08 | Product name differs across source artefacts. | Use “Local Finance Document Assistant” from the user's fixed description. |
| TBD-09 | CLI review Must vs GUI Should priority is unclear. | User explicitly requires command-line and UI review; both are in scope. |
| TBD-10 | Gemini/cloud training diagrams conflict with local-by-default scope. | User forbids Gemini and retraining and requires offline operation after download; do not invoke cloud services. |
| TBD-11 | PDF rendering is 150 DPI in diagrams but preview is 200 DPI in a wireframe. | Treat as separate stages: 150 DPI processing render and 200 DPI preview; both are implemented and tested. |
| TBD-12 | Diagrams omit field extraction, validation and human review. | Follow the written F3, F6 and F7 requirements; diagrams do not override them. |

## Conflicts and implementation decisions

1. **C1 — Runtime:** SRS REQ-INF-01 names Ollama/llama.cpp, while the fixed implementation is Transformers with `distill_pipeline.py`. Use Transformers and record this as a deviation.
2. **C2 — UI/platform:** SRS describes a local Python desktop application; fixed implementation is a React/Vite/TypeScript web UI with FastAPI. Use the fixed web stack and record the deviation.
3. **C3 — Model:** SRS permits a Week 4 model substitution; fixed decision requires Qwen3-VL-4B-Instruct NF4 and the released packed adapter. Do not substitute or retrain.
4. **C4 — Cloud/F11:** SRS includes Gemini teacher generation and an optional cloud baseline; fixed decisions require no Gemini, no retraining and offline operation after download. F11 training/cloud execution is therefore not in scope; inspect existing training code against F11 without running it.
5. **C5 — Model comparison:** REQ-CMP-01 asks for two models or quantisation levels, but the fixed decision prohibits substituting the specified model/quantisation. User decided to retain Qwen NF4 and compare base-vs-adapter only; mark CMP-01 blocked because this does not meet its two-model/quantisation criterion.
6. **C6 — F11 implementation:** REQ-OPT-06–12 describe calling Gemini and training. Fixed instructions prohibit both. Keep these requirements explicitly not implemented/not verified; check the existing notebook/code against them without executing training or network calls.
7. **C7 — DPI:** Distinguish the SRS's 150-DPI processing render from the 200-DPI preview. If both refer to the same image, confirm which value takes precedence.

The required web UI, Transformers runtime and ChromaDB deviations must be recorded in `docs/deviations.md` in a later milestone.

## Milestone 2 implementation and verification

- Added a checksum-pinned downloader for the v1.0 release pickle and a local
  Hugging Face snapshot. The existing pickle matches the published SHA-256.
- Confirmed with `pickletools` that the pickle expects
  `distill_pipeline.DocQAPipeline`; the lazy loader registers that module before
  deserialization and points the pipeline at the downloaded local base model.
- The Q&A system prompt remains unchanged. JSON extraction has a separate prompt
  and a 512-token limit; adapter-off/on timings are returned for comparison.
- Six automated tests passed with a clearly labelled fake pipeline. No real
  model was loaded; CPU/GPU inference and full pickle deserialization are not verified.

## Milestone 3 implementation and verification

- Added PNG/JPG/PDF/DOCX/TXT import, 150-DPI processing images, 200-DPI previews,
  active-page selection, the four-page default cap and explicit override.
- Added field/table extraction and document-Q&A API routes. JSON parsing errors
  are returned as failed extractions, and answers carry page and response time.
- Seventeen automated tests passed with fake model responses. DOCX/TXT conversion
  was tested for the clear missing-LibreOffice error; successful conversion and
  actual model inference are not verified in this Codespace.

## Milestone 4 implementation and verification

- Added deterministic date/amount/tax/line-item and table-cell validation with
  field-specific reasons; validation tests include seeded inconsistencies.
- Added local original-file/page persistence and ChromaDB metadata history.
  Chroma uses no embedding function, receives explicit placeholder vectors, and
  telemetry is disabled; no embedding model is called or downloaded by this code.
- Added CLI/API confirmation and correction for extracted fields and table
  cells. JSON/CSV exports preserve original and corrected values; verified
  exports are blocked until every exported value is confirmed or corrected.
- Twenty-six automated tests passed. These tests use fake model outputs; real
  inference, successful LibreOffice conversion, and network-isolated Chroma
  behavior remain not verified.

## Milestone 6 implementation and verification

- Added 30 deterministic synthetic invoices (six each as PNG, JPG, PDF, DOCX
  and TXT) with a reviewable manifest of expected fields, line-item tables,
  30 scored QA questions and seeded missing/inconsistent-value cases.
- Added deterministic field, amount/date, table row/column/cell, QA exact-match
  and ANLS metrics, failure-case validation coverage, per-configuration median
  latency, sampled process-RAM and CUDA allocated-memory reporting.
- Added a direct local-runtime evaluation CLI, local report persistence, and
  Metrics/labelled Compare UI sections. No network service or fake model is
  used by the evaluator.
- Thirty-seven automated tests and the frontend production build passed. No
  real model was loaded or evaluated; measured model accuracy, CPU/GPU RAM usage,
  successful DOCX/TXT conversion, and network-disabled operation remain not
  verified. The report states network isolation was not performed.

## Milestone 5 implementation and verification

- Added the desktop React UI with persistent Hub, Pages, Ask QA, Compare,
  Metrics and Config navigation, following the extracted SRS wireframes.
- Connected import/history, page selection, configuration, Q&A and base/adapter
  comparison to the local API. Added QA answer history/flagging and field/table
  review and export controls.
- Frontend production build passed; all 28 backend tests passed using fake
  model responses. No interactive browser session or real-model inference was
  run; both remain not verified. Metrics intentionally show no results until
  the evaluation harness is implemented and run.

## Milestone 7 implementation and verification

- Added backend and frontend Docker images, loopback-only
  host ports, internal runtime networking, an opt-in model-download profile,
  persistent volumes, and backend/frontend health checks.
- Installed LibreOffice in the backend image at build time; no runtime package
  installation is used. Added Docker setup, local/offline operation, and
  Windows CPU startup and evaluation commands to the README.
- Both images built successfully; Compose configuration validated. In a
  temporary internal Docker network, the backend health endpoint and frontend
  `/api/health` proxy passed, and DOCX/TXT conversion plus PDF rendering passed.
- Backend tests and frontend production build passed. GPU access/inference,
  outbound denial from runtime containers, and network-disabled model
  inference remain not verified in this Codespace.

## Windows CPU runtime follow-up

- Removed the mandatory Compose GPU request and added automatic CPU selection
  when CUDA is unavailable. The adapter, NF4 double quantization and float16
  compute configuration are unchanged.
- Switched the backend image to CPU-only PyTorch and raised the bitsandbytes
  minimum to the stable release with CPU NF4 support. Added PowerShell setup,
  start and stop scripts for native Windows use without Docker; Docker Compose
  remains optional. LibreOffice must be installed locally for DOCX/TXT import.
- A fake-runtime test covers CPU device selection and verifies the required
  quantization settings. Real CPU model loading, RAM use and response time
  remain not verified; no real model was loaded in this Codespace. Native
  Windows execution also remains not verified.
- The CPU backend image built successfully; PyTorch reported CUDA unavailable,
  a synthetic bitsandbytes NF4 CPU forward pass passed, and the backend health
  endpoint responded. Windows execution and full model inference remain not
  verified.

## Saved conversation history follow-up

- Added `GET /api/history/conversations` to expose saved Q&A entries across
  local documents. The Hub now visibly lists saved conversations and opens the
  selected document directly in Ask QA; the transcript remains available there.
- Added API coverage for the global conversation list. Q&A is stored with its
  document record under the local data directory and survives page selection.
- Follow-up prompts include up to four most recent turns from the same
  document. This is recency-based context, not semantic retrieval; no embedding
  model or semantic search is used.
