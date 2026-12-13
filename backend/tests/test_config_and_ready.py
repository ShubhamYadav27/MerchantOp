from pathlib import Path

import pytest
import respx
from httpx import ASGITransport, AsyncClient

from app.config import BACKEND_ROOT, Settings, settings
from app.exceptions import ConfigurationError
from app.main import app
from tests import test_live_woocommerce as live_tests
from tests.conftest import OFFLINE_DUMMY_ENV, configure_test_environment


def test_env_resolution_independent_of_cwd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert BACKEND_ROOT.name == "backend"
    assert Settings.model_config.get("env_file") == BACKEND_ROOT / ".env"

    env_file = tmp_path / ".env"
    env_file.write_text(
        "WOOCOMMERCE_STORE_URL=https://dotenv-store.example.com\n"
        "WOOCOMMERCE_CONSUMER_KEY=ck_from_dotenv\n"
        "WOOCOMMERCE_CONSUMER_SECRET=cs_from_dotenv\n",
        encoding="utf-8",
    )
    other_dir = tmp_path / "elsewhere"
    other_dir.mkdir()
    monkeypatch.chdir(other_dir)
    monkeypatch.delenv("WOOCOMMERCE_STORE_URL", raising=False)
    monkeypatch.delenv("WOOCOMMERCE_CONSUMER_KEY", raising=False)
    monkeypatch.delenv("WOOCOMMERCE_CONSUMER_SECRET", raising=False)

    monkeypatch.setitem(Settings.model_config, "env_file", env_file)
    loaded = Settings()
    assert loaded.woocommerce_store_url == "https://dotenv-store.example.com"
    assert loaded.woocommerce_consumer_key == "ck_from_dotenv"


def test_env_var_takes_precedence_over_secret_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    secret_file = tmp_path / "wc_key.txt"
    secret_file.write_text("ck_from_secret_file\n", encoding="utf-8")

    monkeypatch.setenv("WOOCOMMERCE_CONSUMER_KEY", "ck_from_os_env")
    monkeypatch.setenv("WOOCOMMERCE_CONSUMER_KEY_FILE", str(secret_file))

    monkeypatch.setitem(Settings.model_config, "env_file", None)
    loaded = Settings()
    assert loaded.woocommerce_consumer_key == "ck_from_os_env"


def test_secret_file_loaded_when_env_unset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    key_file = tmp_path / "wc_key.txt"
    secret_file = tmp_path / "wc_secret.txt"
    mcp_file = tmp_path / "mcp_key.txt"
    key_file.write_text("  ck_file_value \n", encoding="utf-8")
    secret_file.write_text("cs_file_value\n", encoding="utf-8")
    mcp_file.write_text("mcp_file_token\n", encoding="utf-8")

    monkeypatch.delenv("WOOCOMMERCE_CONSUMER_KEY", raising=False)
    monkeypatch.delenv("WOOCOMMERCE_CONSUMER_SECRET", raising=False)
    monkeypatch.delenv("MERCHANTOP_MCP_API_KEY", raising=False)
    monkeypatch.setenv("WOOCOMMERCE_CONSUMER_KEY_FILE", str(key_file))
    monkeypatch.setenv("WOOCOMMERCE_CONSUMER_SECRET_FILE", str(secret_file))
    monkeypatch.setenv("MERCHANTOP_MCP_API_KEY_FILE", str(mcp_file))

    monkeypatch.setitem(Settings.model_config, "env_file", None)
    loaded = Settings()
    assert loaded.woocommerce_consumer_key == "ck_file_value"
    assert loaded.woocommerce_consumer_secret == "cs_file_value"
    assert loaded.mcp_api_keys == ("mcp_file_token",)
    assert loaded.secret_file_errors == {}


def test_missing_or_unreadable_secret_file_handled_safely(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    missing_path = tmp_path / "does_not_exist_secret.txt"
    monkeypatch.delenv("WOOCOMMERCE_CONSUMER_KEY", raising=False)
    monkeypatch.setenv("WOOCOMMERCE_CONSUMER_KEY_FILE", str(missing_path))

    monkeypatch.setitem(Settings.model_config, "env_file", None)
    loaded = Settings()
    assert loaded.woocommerce_consumer_key == ""
    assert "WOOCOMMERCE_CONSUMER_KEY" in loaded.secret_file_errors
    # Must never expose raw filesystem paths in the diagnostic error
    err_msg = loaded.secret_file_errors["WOOCOMMERCE_CONSUMER_KEY"]
    assert str(tmp_path) not in err_msg
    assert "does_not_exist_secret.txt" not in err_msg

    ready, reason = loaded.check_readiness()
    assert ready is False
    assert reason == err_msg


@pytest.mark.asyncio
@respx.mock
async def test_health_and_ready_endpoints(monkeypatch: pytest.MonkeyPatch) -> None:
    # Ensure /ready does not make any external WooCommerce HTTP calls
    uncalled_route = respx.get("https://example.com/wp-json/wc/v3/orders").mock()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r_health = await client.get("/health")
        assert r_health.status_code == 200
        assert r_health.json() == {"status": "ok"}

        r_ready = await client.get("/ready")
        assert r_ready.status_code == 200
        assert r_ready.json() == {"status": "ready", "reason": None}
        assert not uncalled_route.called

        # Unconfigured -> /health stays 200, /ready returns 503 without secrets
        monkeypatch.setattr(settings, "woocommerce_store_url", "")
        r_health_still_ok = await client.get("/health")
        assert r_health_still_ok.status_code == 200

        r_not_ready = await client.get("/ready")
        assert r_not_ready.status_code == 503
        body = r_not_ready.json()
        assert body["status"] == "not_ready"
        assert "not configured" in body["reason"].lower()
        assert "ck_test" not in r_not_ready.text
        assert "cs_test" not in r_not_ready.text


def test_mcp_allowed_hosts_and_origins_validation() -> None:
    defaults = Settings()
    assert defaults.mcp_allowed_hosts == ("127.0.0.1:*", "localhost:*", "[::1]:*")
    assert defaults.mcp_allowed_origins == (
        "http://127.0.0.1:*",
        "http://localhost:*",
        "http://[::1]:*",
    )

    custom = Settings(
        merchantop_mcp_allowed_hosts="mcp.merchant.example, mcp.merchant.example:443",
        merchantop_mcp_allowed_origins="https://studio.merchant.example",
    )
    assert custom.mcp_allowed_hosts == (
        "mcp.merchant.example",
        "mcp.merchant.example:443",
    )
    assert custom.mcp_allowed_origins == ("https://studio.merchant.example",)

    empty_origins = Settings(merchantop_mcp_allowed_origins="")
    assert empty_origins.mcp_allowed_origins == ()

    for bad_hosts in (
        "",
        "   ",
        "localhost:*,",
        "localhost:*,,127.0.0.1:*",
        "*",
        "*:*",
        "*.example.com",
        "https://mcp.example.com",
        "mcp.example.com/path",
        "mcp.example.com:99999",
        "user@mcp.example.com",
    ):
        with pytest.raises(ValueError):
            Settings(merchantop_mcp_allowed_hosts=bad_hosts)

    for bad_origins in (
        "   ",
        "https://studio.example.com,",
        "*",
        "*:*",
        "http://*:*",
        "https://*.example.com",
        "studio.example.com",
        "ftp://studio.example.com",
        "https://studio.example.com/path",
        "https://user@studio.example.com",
        "https://studio.example.com:99999",
    ):
        with pytest.raises(ValueError):
            Settings(merchantop_mcp_allowed_origins=bad_origins)


def test_offline_mode_injects_and_isolates_dummy_env() -> None:
    simulated_env: dict[str, str] = {
        "WOOCOMMERCE_STORE_URL": "https://merchant-local.invalid",
        "WOOCOMMERCE_CONSUMER_KEY": "ck_synthetic_local",
        "WOOCOMMERCE_CONSUMER_SECRET": "cs_synthetic_local",
    }
    applied = configure_test_environment(simulated_env)
    assert applied is True
    for key, expected in OFFLINE_DUMMY_ENV.items():
        assert simulated_env[key] == expected

    # Default offline pytest run remains deterministically pinned to offline dummy settings.
    assert settings.woocommerce_store_url == "https://example.com"
    assert settings.woocommerce_consumer_key == "ck_test"
    assert settings.woocommerce_consumer_secret == "cs_test"


def test_live_opt_in_preserves_staging_env_and_dotenv_loading(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    live_env: dict[str, str] = {
        "WOOCOMMERCE_LIVE_TEST": "1",
        "WOOCOMMERCE_STORE_URL": "https://staging.merchant.invalid",
        "WOOCOMMERCE_CONSUMER_KEY": "ck_synthetic_staging",
        "WOOCOMMERCE_CONSUMER_SECRET": "cs_synthetic_staging",
    }
    applied = configure_test_environment(live_env)
    assert applied is False
    assert live_env["WOOCOMMERCE_STORE_URL"] == "https://staging.merchant.invalid"
    assert live_env["WOOCOMMERCE_CONSUMER_KEY"] == "ck_synthetic_staging"
    assert live_env["WOOCOMMERCE_CONSUMER_SECRET"] == "cs_synthetic_staging"

    # When OS env vars are absent in live mode, Settings loads backend/.env cleanly;
    # when OS env vars are present, OS env vars take precedence.
    dotenv_file = tmp_path / ".env"
    dotenv_file.write_text(
        "WOOCOMMERCE_STORE_URL=https://dotenv-staging.invalid\n"
        "WOOCOMMERCE_CONSUMER_KEY=ck_dotenv_staging\n"
        "WOOCOMMERCE_CONSUMER_SECRET=cs_dotenv_staging\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("WOOCOMMERCE_LIVE_TEST", "1")
    monkeypatch.delenv("WOOCOMMERCE_STORE_URL", raising=False)
    monkeypatch.delenv("WOOCOMMERCE_CONSUMER_KEY", raising=False)
    monkeypatch.delenv("WOOCOMMERCE_CONSUMER_SECRET", raising=False)
    monkeypatch.setitem(Settings.model_config, "env_file", dotenv_file)

    from_dotenv = Settings()
    assert from_dotenv.woocommerce_store_url == "https://dotenv-staging.invalid"
    assert from_dotenv.woocommerce_consumer_key == "ck_dotenv_staging"
    assert from_dotenv.woocommerce_consumer_secret == "cs_dotenv_staging"

    monkeypatch.setenv("WOOCOMMERCE_STORE_URL", "https://os-override.invalid")
    from_os_override = Settings()
    assert from_os_override.woocommerce_store_url == "https://os-override.invalid"


def test_live_settings_fail_closed_on_missing_invalid_or_dummy_values(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(Settings.model_config, "env_file", None)

    for url, key, secret in (
        ("", "ck_synthetic", "cs_synthetic"),
        ("https://staging.merchant.invalid", "", "cs_synthetic"),
        ("https://staging.merchant.invalid", "ck_synthetic", ""),
        ("http://staging.merchant.invalid", "ck_synthetic", "cs_synthetic"),
        ("https://example.com", "ck_synthetic", "cs_synthetic"),
        ("https://staging.merchant.invalid", "ck_test", "cs_synthetic"),
        ("https://staging.merchant.invalid", "ck_synthetic", "cs_test"),
    ):
        monkeypatch.setenv("WOOCOMMERCE_STORE_URL", url)
        monkeypatch.setenv("WOOCOMMERCE_CONSUMER_KEY", key)
        monkeypatch.setenv("WOOCOMMERCE_CONSUMER_SECRET", secret)
        with pytest.raises(ConfigurationError):
            live_tests.resolve_live_settings(Settings())

    monkeypatch.setenv("WOOCOMMERCE_STORE_URL", "https://staging.merchant.invalid")
    monkeypatch.setenv("WOOCOMMERCE_CONSUMER_KEY", "ck_synthetic")
    monkeypatch.setenv("WOOCOMMERCE_CONSUMER_SECRET", "cs_synthetic")
    valid_live = Settings()
    assert live_tests.resolve_live_settings(valid_live) is valid_live


@pytest.mark.asyncio
async def test_live_opt_in_gate_skips_when_disabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("WOOCOMMERCE_LIVE_TEST", raising=False)
    with pytest.raises(pytest.skip.Exception):
        await live_tests.test_live_woocommerce_read_only_contract()

    monkeypatch.setenv("WOOCOMMERCE_LIVE_TEST", "0")
    with pytest.raises(pytest.skip.Exception):
        await live_tests.test_live_woocommerce_read_only_contract()
