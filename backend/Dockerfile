# StockLink backend (Django + gunicorn). Same image for the API and the scheduler.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN apt-get update \
 && apt-get install -y --no-install-recommends fonts-dejavu-core postgresql-client \
 && apt-get clean
WORKDIR /app
COPY requirements.txt requirements-dev.txt ./
ARG INSTALL_DEV=0
RUN pip install -r requirements.txt && if [ "$INSTALL_DEV" = "1" ]; then pip install -r requirements-dev.txt; fi
COPY . .
RUN useradd --create-home --uid 10001 stocklink \
 && mkdir -p /data/media /data/private_media /app/staticfiles \
 && chown -R stocklink /data /app/staticfiles \
 && sed -i 's/\r$//' /app/docker-entrypoint.sh \
 && chmod +x /app/docker-entrypoint.sh
USER stocklink
ENV RUFF_CACHE_DIR=/tmp/.ruff_cache STOCKLINK_MEDIA_ROOT=/data/media STOCKLINK_PRIVATE_MEDIA_ROOT=/data/private_media \
    STOCKLINK_PDF_FONT=/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf POSTGRES_PORT=5432
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=10 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health/live', timeout=2).status==200 else 1)"
ENTRYPOINT ["/app/docker-entrypoint.sh"]
CMD ["web"]
