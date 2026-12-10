"""JSON path extraction compiled for the connection vendor."""

import re
from typing import Any, ClassVar

from django.core.exceptions import FieldError
from django.db.models import (
    BooleanField,
    CharField,
    DateField,
    DateTimeField,
    Field,
    FloatField,
    Func,
    IntegerField,
    TextField,
)

from django_deep.columns import validate_identifier
from django_deep.vendor import connection_vendor

_PATH_SEGMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*\Z")

_INTEGER_CAST: dict[str, str] = {
    "sqlite": "INTEGER",
    "postgresql": "INTEGER",
    "mysql": "SIGNED",
    "oracle": "NUMBER(38)",
}
_FLOAT_CAST: dict[str, str] = {
    "sqlite": "REAL",
    "postgresql": "DOUBLE PRECISION",
    "mysql": "DOUBLE",
    "oracle": "BINARY_DOUBLE",
}


class JsonExtract(Func):
    """Extract a JSON path.

    ``output_field`` selects the result type. The default is text. Supported
    types are text, date, boolean, integer, and float. ``json_field`` is a
    column identifier. ``data_path`` is a ``__`` separated list of identifier
    segments. Both are validated metadata, not bound parameters.

    Add a backend by putting its vendor name in ``templates``. Compilation
    reads ``connection.vendor`` and raises ``NotImplementedError`` when the
    vendor has no template.
    """

    function = None
    output_field = TextField()
    templates: ClassVar[dict[str, str]] = {
        "postgresql": "%(json_field)s #>> '{%(data_path)s}'",
        "mysql": "JSON_UNQUOTE(JSON_EXTRACT(%(json_field)s, '$.%(data_path)s'))",
        "sqlite": "json_extract(%(json_field)s, '$.%(data_path)s')",
        "oracle": "JSON_VALUE(%(json_field)s, '$.%(data_path)s')",
    }

    def __init__(
        self,
        json_field: str,
        data_path: str,
        output_field: Field | None = None,
        **extra: Any,
    ) -> None:
        self.json_field = validate_identifier(json_field, kind="column")
        self.data_path = validate_json_path(data_path)
        super().__init__(output_field=output_field, **extra)

    def get_data_postgresql(self, data: str) -> str:
        """Transform a Django path into a PostgreSQL JSON path."""
        return ",".join(data.split("__"))

    def get_data_default(self, data: str) -> str:
        """Transform a Django path into a dotted JSON path."""
        return ".".join(data.split("__"))

    def as_sql(self, compiler: Any, connection: Any, **extra_context: Any) -> tuple:
        """Compile JSON extraction for ``connection``'s vendor."""
        del compiler, extra_context
        connection.ops.check_expression_support(self)
        vendor = connection_vendor(connection)
        if vendor not in self.templates:
            raise NotImplementedError(
                f"JsonExtract is not available for database {vendor}"
            )
        transform = getattr(self, f"get_data_{vendor}", self.get_data_default)
        sql = self.templates[vendor] % {
            "json_field": connection.ops.quote_name(self.json_field),
            "data_path": transform(self.data_path),
        }
        if type(self) is JsonExtract:
            sql = _cast_extracted_sql(vendor, sql, self.output_field)
        return sql, ()


def validate_json_path(path: str) -> str:
    """Return ``path`` when every ``__`` segment is an identifier.

    Raises:
        FieldError: The path is empty or contains a segment that is not an
            identifier.
    """
    if not isinstance(path, str) or not path:
        raise FieldError(f"Invalid JSON path: {path!r}.")
    segments = path.split("__")
    if any(_PATH_SEGMENT.fullmatch(segment) is None for segment in segments):
        raise FieldError(f"Invalid JSON path: {path!r}.")
    return path


def _cast_extracted_sql(vendor: str, sql: str, output_field: Field | None) -> str:
    if output_field is None or isinstance(output_field, (TextField, CharField)):
        return sql
    if isinstance(output_field, BooleanField):
        return sql
    if isinstance(output_field, DateField) and not isinstance(
        output_field, DateTimeField
    ):
        return _date_cast(vendor, sql)
    if isinstance(output_field, FloatField):
        return f"CAST({sql} AS {_FLOAT_CAST[vendor]})"
    if isinstance(output_field, IntegerField):
        return f"CAST({sql} AS {_INTEGER_CAST[vendor]})"
    raise FieldError(f"JsonExtract does not support {output_field.__class__.__name__}.")


def _date_cast(vendor: str, sql: str) -> str:
    if vendor == "sqlite":
        return f"date({sql})"
    if vendor == "postgresql":
        return f"TO_DATE({sql}, 'YYYY-MM-DD')"
    if vendor == "mysql":
        return f"CAST({sql} AS DATE)"
    if vendor == "oracle":
        return f"TO_DATE({sql}, 'YYYY-MM-DD')"
    raise NotImplementedError(f"JsonExtract date cast is not available for {vendor}")
