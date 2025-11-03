FROM lukemathwalker/cargo-chef:latest-rust-1 AS chef
WORKDIR /app

FROM chef AS planner
COPY . .
RUN cargo chef prepare --recipe-path recipe.json

FROM chef AS builder 
COPY --from=planner /app/recipe.json recipe.json
# Build dependencies - this is the caching Docker layer!
RUN cargo chef cook --release --recipe-path recipe.json
# Build application
COPY . .
RUN cargo build --release --bin mock_api

# We do not need the Rust toolchain to run the binary!
FROM debian:bookworm-slim AS runtime

# Install runtime dependencies
RUN apt-get update && apt-get install -y \
	ca-certificates \
	libssl3 \
	&& rm -rf /var/lib/apt/lists/*

WORKDIR /app

# --- CHANGES FOR ENVIRONMENT AND DATA ---

# 1. Set the APP_ROOT environment variable.
# Your Rust code will now read this and use /app as the base path.
ENV APP_ROOT /app

# 2. Copy your local 'data' directory into the container.
# Because WORKDIR is /app, this copies 'data' to '/app/data'.
COPY data ./data

# --- END OF CHANGES ---

COPY --from=builder /app/target/release/mock_api /usr/local/bin/mock_api
ENTRYPOINT ["/usr/local/bin/mock_api"]
