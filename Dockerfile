# One image: the built web app plus the API and MCP server, served from one address.
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim
WORKDIR /app/backend
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app ./app
COPY backend/scripts ./scripts
COPY data/original /app/data/original
COPY --from=web /web/dist /app/web
ENV STATIC_DIR=/app/web PYTHONUNBUFFERED=1
RUN useradd --create-home twiggy
USER twiggy
CMD ["sh", "-c", "python -m scripts.import_dataset --if-empty && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
