# agents-service: reasoning agents (port 9100), read-only evidence access, no Docker/database writes.
# Build from the repository root so the shared contracts library is included:
#   docker build -f src/agents-service/Dockerfile -t atlas-agents .
FROM python:3.12-slim-bookworm

ENV DEBIAN_FRONTEND=noninteractive \
    LANG=C.UTF-8 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/home/app/.venv

RUN set -ex; \
    pip install --no-cache-dir --upgrade pip uv && \
    useradd -ms /bin/bash app -d /home/app -u 1000 && \
    mkdir -p /app/src/agents-service /app/shared && \
    chown -R app:app /app

USER app
WORKDIR /app/src/agents-service

COPY --chown=app:app shared/contracts /app/shared/contracts
COPY --chown=app:app shared/persistence /app/shared/persistence
COPY --chown=app:app src/agents-service/pyproject.toml src/agents-service/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY --chown=app:app src/agents-service/ ./
RUN uv sync --frozen --no-dev

EXPOSE 9100
ENTRYPOINT ["/bin/bash", "docker-entrypoint.sh"]
CMD ["serve"]
