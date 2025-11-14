use std::net::SocketAddr;

use axum::{Router, http::StatusCode, routing::get};
use dotenv::dotenv;
use tracing::{error, info};

use crate::{
    app::create_app_state,
    route::{product_catalog::product_route, product_promotion::promotion_route},
};

pub mod app;
pub mod data;
pub mod error;
pub mod route;
pub mod util;

#[tokio::main]
async fn main() {
    tracing_subscriber::fmt::init();
    dotenv().ok();
    // #[cfg(debug_assertions)]
    // {
    //     match dotenv::dotenv() {
    //         Ok(path) => tracing::info!("Loaded .env from: {:?}", path),
    //         Err(_) => tracing::warn!(".env file not found, using system environment variables"),
    //     }
    // }

    let app_state = create_app_state().await.expect("State can not be created");

    let app = Router::new()
        .nest("/product", product_route())
        .nest("/promotion", promotion_route())
        .route("/health", get(health))
        .with_state(app_state);

    let port = std::env::var("PORT")
        .unwrap_or_else(|_| "3300".to_string())
        .parse::<u16>()
        .expect("PORT must be a valid number");

    let listener = tokio::net::TcpListener::bind(format!("0.0.0.0:{}", port))
        .await
        .unwrap();
    axum::serve(listener, app).await.unwrap();
    info!("Server listening on http://0.0.0.0:3000");
}

async fn health() -> String {
    "OK".to_string()
}
