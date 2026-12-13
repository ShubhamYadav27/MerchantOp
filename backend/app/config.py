import ipaddress
import os
import re
from pathlib import Path
from urllib.parse import urlparse

from pydantic import PrivateAttr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.exceptions import ConfigurationError

BACKEND_ROOT = Path(__file__).resolve().parent.parent
LOCAL_HTTP_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
_HOSTNAME_RE = re.compile(
    r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*$"
)


def _is_valid_host_identifier(host: str) -> bool:
    if not host or "*" in host:
        return False
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return bool(_HOSTNAME_RE.fullmatch(host))


def parse_mcp_allowed_hosts(raw: str) -> tuple[str, ...]:
    """Parse and validate comma-separated Host allowlist entries for MCP DNS-rebinding protection."""
    if not raw or not raw.strip():
        raise ValueError("MERCHANTOP_MCP_ALLOWED_HOSTS must not be empty.")

    entries: list[str] = []
    for part in raw.split(","):
        entry = part.strip()
        if not entry:
            raise ValueError(
                "MERCHANTOP_MCP_ALLOWED_HOSTS must not contain empty entries."
            )
        if any(ch.isspace() or ord(ch) < 32 for ch in entry):
            raise ValueError(
                "MERCHANTOP_MCP_ALLOWED_HOSTS contains invalid whitespace or control characters."
            )
        if any(token in entry for token in ("://", "/", "?", "#", "@")):
            raise ValueError(
                "MERCHANTOP_MCP_ALLOWED_HOSTS entries must be host[:port] values without scheme or path."
            )

        base_entry = entry.removesuffix(":*")
        if "*" in base_entry or not base_entry:
            raise ValueError(
                "MERCHANTOP_MCP_ALLOWED_HOSTS must not use wildcard hostnames."
            )

        if base_entry.startswith("["):
            close_idx = base_entry.find("]")
            if close_idx == -1:
                raise ValueError("Malformed IPv6 host in MERCHANTOP_MCP_ALLOWED_HOSTS.")
            inner_ip = base_entry[1:close_idx]
            remainder = base_entry[close_idx + 1 :]
            try:
                parsed_ip = ipaddress.ip_address(inner_ip)
            except ValueError as exc:
                raise ValueError(
                    "Malformed IPv6 host in MERCHANTOP_MCP_ALLOWED_HOSTS."
                ) from exc
            if parsed_ip.version != 6:
                raise ValueError("Bracketed host must be a valid IPv6 address.")
            if remainder:
                if not remainder.startswith(":"):
                    raise ValueError(
                        "Malformed host port in MERCHANTOP_MCP_ALLOWED_HOSTS."
                    )
                _validate_port_str(remainder[1:], "MERCHANTOP_MCP_ALLOWED_HOSTS")
        else:
            host_part, sep, port_part = base_entry.partition(":")
            if ":" in port_part:
                raise ValueError(
                    "IPv6 hosts in MERCHANTOP_MCP_ALLOWED_HOSTS must be bracketed."
                )
            if not _is_valid_host_identifier(host_part):
                raise ValueError(
                    f"Invalid host entry in MERCHANTOP_MCP_ALLOWED_HOSTS: {entry!r}"
                )
            if sep:
                _validate_port_str(port_part, "MERCHANTOP_MCP_ALLOWED_HOSTS")

        entries.append(entry)

    return tuple(entries)


def _validate_port_str(port_str: str, setting_name: str) -> None:
    if not port_str or not port_str.isdigit():
        raise ValueError(f"Invalid port in {setting_name}.")
    port_num = int(port_str)
    if port_num < 1 or port_num > 65535:
        raise ValueError(f"Port out of range in {setting_name}.")


def parse_mcp_allowed_origins(raw: str) -> tuple[str, ...]:
    """Parse and validate comma-separated Origin allowlist entries for MCP transport security."""
    if raw == "":
        return ()
    if not raw.strip():
        raise ValueError("MERCHANTOP_MCP_ALLOWED_ORIGINS must not be whitespace-only.")

    entries: list[str] = []
    for part in raw.split(","):
        entry = part.strip()
        if not entry:
            raise ValueError(
                "MERCHANTOP_MCP_ALLOWED_ORIGINS must not contain empty entries."
            )
        if any(ch.isspace() or ord(ch) < 32 for ch in entry):
            raise ValueError(
                "MERCHANTOP_MCP_ALLOWED_ORIGINS contains invalid whitespace or control characters."
            )

        check_target = entry.removesuffix(":*")
        if "*" in check_target:
            raise ValueError(
                "MERCHANTOP_MCP_ALLOWED_ORIGINS must not use wildcard schemes or hostnames."
            )

        parsed = urlparse(check_target)
        if parsed.scheme.lower() not in ("http", "https"):
            raise ValueError(
                "MERCHANTOP_MCP_ALLOWED_ORIGINS entries must use http:// or https://."
            )
        if (
            parsed.username is not None
            or parsed.password is not None
            or "@" in parsed.netloc
        ):
            raise ValueError(
                "MERCHANTOP_MCP_ALLOWED_ORIGINS must not contain credentials."
            )
        if parsed.path or parsed.params or parsed.query or parsed.fragment:
            raise ValueError(
                "MERCHANTOP_MCP_ALLOWED_ORIGINS entries must be bare origins without paths or queries."
            )
        if not parsed.hostname or not _is_valid_host_identifier(parsed.hostname):
            raise ValueError(
                f"Invalid origin hostname in MERCHANTOP_MCP_ALLOWED_ORIGINS: {entry!r}"
            )
        if not entry.endswith(":*"):
            try:
                port = parsed.port
            except ValueError as exc:
                raise ValueError(
                    "Invalid port in MERCHANTOP_MCP_ALLOWED_ORIGINS."
                ) from exc
            if port is not None and (port < 1 or port > 65535):
                raise ValueError("Port out of range in MERCHANTOP_MCP_ALLOWED_ORIGINS.")

        entries.append(entry)

    return tuple(entries)


_SECRET_FILE_MAPPINGS: tuple[tuple[str, str, str], ...] = (
    (
        "woocommerce_consumer_key",
        "woocommerce_consumer_key_file",
        "WOOCOMMERCE_CONSUMER_KEY",
    ),
    (
        "woocommerce_consumer_secret",
        "woocommerce_consumer_secret_file",
        "WOOCOMMERCE_CONSUMER_SECRET",
    ),
    (
        "merchantop_mcp_api_key",
        "merchantop_mcp_api_key_file",
        "MERCHANTOP_MCP_API_KEY",
    ),
    (
        "merchantop_mcp_api_key_secondary",
        "merchantop_mcp_api_key_secondary_file",
        "MERCHANTOP_MCP_API_KEY_SECONDARY",
    ),
    (
        "merchantop_internal_api_key",
        "merchantop_internal_api_key_file",
        "MERCHANTOP_INTERNAL_API_KEY",
    ),
)


def parse_trusted_proxies(
    raw: str,
) -> tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...]:
    """Parse comma-separated IP/CIDR entries into validated IP networks."""
    networks: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
    for entry in raw.split(","):
        cleaned = entry.strip()
        if not cleaned:
            continue
        networks.append(ipaddress.ip_network(cleaned, strict=False))
    return tuple(networks)


def validate_store_url(raw_url: str) -> str:
    """Validate and normalize the configured WooCommerce REST API base URL."""
    stripped = str(raw_url).strip()
    if not stripped:
        raise ConfigurationError("WooCommerce store URL is not configured.")

    if any(ch.isspace() or ord(ch) < 32 for ch in stripped):
        raise ConfigurationError("WooCommerce store URL is malformed.")

    parsed = urlparse(stripped)
    scheme = parsed.scheme.lower()
    if scheme not in ("https", "http"):
        raise ConfigurationError(
            "WooCommerce store URL must use HTTPS in production, or localhost for development."
        )

    if (
        parsed.username is not None
        or parsed.password is not None
        or "@" in parsed.netloc
    ):
        raise ConfigurationError(
            "WooCommerce store URL must not contain embedded credentials."
        )

    try:
        _ = parsed.port
    except ValueError as exc:
        raise ConfigurationError(
            "WooCommerce store URL contains an invalid port."
        ) from exc

    hostname = (parsed.hostname or "").lower()
    if not hostname or not parsed.netloc:
        raise ConfigurationError("WooCommerce store URL is malformed.")

    if parsed.query or parsed.fragment:
        raise ConfigurationError(
            "WooCommerce store URL must not include query parameters or fragments."
        )

    if scheme == "http" and hostname not in LOCAL_HTTP_HOSTS:
        raise ConfigurationError(
            "WooCommerce store URL must use HTTPS in production, or localhost for development."
        )

    normalized = stripped.rstrip("/")
    if not normalized.endswith("/wp-json/wc/v3"):
        normalized = f"{normalized}/wp-json/wc/v3"
    return normalized


class Settings(BaseSettings):
    woocommerce_store_url: str = ""
    woocommerce_consumer_key: str = ""
    woocommerce_consumer_key_file: str = ""
    woocommerce_consumer_secret: str = ""
    woocommerce_consumer_secret_file: str = ""
    woocommerce_timeout_seconds: int = 10
    woocommerce_max_retries: int = 3

    # Phase 2A / 5 Security & Rate Limiting
    merchantop_rate_limit_requests: int = 100
    merchantop_rate_limit_window_seconds: int = 60
    merchantop_mcp_api_key: str = ""
    merchantop_mcp_api_key_file: str = ""
    merchantop_mcp_api_key_secondary: str = ""
    merchantop_mcp_api_key_secondary_file: str = ""
    merchantop_internal_api_key: str = ""
    merchantop_internal_api_key_file: str = ""
    merchantop_trusted_proxies: str = ""
    merchantop_mcp_allowed_hosts: str = "127.0.0.1:*,localhost:*,[::1]:*"
    merchantop_mcp_allowed_origins: str = (
        "http://127.0.0.1:*,http://localhost:*,http://[::1]:*"
    )

    _secret_file_errors: dict[str, str] = PrivateAttr(default_factory=dict)

    model_config = SettingsConfigDict(
        env_file=BACKEND_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("merchantop_trusted_proxies")
    @classmethod
    def _validate_trusted_proxies(cls, value: str) -> str:
        parse_trusted_proxies(value)
        return value

    @field_validator("merchantop_mcp_allowed_hosts")
    @classmethod
    def _validate_mcp_allowed_hosts(cls, value: str) -> str:
        parse_mcp_allowed_hosts(value)
        return value

    @field_validator("merchantop_mcp_allowed_origins")
    @classmethod
    def _validate_mcp_allowed_origins(cls, value: str) -> str:
        parse_mcp_allowed_origins(value)
        return value

    @model_validator(mode="after")
    def _resolve_secret_files(self) -> "Settings":
        """Load *_FILE secrets safely when the direct environment variable is unset/empty."""
        self._secret_file_errors = {}
        for value_attr, file_attr, env_name in _SECRET_FILE_MAPPINGS:
            direct_env = os.environ.get(env_name, "").strip()
            current_val = str(getattr(self, value_attr, "")).strip()
            if direct_env:
                setattr(self, value_attr, direct_env)
                continue
            if current_val:
                setattr(self, value_attr, current_val)
                continue

            file_path = str(getattr(self, file_attr, "")).strip()
            if not file_path:
                continue

            try:
                content = Path(file_path).read_text(encoding="utf-8").strip()
            except (OSError, UnicodeDecodeError):
                self._secret_file_errors[env_name] = (
                    f"Secret file for {env_name} is missing or unreadable."
                )
                continue

            if not content:
                self._secret_file_errors[env_name] = (
                    f"Secret file for {env_name} is empty."
                )
                continue

            setattr(self, value_attr, content)
        return self

    @property
    def secret_file_errors(self) -> dict[str, str]:
        return dict(self._secret_file_errors)

    @property
    def mcp_api_keys(self) -> tuple[str, ...]:
        """Return configured non-empty MCP Bearer tokens (primary + optional secondary)."""
        keys = [
            key.strip()
            for key in (
                self.merchantop_mcp_api_key,
                self.merchantop_mcp_api_key_secondary,
            )
            if key and key.strip()
        ]
        return tuple(keys)

    @property
    def trusted_proxy_networks(
        self,
    ) -> tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...]:
        """Return parsed IP networks allowed to supply X-Forwarded-For headers."""
        return parse_trusted_proxies(self.merchantop_trusted_proxies)

    @property
    def mcp_allowed_hosts(self) -> tuple[str, ...]:
        """Return validated Host header allowlist entries for MCP DNS-rebinding protection."""
        return parse_mcp_allowed_hosts(self.merchantop_mcp_allowed_hosts)

    @property
    def mcp_allowed_origins(self) -> tuple[str, ...]:
        """Return validated Origin header allowlist entries for MCP transport security."""
        return parse_mcp_allowed_origins(self.merchantop_mcp_allowed_origins)

    @property
    def normalized_store_url(self) -> str:
        """Returns the base WooCommerce v3 API URL securely normalized."""
        url = str(self.woocommerce_store_url).strip().rstrip("/")
        if not url:
            return ""
        if not url.endswith("/wp-json/wc/v3"):
            url = f"{url}/wp-json/wc/v3"
        return url

    def check_readiness(self) -> tuple[bool, str | None]:
        """Validate configuration readiness without making external network calls."""
        if self._secret_file_errors:
            first_error = next(iter(self._secret_file_errors.values()))
            return False, first_error

        try:
            validate_store_url(self.woocommerce_store_url)
        except ConfigurationError as exc:
            return False, str(exc)

        if (
            not self.woocommerce_consumer_key.strip()
            or not self.woocommerce_consumer_secret.strip()
        ):
            return False, "WooCommerce credentials are not configured."

        if not self.mcp_api_keys:
            return False, "MerchantOp MCP API key is not configured."

        if not self.merchantop_internal_api_key.strip():
            return False, "MerchantOp internal API key is not configured."

        return True, None


settings = Settings()
