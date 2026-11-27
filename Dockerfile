# Supplier-risk graph app, built entirely from the committed cache: no network needed at build or run time.
#   make image          build (runs `make offline` inside: DuckDB, graph, backtests, site)
#   make airgap-check   run it with --network none and check health, every tab and zero outbound attempts
#   docker run -p 8501:8501 supplier-graph     then open http://localhost:8501
# No API key is baked in. Without one the agent tab is off and every other tab works; to enable it, pass
# -e ANTHROPIC_API_KEY=... -e BUDGET_USD=... at run time (never in the image).
FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONPATH=/app/src \
    STREAMLIT_SERVER_HEADLESS=true STREAMLIT_BROWSER_GATHER_USAGE_STATS=false \
    STREAMLIT_SERVER_PORT=8501 STREAMLIT_SERVER_ADDRESS=0.0.0.0

RUN apt-get update && apt-get install -y --no-install-recommends make && rm -rf /var/lib/apt/lists/*
RUN useradd --create-home --uid 1000 app
WORKDIR /app

# dependencies first, so code changes don't reinstall them
COPY pyproject.toml ./
RUN mkdir -p src/supplier_graph && touch src/supplier_graph/__init__.py && pip install -e . && rm -rf src

COPY --chown=app:app . .
USER app
# verify the cached inputs against their recorded hashes, then rebuild every derived artifact offline
RUN make verify-cache PY=python && make offline PY=python

EXPOSE 8501
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health', timeout=4).read() == b'ok' else 1)"
CMD ["streamlit", "run", "app/streamlit_app.py"]
