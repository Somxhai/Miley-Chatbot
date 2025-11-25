use migration::{Migrator, MigratorTrait};

use axum::{Router, routing::get};
use tracing::info;

use crate::{
    app::create_app_state,
    route::{
        metrics::dashboard_routes, product::product_routes, product_promotion::promotion_routes,
    },
};

pub mod app;
pub mod error;
mod route;

#[tokio::main]
async fn main() -> eyre::Result<()> {
    deltalake::aws::register_handlers(None);
    tracing_subscriber::fmt::init();
    #[cfg(debug_assertions)]
    {
        match dotenv::dotenv() {
            Ok(path) => tracing::info!("Loaded .env from: {:?}", path),
            Err(_) => tracing::warn!(".env file not found, using system environment variables"),
        }
    }

    let app_state = create_app_state().await.expect("State can not be created");

    Migrator::up(&app_state.db, None).await?;

    let app = Router::new()
        .route("/", get(health))
        .nest("/product", product_routes())
        .nest("/promotion", promotion_routes())
        .nest("/metric", dashboard_routes())
        .with_state(app_state);

    // let addr = SocketAddr::from(([127, 0, 0, 1], 3200));
    let listener = tokio::net::TcpListener::bind("0.0.0.0:3000").await.unwrap();
    // if let Err(e) = axum_server::bind(addr).serve(app.into_make_service()).await {
    //     error!("Failed to serve the app: {:?}", e);
    // } else {
    //     info!("Successfully serve app!");
    // }
    axum::serve(listener, app).await.unwrap();
    info!("Server listening on http://0.0.0.0:3000");
    Ok(())
}

async fn health() -> String {
    "HEALTH OK".to_string()
}
