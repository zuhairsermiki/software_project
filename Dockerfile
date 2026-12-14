FROM python:3.11-slim-bookworm

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HF_HUB_DISABLE_TELEMETRY=1 \
    WANDB_DISABLED=true \
    DO_NOT_TRACK=1 \
    TOKENIZERS_PARALLELISM=false

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ca-certificates \
        fonts-liberation \
        libreoffice-writer \
    && rm -rf /var/lib/apt/lists/*

COPY project/requirements.txt project/requirements.txt
COPY project/model/requirements.txt project/model/requirements.txt
RUN python -m pip install --no-cache-dir --upgrade pip \
    && python -m pip install --no-cache-dir \
        --extra-index-url https://download.pytorch.org/whl/cpu \
        "torch==2.6.0+cpu" \
    && python -m pip install --no-cache-dir \
        -r project/requirements.txt \
        -r project/model/requirements.txt

COPY project/backend ./project/backend
COPY project/model/distill_pipeline.py project/model/download_model.py ./project/model/
COPY project/evaluation ./project/evaluation

RUN mkdir -p /app/model /app/model_cache /data

EXPOSE 8000

CMD ["python", "-m", "uvicorn", "project.backend.app:app", "--host", "0.0.0.0", "--port", "8000"]
