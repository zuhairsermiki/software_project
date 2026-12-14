# Project rules
- docs/ holds the SRS and defines all features. model/ holds the notebook, pickle
  files, pipeline and QLoRA weights, and defines how inference works.
- Do not invent features or model behavior. Ask when unclear.
- Stack unless the SRS says otherwise: React + Vite + TypeScript, FastAPI,
  ChromaDB, Docker Compose.
- Never retrain, mock or replace the model, or swap it for an external API.
- If the weights are only an adapter, load the matching base model and apply the
  adapter with PEFT.
- Filter every history query by the authenticated user ID taken from the verified
  token. Hash all passwords.
- Pin package and image versions. Keep secrets in .env and provide .env.example.
- Never claim something works unless you ran it.
- Large model files, including the .pkl, are assets of GitHub Release v1.0 in
  zuhairsermiki/software_project, not files in the repository.
- Download them into model/ with a script. Never commit them or replace them with
  dummy files.
