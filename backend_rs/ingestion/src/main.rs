// use lambda_http::{run, service_fn, tracing, Error};
use lambda_http::lambda_runtime::{service_fn, tracing, Error};

mod http_handler;
use http_handler::function_handler;

#[tokio::main]
async fn main() -> Result<(), Error> {
    tracing::init_default_subscriber();
    let func = service_fn(function_handler);

    lambda_http::lambda_runtime::run(func).await?;
    Ok(())
}
