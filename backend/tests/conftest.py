import os
from collections.abc import MutableMapping

OFFLINE_DUMMY_ENV: dict[str, str] = {
    "WOOCOMMERCE_STORE_URL": "https://example.com",
    "WOOCOMMERCE_CONSUMER_KEY": "ck_test",
    "WOOCOMMERCE_CONSUMER_SECRET": "cs_test",
    "MERCHANTOP_RATE_LIMIT_REQUESTS": "100",
    "MERCHANTOP_RATE_LIMIT_WINDOW_SECONDS": "60",
    "MERCHANTOP_MCP_API_KEY": "test-mcp-key",
    "MERCHANTOP_MCP_API_KEY_SECONDARY": "",
    "MERCHANTOP_INTERNAL_API_KEY": "test-internal-key",
    "MERCHANTOP_TRUSTED_PROXIES": "",
}


def configure_test_environment(
    environ: MutableMapping[str, str] | None = None,
) -> bool:
    """Apply deterministic offline test defaults unless live opt-in mode is enabled.

    Returns True when offline dummy defaults were applied, False in live mode.
    """
    target = os.environ if environ is None else environ
    if target.get("WOOCOMMERCE_LIVE_TEST") == "1":
        return False

    for key, value in OFFLINE_DUMMY_ENV.items():
        target[key] = value
    return True


configure_test_environment()
