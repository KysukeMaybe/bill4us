FROM python:3.13-slim

# libmagic1 is required by python-magic (used by neonize)
RUN apt-get update && apt-get install -y --no-install-recommends \
    libmagic1 \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /app
COPY pyproject.toml uv.lock* ./
COPY src/ src/

RUN uv sync --no-dev --frozen || uv sync --no-dev

CMD ["uv", "run", "bill4us"]
