
# Stage 1: chef (build tool)
FROM lukemathwalker/cargo-chef:latest-rust-1-bookworm AS chef
WORKDIR /app

# Stage 2: planner (prepare recipe for caching)
FROM chef AS planner
# Copy shared first (for path dependency)
COPY ./shared ./shared
COPY ./jobs/product_catalog_ingestion ./jobs/product_catalog_ingestion
WORKDIR /app/jobs/product_catalog_ingestion
RUN cargo chef prepare --recipe-path recipe.json

# Stage 3: builder (cache dependencies and build)
FROM chef AS builder
WORKDIR /app
COPY ./shared ./shared
COPY --from=planner /app/jobs/product_catalog_ingestion/recipe.json ./jobs/product_catalog_ingestion/
WORKDIR /app/jobs/product_catalog_ingestion
RUN cargo chef cook --release --recipe-path recipe.json

# Copy source code and build binary
COPY ./jobs/product_catalog_ingestion ./jobs/product_catalog_ingestion
WORKDIR /app/jobs/product_catalog_ingestion
RUN cargo build --release --bin product_catalog_ingestion

# Stage 4: runtime
FROM debian:bookworm-slim AS runtime
WORKDIR /app
RUN apt-get update \
	&& apt-get install -y libssl3 ca-certificates --no-install-recommends \
	&& rm -rf /var/lib/apt/lists/*
COPY --from=builder /app/jobs/product_catalog_ingestion/target/release/product_catalog_ingestion /usr/local/bin/
ENTRYPOINT ["/usr/local/bin/product_catalog_ingestion"]
