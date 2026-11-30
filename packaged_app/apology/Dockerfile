# apology: the late-delivery apology. ONE image, four processes (docker-compose.yml):
#   apology         the API and the dashboard (uvicorn app:app, port 8007)
#   apology-watch   the late watcher (python watch.py)
#   apology-worker  the gesture workers (python worker.py), two copies
#   apology-relay   the outbox relay (python relay.py)
FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 SERVICE_NAME=apology
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY *.py ./
COPY static ./static

EXPOSE 8007
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8007", "--no-access-log"]
