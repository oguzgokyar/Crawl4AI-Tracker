# Crawl4AI Tracker in a container: Crawl4AI + Playwright + Chromium embedded.
# Base image ships Playwright 1.62 with its Chromium build and all OS libraries.
FROM mcr.microsoft.com/playwright/python:v1.62.0-noble

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    SEO_BROWSER_MODE=embedded \
    SEO_DATA_DIR=/data

WORKDIR /app
COPY requirements.txt /app/seo_rank_tracker/requirements.txt
RUN pip install --no-cache-dir -r /app/seo_rank_tracker/requirements.txt \
 && python -m playwright install chromium \
 && (crawl4ai-setup || true)

COPY . /app/seo_rank_tracker
RUN mkdir -p /data

VOLUME ["/data"]
EXPOSE 8080
HEALTHCHECK --interval=60s --timeout=20s --start-period=30s --retries=3 \
  CMD python -m seo_rank_tracker.doctor --quick || exit 1

CMD ["python", "-m", "seo_rank_tracker.dashboard", "8080"]
