FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 libpq5 \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system app \
    && useradd --system --gid app --home-dir /app app
COPY requirements/ml.txt /tmp/requirements.txt
RUN python -m pip install --upgrade pip && python -m pip install -r /tmp/requirements.txt
COPY --chown=app:app . /app
RUN mkdir -p /app/data/ml && chown -R app:app /app/data
USER app
CMD ["celery", "-A", "app.workers.tasks.celery_app", "worker", "--loglevel=info", "--concurrency=1", "--queues=ml"]
