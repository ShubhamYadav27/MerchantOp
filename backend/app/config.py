from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    woocommerce_store_url: str = ""
    woocommerce_consumer_key: str = ""
    woocommerce_consumer_secret: str = ""
    woocommerce_timeout_seconds: int = 10
    woocommerce_max_retries: int = 3

    # Phase 5 Rate Limiting
    merchantop_rate_limit_requests: int = 100
    merchantop_rate_limit_window_seconds: int = 60

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    @property
    def normalized_store_url(self) -> str:
        """Returns the base WooCommerce v3 API URL securely normalized."""
        url = str(self.woocommerce_store_url).rstrip("/")
        if not url:
            return ""
        if not url.endswith("/wp-json/wc/v3"):
            url = f"{url}/wp-json/wc/v3"
        return url


settings = Settings()
