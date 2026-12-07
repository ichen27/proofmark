# Proofmark's classifier as a scoring server (python -m detecteval.hosted).
# Build from deploy/cloudflare after running ./build-context.sh, which fills context/ with the code,
# the reference scores and the trained weights. The weights are not in Git.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1 \
    RAW_DATA_DIR=/data \
    PYTHONPATH=/app/src \
    PORT=8080

# The versions in uv.lock. PyTorch comes from its CPU-only index: the default Linux build carries
# gigabytes of GPU libraries this server never uses.
RUN pip install --index-url https://download.pytorch.org/whl/cpu torch==2.15.0 \
 && pip install transformers==5.23.0 starlette==1.10.0 uvicorn==0.54.0 numpy==2.5.4 duckdb==2.0.0

COPY context/src /app/src
COPY context/results /app/results
COPY context/data /data

RUN useradd --create-home --uid 10001 app
USER app
WORKDIR /app
EXPOSE 8080
CMD ["python", "-m", "detecteval.hosted"]
