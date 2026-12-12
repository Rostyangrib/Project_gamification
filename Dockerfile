FROM node:20-alpine@sha256:fb4cd12c85ee03686f6af5362a0b0d56d50c58a04632e6c0fb8363f609372293 AS frontend-dev
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0", "--strictPort"]

FROM frontend-dev AS frontend-builder
RUN npm run build

FROM python:3.12-slim
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY --from=frontend-builder /app/frontend/dist /app/frontend/dist

COPY . .

CMD ["python", "start.py"]
