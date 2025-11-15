use std::{
    env,
    fs::File,
    io::BufReader,
    path::{Path, PathBuf},
};

use serde::de::DeserializeOwned;
use tracing::info;

use crate::error::AppError;

/// Read CSV generically
pub fn read_csv<T, P>(path: P) -> Result<Vec<T>, AppError>
where
    T: DeserializeOwned,
    P: AsRef<Path>,
{
    let base_dir = match env::var("APP_ROOT") {
        Ok(val) => PathBuf::from(val),
        Err(_) => env::current_dir().map_err(AppError::IO)?,
    };

    let file_path = base_dir.join(path.as_ref());
    info!("Reading CSV from path: {}", file_path.to_string_lossy());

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

/// Read JSON generically
pub fn read_json<T, P>(path: P) -> Result<Vec<T>, AppError>
where
    T: DeserializeOwned,
    P: AsRef<Path>,
{
    let base_dir = match env::var("APP_ROOT") {
        Ok(val) => PathBuf::from(val),
        Err(_) => env::current_dir().map_err(AppError::IO)?,
    };

    let file_path = base_dir.join(path.as_ref());
    info!("Reading JSON from path: {}", file_path.to_string_lossy());

    let file = File::open(&file_path).map_err(AppError::IO)?;
    let reader = BufReader::new(file);

    let data: Vec<T> = serde_json::from_reader(reader).map_err(|e| AppError::JsonParse(e))?;

    Ok(data)
}

/// Read CSV + multiple JSON files and merge results
pub fn read_all_data<T>() -> Result<Vec<T>, AppError>
where
    T: DeserializeOwned,
{
    // Adjust file names based on your folder structure
    let csv_data: Vec<T> = read_csv("data/grocery_inventory.csv")?;
    let json1: Vec<T> = read_json("data/product_catalog.json")?;
    let json2: Vec<T> = read_json("data/product_promotion.json")?;

    // Merge them
    let mut all = Vec::new();
    all.extend(csv_data);
    all.extend(json1);
    all.extend(json2);

    Ok(all)
}
