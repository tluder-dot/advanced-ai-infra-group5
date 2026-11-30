# notify: push messages to the customer's phone. FastAPI + httpx only: a small image.
# The first lines are the SAME as the hub's Dockerfile, with the same requirements.txt, on purpose:
# Docker reuses the hub's layers, so notify costs almost nothing more to download or store.
FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 WORLD_DIR=/world
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# From here on, notify's own lines. docker-compose mounts notify/ over /app (your code, live).
ENV SERVICE_NAME=notify HUB_URL=http://hub:8000 ROUTE_URL=http://route:8002
COPY *.py ./

EXPOSE 8003
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8003", "--no-access-log"]
