# FundFacts API (+ optional same-origin UI). Python 3.12 slim for Railway.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    CHROMA_PATH=data/chroma \
    EMBEDDING_MODEL=BAAI/bge-small-en-v1.5 \
    HF_HOME=/app/.cache/huggingface \
    TRANSFORMERS_CACHE=/app/.cache/huggingface \
    SENTENCE_TRANSFORMERS_HOME=/app/.cache/sentence-transformers

WORKDIR /app

# Minimal OS deps often needed by torch/chromadb wheels
RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY requirements-prod.txt .
RUN pip install --upgrade pip \
    && pip install -r requirements-prod.txt

# Pre-download BGE-small so first /api/ask does not hit Hugging Face at runtime
RUN python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('${EMBEDDING_MODEL}')"

COPY src ./src
# Seed corpus outside /app/data so a volume mount on data/ does not hide it
COPY data/chunks ./seed/chunks
COPY data/manifest ./seed/manifest
COPY data/processed ./seed/processed
COPY scripts/docker_entrypoint.py ./scripts/docker_entrypoint.py
RUN mkdir -p data/chroma \
    && cp -a seed/chunks data/chunks \
    && cp -a seed/manifest data/manifest \
    && cp -a seed/processed data/processed

EXPOSE 8000

# Railway injects PORT. Set SKIP_INDEX_ON_START=1 to skip rebuild when volume already indexed.
# Prefer volume mount at /app/data/chroma (not all of /app/data). Entrypoint seeds if needed.
CMD ["python", "scripts/docker_entrypoint.py"]
