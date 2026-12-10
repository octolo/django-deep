from django.utils.version import get_version
from .manager import DeepManager
from .parser import DeepParser

VERSION = (0, 1, 3, "final", 0)

__version__ = get_version(VERSION)

__all__ = ["DeepManager", "DeepParser", "__version__"]
