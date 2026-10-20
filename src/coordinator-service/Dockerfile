# coordinator-service: public API + campaign workflow.
# Build from the repository root so the shared libraries (contracts, persistence) are included:
#   docker build -f src/coordinator-service/Dockerfile -t atlas-coordinator .
FROM python:3.12-slim-bookworm

ENV DEBIAN_FRONTEND=noninteractive \
    LANG=C.UTF-8 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/home/app/.venv

RUN set -ex; \
    pip install --no-cache-dir --upgrade pip uv && \
    useradd -ms /bin/bash app -d /home/app -u 1000 && \
    mkdir -p /app/src/coordinator-service /app/shared /atlas-uploads && \
    chown -R app:app /app /atlas-uploads

USER app
# Same relative layout as the repository: pyproject.toml points at ../../shared/{contracts,persistence}
WORKDIR /app/src/coordinator-service

COPY --chown=app:app shared/contracts /app/shared/contracts
COPY --chown=app:app shared/persistence /app/shared/persistence
COPY --chown=app:app src/coordinator-service/pyproject.toml src/coordinator-service/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY --chown=app:app src/coordinator-service/ ./
RUN uv sync --frozen --no-dev

EXPOSE 9000
ENTRYPOINT ["/bin/bash", "docker-entrypoint.sh"]
CMD ["serve"]
