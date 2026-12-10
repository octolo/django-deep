from typing import Any, ClassVar, Optional

from django.conf import settings
from django.db.models import CharField, Field, JSONField, QuerySet, Subquery

from django_deep.columns import quote_selected_column
from django_deep.vendor import connection_vendor, first_row_clause


concat_symbol = getattr(settings, "CONCAT_SYMBOL", "(::)")


class ExtractValueSubquery(Subquery):
    """Extract one column from the first row of a queryset.

    ``field`` is a selected column name or ``pk``. ``default`` is a bound
    parameter and applies when a row exists and the column is null. An empty
    queryset still yields SQL NULL. Order the queryset, and slice it when the
    database would otherwise drop ``ORDER BY``, to choose the row. Oracle
    uses ``FETCH FIRST 1 ROW ONLY`` instead of ``LIMIT 1``.
    """

    template: ClassVar[str] = (
        "(SELECT COALESCE(%(field)s, %(default)s) "
        "FROM (%(subquery)s) %(name)s %(row_limit)s)"
    )

    def __init__(
        self,
        queryset: QuerySet,
        output_field: Optional[Field] = None,
        *,
        field: str = "pk",
        default: Any = None,
        **extra: Any,
    ) -> None:
        """Initialize the extract.

        Args:
            queryset: Rows to read. The queryset is not modified.
            output_field: Result type. Required when Django cannot infer it.
            field: Selected column name, or ``pk``.
            default: Bound value used when the selected column is null.
            **extra: Template values. ``name`` defaults to ``_first_value``.
        """
        self.column_name = field
        self.default = default
        extra["name"] = extra.get("name", "_first_value")
        super().__init__(queryset, output_field, **extra)

    def as_sql(
        self,
        compiler: Any,
        connection: Any,
        template: Optional[str] = None,
        **extra_context: Any,
    ) -> tuple:
        """Compile the extraction and bind ``default`` when it is not null."""
        extra_context["row_limit"] = first_row_clause(connection)
        extra_context["name"] = connection.ops.quote_name(self.extra["name"])
        extra_context["field"] = quote_selected_column(
            connection, self.query, self.column_name
        )
        if self.default is None:
            extra_context["default"] = "NULL"
            return super().as_sql(
                compiler, connection, template=template, **extra_context
            )
        extra_context["default"] = _bound_default_sql(connection, self.default)
        sql, params = super().as_sql(
            compiler, connection, template=template, **extra_context
        )
        return sql, (self.default, *params)


def _bound_default_sql(connection: Any, default: Any) -> str:
    """Return the placeholder for a bound extract default.

    Oracle rejects ``COALESCE`` of ``NVARCHAR2`` and a ``VARCHAR2`` bind.
    """
    if connection_vendor(connection) == "oracle" and isinstance(default, str):
        return "TO_NCHAR(%s)"
    return "%s"


class ExtractMultipleValuesSubquery(Subquery):
    """Concatenate several columns from the first row of a queryset.

    Field names are selected columns. SQLite and PostgreSQL join them with
    ``||``. Oracle joins ``TO_NCHAR`` values with a national-character
    separator, because mixing ``VARCHAR2`` and ``NVARCHAR2`` raises
    ``ORA-12704``. Other vendors use ``CONCAT``. The default is a bound
    parameter and applies only when a row exists and the concatenation is
    null. Oracle uses ``FETCH FIRST`` instead of ``LIMIT``.
    """

    template: ClassVar[str] = (
        "(SELECT COALESCE(%(string_concat)s, %(default)s) "
        "FROM (%(subquery)s) %(name)s %(row_limit)s)"
    )
    output_field = CharField()
    concat: ClassVar[str] = f"'{concat_symbol}'"

    def __init__(
        self,
        queryset: QuerySet,
        output_field: Optional[CharField] = None,
        *,
        fields: list,
        default: Any = None,
        **extra: Any,
    ) -> None:
        """Initialize the multi-column extract.

        Args:
            queryset: Rows to read. The queryset is not modified.
            output_field: Result type. Defaults to text.
            fields: Selected column names from the first row.
            default: Bound value used when the joined text is null.
            **extra: Template values. ``name`` defaults to ``_first_row_concat``.
        """
        self.fields = list(fields)
        self.default = default
        extra["name"] = extra.get("name", "_first_row_concat")
        super().__init__(queryset, output_field or CharField(), **extra)

    def as_sql(
        self,
        compiler: Any,
        connection: Any,
        template: Optional[str] = None,
        **extra_context: Any,
    ) -> tuple:
        """Compile concatenation for the connection vendor."""
        quoted = [
            quote_selected_column(connection, self.query, field)
            for field in self.fields
        ]
        extra_context["row_limit"] = first_row_clause(connection)
        extra_context["name"] = connection.ops.quote_name(self.extra["name"])
        vendor = connection_vendor(connection)
        if vendor == "oracle":
            pieces = [f"TO_NCHAR({column})" for column in quoted]
            string_concat = f" || N{self.concat} || ".join(pieces)
        elif vendor in {"postgresql", "sqlite"}:
            string_concat = f" || {self.concat} || ".join(quoted)
        else:
            string_concat = f"CONCAT({', '.join(quoted)})"
        extra_context["string_concat"] = string_concat
        if self.default is None:
            extra_context["default"] = "NULL"
            return super().as_sql(
                compiler, connection, template=template, **extra_context
            )
        extra_context["default"] = _bound_default_sql(connection, self.default)
        sql, params = super().as_sql(
            compiler, connection, template=template, **extra_context
        )
        return sql, (self.default, *params)


class ExtractJsonSubquery(Subquery):
    """Return the first row's selected columns as one JSON object.

    Concatenated extracts do not escape their separators, so a stored value
    that contains them cannot be split reliably. This helper keeps the values
    structured. SQLite uses ``json_object``. Oracle uses ``JSON_OBJECT``.
    An empty queryset is SQL NULL.
    """

    template: ClassVar[str] = (
        "(SELECT json_object(%(pairs)s) FROM (%(subquery)s) %(name)s %(row_limit)s)"
    )
    _oracle_template: ClassVar[str] = (
        "(SELECT JSON_OBJECT(%(pairs)s NULL ON NULL RETURNING CLOB) "
        "FROM (%(subquery)s) %(name)s %(row_limit)s)"
    )
    output_field = JSONField()

    def __init__(
        self,
        queryset: QuerySet,
        output_field: Optional[Field] = None,
        *,
        fields: list,
        **extra: Any,
    ) -> None:
        """Initialize the JSON object extract.

        Args:
            queryset: Rows to read. The queryset is not modified.
            output_field: Result type. Defaults to JSON.
            fields: Selected column names. Each name becomes an object key.
            **extra: Template values. ``name`` defaults to ``_first_row_json``.
        """
        self.fields = list(fields)
        extra["name"] = extra.get("name", "_first_row_json")
        super().__init__(queryset, output_field or JSONField(), **extra)

    def as_sql(
        self,
        compiler: Any,
        connection: Any,
        template: Optional[str] = None,
        **extra_context: Any,
    ) -> tuple:
        """Compile a JSON object for SQLite or Oracle."""
        vendor = connection_vendor(connection)
        if vendor not in {"sqlite", "oracle"}:
            raise NotImplementedError(
                f"ExtractJsonSubquery is not available for database {vendor}"
            )
        pairs = []
        for field in self.fields:
            quoted = quote_selected_column(connection, self.query, field)
            key = field.replace("'", "''")
            if vendor == "oracle":
                pairs.append(f"'{key}' VALUE {quoted}")
            else:
                pairs.append(f"'{key}', {quoted}")
        extra_context["pairs"] = ", ".join(pairs)
        extra_context["name"] = connection.ops.quote_name(self.extra["name"])
        extra_context["row_limit"] = first_row_clause(connection)
        selected = self._oracle_template if vendor == "oracle" else template
        return super().as_sql(compiler, connection, template=selected, **extra_context)
