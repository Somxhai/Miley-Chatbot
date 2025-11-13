use std::sync::Arc;

use crate::model::ProductCatalog;
use chrono::{NaiveDate, Utc};
use deltalake::arrow::{
    array::RecordBatch,
    datatypes::{DataType, Field, Schema},
};

pub fn build_arrow_from_products(
    schema: Arc<Schema>,
    products: &[ProductCatalog],
) -> Result<RecordBatch, deltalake::arrow::error::ArrowError> {
    use deltalake::arrow::array::{Date32Array, Float64Array, Int64Array, StringArray};

    let n = products.len();

    // Helper to convert Option<NaiveDate> to days since epoch
    let date_to_days = |date: Option<NaiveDate>| -> Option<i32> {
        date.map(|d| {
            let epoch = NaiveDate::from_ymd_opt(1970, 1, 1).unwrap();
            (d - epoch).num_days() as i32
        })
    };

    // Get current date for ingest_date
    let ingest_date = Utc::now().date_naive();
    let ingest_days = date_to_days(Some(ingest_date));

    // Convert ProductCatalog fields to Arrow arrays
    let product_id_array = StringArray::from(
        products
            .iter()
            .map(|p| Some(p.product_id.as_str()))
            .collect::<Vec<_>>(),
    );

    let product_name_array = StringArray::from(
        products
            .iter()
            .map(|p| Some(p.product_name.as_str()))
            .collect::<Vec<_>>(),
    );

    let catagory_array = StringArray::from(
        products
            .iter()
            .map(|p| p.catagory.as_deref())
            .collect::<Vec<_>>(),
    );

    let supplier_id_array = StringArray::from(
        products
            .iter()
            .map(|p| p.supplier_id.as_deref())
            .collect::<Vec<_>>(),
    );

    let supplier_name_array = StringArray::from(
        products
            .iter()
            .map(|p| p.supplier_name.as_deref())
            .collect::<Vec<_>>(),
    );

    let stock_quantity_array = Int64Array::from(
        products
            .iter()
            .map(|p| Some(p.stock_quantity))
            .collect::<Vec<_>>(),
    );

    let reorder_level_array = Int64Array::from(
        products
            .iter()
            .map(|p| Some(p.reorder_level))
            .collect::<Vec<_>>(),
    );

    let reorder_quantity_array = Int64Array::from(
        products
            .iter()
            .map(|p| Some(p.reorder_quantity))
            .collect::<Vec<_>>(),
    );

    let unit_price_array = Float64Array::from(
        products
            .iter()
            .map(|p| Some(p.unit_price))
            .collect::<Vec<_>>(),
    );

    let date_received_array = Date32Array::from(
        products
            .iter()
            .map(|p| date_to_days(p.date_received))
            .collect::<Vec<_>>(),
    );

    let last_order_date_array = Date32Array::from(
        products
            .iter()
            .map(|p| date_to_days(p.last_order_date))
            .collect::<Vec<_>>(),
    );

    let expiration_date_array = Date32Array::from(
        products
            .iter()
            .map(|p| date_to_days(p.expiration_date))
            .collect::<Vec<_>>(),
    );

    let warehouse_location_array = StringArray::from(
        products
            .iter()
            .map(|p| p.warehouse_location.as_deref())
            .collect::<Vec<_>>(),
    );

    let sales_volume_array = Int64Array::from(
        products
            .iter()
            .map(|p| Some(p.sales_volume))
            .collect::<Vec<_>>(),
    );

    let inventory_turnover_rate_array = Float64Array::from(
        products
            .iter()
            .map(|p| Some(p.inventory_turnover_rate))
            .collect::<Vec<_>>(),
    );

    let status_array = StringArray::from(
        products
            .iter()
            .map(|p| p.status.as_deref())
            .collect::<Vec<_>>(),
    );

    let description_array = StringArray::from(
        products
            .iter()
            .map(|p| p.description.as_deref())
            .collect::<Vec<_>>(),
    );

    let ingest_date_array = Date32Array::from(vec![ingest_days; n]);

    // Build RecordBatch
    let batch = RecordBatch::try_new(
        schema,
        vec![
            Arc::new(product_id_array),              // product_id
            Arc::new(product_name_array),            // product_name
            Arc::new(catagory_array),                // catagory
            Arc::new(supplier_id_array),             // supplier_id
            Arc::new(supplier_name_array),           // supplier_name
            Arc::new(stock_quantity_array),          // stock_quantity
            Arc::new(reorder_level_array),           // reorder_level
            Arc::new(reorder_quantity_array),        // reorder_quantity
            Arc::new(unit_price_array),              // unit_price
            Arc::new(date_received_array),           // date_received
            Arc::new(last_order_date_array),         // last_order_date
            Arc::new(expiration_date_array),         // expiration_date
            Arc::new(warehouse_location_array),      // warehouse_location
            Arc::new(sales_volume_array),            // sales_volume
            Arc::new(inventory_turnover_rate_array), // inventory_turnover_rate
            Arc::new(status_array),                  // status
            Arc::new(description_array),             // description
            Arc::new(ingest_date_array),             // ingest_date
        ],
    )?;

    Ok(batch)
}

pub fn build_schema() -> Arc<Schema> {
    Arc::new(Schema::new(vec![
        Field::new("product_id", DataType::Utf8, false),
        Field::new("product_name", DataType::Utf8, false),
        Field::new("category", DataType::Utf8, true),
        Field::new("supplier_id", DataType::Utf8, true),
        Field::new("supplier_name", DataType::Utf8, true),
        Field::new("stock_quantity", DataType::Int64, false),
        Field::new("reorder_level", DataType::Int64, false),
        Field::new("reorder_quantity", DataType::Int64, false),
        Field::new("unit_price", DataType::Float64, false),
        Field::new("date_received", DataType::Date32, true),
        Field::new("last_order_date", DataType::Date32, true),
        Field::new("expiration_date", DataType::Date32, true),
        Field::new("warehouse_location", DataType::Utf8, true),
        Field::new("sales_volume", DataType::Int64, false),
        Field::new("inventory_turnover_rate", DataType::Float64, false),
        Field::new("status", DataType::Utf8, true),
        Field::new("description", DataType::Utf8, true),
        Field::new("ingest_date", DataType::Date32, false),
    ]))
}
