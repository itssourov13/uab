# UniversalAIBridge gateway (Phase 4.3 packaging)
# Default: managed browser may need host display / --headless
FROM python:3.12-slim

WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends \
    libnss3 libatk1.0-0 libatk-bridge2.0-0 libcups2 libdrm2 \
    libxkbcommon0 libxcomposite1 libxdamage1 libxfixes3 libxrandr2 \
    libgbm1 libasound2 \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md ./
COPY src ./src
COPY config ./config
RUN pip install --no-cache-dir . && playwright install chromium

ENV UAB_CONFIG=/app/config/default.yaml
EXPOSE 3927
CMD ["uab", "start", "--headless"]
