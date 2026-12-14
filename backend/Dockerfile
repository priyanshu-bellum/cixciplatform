# syntax=docker/dockerfile:1
FROM python:3.12-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y \
    libpq-dev gcc \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies. Test tools only when INSTALL_DEV=true (local and dev images).
COPY requirements.txt requirements-dev.txt ./
ARG INSTALL_DEV=false
# The pip cache survives between builds, so a changed requirements file downloads only what is new.
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install -r $( [ "$INSTALL_DEV" = "true" ] && echo requirements-dev.txt || echo requirements.txt )

# Copy source
COPY . .

EXPOSE 8000
