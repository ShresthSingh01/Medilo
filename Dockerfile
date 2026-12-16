# Stage 1: Build React + Three.js + PWA frontend bundle
FROM node:22-alpine AS frontend-builder
WORKDIR /build/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: Unified FastAPI + PyMuPDF + RapidOCR + DICOM runtime
FROM python:3.12-slim AS runtime
WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=5055

# System libraries required by OpenCV/RapidOCR and PyMuPDF on Debian slim
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0 \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
# Skip llama-cpp-python source build in cloud container (cloud + deterministic fallback remain active)
RUN grep -vE '^(llama-cpp-python|#)' requirements.txt > /tmp/requirements-cloud.txt && \
    pip install --no-cache-dir -r /tmp/requirements-cloud.txt && \
    rm -f /tmp/requirements-cloud.txt

COPY app.py config.py ./
COPY knowledge_base/ ./knowledge_base/
COPY utils/ ./utils/
COPY --from=frontend-builder /build/frontend/dist ./frontend/dist

RUN mkdir -p /app/uploads /data

EXPOSE 5055

CMD ["sh", "-c", "uvicorn app:app --host 0.0.0.0 --port ${PORT:-5055}"]
