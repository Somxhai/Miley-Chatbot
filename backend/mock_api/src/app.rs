use std::{env, sync::Arc};

use sea_orm::{Database, DatabaseConnection};

use crate::{
    data::{product_catalog::ProductCatalog, product_promotion::Promotion},
    error::AppError,
    util::file::read_csv,
};

#[derive(Clone)]
pub struct AppState {
    pub db: DatabaseConnection,
    pub data: Arc<AppData>,
}

pub struct AppData {
    pub promotions: Vec<Promotion>,
    pub product_catalogs: Vec<ProductCatalog>,
}

pub async fn connect_to_db() -> Result<DatabaseConnection, AppError> {
    let db_url = env::var("DATABASE_URL").expect("DATABASE_URL is not set");
    let db: DatabaseConnection = Database::connect(db_url).await?;
    Ok(db)
}

pub async fn create_app_state() -> Result<AppState, AppError> {
    let db = connect_to_db().await?;

    let promotions = read_csv::<Promotion, _>("data/promotion.csv")?;
    let product_catalogs = read_csv::<ProductCatalog, _>("data/grocery_inventory.csv")?;

    Ok(AppState {
        db,
        data: Arc::new(AppData {
            promotions,
            product_catalogs,
        }),
    })
}
