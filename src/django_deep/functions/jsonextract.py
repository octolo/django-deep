"""JSON path extraction compiled for the connection vendor."""

import re
from typing import Any, ClassVar

from django.core.exceptions import FieldError
from django.db.models import (
    BooleanField,
    CharField,
    DateField,
    DateTimeField,
    DecimalField,
    Field,
    FloatField,
    Func,
    IntegerField,
    JSONField,
    TextField,
)

from django_deep.vendor import connection_vendor

_PATH_SEGMENT = re.compile(r"^(?:[A-Za-z_][A-Za-z0-9_-]*|[0-9]+)\Z")
_COLUMN_PART = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*\Z")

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
    types are text, date, datetime, boolean, integer, float, decimal, and
    JSON. ``json_field`` is a column, a related lookup such as
    ``user__metadata``, or an expression. ``data_path`` is a ``__`` separated
    list of keys, hyphenated keys, or array indexes, for example
    ``items__0__email``. Both are validated metadata, not bound parameters.
    When the column belongs to the query model, compilation qualifies it with
    that model's table alias so a join on the same column name stays
    unambiguous.

    Add a backend by putting its vendor name in ``templates``. Compilation
    reads ``connection.vendor`` and raises ``NotImplementedError`` when the
    vendor has no template.
    """

    function = None
    output_field = TextField()
    templates: ClassVar[dict[str, str]] = {
        "postgresql": "%(json_field)s #>> '{%(data_path)s}'",
        "mysql": "JSON_UNQUOTE(JSON_EXTRACT(%(json_field)s, '%(data_path)s'))",
        "sqlite": "json_extract(%(json_field)s, '%(data_path)s')",
        "oracle": "JSON_VALUE(%(json_field)s, '%(data_path)s')",
    }

    def __init__(
        self,
        json_field: str,
        data_path: str,
        output_field: Field | None = None,
        **extra: Any,
    ) -> None:
        self.data_path = validate_json_path(data_path)
        self.json_expr = None
        if isinstance(json_field, str):
            self.json_field = validate_json_source(json_field)
        elif hasattr(json_field, "resolve_expression"):
            self.json_field = ""
            self.json_expr = json_field
        else:
            raise TypeError(
                "JsonExtract source must be a column path or an expression."
            )
        super().__init__(output_field=output_field, **extra)

    def resolve_expression(
        self,
        query: Any = None,
        allow_joins: bool = True,
        reuse: Any = None,
        summarize: bool = False,
        for_save: bool = False,
    ) -> "JsonExtract":
        """Resolve the JSON column on ``query``, including a related lookup."""
        resolved = super().resolve_expression(
            query, allow_joins, reuse, summarize, for_save
        )
        if resolved.json_expr is not None:
            resolved.json_expr = resolved.json_expr.resolve_expression(
                query, allow_joins, reuse, summarize, for_save
            )
            return resolved
        if query is None or not resolved.json_field:
            return resolved
        try:
            resolved.json_expr = query.resolve_ref(
                resolved.json_field, allow_joins, reuse, summarize
            )
        except FieldError:
            if "__" in resolved.json_field:
                raise
            return resolved
        resolved.json_field = ""
        return resolved

    def get_data_postgresql(self, data: str) -> str:
        """Transform a Django path into a PostgreSQL JSON path."""
        return ",".join(data.split("__"))

    def get_data_default(self, data: str) -> str:
        """Transform a Django path into a JSON path, including ``$``."""
        rendered = "$"
        for segment in data.split("__"):
            if segment.isdigit():
                rendered += f"[{segment}]"
            elif "-" in segment:
                rendered += f'."{segment}"'
            else:
                rendered += f".{segment}"
        return rendered

    def as_sql(self, compiler: Any, connection: Any, **extra_context: Any) -> tuple:
        """Compile JSON extraction for ``connection``'s vendor."""
        del extra_context
        connection.ops.check_expression_support(self)
        vendor = connection_vendor(connection)
        if vendor not in self.templates:
            raise NotImplementedError(
                f"JsonExtract is not available for database {vendor}"
            )
        transform = getattr(self, f"get_data_{vendor}", self.get_data_default)
        json_sql, json_params = self._compile_json_field(compiler, connection)
        sql = self.templates[vendor] % {
            "json_field": json_sql,
            "data_path": transform(self.data_path),
        }
        if type(self) is JsonExtract:
            sql = _cast_extracted_sql(vendor, sql, self.output_field)
        return sql, tuple(json_params)

    def _compile_json_field(self, compiler: Any, connection: Any) -> tuple:
        """Quote the JSON column, including its table alias when it resolves."""
        if self.json_expr is not None:
            source = self.json_expr
            if not hasattr(source, "as_sql"):
                source = source.resolve_expression(compiler.query)
            sql, params = compiler.compile(source)
            return sql, params
        try:
            resolved = compiler.query.resolve_ref(self.json_field, allow_joins=True)
        except FieldError:
            if "__" in self.json_field:
                raise
            return connection.ops.quote_name(self.json_field), ()
        sql, params = compiler.compile(resolved)
        return sql, params


def validate_json_source(name: str) -> str:
    """Return ``name`` when it is a column or a ``__`` lookup of identifiers.

    Raises:
        FieldError: ``name`` is empty or contains a segment that is not an
            identifier.
    """
    if not isinstance(name, str) or not name:
        raise FieldError(f"Invalid column name: {name!r}.")
    parts = name.split("__")
    if any(_COLUMN_PART.fullmatch(part) is None for part in parts):
        raise FieldError(f"Invalid column name: {name!r}.")
    return name


def validate_json_path(path: str) -> str:
    """Return ``path`` when every ``__`` segment is a key or an array index.

    A key is an identifier and may contain hyphens. An index is a decimal
    integer, so ``items__0__email`` is accepted. Quotes and dots are rejected.

    Raises:
        FieldError: The path is empty or contains a segment that is not a key
            or an index.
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
        if vendor == "oracle":
            return (
                f"CASE LOWER({sql}) WHEN 'true' THEN 1 "
                "WHEN 'false' THEN 0 ELSE NULL END"
            )
        return sql
    if isinstance(output_field, DateTimeField):
        return sql
    if isinstance(output_field, DateField):
        return _date_cast(vendor, sql)
    if isinstance(output_field, (DecimalField, JSONField)):
        return sql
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
