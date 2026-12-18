# Cloud Crawler App edition. Every target is a plain uv invocation. Nothing here reaches Azure in this slice.
.PHONY: setup lock lint test test-contract run run-recorded run-stdio image clean

# .python-version names the line only (3.15). uv refuses to pin that line against requires-python >=3.15.2, because
# the line also covers 3.15.0 and 3.15.1, so the pin skips that check (--no-project). uv sync then uses the 3.15
# interpreter it finds, and fails if that one is older than 3.15.2 (`uv python install 3.15.2` fixes that).
setup:
	uv python pin --no-project 3.15
	uv sync --all-packages

lock:
	uv lock
	bash scripts/export-lockfiles.sh

lint:
	uv run ruff check .
	uv run ruff format --check .
	bash scripts/check-lockfiles.sh
	bash scripts/check-versions.sh
	uv run python scripts/check-release-version.py

test:
	uv run pytest -q --cov=packages --cov=src --cov-report=term-missing

# Starts the real Azure MCP Server 3.0.0 through npx, over stdio and over HTTP on 127.0.0.1, and stops it again
# (Node.js 26 and network needed; no Azure sign-in).
test-contract:
	uv run pytest tests/contract -q -m azmcp

run:
	PORT=8080 uv run python -m cloud_crawler_appliance

# The appliance with the recorded Azure MCP host: collection_run_azure replays samples/azure-mcp (no Azure access).
run-recorded:
	PORT=8080 CC_AZMCP_MODE=recorded uv run python -m cloud_crawler_appliance

# The development model: Azure MCP Server 3.0.0 as a child process over stdio with your own credential chain
# (for example AZURE_TOKEN_CREDENTIALS=AzureCliCredential after az login). Every call is read-only.
run-stdio:
	PORT=8080 CC_AZMCP_MODE=stdio uv run python -m cloud_crawler_appliance

image:
	docker build -f infrastructure/docker/Dockerfile -t hcw-cloud-crawler-appliance:dev .

clean:
	rm -rf .venv .pytest_cache .ruff_cache .coverage coverage.xml htmlcov dist
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
