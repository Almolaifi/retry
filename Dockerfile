# Cluster Board, version 1.0
FROM python:3.15-alpine

LABEL org.opencontainers.image.title="cluster-board"
LABEL org.opencontainers.image.description="Shows what runs in the cluster"
LABEL org.opencontainers.image.version="1.0"

# General variables
ENV APP_NAME=cluster-board
ENV APP_VERSION=1.0
ENV APP_LANGUAGE=en
ENV APP_OWNER=platform-team
ENV LOG_LEVEL=info
ENV TZ=Asia/Riyadh
ENV LANG=C.UTF-8
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

# Updates and tools
RUN apk update
RUN apk add --no-cache bash curl tzdata ca-certificates

# Folders and build information
RUN mkdir -p /app/logs /app/tmp
RUN python3 --version > /app/build-info.txt
RUN date >> /app/build-info.txt

WORKDIR /app
COPY ap.py .

EXPOSE 8080
CMD ["python3", "app.py"]
