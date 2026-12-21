# Base pinned by digest (python:3.12-slim); bump tag and digest together.
FROM python:3.12-slim@sha256:d348349087e79cfc52b4a3eda389c62ff9cee8f71f01cafb9e0f4e3e7eb70c14

# Pull in the Debian security updates published since the pinned base image was cut
# (e.g. perl-base); the base digest alone lags behind the archive.
RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py .
COPY static/ static/

EXPOSE 8791
CMD ["python", "app.py"]
