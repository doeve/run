FROM golang:1.22-alpine
RUN adduser -D -u 65534 sandbox 2>/dev/null || true

# Caches + temp on the (writable, exec-able) rootfs, owned by the sandbox user.
# /tmp is mounted noexec at run time, so go's build/exec must not land there.
ENV HOME=/home/sandbox \
    GOCACHE=/home/sandbox/.cache/go-build \
    GOPATH=/home/sandbox/go \
    GOTMPDIR=/home/sandbox/gotmp \
    GO111MODULE=off
RUN mkdir -p /home/sandbox/gotmp /work && chown -R 65534 /home/sandbox /work

# Pre-warm the build cache so the first `go run` in a fresh container is fast.
USER 65534
RUN printf 'package main\nimport "fmt"\nfunc main(){ fmt.Println("warmup") }\n' \
      > /home/sandbox/w.go \
    && go run /home/sandbox/w.go \
    && rm -f /home/sandbox/w.go
USER root

WORKDIR /work
CMD ["sleep", "infinity"]
