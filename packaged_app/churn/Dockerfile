# churn: the churn model (XGBoost) on the CPU. "xgboost-cpu" is the official build without GPU libraries.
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
COPY *.py ./

# The model and the world are NOT copied in: docker-compose mounts ./world at /world (read-only).
EXPOSE 8001
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8001", "--no-access-log"]
