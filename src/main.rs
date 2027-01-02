use vigilansee_api::web::ApiConfig;
use vigilansee_db::{connect, init_db};

#[tokio::main]
async fn main() {
    let database_url = std::env::var("DATABASE_URL").expect("DATABASE_URL must be set");
    let config = match ApiConfig::from_env() {
        Ok(config) => config,
        Err(err) => {
            eprintln!("cannot read the API settings: {err}");
            std::process::exit(1);
        }
    };

    let pool = connect(&database_url).await;
    init_db(&pool).await;

    vigilansee_api::web::serve(config).await;
}
