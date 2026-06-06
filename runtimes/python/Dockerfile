FROM python:3.12-alpine
RUN adduser -D -u 65534 sandbox 2>/dev/null || true
RUN mkdir -p /work && chown 65534 /work
WORKDIR /work
CMD ["sleep", "infinity"]
