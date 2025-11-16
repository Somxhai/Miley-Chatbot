use std::env;

use sea_orm::{Database, DatabaseConnection};

use crate::error::AppError;

#[derive(Clone)]
pub struct AppState {
    pub db: DatabaseConnection,
}

pub async fn connect_to_db() -> Result<DatabaseConnection, AppError> {
    let db_url = env::var("DATABASE_URL").expect("DATABASE_URL is not set");
    let db: DatabaseConnection = Database::connect(db_url).await?;
    Ok(db)
}

pub async fn create_app_state() -> Result<AppState, AppError> {
    let db = connect_to_db().await?;

    Ok(AppState { db })
}
