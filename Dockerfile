FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 \
    PORT=8080 \
    DATA_DIR=/data

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
 && useradd --system --uid 1000 --home /app kronsynq \
 && mkdir -p /data && chown kronsynq /data

COPY app/*.py ./app/
COPY static/*.js static/*.css static/*.html static/*.svg static/kronsynq.png ./static/
RUN chmod -R a+rX app static requirements.txt

USER kronsynq
VOLUME ["/data"]
EXPOSE 8080
HEALTHCHECK --start-period=5s --interval=15s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8080/api/health', timeout=4).status == 200 else 1)"
CMD ["python", "-m", "app.server"]
LABEL org.opencontainers.image.source="https://github.com/Jfb3rg/KronSynq" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.version="0.4.2-dev"
