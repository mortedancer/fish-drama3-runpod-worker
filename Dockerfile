# syntax=docker/dockerfile:1
# RunPod Serverless worker: Fish Audio Drama 3 via the official fish-speech api_server.
#
# Base image pinned by digest (Docker Hub, read 27.11.2026):
#   fishaudio/fish-speech:server-cuda  pushed 2026-10-29T17:06:40Z, ~6.12 GB compressed
#   index digest  sha256:b5d72a2f39aa3e08c897140c5f381171d2aac57779cb3ef416a0324b445772a0
#   linux/amd64   sha256:0c2549a3f723c2b74315ea80e3ac66969f8043bde410210ac8b9cd2cf79b1eb1
# Release alternative: server-cuda-v3.0.0-beta @ sha256:b9940ac9a9272721e5f29f3903492f28a2fddc78ec8810e819e86f814159edf8
# To move to a newer base: docker buildx imagetools inspect fishaudio/fish-speech:server-cuda
#
# NO MODEL WEIGHTS ARE BAKED IN. They live on the RunPod network volume (/runpod-volume,
# see src/weights.py) or come from RunPod's cached-model feature.
#
# These Fish Audio Materials are licensed under the Fish Audio Community License, Version 1.0.
# Copyright © 39 AI, INC. All Rights Reserved.  Built with Fish Audio.
ARG FISH_BASE=fishaudio/fish-speech:server-cuda@sha256:b5d72a2f39aa3e08c897140c5f381171d2aac57779cb3ef416a0324b445772a0
FROM ${FISH_BASE}

# The base image runs as the non-root user "fish" (uid 1000). The worker runs as root:
# RunPod network volumes are root-owned and download_weights must write there.
# hadolint ignore=DL3002
USER 0:0

# Separate venv for the handler so runpod's dependencies (fastapi, aiohttp, ...) can never
# change fish-speech's pinned stack (pydantic==2.9.2, torch==2.8.0, transformers ...).
# uv is shipped in the base image (/bin/uv).
COPY requirements.txt /worker/requirements.txt
RUN uv venv /opt/worker-venv --python 3.12 \
    && uv pip install --python /opt/worker-venv/bin/python --no-cache -r /worker/requirements.txt

COPY handler.py /worker/handler.py
COPY src/ /worker/src/
COPY LICENSE-FISH-AUDIO NOTICE /worker/

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    FISH_SPEECH_DIR=/app \
    FISH_PYTHON=/app/.venv/bin/python \
    FISH_API_LISTEN=127.0.0.1:8080 \
    DEVICE=cuda:0 \
    MAX_TEXT_LENGTH=3000 \
    WEIGHTS_DIR=/runpod-volume/checkpoints/drama-3 \
    HF_MODEL_ID=fishaudio/drama-3 \
    HF_XET_CACHE=/tmp/hf-xet \
    SERVER_START_TIMEOUT=1200 \
    GENERATION_TIMEOUT=600 \
    WARMUP_ON_START=1

# The base image's HEALTHCHECK/ENTRYPOINT start the server on 0.0.0.0 with s2-pro defaults;
# here the handler owns the server process (localhost only).
HEALTHCHECK NONE
WORKDIR /worker
ENTRYPOINT []
CMD ["/opt/worker-venv/bin/python", "-u", "/worker/handler.py"]
