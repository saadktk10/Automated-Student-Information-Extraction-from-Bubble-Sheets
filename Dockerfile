# Bubble sheet extraction: the review app in a container that works offline.
#
# NOT YET BUILT OR TESTED: Docker is not installed on the development laptop (Phase 8, DECISIONS 94).
# Before building: uv.lock resolves the CUDA build of torch on Linux (several GB). Point torch at the
# CPU wheel index for Linux in pyproject.toml ([tool.uv.sources]) and re-lock, then measure the image.
#
# Build (downloads the OCR models once, at build time):
#   docker build -t bubblesheet .
# Run, reachable from this computer only (the app has no login), with records kept outside the image:
#   docker run --rm -p 127.0.0.1:8501:8501 -v "%cd%/outputs:/app/outputs" bubblesheet
# Then open http://localhost:8501. After the build, no network is needed: try `--network none` with
# the CLI, for example `docker run --rm --network none bubblesheet uv run --no-sync python -m bubblesheet.cli version`.

FROM python:3.12-slim

# Tesseract for OCR, and the libraries OpenCV needs. No other system packages.
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng curl unzip libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.12.17 /uv /usr/local/bin/uv

# Non-root user that owns the app folder
RUN useradd --create-home --uid 1000 app
WORKDIR /app
RUN chown app:app /app
USER app

# Exact versions from the lock file, without development tools
COPY --chown=app:app pyproject.toml uv.lock README.md ./
COPY --chown=app:app src ./src
RUN uv sync --frozen --no-dev

# OCR models at build time, so the running container needs no network
COPY --chown=app:app scripts/download_models.sh ./scripts/
RUN sh scripts/download_models.sh

COPY --chown=app:app config ./config
COPY --chown=app:app app ./app
COPY --chown=app:app .streamlit ./.streamlit

ENV TESSERACT_CMD=/usr/bin/tesseract \
    HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1
EXPOSE 8501
# Inside the container the app must listen on all interfaces; the run command above publishes it to
# 127.0.0.1 on the host only.
CMD ["uv", "run", "--no-sync", "streamlit", "run", "app/streamlit_app.py", "--server.address", "0.0.0.0"]
