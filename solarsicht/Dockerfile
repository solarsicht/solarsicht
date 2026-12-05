# syntax=docker/dockerfile:1

# ---------------------------------------------------------------------------
# Frontend: Vue/Vite build (Node 22)
# ---------------------------------------------------------------------------
FROM node:22-slim AS frontend-build

WORKDIR /build

COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund

COPY frontend/ ./
RUN npm run build

# ---------------------------------------------------------------------------
# Backend + built frontend
# ---------------------------------------------------------------------------
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    DATA_DIR=/data \
    PORT=8000 \
    FRONTEND_DIR=/app/frontend/dist

WORKDIR /app/backend

COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ ./
COPY --from=frontend-build /build/dist /app/frontend/dist

COPY run.sh /run.sh
RUN chmod +x /run.sh && mkdir -p /data

EXPOSE 8000
CMD ["/run.sh"]
