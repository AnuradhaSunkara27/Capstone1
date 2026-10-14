# ==============================================================================
# Multi-Stage Dockerfile for Distributed Ingestion Worker (ECS Fargate)
# ==============================================================================

FROM python:3.11-slim AS builder

WORKDIR /build

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir --user -r requirements.txt

# Final Worker Image
FROM python:3.11-slim AS runtime

WORKDIR /app

# Copy installed Python packages from builder
COPY --from=builder /root/.local /root/.local
ENV PATH=/root/.local/bin:$PATH
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

# Copy application source code
COPY app/ /app/app/
COPY sample_data/ /app/sample_data/
COPY scripts/ /app/scripts/

# Create persistent storage directories
RUN mkdir -p /app/local_storage/s3

ENTRYPOINT ["python", "-m", "app.workers.ingestion_worker"]
