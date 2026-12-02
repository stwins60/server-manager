# Server Manager -- web dashboard image.
FROM python:3.12-slim AS base

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# paramiko/cryptography need a compiler + libffi on some slim images.
RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential libffi-dev \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN mkdir -p /app/instance
VOLUME ["/app/instance"]

EXPOSE 5000

# Single worker by design: the background metrics scheduler (app/__init__.py)
# starts once per process, so extra workers would poll every server multiple
# times in parallel and race on SQLite writes. This is a personal fleet
# dashboard, not a high-traffic service -- 1 worker is plenty. If you need
# more request concurrency, disable METRICS_POLL_ENABLED and run polling as
# a separate one-off process instead.
CMD ["gunicorn", "-b", "0.0.0.0:5000", "-w", "1", "--timeout", "60", "run:app"]
