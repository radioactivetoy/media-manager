FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    MM_SOURCE_DIRS=/media/incoming MM_MOVIES_DIR=/media/movies MM_TV_DIR=/media/tv MM_CONFIG_DIR=/config

WORKDIR /app
COPY pyproject.toml README.md ./
COPY mediamgr ./mediamgr
RUN pip install --no-cache-dir . \
 && mkdir -p /config /media/incoming /media/movies /media/tv \
 && chown 568:568 /config

# Runs as the TrueNAS "apps" user by default. Override with `user: "UID:GID"` in compose
# so sorted files are owned by whoever owns your media share.
USER 568:568
VOLUME ["/config"]
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz')"]
CMD ["mediamgr", "serve", "--host", "0.0.0.0", "--port", "8080"]
