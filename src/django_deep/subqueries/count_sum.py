from typing import Any, ClassVar, Optional

from django.db.models import (
    DecimalField,
    Field,
    FloatField,
    IntegerField,
    QuerySet,
    Subquery,
)

from django_deep.columns import find_field, quote_selected_column


class SumSubquery(Subquery):
    """Sum a selected column from a queryset.

    An empty queryset and a queryset whose values are all null both return 0.
    SQL ``SUM`` skips nulls. ``sum_field`` must be a selected column name or
    ``pk``. The numeric type follows the model field unless ``output_field``
    is passed.
    """

    template: ClassVar[str] = (
        "(SELECT COALESCE(SUM(%(sum_field)s), 0) FROM (%(subquery)s) %(name)s)"
    )

    def __init__(
        self,
        queryset: QuerySet,
        output_field: Optional[Field] = None,
        *,
        sum_field: str,
        **extra: Any,
    ) -> None:
        """Initialize the sum.

        Args:
            queryset: Rows to sum. The queryset is not modified.
            output_field: Result type. Inferred from ``sum_field`` when omitted.
            sum_field: Selected column name, or ``pk``.
            **extra: Template values. ``name`` defaults to ``_sum``.
        """
        self.sum_field = sum_field
        extra["name"] = extra.get("name", "_sum")
        super().__init__(
            queryset,
            output_field or _output_field_for_sum(queryset, sum_field),
            **extra,
        )

    def as_sql(self, compiler: Any, connection: Any, **extra_context: Any) -> tuple:
        """Compile the sum for ``connection``."""
        extra_context["sum_field"] = quote_selected_column(
            connection, self.query, self.sum_field
        )
        return super().as_sql(compiler, connection, **extra_context)


class CountSubquery(Subquery):
    """Count selected values from a queryset.

    The default ``count_field`` is ``pk``, resolved to the primary-key column.
    ``COUNT`` ignores nulls, so a nullable column counts only non-null values.
    An empty queryset returns 0.
    """

    template: ClassVar[str] = (
        "(SELECT COALESCE(COUNT(%(count_field)s), 0) FROM (%(subquery)s) %(name)s)"
    )
    output_field = IntegerField()

    def __init__(
        self,
        queryset: QuerySet,
        output_field: Optional[Field] = None,
        *,
        count_field: str = "pk",
        **extra: Any,
    ) -> None:
        """Initialize the count.

        Args:
            queryset: Rows to count. The queryset is not modified.
            output_field: Result type. Defaults to an integer.
            count_field: Selected column name, or ``pk``.
            **extra: Template values. ``name`` defaults to ``_count``.
        """
        self.count_field = count_field
        extra["name"] = extra.get("name", "_count")
        super().__init__(queryset, output_field, **extra)

    def as_sql(self, compiler: Any, connection: Any, **extra_context: Any) -> tuple:
        """Compile the count for ``connection``."""
        extra_context["count_field"] = quote_selected_column(
            connection, self.query, self.count_field
        )
        return super().as_sql(compiler, connection, **extra_context)


def _output_field_for_sum(queryset: QuerySet, sum_field: str) -> Field:
    field = find_field(queryset.model, sum_field)
    if isinstance(field, DecimalField):
        return DecimalField(
            max_digits=field.max_digits,
            decimal_places=field.decimal_places,
        )
    if isinstance(field, FloatField):
        return FloatField()
    return IntegerField()
