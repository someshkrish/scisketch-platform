FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc libpq-dev libjpeg-dev zlib1g-dev libfreetype6-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Playwright's own documented path for a custom Python image: installs the Chromium binary
# plus its OS-level deps (fonts, libnss3, etc.) via --with-deps.
RUN playwright install --with-deps chromium

COPY app ./app

EXPOSE 8100

# One worker by default: each worker can run its own Chromium, and small hosts (Render free, 512 MB) run out of memory with two.
# Override with WEB_CONCURRENCY (uvicorn reads it) on a machine with room.
ENV WEB_CONCURRENCY=1
# Leaner Chromium (no GPU process, low-end mode, no background services): measured pixel-identical, and it lets a 512 MB host render.
ENV CHROMIUM_EXTRA_ARGS="--disable-gpu --enable-low-end-device-mode --in-process-gpu --disable-extensions --disable-background-networking --disable-sync --disable-default-apps --mute-audio --no-first-run --disable-component-update"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8100"]
