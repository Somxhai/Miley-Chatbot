use std::{
    env,
    path::{Path, PathBuf},
};

use serde::de::DeserializeOwned;
use tracing::info;

use crate::{data::product_catalog::ProductCatalog, error::AppError};

pub fn read_product_catalog() -> Result<Vec<ProductCatalog>, AppError> {
    let path = "data/grocery_inventory.csv";
    let mut reader = csv::Reader::from_path(path).map_err(AppError::CSVParse)?;

    let mut product_catalogs = Vec::new();
    for result in reader.deserialize() {
        match result {
            Ok(record) => product_catalogs.push(record),
            Err(e) => eprintln!("Failed to parse CSV row: {:?}", e),
        }
    }

    Ok(product_catalogs)
}

pub fn read_csv<T, P>(path: P) -> Result<Vec<T>, AppError>
where
    T: DeserializeOwned,
    P: AsRef<Path>,
{
    // 1. Get base path: Use APP_ROOT env var, or fall back to current working dir.
    let base_dir = match env::var("APP_ROOT") {
        Ok(val) => PathBuf::from(val),
        Err(_) => env::current_dir().map_err(AppError::IO)?, // Assuming AppError has an From<std::io::Error>
    };

    // 2. Construct full path relative to the base directory
    let file_path = base_dir.join(path.as_ref());
    info!("Reading CSV from path: {}", file_path.to_string_lossy());

    // --- The rest of your function is perfect ---

    let mut reader = csv::ReaderBuilder::new()
        .flexible(true)
        .trim(csv::Trim::All)
        .from_path(&file_path)
        .map_err(AppError::CSVParse)?;

    let mut records = Vec::new();
    for result in reader.deserialize() {
        match result {
            Ok(record) => records.push(record),
            Err(e) => eprintln!("Failed to parse CSV row: {:?}", e),
        }
    }

    Ok(records)
}
