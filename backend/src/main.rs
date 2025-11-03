use std::net::SocketAddr;

use axum::Router;
use dotenv::dotenv;
use tracing::{error, info};

use crate::{
    app::create_app_state,
    route::{
        metrics::dashboard_routes, product::product_routes, product_promotion::promotion_routes,
    },
};

pub mod app;
pub mod error;
pub mod model;
mod route;

#[tokio::main]
async fn main() {
    deltalake::aws::register_handlers(None);
    tracing_subscriber::fmt::init();
    if std::env::var("APP_ENV").unwrap_or_default() == "local" {
        dotenv::dotenv().ok();
    }

    let app_state = create_app_state().await.expect("State can not be created");
    let app = Router::new()
        .nest("/product", product_routes())
        .nest("/promotion", promotion_routes())
        .nest("/metric", dashboard_routes())
        .with_state(app_state);

    let addr = SocketAddr::from(([127, 0, 0, 1], 3200));

    if let Err(e) = axum_server::bind(addr).serve(app.into_make_service()).await {
        error!("Failed to serve the app: {:?}", e);
    } else {
        info!("Successfully serve app!");
    }
}
