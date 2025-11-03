use std::sync::Arc;

use crate::model::Promotion;
use chrono::{NaiveDateTime, TimeZone};
use deltalake::arrow::{
    array::RecordBatch,
    datatypes::{DataType, Field, Schema, TimeUnit},
};

pub fn build_arrow_from_promos(
    schema: Arc<Schema>,
    promos: &[Promotion],
) -> Result<RecordBatch, deltalake::arrow::error::ArrowError> {
    use chrono::Utc;
    use deltalake::arrow::array::{
        BooleanArray, Float64Array, Int64Array, StringArray, TimestampMicrosecondArray,
    };

    let n = promos.len();

    // Helper to convert Option<NaiveDateTime> to microseconds UTC
    let dt_to_micros = |dt: Option<NaiveDateTime>| -> Option<i64> {
        dt.map(|d| Utc.from_utc_datetime(&d).timestamp_micros())
    };

    // Convert Promotion fields to Arrow arrays
    let promotion_id_array = StringArray::from(
        promos
            .iter()
            .map(|p| Some(p.promotion_id.as_str()))
            .collect::<Vec<_>>(),
    );
    let product_id_array = StringArray::from(
        promos
            .iter()
            .map(|p| Some(p.product_id.as_str()))
            .collect::<Vec<_>>(),
    );
    let name_array = StringArray::from(
        promos
            .iter()
            .map(|p| Some(p.name.as_str()))
            .collect::<Vec<_>>(),
    );
    let description_array = StringArray::from(
        promos
            .iter()
            .map(|p| p.description.as_deref())
            .collect::<Vec<_>>(),
    );
    let promo_type_array = StringArray::from(
        promos
            .iter()
            .map(|p| p.promo_type.as_deref())
            .collect::<Vec<_>>(),
    );
    let value_array = Float64Array::from(promos.iter().map(|p| Some(p.value)).collect::<Vec<_>>());
    let start_at_array =
        TimestampMicrosecondArray::from_iter(promos.iter().map(|p| dt_to_micros(p.start_at)))
            .with_timezone("UTC");

    let end_at_array =
        TimestampMicrosecondArray::from_iter(promos.iter().map(|p| dt_to_micros(p.end_at)))
            .with_timezone("UTC");
    let is_active_array = BooleanArray::from(
        promos
            .iter()
            .map(|p| p.is_active.unwrap_or(false))
            .collect::<Vec<_>>(),
    );

    // Fields not in Promotion → fill with Nulls or default
    let buy_qty_array = Int64Array::from(vec![None; n]);
    let get_qty_array = Int64Array::from(vec![None; n]);
    let landing_url_array = StringArray::from(vec![None::<&str>; n]);
    let created_at_array =
        TimestampMicrosecondArray::from_iter(promos.iter().map(|p| dt_to_micros(p.end_at)))
            .with_timezone("UTC");

    // Build RecordBatch
    let batch = RecordBatch::try_new(
        schema,
        vec![
            Arc::new(promotion_id_array), // promotion_id
            Arc::new(product_id_array),   // product_id
            Arc::new(name_array),         // name
            Arc::new(description_array),  // description
            Arc::new(promo_type_array),   // promo_type
            Arc::new(value_array),        // value
            Arc::new(buy_qty_array),      // buy_qty
            Arc::new(get_qty_array),      // get_qty
            Arc::new(start_at_array),     // start_at
            Arc::new(end_at_array),       // end_at
            Arc::new(landing_url_array),  // landing_url
            Arc::new(is_active_array),    // is_active
            Arc::new(created_at_array),   // created_at
        ],
    )?;

    Ok(batch)
}

pub fn build_schema() -> Arc<Schema> {
    Arc::new(Schema::new(vec![
        Field::new("promotion_id", DataType::Utf8, false),
        Field::new("product_id", DataType::Utf8, false),
        Field::new("name", DataType::Utf8, true),
        Field::new("description", DataType::Utf8, true),
        Field::new("promo_type", DataType::Utf8, false),
        // ตรงกับ Option<f64>
        Field::new("value", DataType::Float64, true),
        // ตรงกับ Option<i64>
        Field::new("buy_qty", DataType::Int64, true),
        Field::new("get_qty", DataType::Int64, true),
        // Timestamp(Microsecond, Some("UTC")) เป็นมาตรฐานที่ดีสำหรับ Delta Lake
        Field::new(
            "start_at",
            DataType::Timestamp(TimeUnit::Microsecond, Some("UTC".into())),
            true,
        ),
        Field::new(
            "end_at",
            DataType::Timestamp(TimeUnit::Microsecond, Some("UTC".into())),
            true,
        ),
        Field::new("landing_url", DataType::Utf8, true),
        Field::new("is_active", DataType::Boolean, false),
        Field::new(
            "created_at",
            DataType::Timestamp(TimeUnit::Microsecond, Some("UTC".into())),
            true,
        ),
    ]))
}
