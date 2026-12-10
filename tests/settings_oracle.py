"""Oracle test settings.

Missing Oracle configuration fails. These settings never fall back to SQLite.
``default`` and ``other`` are two users on one FREEPDB1 service, not two
database servers. Django creates those users from ``USER`` and drops them
after the run. Tablespaces stay the existing ``USERS`` and ``TEMP``.
"""

import os

from django.core.exceptions import ImproperlyConfigured

from tests import settings as sqlite_settings

for _name in dir(sqlite_settings):
    if _name.isupper():
        globals()[_name] = getattr(sqlite_settings, _name)

_password = os.environ.get("ORACLE_PASSWORD")
if not _password:
    raise ImproperlyConfigured(
        "ORACLE_PASSWORD is required for tests.settings_oracle. "
        "SQLite tests use tests.settings and do not need Oracle."
    )


def _alias(test_user: str) -> dict:
    host = os.environ.get("ORACLE_HOST", "127.0.0.1")
    port = os.environ.get("ORACLE_PORT", "1521")
    service = os.environ.get("ORACLE_SERVICE", "FREEPDB1")
    # Django passes NAME as a SID when PORT is set. FREEPDB1 is a service.
    return {
        "ENGINE": "django.db.backends.oracle",
        "NAME": f"{host}:{port}/{service}",
        "USER": os.environ.get("ORACLE_USER", "SYSTEM"),
        "PASSWORD": _password,
        "HOST": "",
        "PORT": "",
        "TEST": {
            "USER": test_user,
            "TBLSPACE": "USERS",
            "TBLSPACE_TMP": "TEMP",
            "CREATE_DB": False,
        },
    }


DATABASES = {
    "default": _alias("DEEP_DEFAULT"),
    "other": _alias("DEEP_OTHER"),
}
