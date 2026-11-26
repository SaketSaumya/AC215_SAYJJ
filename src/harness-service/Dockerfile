# harness-service: validators, provisioning worker, k6 executor and result processor (port 9200).
# It drives the host's Docker Engine through the mounted socket: the Docker CLI, Buildx and Compose plugins are copied in.
# Build from the repository root so the shared contracts library is included:
#   docker build -f src/harness-service/Dockerfile -t atlas-harness .
FROM docker:28.3.3-cli AS docker-cli
FROM docker/compose-bin:v2.39.2 AS compose-bin

FROM python:3.12-slim-bookworm

ENV DEBIAN_FRONTEND=noninteractive \
    LANG=C.UTF-8 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv

COPY --from=docker-cli /usr/local/bin/docker /usr/local/bin/docker
COPY --from=docker-cli /usr/local/libexec/docker/cli-plugins/docker-buildx /usr/local/lib/docker/cli-plugins/docker-buildx
COPY --from=compose-bin /docker-compose /usr/local/lib/docker/cli-plugins/docker-compose

# git: Git repository targets are cloned here and built with `docker build` (buildx) on the host's Docker Engine.
RUN set -ex; apt-get update && apt-get install -y --no-install-recommends git ca-certificates && rm -rf /var/lib/apt/lists/*; \
    pip install --no-cache-dir --upgrade pip uv && mkdir -p /app/src/harness-service /app/shared /atlas-uploads && chown 1000:1000 /atlas-uploads

# Runs as root: access to /var/run/docker.sock is the point of this container (it is the only one with it).
WORKDIR /app/src/harness-service

COPY shared/contracts /app/shared/contracts
COPY src/harness-service/pyproject.toml src/harness-service/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY src/harness-service/ ./
RUN uv sync --frozen --no-dev

EXPOSE 9200
ENTRYPOINT ["/bin/bash", "docker-entrypoint.sh"]
CMD ["serve"]
