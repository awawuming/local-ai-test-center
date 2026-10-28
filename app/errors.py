"""Project-specific exceptions with actionable error messages."""


class ConfigError(Exception):
    """Raised when project configuration or test case data is invalid."""


class OllamaError(RuntimeError):
    """Base class for Ollama request and response errors."""


class OllamaConnectionError(OllamaError):
    """Raised when the Ollama service cannot be reached."""


class OllamaTimeoutError(OllamaError):
    """Raised when an Ollama request exceeds its timeout."""


class OllamaRequestError(OllamaError):
    """Raised for other HTTP transport errors."""


class OllamaHTTPError(OllamaError):
    """Raised when Ollama returns a non-200 HTTP status."""


class OllamaResponseError(OllamaError):
    """Raised when an API response does not match the expected schema."""
