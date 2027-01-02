# The scheduler with the local stages. Build from the repo root:
#   docker build -f vigilansee-core/Dockerfile .
# Builder and runtime must share the same Debian release (glibc compatibility)
FROM docker.io/library/rust:1.99.1-bookworm AS builder

# Retry crate downloads instead of failing on a transient network/DNS error
ENV CARGO_NET_RETRY=10

# demoparser's build script needs protoc
RUN apt-get update && apt-get install -y --no-install-recommends protobuf-compiler \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY . .

RUN cargo build --release --locked -p vigilansee-core

FROM docker.io/library/debian:bookworm-slim

WORKDIR /app

COPY --from=builder /app/target/release/vigilansee-core .
COPY vigilansee-core/reference/reference-v1.json ./reference-v1.json

CMD ["./vigilansee-core"]
