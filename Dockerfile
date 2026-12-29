# Stage 1: Build Web UI
FROM node:22-alpine AS web-builder
WORKDIR /app/web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

# Stage 2: Python environment
FROM python:3.13-slim

COPY --from=ghcr.io/astral-sh/uv:0.11.21 /uv /uvx /bin/

WORKDIR /app

# The hosted app runs on OpenRouter and needs PRICOR_OPENROUTER_API_KEY. The Gemini provider needs a
# key on the paid service (docs/model-providers.md); this model has a paid tier, the code default does not.
ENV PYTHONUNBUFFERED=1 \
    PORT=8080 \
    PRICOR_MODEL_PROVIDER=openrouter \
    PRICOR_GEMINI_MODEL=gemini-3.1-flash-lite

COPY pyproject.toml uv.lock README.md ./
COPY src/ ./src/
COPY --from=web-builder /app/src/pricor/web_dist ./src/pricor/web_dist

# Install exactly what uv.lock pins, so the image runs the versions CI tested: resolving at build
# time let a new upstream release break production (#80). The lock resolves torch to its CUDA
# build, but Laya runs on the CPU here, so torch and the CUDA-only packages it pulls on Linux are
# dropped from the export and the CPU wheel of the same version (pinned in pyproject.toml) is
# installed instead. --no-deps keeps every step from resolving anything new, and uv pip check
# fails the build if a dependency is missing. Only the model files inference reads are copied
# (see .gcloudignore).
RUN uv export --frozen --no-dev --no-emit-project --no-hashes --extra laya \
        --no-emit-package torch -o /tmp/requirements.txt \
    && grep -vE '^(triton|nvidia-|cuda-)' /tmp/requirements.txt > /tmp/requirements-cpu.txt \
    && uv pip install --system --no-cache --no-deps -r /tmp/requirements-cpu.txt \
    && uv pip install --system --no-cache --no-deps \
        --index-url https://download.pytorch.org/whl/cpu "torch==2.14.1" \
    && uv pip install --system --no-cache --no-deps . \
    && uv pip check --system \
    && rm /tmp/requirements.txt /tmp/requirements-cpu.txt
COPY models/laya-pricor/ ./models/laya-pricor/

ENV PRICOR_LAYA_DEVICE=cpu \
    PRICOR_PRELOAD_MODELS=1 \
    PRICOR_WORKSPACES_DIR=/tmp/pricor-workspaces \
    PRICOR_WORKSPACES_BUCKET=run-sources-pricor-us-central1 \
    HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1

EXPOSE 8080

CMD ["sh", "-c", "exec uvicorn pricor.entrypoints.wiring:app_from_env --factory --host 0.0.0.0 --port ${PORT:-8000}"]
