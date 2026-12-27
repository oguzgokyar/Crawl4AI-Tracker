# Stage 1: Build minimalist React + TypeScript Admin Dashboard
FROM node:24-slim AS web-builder
RUN corepack enable && corepack prepare pnpm@12 --activate
WORKDIR /build/web
COPY web/package.json web/pnpm-lock.yaml web/pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile
COPY web/ ./
RUN pnpm run build

# Stage 2: Crawl4AI + Playwright Chromium + FastAPI single-port server
FROM mcr.microsoft.com/playwright/python:v1.62.0-noble

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    SEO_BROWSER_MODE=embedded \
    SEO_DATA_DIR=/data \
    SEO_WEB_DIST_DIR=/app/web/dist \
    PORT=8080

WORKDIR /app
COPY pyproject.toml README.md alembic.ini ./
COPY src/ ./src/
COPY alembic/ ./alembic/
COPY --from=web-builder /build/web/dist ./web/dist

RUN pip install --no-cache-dir . \
 && python -m playwright install chromium \
 && (crawl4ai-setup || true) \
 && mkdir -p /data

VOLUME ["/data"]
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=10s --start-period=25s --retries=3 \
  CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8080\")}/api/v1/system/health', timeout=5)" || exit 1

CMD ["sh", "-c", "exec crawl4ai-tracker serve --host 0.0.0.0 --port ${PORT:-8080}"]
