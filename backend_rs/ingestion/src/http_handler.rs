use std::env;

use lambda_http::{Body, Error, Request, RequestPayloadExt, Response};
use serde::{Deserialize, Serialize};
use url::Url;

#[cfg(debug_assertions)]
fn load_env() {
    dotenv::dotenv().ok();
}

#[derive(Deserialize)]
struct LambdaPayload {
    cursor: Option<String>,
    limit: String,
}

#[derive(Deserialize)]
struct ProductCatalogJson {
    // products: Vec<ProductCatalog>,
    #[serde(rename = "nextCursor")]
    next_cursor: Option<String>,
    // limit: String,
}

#[derive(Serialize)]
struct LambdaResponse {
    #[serde(rename = "nextCursor")]
    next_cursor: Option<String>,
}
/// This is the main body for the function.
/// Write your code inside it.
/// There are some code example in the following URLs:
/// - https://github.com/awslabs/aws-lambda-rust-runtime/tree/main/examples
pub(crate) async fn function_handler(event: Request) -> Result<Response<Body>, Error> {
    load_env();

    let payload = event
        .payload::<LambdaPayload>()?
        .unwrap_or_else(|| LambdaPayload {
            cursor: None,
            limit: "100".to_string(),
        });

    let cursor = payload.cursor;
    let limit = payload.limit;

    let api_url = env::var("SEVEN_ELEVEN_API").expect("SEVEN_ELEVEN_API must be set");
    // Fetch data from API
    let client = reqwest::Client::new();

    let mut query_params = vec![("limit", limit.as_str())];
    if let Some(c) = cursor.as_deref() {
        // as_deref() -> Option<&str>
        query_params.push(("cursor", c));
    }
    let url = Url::parse(&api_url)?;
    let url = url.join("/product/catalog")?;

    let req = client.get(url.as_str()).query(&query_params).send().await?;
    let data: ProductCatalogJson = req.json().await?;

    // Extract some useful information from the request
    // let who = event
    //     .query_string_parameters_ref()
    //     .and_then(|params| params.first("name"))
    //     .unwrap_or("world");
    // let message = format!("Hello {who}, this is an AWS Lambda HTTP request");
    //
    // // Return something that implements IntoResponse.
    // // It will be serialized to the right response event automatically by the runtime
    let json = serde_json::to_string(&LambdaResponse {
        next_cursor: data.next_cursor,
    })
    .expect("Something went wrong with serde_json");
    let resp = Response::builder()
        .status(200)
        .header("content-type", "text/json")
        .body(json.into())
        .map_err(Box::new)?;
    Ok(resp)
}
#[cfg(test)]
fn load_env_for_tests() {
    dotenv::dotenv().ok();
}

#[cfg(test)]
mod tests {
    use super::*;
    use lambda_http::{Body, Request};

    #[tokio::test]
    async fn test_empty_payload() {
        load_env_for_tests();

        let request = Request::default();
        let response = function_handler(request).await.unwrap();
        println!("{}", response.status());
        assert_eq!(response.status(), 200);

        let body = std::str::from_utf8(response.body()).unwrap();
        assert!(body.contains("nextCursor"));
    }

    #[tokio::test]
    async fn test_with_json_payload() {
        load_env_for_tests();

        let json_payload = r#"{"cursor": "test_cursor", "limit": "10"}"#;
        let mut request = Request::default();
        *request.body_mut() = Body::from(json_payload);

        let response = function_handler(request).await.unwrap();
        assert_eq!(response.status(), 200);

        let body = std::str::from_utf8(response.body()).unwrap();
        println!("{}", body);
        assert!(body.contains("nextCursor"));
    }
}
