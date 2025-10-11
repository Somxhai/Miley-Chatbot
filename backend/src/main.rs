use std::net::SocketAddr;

use axum::Router;
use dotenv::dotenv;
use tracing::{error, info};

use crate::route::product::product_routes;

mod error;
mod route;

#[tokio::main]
async fn main() {
    deltalake::aws::register_handlers(None);
    tracing_subscriber::fmt::init();
    dotenv().ok();

    let app = Router::new().nest("/product", product_routes());

    let addr = SocketAddr::from(([127, 0, 0, 1], 3200));

    if let Err(e) = axum_server::bind(addr).serve(app.into_make_service()).await {
        error!("Failed to serve the app: {:?}", e);
    } else {
        info!("Successfully serve app!");
    }
}
