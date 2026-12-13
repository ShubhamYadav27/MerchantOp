import os

os.environ["WOOCOMMERCE_STORE_URL"] = "https://example.com"
os.environ["WOOCOMMERCE_CONSUMER_KEY"] = "ck_test"
os.environ["WOOCOMMERCE_CONSUMER_SECRET"] = "cs_test"
os.environ["MERCHANTOP_RATE_LIMIT_REQUESTS"] = "100"
os.environ["MERCHANTOP_RATE_LIMIT_WINDOW_SECONDS"] = "60"
os.environ["MERCHANTOP_MCP_API_KEY"] = "test-mcp-key"
os.environ["MERCHANTOP_MCP_API_KEY_SECONDARY"] = ""
os.environ["MERCHANTOP_INTERNAL_API_KEY"] = "test-internal-key"
os.environ["MERCHANTOP_TRUSTED_PROXIES"] = ""
