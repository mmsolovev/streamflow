"""Keep the web settings entry point and a single process-wide cache."""
from config.web import BackendSettings, get_backend_settings

__all__ = ["BackendSettings", "get_backend_settings"]
