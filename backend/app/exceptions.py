class WooCommerceError(Exception):
    """Base exception for WooCommerce API errors."""


class ConfigurationError(WooCommerceError):
    """Raised when configuration is missing or invalid."""


class AuthenticationError(WooCommerceError):
    """Raised on 401 Unauthorized."""


class AuthorizationError(WooCommerceError):
    """Raised on 403 Forbidden."""


class NotFoundError(WooCommerceError):
    """Raised on 404 Not Found."""


class RateLimitError(WooCommerceError):
    """Raised on 429 Too Many Requests."""


class UpstreamServerError(WooCommerceError):
    """Raised on 5xx Server Errors."""


class TimeoutError(WooCommerceError):
    """Raised on request timeout."""


class ConnectionError(WooCommerceError):
    """Raised on connection failure."""


class InvalidResponseError(WooCommerceError):
    """Raised when the response is not valid JSON."""
