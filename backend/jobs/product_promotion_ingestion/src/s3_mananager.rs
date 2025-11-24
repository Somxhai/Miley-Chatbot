use std::sync::Arc;

use crate::model::Promotion;
use chrono::{NaiveDate, NaiveDateTime, TimeZone, Utc};
use deltalake::arrow::{
    array::{Date32Array, RecordBatch},
    datatypes::{DataType, Field, Schema, TimeUnit},
};

pub fn build_arrow_from_promos(
    schema: Arc<Schema>,
    promos: &[Promotion],
) -> Result<RecordBatch, deltalake::arrow::error::ArrowError> {
    use deltalake::arrow::array::{
        BooleanArray, Float64Array, Int32Array, StringArray, TimestampMicrosecondArray,
    };

    // Helper to convert NaiveDateTime to microseconds UTC
    let dt_to_micros = |dt: &NaiveDateTime| -> i64 { Utc.from_utc_datetime(dt).timestamp_micros() };

    // Helper to convert Option<Decimal> to Option<f64>
    let decimal_to_f64 = |dec: &Option<rust_decimal::Decimal>| -> Option<f64> {
        dec.and_then(|d| d.to_string().parse::<f64>().ok())
    };

    // Convert Promotion fields to Arrow arrays
    let promotion_id_array = StringArray::from(
        promos
            .iter()
            .map(|p| Some(p.promotion_id.to_string()))
            .collect::<Vec<_>>(),
    );

    let product_id_array = StringArray::from(
        promos
            .iter()
            .map(|p| Some(p.product_id.to_string()))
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
            .map(|p| Some(p.description.as_str()))
            .collect::<Vec<_>>(),
    );

    let promo_type_array = StringArray::from(
        promos
            .iter()
            .map(|p| Some(p.promo_type.as_str()))
            .collect::<Vec<_>>(),
    );

    let value_array = Float64Array::from(
        promos
            .iter()
            .map(|p| decimal_to_f64(&p.value))
            .collect::<Vec<_>>(),
    );

    let buy_qty_array = Int32Array::from(promos.iter().map(|p| p.buy_qty).collect::<Vec<_>>());

    let get_qty_array = Int32Array::from(promos.iter().map(|p| p.get_qty).collect::<Vec<_>>());

    let start_at_array = TimestampMicrosecondArray::from(
        promos
            .iter()
            .map(|p| dt_to_micros(&p.start_at))
            .collect::<Vec<_>>(),
    )
    .with_timezone("UTC");

    let end_at_array = TimestampMicrosecondArray::from(
        promos
            .iter()
            .map(|p| dt_to_micros(&p.end_at))
            .collect::<Vec<_>>(),
    )
    .with_timezone("UTC");

    let landing_url_array = StringArray::from(
        promos
            .iter()
            .map(|p| p.landing_url.as_deref())
            .collect::<Vec<_>>(),
    );

    let is_active_array =
        BooleanArray::from(promos.iter().map(|p| p.is_active).collect::<Vec<_>>());

    let created_at_array = TimestampMicrosecondArray::from(
        promos
            .iter()
            .map(|p| dt_to_micros(&p.created_at))
            .collect::<Vec<_>>(),
    )
    .with_timezone("UTC");
    let epoch = NaiveDate::from_ymd_opt(1970, 1, 1).unwrap();
    let today = Utc::now().date_naive();
    let days_since_epoch = (today - epoch).num_days() as i32;
    let ingest_date_array = Date32Array::from(vec![days_since_epoch; promos.len()]);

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
            Arc::new(ingest_date_array),
        ],
    )?;

    Ok(batch)
}

pub fn build_schema() -> Arc<Schema> {
    Arc::new(Schema::new(vec![
        Field::new("promotion_id", DataType::Utf8, false),
        Field::new("product_id", DataType::Utf8, false),
        Field::new("name", DataType::Utf8, false),
        Field::new("description", DataType::Utf8, false),
        Field::new("promo_type", DataType::Utf8, false),
        Field::new("value", DataType::Float64, true),
        Field::new("buy_qty", DataType::Int32, true),
        Field::new("get_qty", DataType::Int32, true),
        Field::new(
            "start_at",
            DataType::Timestamp(TimeUnit::Microsecond, Some("UTC".into())),
            false,
        ),
        Field::new(
            "end_at",
            DataType::Timestamp(TimeUnit::Microsecond, Some("UTC".into())),
            false,
        ),
        Field::new("landing_url", DataType::Utf8, true),
        Field::new("is_active", DataType::Boolean, false),
        Field::new(
            "created_at",
            DataType::Timestamp(TimeUnit::Microsecond, Some("UTC".into())),
            false,
        ),
        Field::new("ingest_date", DataType::Date32, false),
    ]))
}
