FROM python:3.12-slim AS base

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY src/ src/

# non-root
RUN useradd -u 10001 -m appuser
USER 10001

EXPOSE 8000
ENV PYTHONPATH=/app/src
CMD ["uvicorn", "run_api.main:app", "--host", "0.0.0.0", "--port", "8000"]
