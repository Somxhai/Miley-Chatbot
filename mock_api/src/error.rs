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
    #[error("Io error: {0}")]
    IO(#[from] std::io::Error),

    #[error("CSV error: {0}")]
    CSVParse(#[from] csv::Error),

    #[error("Database error: {0}")]
    DbError(#[from] sea_orm::error::DbErr),

    // --- 4xx Client Errors (The client did something wrong) ---
    #[error("Resource not found")]
    NotFound, // For 404 Not Found

    #[error("Failed to parse JSON: {0}")]
    JsonParse(#[from] serde_json::Error),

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
            AppError::NotFound => (StatusCode::NOT_FOUND, self.to_string()),
            AppError::BadRequest(msg) => (StatusCode::BAD_REQUEST, msg),
            AppError::IO(msg) => (StatusCode::INTERNAL_SERVER_ERROR, msg.to_string()),
            AppError::CSVParse(msg) => (StatusCode::INTERNAL_SERVER_ERROR, msg.to_string()),
            AppError::Unauthorized => (StatusCode::UNAUTHORIZED, self.to_string()),
            AppError::Internal => (StatusCode::INTERNAL_SERVER_ERROR, self.to_string()),
            AppError::JsonParse(_) => (
                StatusCode::INTERNAL_SERVER_ERROR,
                "An internal error occurred".to_string(),
            ),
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
