# Multi-stage build: compile React, then serve from FastAPI.
# Final image: ~250 MB, deploys to Fly.io single small machine ($0-5/mo).

# ── Stage 1: build the frontend ───────────────────────────────────────────────
FROM node:20-slim AS frontend
WORKDIR /app/frontend
COPY playground/frontend/package*.json ./
RUN npm ci
COPY playground/frontend/ ./
ENV VITE_API_BASE_URL=""
RUN npm run build

# ── Stage 2: build the Python app ─────────────────────────────────────────────
FROM python:3.12-slim
WORKDIR /app

# System deps for scipy / statsmodels wheels
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
    && rm -rf /var/lib/apt/lists/*

# Install the causal-lift library + playground requirements
COPY pyproject.toml ./
COPY src/ ./src/
COPY README.md LICENSE ./
COPY playground/backend/requirements.txt ./playground/backend/requirements.txt
RUN pip install --no-cache-dir -e . \
    && pip install --no-cache-dir -r playground/backend/requirements.txt

# Copy the playground backend
COPY playground/backend/ ./playground/backend/

# Copy the built frontend
COPY --from=frontend /app/frontend/dist ./playground/frontend/dist

# Persistent data directory (mounted as Fly volume in production)
RUN mkdir -p /app/data
ENV CAUSAL_LIFT_DB=/app/data/playground.sqlite

ENV PORT=8080
EXPOSE 8080

# Serve API + static frontend on the same port
CMD ["python", "-m", "uvicorn", "playground.backend.main:app", \
     "--host", "0.0.0.0", "--port", "8080"]
