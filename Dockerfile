FROM node:24-bookworm-slim AS frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/index.html frontend/tsconfig.json frontend/vite.config.ts ./
COPY frontend/src ./src
COPY frontend/public ./public
ENV VITE_CAREPATH_PUBLIC=1
RUN npm run build

FROM python:3.14-slim
WORKDIR /app
RUN pip install --no-cache-dir fastapi==0.165.2 uvicorn==0.56.0 \
    && useradd --create-home --uid 10001 appuser
COPY backend/portfolio.py backend/cms_policy_snapshot.json ./backend/
COPY --from=frontend /build/dist ./frontend/dist
ENV PORT=10000 PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER appuser
EXPOSE 10000
CMD ["sh", "-c", "exec uvicorn backend.portfolio:app --host 0.0.0.0 --no-access-log --port \"$PORT\""]
