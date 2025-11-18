# Dockerfile.product_catalog_transformer_job
FROM lukemathwalker/cargo-chef:latest-rust-1-bookworm AS chef
WORKDIR /app

FROM chef AS planner
COPY ./shared ./shared
COPY ./jobs/product_catalog_transformer ./jobs/product_catalog_transformer
WORKDIR /app/jobs/product_catalog_transformer
RUN cargo chef prepare --recipe-path recipe.json

FROM chef AS builder
WORKDIR /app
COPY ./shared ./shared
COPY --from=planner /app/jobs/product_catalog_transformer/recipe.json ./jobs/product_catalog_transformer/
WORKDIR /app/jobs/product_catalog_transformer
RUN cargo chef cook --release --recipe-path recipe.json
COPY ./jobs/product_catalog_transformer ./jobs/product_catalog_transformer
RUN cargo build --release --bin product_catalog_transformer

FROM debian:bookworm-slim AS runtime
WORKDIR /app
RUN apt-get update \
	&& apt-get install -y libssl3 ca-certificates --no-install-recommends \
	&& rm -rf /var/lib/apt/lists/*
COPY --from=builder /app/jobs/product_catalog_transformer/target/release/product_catalog_transformer /usr/local/bin/
ENTRYPOINT ["/usr/local/bin/product_catalog_transformer"]

