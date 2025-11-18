use serde::{Deserialize, Deserializer};

pub fn de_float_or_string<'de, D>(deserializer: D) -> Result<String, D::Error>
where
    D: Deserializer<'de>,
{
    #[derive(Deserialize)]
    #[serde(untagged)]
    enum FloatOrString {
        F(f64),
        S(String),
    }

    match FloatOrString::deserialize(deserializer)? {
        FloatOrString::F(v) => Ok(v.to_string()),
        FloatOrString::S(s) => Ok(s),
    }
}

pub fn de_null_float_string_to_string<'de, D>(deserializer: D) -> Result<String, D::Error>
where
    D: Deserializer<'de>,
{
    #[derive(Deserialize)]
    #[serde(untagged)]
    enum Value {
        Null,
        F(f64),
        I(i64),
        S(String),
    }

    match Value::deserialize(deserializer)? {
        Value::Null => Ok("0".to_string()),
        Value::F(v) => Ok(v.to_string()),
        Value::I(v) => Ok(v.to_string()),
        Value::S(s) => {
            if s.trim().is_empty() {
                Ok("0".to_string())
            } else {
                Ok(s)
            }
        }
    }
}

pub fn de_any_to_string<'de, D>(deserializer: D) -> Result<String, D::Error>
where
    D: Deserializer<'de>,
{
    #[derive(Deserialize)]
    #[serde(untagged)]
    enum Value {
        Null,
        F(f64),
        I(i64),
        S(String),
    }

    match Value::deserialize(deserializer)? {
        Value::Null => Ok("null".to_string()),
        Value::F(v) => Ok(v.to_string()),
        Value::I(v) => Ok(v.to_string()),
        Value::S(s) => {
            if s.trim().is_empty() {
                Ok("null".to_string())
            } else {
                Ok(s)
            }
        }
    }
}
