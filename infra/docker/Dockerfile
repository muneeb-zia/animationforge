# Shared image for the API and the Celery worker.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

# TTS fallback for containers (no OS voice available): espeak-ng. FFmpeg ships via imageio-ffmpeg.
RUN apt-get update && apt-get install -y --no-install-recommends espeak-ng fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml ./
COPY apps ./apps
COPY core ./core
COPY forge_gateway ./forge_gateway
COPY services ./services
RUN pip install -e ".[full]"

ENV DATA_DIR=/data
VOLUME /data
EXPOSE 8000
CMD ["python", "-m", "apps.api.main"]
