from typing import Any, ClassVar

from django.db.models import JSONField, QuerySet, Subquery

from django_deep.columns import selected_output_aliases, validate_identifier
from django_deep.vendor import connection_vendor


class JsonAggSubquery(Subquery):
    """Aggregate subquery rows as a JSON array of objects.

    On SQLite each object uses the selected column names as keys. An empty
    queryset returns an empty array. Element order follows the queryset when
    that queryset is sliced, which keeps the ``ORDER BY`` in the inner SQL.
    Templates for vendors other than SQLite are experimental.
    """

    template: ClassVar[str] = (
        "(SELECT %(vendor_method)s AS %(name)s FROM (%(subquery)s) subquery)"
    )
    templates: ClassVar[dict] = {
        "postgresql": "json_agg(subquery)",
        "mysql": "JSON_ARRAYAGG(subquery)",
        "sqlite": "json_group_array(subquery)",
        "oracle": "JSON_ARRAYAGG(subquery)",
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
