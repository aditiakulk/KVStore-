# the whole demo in one container: 3 c++ nodes, the gateway, and the dashboard
#   docker build -t kvstore . && docker run -p 8000:8000 kvstore

FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci
COPY frontend .
RUN npm run build

FROM gcc:14 AS server
WORKDIR /src
COPY server/src .
RUN g++ -std=c++17 -O2 -pthread -static main.cpp -o kv_node

FROM python:3.12-slim
WORKDIR /app
COPY gateway/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY gateway/*.py ./
COPY --from=server /src/kv_node .
COPY --from=web /web/dist static
EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn demo:app --host 0.0.0.0 --port ${PORT:-8000}"]
