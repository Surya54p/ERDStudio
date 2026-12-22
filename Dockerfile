FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    ERD_DATA_DIR=/data \
    ERD_HOST=0.0.0.0 \
    ERD_PORT=8081

RUN addgroup --system erd && adduser --system --ingroup erd erd && \
    mkdir -p /app/static /data && chown -R erd:erd /app /data

WORKDIR /app
COPY --chown=erd:erd server.py /app/server.py
COPY --chown=erd:erd static/index.html /app/static/index.html

VOLUME ["/data"]
USER erd
EXPOSE 8081

HEALTHCHECK --interval=15s --timeout=3s --start-period=5s --retries=3 \
  CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8081/api/health', timeout=2)" || exit 1

CMD ["python3", "/app/server.py"]
