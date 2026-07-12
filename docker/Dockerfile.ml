FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    g++ \
    gfortran \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY requirements/ml.txt /app/requirements/ml.txt

RUN pip install --upgrade pip \
 && pip install --no-cache-dir -r /app/requirements/ml.txt

COPY . .

CMD ["celery","-A","app.workers.tasks.celery_app","worker","--queues=ml","--concurrency=1","--loglevel=info"]