# Zomi Fact-Check - one image for the chat app and the reviewer dashboard.
# Packages come from pyproject.toml + uv.lock, so the server gets exactly the versions you tested.
FROM python:3.11-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    HF_HOME=/app/.hf-cache \
    PYTHONUNBUFFERED=1

# 1) packages first (this layer is reused as long as pyproject.toml / uv.lock don't change)
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# 2) then the code
COPY . .

# 3) download the embedding model once, at build time, so the first user doesn't wait for it
RUN uv run --no-sync python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('intfloat/multilingual-e5-small')"

EXPOSE 8501 8502
