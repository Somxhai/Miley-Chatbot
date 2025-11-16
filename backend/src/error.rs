use axum::{
    Json,
    http::StatusCode,
    response::{IntoResponse, Response},
};
use serde_json::json;
use thiserror::Error;
use tracing::error; // Recommended for logging

#[derive(Debug, Error)]
pub enum AppError {
    // --- 5xx Server Errors (Something is wrong with our server/code) ---
    #[error("Delta lake error: {0}")]
    Deltalake(#[from] deltalake::errors::DeltaTableError),

    #[error("Datafusion error: {0}")]
    Datafusion(#[from] deltalake::datafusion::error::DataFusionError),

    #[error("ArrowError error: {0}")]
    ArrowError(#[from] deltalake::arrow::error::ArrowError),

    #[error("Database error: {0}")]
    DbError(#[from] sea_orm::error::DbErr),

    // --- 4xx Client Errors (The client did something wrong) ---
    #[error("Resource not found")]
    NotFound, // For 404 Not Found

    #[error("Bad request: {0}")]
    BadRequest(String), // For 400 Bad Request with a specific message

    #[error("Unauthorized")]
    Unauthorized, // For 401 Unauthorized

    #[error("Internal error")]
    Internal,
}

impl IntoResponse for AppError {
    fn into_response(self) -> Response {
        let (status, message) = match self {
            // Client Errors (4xx)
            AppError::NotFound => (StatusCode::NOT_FOUND, self.to_string()),
            AppError::BadRequest(msg) => (StatusCode::BAD_REQUEST, msg),
            AppError::Unauthorized => (StatusCode::UNAUTHORIZED, self.to_string()),
            AppError::Internal => (StatusCode::INTERNAL_SERVER_ERROR, self.to_string()),

            // Server Errors (5xx)
            // For these, we log the detailed error and return a generic message.
            AppError::Deltalake(ref err) => {
                error!("Deltalake Error: {}", err);
                (
                    StatusCode::INTERNAL_SERVER_ERROR,
                    "An internal error occurred".to_string(),
                )
            }
            AppError::Datafusion(ref err) => {
                error!("Datafusion Error: {}", err);
                (
                    StatusCode::INTERNAL_SERVER_ERROR,
                    "An internal error occurred".to_string(),
                )
            }
            AppError::ArrowError(ref err) => {
                error!("Arrow Error: {}", err);
                (
                    StatusCode::INTERNAL_SERVER_ERROR,
                    "An internal error occurred".to_string(),
                )
            }
            AppError::DbError(ref err) => {
                error!("Database Error: {}", err);
                (
                    StatusCode::INTERNAL_SERVER_ERROR,
                    "An internal error occurred".to_string(),
                )
            }
        };

        let body = Json(json!({ "error": message }));
        (status, body).into_response()
    }
}
