FROM golang:1.26-trixie AS go

FROM rust:1.100-slim-trixie
ARG RUST_MUSL=aarch64-unknown-linux-musl
RUN rustup target add $RUST_MUSL \
 && apt-get update \
 && apt-get install -y --no-install-recommends python3 wrk time binutils clang libstdc++-14-dev \
 && rm -rf /var/lib/apt/lists/*
COPY --from=go /usr/local/go /usr/local/go
ENV PATH=/usr/local/go/bin:$PATH GOFLAGS=-trimpath CGO_ENABLED=0 GOCACHE=/tmp/gocache
