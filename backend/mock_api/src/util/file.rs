use std::path::{Path, PathBuf};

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
    let root = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
    info!("Read CSV path: {}", root.join(&path).to_string_lossy());
    let mut reader = csv::ReaderBuilder::new()
        .flexible(true)
        .trim(csv::Trim::All)
        .from_path(root.join(path))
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
