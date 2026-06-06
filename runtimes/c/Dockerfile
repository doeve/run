FROM alpine:3.20
RUN apk add --no-cache gcc musl-dev
RUN mkdir -p /work && chown 65534 /work
WORKDIR /work
CMD ["sleep", "infinity"]
