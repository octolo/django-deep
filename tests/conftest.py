import os

from tests.testapp.setup import setup_data

__all__ = ["setup_data"]


def pytest_ignore_collect(collection_path, config):
    """Keep the Oracle contract out of the SQLite suite.

    ``pytest tests/test_oracle_contract.py`` exits with "no tests collected"
    unless ``DJANGO_DEEP_DATABASE=oracle``. A skipped module would exit 0.
    """
    del config
    name = getattr(collection_path, "name", None)
    if name is None:
        name = os.path.basename(str(collection_path))
    if name != "test_oracle_contract.py":
        return False
    return os.environ.get("DJANGO_DEEP_DATABASE") != "oracle"
