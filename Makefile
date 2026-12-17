PY := .venv/bin/python
COMPOSE := docker compose

.PHONY: venv up down reset test test-live eval experiment report snapshots secrets-check demo logs

venv:
	python3 -m venv .venv
	.venv/bin/pip install -q -r requirements-dev.txt
	.venv/bin/python -m playwright install chromium   # only used to screenshot the report for the README

up:
	$(COMPOSE) up -d --build --wait mcp_ops mcp_sales mcp_fin mcp_ops_base mcp_sales_base mcp_fin_base live_writer

down:
	$(COMPOSE) down

reset:
	$(COMPOSE) down -v
	$(MAKE) up

# Layers 1-4. live_writer is paused so data is frozen for checksum/consistency checks.
test:
	$(COMPOSE) stop live_writer
	$(PY) -m pytest -q -m "not live"; status=$$?; $(COMPOSE) up -d --no-deps live_writer; exit $$status

test-live:
	$(COMPOSE) up -d --no-deps live_writer
	$(PY) -m pytest -q -m live

# Layer 5: golden Q&A with Haiku via `claude -p` (subscription).
eval:
	$(PY) -m tests.eval.run_eval $(ARGS)

# Before/after experiment for the metric-semantics layer (Haiku via `claude -p`; ~120 conversations at --runs 5).
# live_writer is paused so today's expected values stay fixed.
experiment:
	$(COMPOSE) stop live_writer
	$(PY) -m tests.eval.run_semantic_experiment $(ARGS); status=$$?; $(COMPOSE) up -d --no-deps live_writer; exit $$status

# Bilingual HTML report built from real runs: pytest (JUnit), live permission cases, agent scenarios, eval history.
report:
	$(COMPOSE) stop live_writer
	-$(PY) -m pytest -q -m "not live" --junitxml=report/junit.xml
	$(COMPOSE) up -d --no-deps live_writer
	$(PY) -m report.build_report $(ARGS)
	$(PY) -m report.snapshots
	@echo "open report/report.html (EN) and report/report.zh-TW.html (zh); images in docs/images/ and docs/images/zh-TW/"

# Re-screenshot both reports into docs/images/ and docs/images/zh-TW/ (set CHROMIUM_PATH to use an existing Chromium).
snapshots:
	$(PY) -m report.snapshots

# Fails if any git-tracked file looks like it contains an Anthropic key, a JWT or Claude credentials.
secrets-check:
	@! git ls-files -z | xargs -0 grep -InE 'sk-ant-[A-Za-z0-9_-]+|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}|"(accessToken|refreshToken)"' -- \
		&& echo "secrets-check: no keys or tokens in tracked files"

demo:
	@echo "open http://localhost:8000"
	$(PY) -m uvicorn chat_backend.app:app --port 8000

logs:
	tail -f logs/audit-ops.jsonl logs/audit-sales.jsonl logs/audit-fin.jsonl
