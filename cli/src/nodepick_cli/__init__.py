import importlib.metadata

try:
    __version__ = importlib.metadata.version("nodepick-cli")
except Exception:
    __version__ = "0.2.2"

from .main import app

__all__ = ["app", "__version__"]

