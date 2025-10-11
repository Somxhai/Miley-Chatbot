use axum::{
    Json,
    http::StatusCode,
    response::{IntoResponse, Response},
};
use serde_json::json;
use thiserror::Error;

#[derive(Debug, Error)]
pub enum AppError {
    #[error("Delta lake error: {0}")]
    Deltalake(#[from] deltalake::errors::DeltaTableError),

    #[error("Datafusion error: {0}")]
    Datafusion(#[from] deltalake::datafusion::error::DataFusionError),

    #[error("ArrowError error: {0}")]
    ArrowError(#[from] deltalake::arrow::error::ArrowError),

    #[error("Internal server error")]
    Internal,
}

impl IntoResponse for AppError {
    fn into_response(self) -> Response {
        let (status, message) = match &self {
            AppError::Deltalake(_) => (StatusCode::INTERNAL_SERVER_ERROR, self.to_string()),
            AppError::Datafusion(_) => (StatusCode::INTERNAL_SERVER_ERROR, self.to_string()),
            AppError::ArrowError(_) => (StatusCode::INTERNAL_SERVER_ERROR, self.to_string()),
            AppError::Internal => (
                StatusCode::INTERNAL_SERVER_ERROR,
                "Something went wrong".into(),
            ),
        };

        let body = Json(json!({
            "error": message,
        }));

        (status, body).into_response()
    }
}
