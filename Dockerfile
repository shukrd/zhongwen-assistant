# Amvera / generic: FastAPI + built Vite SPA on one port.
FROM node:22-alpine AS web
WORKDIR /build/web
COPY web/package.json web/package-lock.json* ./
RUN npm ci
COPY web/ ./
# Same origin: browser calls /me, /listening, … on the Amvera domain.
ENV VITE_API_BASE=
RUN npm run build

FROM python:3.12-slim
WORKDIR /app/api
COPY api/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY api/app ./app
COPY --from=web /build/web/dist /app/static
ENV STATIC_DIR=/app/static
ENV ZH_DATA_DIR=/data
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]