FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PROMETHEUS_MULTIPROC_DIR=/tmp/prometheus_multiproc

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Run as a non-root user; it owns the Prometheus multiprocess directory.
RUN useradd --create-home appuser \
    && mkdir -p "$PROMETHEUS_MULTIPROC_DIR" \
    && chown appuser "$PROMETHEUS_MULTIPROC_DIR"
USER appuser

EXPOSE 5000

CMD ["gunicorn", "-c", "gunicorn.conf.py", "wsgi:app"]
