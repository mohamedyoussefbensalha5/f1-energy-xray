# F1 Energy X-Ray: API + web app in one container (Render, Fly.io, any Docker host).
# Stage 1: build the React frontend.
FROM node:22-slim AS web
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: Python API serving the built frontend.
FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt pyproject.toml README.md ./
COPY src/ src/
RUN pip install --no-cache-dir -r requirements.txt && pip install --no-cache-dir -e .
COPY config/ config/
COPY backend/ backend/
COPY --from=web /app/frontend/dist frontend/dist
ENV PYTHONUNBUFFERED=1 PORT=8000
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.asgi:app --app-dir backend --host 0.0.0.0 --port ${PORT}"]
