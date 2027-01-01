# The IVR lane: api_server_resilient.py on port 9090, running on the kernel
# pinned at vendor/sentinel_os. Build from the repo root with the submodule
# checked out (`git submodule update --init`); without it the first COPY fails.
# Python 3.12 is the version this repo's CI tests on.
FROM python:3.12-slim

WORKDIR /app

# git: requirements.txt installs CNS, DIT and Conservation_Kernel from GitHub.
# curl: the health check.
RUN apt-get update && apt-get install -y --no-install-recommends curl git \
    && rm -rf /var/lib/apt/lists/*

COPY vendor/sentinel_os/sentinel_os/requirements.txt vendor/sentinel_os/sentinel_os/requirements.txt
COPY requirements.txt requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY . /app

# The kernel comes after /app on the import path (Python puts the script's own
# folder first), so this repo's modules win, as conftest.py arranges for tests.
ENV PYTHONPATH=/app/vendor/sentinel_os/sentinel_os
ENV PYTHONUNBUFFERED=1
# The kernel's production switch. With it the ledger refuses to start without
# ICEBERG_LEDGER_ANCHOR_PATH, and refuses the developer-only overrides.
ENV FORTRESS_ENV=production

# The code stays owned by root, so the service cannot change it. It owns only
# the folder for the head anchor; a new named volume mounted there keeps that
# ownership.
RUN useradd --create-home --uid 1000 iceberg \
    && install -d -o iceberg -g iceberg -m 0700 /var/lib/iceberg/anchor
USER iceberg

EXPOSE 9090

# -k: the certificate is the operator's own and is checked by callers, not here.
HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
  CMD curl -fsk "https://localhost:${PORT:-9090}/health" || exit 1

CMD ["python3", "api_server_resilient.py"]
