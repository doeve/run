FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY src/ src/

# The worker drives the host Docker daemon via the mounted socket (SPEC section 6),
# so it runs as root by design - this is the documented tradeoff.
ENV PYTHONPATH=/app/src
CMD ["python", "-m", "run_worker.main"]
