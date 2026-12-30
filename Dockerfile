# syntax=docker/dockerfile:1
FROM node:22-bookworm-slim@sha256:83f487e0a63425e5b4d146fb5e5be574bcbe1b7b843d3ebafdd95eaf7767a7e5 AS frontend
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY frontend/studio ./frontend/studio
COPY tools/third-party-notices.mjs ./tools/third-party-notices.mjs
RUN npm run build

FROM python:3.11-slim-bookworm@sha256:528257d48c1da0dcecc2e725d1ae34498d60c965f1241e39cd6a85a8859bdf84
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 \
    PORT=8765 \
    PORT_SCAN_LIMIT=1 \
    AEGIS_RUNTIME_ROOT=/app/.amp_runtime \
    AEGIS_AMP_DATABASE_ROOT=/app/data/amp_database \
    AMPILOT_AGENT_ENGINE=compatible
WORKDIR /app
COPY requirements.txt requirements.lock ./
RUN pip install --no-cache-dir -r requirements.lock
COPY pyproject.toml README.md server.py ./
COPY backend ./backend
COPY ops/assets.json ./ops/assets.json
COPY packages/amp-select ./packages/amp-select
COPY tools/scripts ./tools/scripts
COPY tools/accounts.py tools/runtime_archive.py tools/deployment_smoke.py ./tools/
COPY frontend/public ./frontend/public
COPY --from=frontend /app/frontend/studio-dist ./frontend/studio-dist
RUN useradd --create-home --uid 10001 ampilot \
    && mkdir -p .amp_runtime data/amp_database \
    && chmod -R a+rX backend frontend packages tools \
    && chown -R ampilot:ampilot .amp_runtime
USER ampilot
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/api/health', timeout=3)"
CMD ["python", "server.py"]
