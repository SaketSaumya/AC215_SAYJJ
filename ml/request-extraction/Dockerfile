# Training image for Vertex AI (Agent Platform) custom jobs. Built by `python -m extraction.submit build`,
# which stages this folder plus the production extract.md prompt as the build context.
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HUB_DISABLE_TELEMETRY=1

# Vertex AI mounts the host's NVIDIA driver at /usr/local/nvidia; CUDA base images point here, slim
# Python images do not, and without it torch finds no driver.
ENV PATH=/usr/local/nvidia/bin:${PATH} \
    LD_LIBRARY_PATH=/usr/local/nvidia/lib64:/usr/local/nvidia/lib \
    NVIDIA_VISIBLE_DEVICES=all \
    NVIDIA_DRIVER_CAPABILITIES=compute,utility

# Triton (TRL's fused loss kernel) compiles a small C launcher on first use, so the image needs gcc.
RUN apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements-train.txt requirements-serve.txt ./
# The CUDA 12.6 build of torch runs on any driver from 525 up; PyPI's default build needs CUDA 13.
RUN pip install --index-url https://download.pytorch.org/whl/cu126 torch==2.14.1 \
 && pip install -r requirements-train.txt -r requirements-serve.txt

COPY extraction ./extraction
COPY configs ./configs

ARG GIT_COMMIT=unknown
ENV GIT_COMMIT=${GIT_COMMIT}

# Training by default; the registered model overrides the command with `python -m extraction.serve`.
ENTRYPOINT ["python", "-m", "extraction.train"]
