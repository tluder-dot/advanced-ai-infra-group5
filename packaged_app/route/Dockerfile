# route: shortest path (Dijkstra) + the promise rule (promise.py). No model in this box.
# The first lines are the SAME as churn/Dockerfile, with the same requirements.txt, on purpose:
# Docker reuses churn's layers (Python, xgboost for churn's churn model), so route costs almost nothing
# more to download or store. (requirements.txt is a copy of churn's: route uses neither redis nor
# xgboost, but a different file would mean a second Python layer on your disk.)
FROM python:3.12-slim-bookworm

# XGBoost needs the OpenMP runtime (libgomp).
RUN apt-get update \
 && apt-get install -y --no-install-recommends libgomp1 \
 && rm -rf /var/lib/apt/lists/*

# Don't write .pyc files into your folder (docker-compose mounts churn/ over /app).
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 SERVICE_NAME=churn WORLD_DIR=/world

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# From here on, route's own lines.
ENV SERVICE_NAME=route HUB_URL=http://hub:8000
COPY . ./

# docker-compose mounts route/ over /app (your code, live) and ./world at /world (read-only).
EXPOSE 8002
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8002", "--no-access-log"]
