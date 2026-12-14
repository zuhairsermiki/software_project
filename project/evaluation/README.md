# Synthetic evaluation

`synthetic_dataset/manifest.json` labels 30 fabricated invoices, with six
documents in each supported format: PNG, JPG, PDF, DOCX and TXT. The manifest
contains expected fields, line-item tables, one QA answer per document and
explicitly seeded missing/inconsistent-value cases. Every document is marked
synthetic and is not for payment.

Regenerate the deterministic dataset with:

```bash
python -m project.evaluation.generate_synthetic_dataset
```

After downloading and verifying the required model artifacts, run the full
base-versus-adapter evaluation on the GPU machine with:

```bash
python -m project.evaluation.evaluate
```

This directly uses the local `ModelRuntime`, processes all five file formats
and writes measured results to
`$LOCAL_FINANCE_DATA_DIR/evaluations/latest.json` (or the application's local
default data directory). Pass `--output PATH` to write an additional report
elsewhere. The Metrics screen reads the latest report from the same local data
directory. The harness does not create a fake model or report illustrative
scores. DOCX and TXT evaluation requires LibreOffice. Network isolation itself
is a separate verification step and is reported as not performed by this
harness.
