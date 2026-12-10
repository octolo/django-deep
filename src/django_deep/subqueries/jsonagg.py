from typing import Any, ClassVar

from django.db.models import JSONField, QuerySet, Subquery

from django_deep.columns import selected_output_aliases, validate_identifier
from django_deep.vendor import connection_vendor


class JsonAggSubquery(Subquery):
    """Aggregate subquery rows as a JSON array of objects.

    On SQLite and Oracle each object uses the selected column names as keys.
    An empty queryset returns an empty array. Element order follows the
    queryset ``order_by`` when Oracle builds ``JSON_ARRAYAGG``, and a sliced
    queryset on SQLite. PostgreSQL and MySQL templates are experimental.
    """

    template: ClassVar[str] = (
        "(SELECT %(vendor_method)s AS %(name)s FROM (%(subquery)s) subquery)"
    )
    templates: ClassVar[dict] = {
        "postgresql": "json_agg(subquery)",
        "mysql": "JSON_ARRAYAGG(subquery)",
        "sqlite": "json_group_array(subquery)",
    }

    def __init__(self, queryset: QuerySet, **extra: Any) -> None:
        """Initialize the aggregate.

        Args:
            queryset: Rows to aggregate.
            **extra: Template values. ``name`` defaults to ``_json_data``.
        """
        extra["name"] = validate_identifier(
            extra.get("name", "_json_data"), kind="alias"
        )
        super().__init__(queryset, output_field=JSONField(), **extra)

    def as_sql(
        self,
        compiler: Any,
        connection: Any,
        template: str | None = None,
        **extra_context: Any,
    ) -> tuple:
        """Compile the aggregate with the vendor of ``connection``."""
        vendor = connection_vendor(connection)
        vendor_method: str | None
        if vendor == "sqlite":
            vendor_method = _sqlite_json_array(self.query, connection)
        elif vendor == "oracle":
            vendor_method = _oracle_json_array(self.query, connection)
        else:
            vendor_method = self.templates.get(vendor)
        if not vendor_method:
            raise NotImplementedError(
                f"JsonAggSubquery is not implemented for {vendor}"
            )
        extra_context["vendor_method"] = vendor_method
        extra_context["name"] = connection.ops.quote_name(self.extra["name"])
        return super().as_sql(
            compiler,
            connection,
            template=template,
            **extra_context,
        )


def _sqlite_json_array(query, connection) -> str:
    pairs = []
    for alias in selected_output_aliases(query, connection):
        key = alias.replace("'", "''")
        pairs.append(f"'{key}', {connection.ops.quote_name(alias)}")
    row = f"json_object({', '.join(pairs)})"
    return f"COALESCE(json_group_array({row}), json_array())"


def _oracle_json_array(query, connection) -> str:
    pairs = []
    for alias in selected_output_aliases(query, connection):
        key = alias.replace("'", "''")
        column = connection.ops.quote_name(alias)
        pairs.append(f"'{key}' VALUE {column}")
    row = "JSON_OBJECT(" + ", ".join(pairs) + " NULL ON NULL RETURNING CLOB)"
    order = _oracle_aggregate_order(query, connection)
    return (
        f"COALESCE(JSON_ARRAYAGG({row}{order} RETURNING CLOB), "
        "JSON_ARRAY(RETURNING CLOB))"
    )


def _oracle_aggregate_order(query, connection) -> str:
    """Return an ``ORDER BY`` clause for columns the queryset already sorts."""
    parts = []
    for item in getattr(query, "order_by", ()):
        if not isinstance(item, str):
            continue
        descending = item.startswith("-")
        name = item[1:] if descending else item
        column = connection.ops.quote_name(name)
        parts.append(f"{column} DESC" if descending else column)
    if not parts:
        return ""
    return " ORDER BY " + ", ".join(parts)
