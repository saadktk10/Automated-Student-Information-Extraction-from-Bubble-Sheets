# Each target is one command, so it can also be run by hand where make is missing.
# All commands go through uv, which uses the locked versions in uv.lock.

.PHONY: setup models test test-all lint check eval app smoke unpack

setup:
	uv sync --frozen

models:
	powershell -NoProfile -ExecutionPolicy Bypass -File scripts/download_models.ps1

test:
	uv run pytest -q

test-all:
	uv run pytest -q -m "slow or not slow"

lint:
	uv run ruff check .

check: lint test

eval:
	uv run python -m bubblesheet.cli evaluate --split dev

app:
	uv run streamlit run app/streamlit_app.py --server.address localhost --browser.gatherUsageStats false

smoke:
	uv run python scripts/smoke_ocr.py

unpack:
	uv run python scripts/unpack_dataset.py
