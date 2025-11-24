# Stage 1: chef
FROM lukemathwalker/cargo-chef:latest-rust-1-bookworm AS chef
WORKDIR /app

# Stage 2: planner
FROM chef AS planner
COPY ./shared ./shared
COPY ./jobs/product_promotion_transformer ./jobs/product_promotion_transformer
WORKDIR /app/jobs/product_promotion_transformer
RUN cargo chef prepare --recipe-path recipe.json

# Stage 3: builder
FROM chef AS builder
WORKDIR /app

# Copy shared dependency
COPY ./shared ./shared

# Copy recipe and cook dependencies
COPY --from=planner /app/jobs/product_promotion_transformer/recipe.json ./jobs/product_promotion_transformer/
WORKDIR /app/jobs/product_promotion_transformer
RUN cargo chef cook --release --recipe-path recipe.json

# Copy all source code (important!)
WORKDIR /app
COPY ./shared ./shared
COPY ./jobs/product_promotion_transformer ./jobs/product_promotion_transformer

# Build the binary
WORKDIR /app/jobs/product_promotion_transformer
RUN cargo build --release --bin product_promotion_transformer

# Stage 4: runtime
FROM debian:bookworm-slim AS runtime
WORKDIR /app

RUN apt-get update \
	&& apt-get install -y libssl3 ca-certificates --no-install-recommends \
	&& rm -rf /var/lib/apt/lists/*

COPY --from=builder /app/jobs/product_promotion_transformer/target/release/product_promotion_transformer /usr/local/bin/

ENTRYPOINT ["/usr/local/bin/product_promotion_transformer"]
