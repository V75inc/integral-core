# Multi-stage production image.
#
# Stage 1 (builder): install dependencies into a virtualenv so the final
# layer can copy a clean tree without compilers, headers, or pip caches.
# Stage 2 (runtime): minimal slim image, non-root user, healthcheck wired
# to the /health endpoint that jvspatial's Server exposes by default.
#
# The image runs uvicorn directly. Workers default to 1 because Fly.io
# typically scales horizontally via VMs rather than vertically inside the
# image; override with `WEB_CONCURRENCY` if needed.

FROM python:3.11-slim AS builder

WORKDIR /build
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    FASTEMBED_CACHE_PATH=/opt/fastembed_cache

# Build deps for wheels we may compile on slim (bcrypt, cryptography).
RUN apt-get update \
 && apt-get install -y --no-install-recommends build-essential \
 && rm -rf /var/lib/apt/lists/*

# Build context is the repo root (see deploy.yml / docker-compose.local.yml).
COPY backend/pyproject.toml backend/uv.lock backend/README.md ./
COPY backend/app ./app
# Build the wheel's resident assets from the canonical sources, never a stale
# locally generated app/resident_harness tree. The runtime also uses this copy.
COPY agent/skills ./app/resident_harness/skills
# Trusted external App handlers import the public SDK at runtime. Install
# its independent package alongside Core so no host PYTHONPATH mount is needed.
COPY sdk/python ./sdk

# Sync the audited production graph into an empty runtime environment.
RUN python -m pip install --no-cache-dir uv==0.13.4 \
 && python -m venv --without-pip /opt/venv \
 && uv export --locked --no-emit-project --no-dev -o /tmp/runtime-requirements.txt \
 && uv pip sync --require-hashes --python /opt/venv/bin/python /tmp/runtime-requirements.txt \
 && uv pip install --no-deps --python /opt/venv/bin/python ./sdk . \
 && uv pip check --python /opt/venv/bin/python

# Check the local packages and critical framework pins before packaging.
RUN /opt/venv/bin/python -c 'import importlib.metadata as m, re, tomllib; \
project = tomllib.load(open("pyproject.toml", "rb"))["project"]; \
assert m.version("integral-core") == project["version"]; \
assert m.version("integral-sdk") == "0.2.0"; \
from integral_sdk import OperationContext; \
pin, = [requirement for requirement in project["dependencies"] if re.match(r"(?i)^jvspatial\b", requirement)]; \
expected = re.fullmatch(r"jvspatial==([0-9]+\.[0-9]+\.[0-9]+)", pin); \
assert expected, f"Expected an exact PyPI release pin, found {pin}"; \
installed = m.version("jvspatial"); \
assert installed == expected[1], f"Expected {pin}, installed jvspatial=={installed}"; \
assert m.version("pydantic-ai-harness") == "0.59.0"; \
assert m.distribution("jvspatial").read_text("direct_url.json") is None'

# Pre-bake the ONNX weights for sentence-transformers/all-MiniLM-L6-v2 so
# the runtime image never fetches from Hugging Face on cold start. The
# production loader pins and pulls model + tokenizer artifacts into
# FASTEMBED_CACHE_PATH; the runtime stage copies that directory into the
# same path under the same env var.
RUN mkdir -p /opt/fastembed_cache \
 && /opt/venv/bin/python -c "from app.services.retrieval.embedding_model import load_model; load_model()"

# ---- runtime ---------------------------------------------------------------
FROM python:3.11-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    HOST=0.0.0.0 \
    PORT=4000 \
    WEB_CONCURRENCY=1 \
    FASTEMBED_CACHE_PATH=/opt/fastembed_cache \
    JVSPATIAL_FILES_ROOT_PATH=/data/files

# Non-root runtime user.
RUN useradd --create-home --uid 10001 --shell /bin/false integral

# Runtime system dependencies:
#   curl         — HEALTHCHECK probe (~1 MB).
#   libmagic1    — MIME sniffing via python-magic (services/attachment_content_sniffer.py).
#   ffmpeg       — provides ffprobe for audio/video metadata (services/attachment_metadata/extractors.py).
#   espeak-ng    — offline exact voice-review playback when the browser has no local voice.
#   libreoffice-core, libreoffice-writer, libreoffice-calc, libreoffice-impress
#                — headless office-format preview (services/attachment_preview.py).
# LibreOffice is the largest cost (~350 MB). If image size becomes a problem,
# split office preview into a separate worker image and call it via queue.
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      curl \
      libmagic1 \
      ffmpeg \
      espeak-ng \
      libreoffice-core \
      libreoffice-writer \
      libreoffice-calc \
      libreoffice-impress \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
COPY --from=builder /opt/fastembed_cache /opt/fastembed_cache
COPY --from=builder /build/app /app/app
COPY --from=builder /build/pyproject.toml /app/pyproject.toml

# Writable runtime dirs for the non-root user. Named volumes first mounted at
# /data inherit this directory's ownership, so attachment bytes survive an
# API container replacement alongside their Postgres metadata. Existing
# root-owned volumes need a one-time ownership repair before this image can
# write to them.
RUN mkdir -p /data/files /tmp/integral_files \
 && chown -R integral:integral /opt/fastembed_cache /data /tmp/integral_files

USER integral

EXPOSE 4000

# Liveness, deliberately — NOT /api/health/ready.
#
# A Docker/Swarm HEALTHCHECK conflates liveness and readiness: an unhealthy
# task gets restarted or replaced. /api/health/ready pings the database and
# returns 503 when it is unreachable, so wiring it here would turn a database
# outage into an API restart loop — restarting the API cannot fix the database,
# and the churn removes capacity that would otherwise recover on its own.
#
# /api/health/ready is the right probe for the LOAD BALANCER, which should
# route away from an instance that cannot serve without killing it. To wire
# that up in Swarm, add to the api service's Traefik labels:
#
#   traefik.http.services.<name>.loadbalancer.healthcheck.path=/api/health/ready
#   traefik.http.services.<name>.loadbalancer.healthcheck.interval=10s
#
# Left unset here because it changes production routing and could not be
# verified from a dev machine; apply and confirm against a live stack.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD curl -fsS "http://localhost:${PORT}/health" >/dev/null || exit 1

# --forwarded-allow-ips: which immediate peers may rewrite scope["client"] /
# scope["scheme"] from X-Forwarded-For / X-Forwarded-Proto. It used to be '*',
# which made uvicorn trust the header from EVERY peer and set request.client
# to the LEFTMOST (caller-typed) X-Forwarded-For entry — so the login / OTP
# rate limiter (app/middleware/rate_limit.py) bucketed on an attacker-chosen
# IP. The default below is the loopback + RFC1918 / ULA ranges the reverse
# proxy (Traefik on the Swarm overlay, or the nginx `web` container) actually
# connects from; for a trusted peer uvicorn walks X-Forwarded-For right-to-
# left past trusted hops, so request.client becomes the real client, and an
# untrusted peer keeps its socket address. --proxy-headers stays on so
# X-Forwarded-Proto still yields https for absolute URLs (OAuth consent).
# Override with FORWARDED_ALLOW_IPS (CSV of IPs / CIDRs) when the proxy sits
# on a public address. Keep RATE_LIMIT_TRUSTED_PROXIES in agreement.
ENV FORWARDED_ALLOW_IPS="127.0.0.1,::1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,fc00::/7"

CMD ["sh", "-c", "uvicorn app.main:app --host ${HOST} --port ${PORT} --workers ${WEB_CONCURRENCY} --proxy-headers --forwarded-allow-ips \"${FORWARDED_ALLOW_IPS}\""]

# ---- core (F0 closeout) ----------------------------------------------------
# Slim Core release artifact: only core_package seeds on disk, domain Apps
# excluded. Build with: docker build --target core -f backend/Dockerfile .
FROM runtime AS core

USER root
# Keep agent-scratch; drop every other package directory.
RUN if [ -d /app/app/packages ]; then \
      find /app/app/packages -mindepth 1 -maxdepth 1 -type d \
        ! -name 'agent-scratch' \
        ! -name '__pycache__' \
        -exec rm -rf {} + ; \
    fi
ENV INTEGRAL_CORE_ONLY=1
USER integral

# Default target for bare `docker build` / compose (product image with Apps).
# Core release artifact: `docker build --target core -f backend/Dockerfile .`
FROM runtime
# Default OSS image: docker build --target core -f backend/Dockerfile .
