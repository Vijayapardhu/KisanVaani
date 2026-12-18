FROM node:22-alpine AS build
WORKDIR /web
COPY web/package*.json ./
RUN npm ci
COPY web/index.html web/tsconfig.json ./
COPY web/src src
RUN npm run build
FROM python:3.11-slim
WORKDIR /srv
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app app
COPY --from=build /web/dist /web/dist
CMD ["sh","-c","python -m app.seed && exec uvicorn app.main:app --no-access-log --host 0.0.0.0 --port 8000"]
