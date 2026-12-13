FROM node:22-bookworm-slim AS frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/index.html frontend/vite.config.js ./
COPY frontend/src ./src
RUN npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 SCOUT_DB_PATH=/data/scout-web.sqlite
WORKDIR /app
COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt \
    && addgroup --system scout \
    && adduser --system --ingroup scout scout \
    && mkdir /data \
    && chown scout:scout /data
COPY backend/app ./backend/app
COPY --from=frontend /build/dist ./frontend/dist
USER scout
EXPOSE 10000
CMD ["sh", "-c", "exec python -m uvicorn backend.app.web:app --host 0.0.0.0 --port \"${PORT:-10000}\" --workers 1"]
