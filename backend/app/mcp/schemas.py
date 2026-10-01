from app.exceptions import (
    AuthenticationError,
    AuthorizationError,
    ConfigurationError,
    ConnectionError,
    InvalidResponseError,
    NotFoundError,
    RateLimitError,
    TimeoutError,
    UpstreamServerError,
)


def safe_error_message(exc: Exception) -> str:
    """Converts internal domain exceptions into safe agent-facing strings."""
    if isinstance(exc, AuthenticationError):
        return "Merchant API authentication failed."
    if isinstance(exc, AuthorizationError):
        return "Merchant API access is forbidden."
    if isinstance(exc, NotFoundError):
        return "The requested merchant resource was not found."
    if isinstance(exc, RateLimitError):
        return "Merchant API rate limit reached."
    if isinstance(exc, UpstreamServerError):
        return "Merchant API is temporarily unavailable."
    if isinstance(exc, TimeoutError):
        return "Merchant API request timed out."
    if isinstance(exc, ConnectionError):
        return "Unable to connect to merchant API."
    if isinstance(exc, InvalidResponseError):
        return "Merchant API returned an invalid response."
    if isinstance(exc, ConfigurationError):
        return "Merchant API is misconfigured."

    # Generic fallback
    return "An unexpected error occurred while communicating with the Merchant API."
