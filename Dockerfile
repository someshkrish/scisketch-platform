FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc libpq-dev libjpeg-dev zlib1g-dev libfreetype6-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Playwright's own documented path for a custom Python image: installs the Chromium binary
# plus its OS-level deps (fonts, libnss3, etc.) via --with-deps.
# Browsers live at a fixed, world-readable path instead of under $HOME: hosts such as Zoho Catalyst AppSail run the container as another user
# with another home directory, where Playwright would otherwise look in $HOME/.cache/ms-playwright and find nothing.
ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
RUN playwright install --with-deps chromium && chmod -R a+rX /ms-playwright

COPY app ./app

EXPOSE 8100

# One worker by default: each worker can run its own Chromium, and small hosts (Render free, 512 MB) run out of memory with two.
# Override with WEB_CONCURRENCY (uvicorn reads it) on a machine with room.
ENV WEB_CONCURRENCY=1
# Listens on $PORT when the host sets one (Render, Zoho Catalyst AppSail's configured port), else 8100.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8100}"]
