from typing import Any, ClassVar, Optional

from django.conf import settings
from django.db.models import CharField, Field, QuerySet, Subquery

from django_deep.columns import quote_selected_column
from django_deep.vendor import connection_vendor


concat_symbol = getattr(settings, "CONCAT_SYMBOL", "(::)")


class ExtractValueSubquery(Subquery):
    """Extract one column from the first row of a queryset.

    ``field`` is a selected column name or ``pk``. ``default`` is a bound
    parameter and applies when a row exists and the column is null. An empty
    queryset still yields SQL NULL. Order the queryset, and slice it when the
    database would otherwise drop ``ORDER BY``, to choose the row.
    """

    template: ClassVar[str] = (
        "(SELECT COALESCE(%(field)s, %(default)s) FROM (%(subquery)s) %(name)s LIMIT 1)"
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
        extra_context["field"] = quote_selected_column(
            connection, self.query, self.column_name
        )
        if self.default is None:
            extra_context["default"] = "NULL"
            return super().as_sql(
                compiler, connection, template=template, **extra_context
            )
        extra_context["default"] = "%s"
        sql, params = super().as_sql(
            compiler, connection, template=template, **extra_context
        )
        return sql, (self.default, *params)


class ExtractMultipleValuesSubquery(Subquery):
    """Concatenate several columns from the first row of a queryset.

    Field names are selected columns. SQLite and PostgreSQL join them with
    ``||``. Other vendors use ``CONCAT``. The default is a bound parameter and
    applies only when a row exists and the concatenation is null.
    """

    template: ClassVar[str] = (
        "(SELECT COALESCE(%(string_concat)s, %(default)s) "
        "FROM (%(subquery)s) %(name)s LIMIT 1)"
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
        if connection_vendor(connection) in {"postgresql", "sqlite"}:
            string_concat = f" || {self.concat} || ".join(quoted)
        else:
            string_concat = f"CONCAT({', '.join(quoted)})"
        extra_context["string_concat"] = string_concat
        if self.default is None:
            extra_context["default"] = "NULL"
            return super().as_sql(
                compiler, connection, template=template, **extra_context
            )
        extra_context["default"] = "%s"
        sql, params = super().as_sql(
            compiler, connection, template=template, **extra_context
        )
        return sql, (self.default, *params)
