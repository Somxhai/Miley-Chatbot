use std::{env, sync::Arc};

use sea_orm::{Database, DatabaseConnection};

use crate::{
    data::{product_catalog::ProductCatalog, product_promotion::Promotion},
    error::AppError,
    util::file::{read_csv, read_json},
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

    let mut promotions = Vec::new();
    promotions.extend(read_json::<Promotion, _>(
        "data/miley_product_promotion_mock_th_300.json",
    )?);

    println!("{}", promotions.len());

    // --- Product Catalogs ---
    let mut product_catalogs = Vec::new();
    product_catalogs.extend(read_json::<ProductCatalog, _>(
        "data/miley_product_catalog_mock_th_1000.json",
    )?);

    println!("{}", product_catalogs.len());
    Ok(AppState {
        db,
        data: Arc::new(AppData {
            promotions,
            product_catalogs,
        }),
    })
}
