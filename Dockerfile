# Bubble sheet extraction: the review app in a container that works offline.
#
# Built and tested 2026-12-24 (Docker Desktop 4.103, DECISIONS 94 and 102): image 3.53 GB unpacked
# (1.5 GB compressed); one sheet extracted offline in 32 s with a peak of 2.07 GB memory; the idle app
# uses about 70 MB. torch and torchvision come from the CPU-only index on Linux (pyproject.toml).
# The build needs about 3 GB of memory for Docker and downloads about 2 GB.
#
# Build (downloads the OCR models once, at build time):
#   docker build -t bubblesheet .
# Run, reachable from this computer only (the app has no login), with records kept outside the image:
#   docker run --rm -p 127.0.0.1:8501:8501 -v "${PWD}/outputs:/app/outputs" bubblesheet   (PowerShell)
#   docker run --rm -p 127.0.0.1:8501:8501 -v "%cd%/outputs:/app/outputs" bubblesheet     (cmd)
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

# OCR models at build time, so the running container needs no network. Before the packages, so a
# dependency change does not download the 1.4 GB of models again
COPY --chown=app:app scripts/download_models.sh ./scripts/
RUN sh scripts/download_models.sh

# Exact versions from the lock file, without development tools
COPY --chown=app:app pyproject.toml uv.lock README.md ./
COPY --chown=app:app src ./src
RUN uv sync --frozen --no-dev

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
