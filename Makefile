# Every reported number is reproducible from these targets. Python: the repo-local venv.
PY ?= .venv/bin/python
PIP ?= .venv/bin/pip
# Import the package from src/ directly. macOS (iCloud/Finder) can set the hidden flag on the venv's editable-install
# .pth file, which Python 3.12 then skips; PYTHONPATH makes every target independent of that file.
export PYTHONPATH := $(CURDIR)/src

.PHONY: learn mcp dq verify-cache image airgap-check alt-backtest partial-eval partial-offline offline headline feed-snapshot install pull pull-tx sam stage er data graph queries test test-all lint eval eval-offline judge-validate app neo4j-up neo4j-load clean-derived backtest challenge compare compare-offline guard-eval judge-validate-subtle site

BOOTSTRAP_PY ?= python3

install:            ## create venv and install package + dev deps (BOOTSTRAP_PY=python3.12 to choose the interpreter)
	test -d .venv || $(BOOTSTRAP_PY) -m venv .venv
	$(PIP) install -q -e ".[dev]"

offline:            ## rebuild everything from the committed cache (no network, no API key): DuckDB, graph, backtest, site
	$(MAKE) data graph backtest alt-backtest site

pull:               ## USAspending bulk download (cached by request hash; add ARGS=--refresh to re-pull)
	$(PY) -m supplier_graph.ingest.usaspending $(ARGS)

sam:                ## SAM.gov entity enrichment, budgeted (SAM_DAILY_BUDGET, default 8 calls)
	$(PY) -m supplier_graph.ingest.sam

feed-snapshot:      ## copy the validated MENA feed (MENA_RISK_FEED_PATH) into data/feeds/mena/ (then: make stage er graph backtest)
	$(PY) -m supplier_graph.ingest.risk_feed

stage:              ## cached pulls + risk feed -> DuckDB
	$(PY) -m supplier_graph.stage

er:                 ## ER evaluation (reports/entity_resolution.md) then resolution
	$(PY) -m supplier_graph.er.evaluate
	$(PY) -m supplier_graph.er.resolve
	$(PY) -m supplier_graph.er.holdout

data: pull stage er ## full data build

pull-tx:            ## USAspending contract transactions FY2022-FY2025 for the risk backtest (cached)
	$(PY) -m supplier_graph.ingest.transactions $(ARGS)

backtest: pull-tx   ## time-split backtest of disruption likelihood + FY2026 outlook (reports/risk_backtest.md)
	$(PY) -m supplier_graph.risk.backtest

mcp:                ## serve the agent's five read-only tools over MCP (stdio); needs pip install -e ".[mcp]"
	$(PY) -m supplier_graph.mcp_server

dq:                 ## data-quality gate on the current pull (reports/data_quality.md); fails on any page-level check
	$(PY) -m supplier_graph.dq $(ARGS)

verify-cache:       ## check every cached input against the SHA-256 recorded when it was pulled
	$(PY) -m supplier_graph.ingest.verify_cache

IMAGE ?= supplier-graph:latest
image:              ## build the app image from the committed cache (no network needed inside the build)
	docker build -t $(IMAGE) .

airgap-check:       ## run the image with --network none: health check, every tab renders, zero outbound attempts
	-docker rm -f supplier-graph-airgap >/dev/null 2>&1
	docker run -d --network none --name supplier-graph-airgap $(IMAGE)
	docker exec supplier-graph-airgap python -m supplier_graph.airgap --url http://127.0.0.1:8501; \
	  status=$$?; docker rm -f supplier-graph-airgap >/dev/null; exit $$status

alt-backtest: pull-tx ## does the what-if alternatives ranking predict real replacements? (reports/alternatives_backtest.md)
	$(PY) -m supplier_graph.risk.alternatives_backtest

graph:              ## build the knowledge graph + risk features (NetworkX; Neo4j via neo4j-load)
	$(PY) -m supplier_graph.graph.build

test:               ## unit + data tests (no API spend)
	$(PY) -m pytest -q

lint:
	.venv/bin/ruff check src tests app

eval:               ## golden set + live agent run + metrics (costs API money; capped)
	$(PY) -m supplier_graph.evalh.run

eval-offline:       ## rebuild golden set and re-score the last logged agent run (no API spend)
	$(PY) -m supplier_graph.evalh.run --offline

judge-validate:     ## validate the LLM judge on known-good / corrupted answers
	$(PY) -m supplier_graph.evalh.judge --validate

challenge:          ## build the v2 challenge set (reports/challenge_set.jsonl); no API spend
	$(PY) -m supplier_graph.evalh.challenge

compare:            ## live comparison run, e.g. make compare ARGS="--set challenge --config haiku_tools --repeat 3"
	$(PY) -m supplier_graph.evalh.compare $(ARGS)

compare-offline:    ## re-score every logged comparison run (reports/comparison.md); no API spend
	$(PY) -m supplier_graph.evalh.compare --offline

partial-eval:       ## live partial-answer regression (2 questions, about $0.06; budget-guarded)
	$(PY) -m supplier_graph.evalh.partial

partial-offline:    ## re-score the logged partial-answer runs (reports/partial_eval.md); no API spend
	$(PY) -m supplier_graph.evalh.partial --offline

guard-eval:         ## offline check of the resolver grounding guard (reports/guard_eval.json)
	$(PY) -m supplier_graph.evalh.guard_eval

judge-validate-subtle: ## judge agreement on real agent prose with subtle corruptions (costs ~$0.18)
	$(PY) -m supplier_graph.evalh.judge --validate-subtle

headline:           ## every headline number in one file (reports/HEADLINE.md) from the result JSONs
	$(PY) -m supplier_graph.headline

learn:              ## build the private study guide (learn/index.html) from learn/LEARN.md; open learn/index.html
	$(PY) learn/build.py

site:               ## static results site for interviews (site/index.html), from the committed reports
	$(PY) -m supplier_graph.site

app:
	.venv/bin/streamlit run app/streamlit_app.py

neo4j-up:
	docker compose up -d neo4j

neo4j-load:         ## load the same graph into Neo4j (needs neo4j-up)
	$(PY) -m supplier_graph.graph.neo4j_backend --load

clean-derived:      ## remove derived DuckDB/graph (cache is kept)
	rm -f data/supplier_graph.duckdb data/supplier_graph.duckdb.wal
	rm -rf data/graph
