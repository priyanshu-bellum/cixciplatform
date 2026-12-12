# syntax=docker/dockerfile:1
FROM python:3.12-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y \
    libpq-dev gcc \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies
COPY requirements.txt .
# The pip cache survives between builds, so a changed requirements.txt downloads only what is new.
RUN --mount=type=cache,target=/root/.cache/pip pip install -r requirements.txt

# Copy source
COPY . .

EXPOSE 8000
