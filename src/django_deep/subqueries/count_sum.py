from typing import Any, ClassVar, Optional

from django.core.exceptions import FieldError
from django.db.models import (
    DateField,
    DateTimeField,
    DecimalField,
    Field,
    FloatField,
    IntegerField,
    QuerySet,
    Subquery,
)

from decimal import Decimal

from django_deep.columns import find_field, numeric_literal, quote_selected_column


class SumSubquery(Subquery):
    """Sum a selected column from a queryset.

    An empty queryset and a queryset whose values are all null both return 0.
    SQL ``SUM`` skips nulls. ``sum_field`` must be a selected column name or
    ``pk``. The numeric type follows that annotation's output field, or the
    model field when the name is not an annotation, unless ``output_field``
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
        distinct: bool = False,
        **extra: Any,
    ) -> None:
        """Initialize the sum.

        Args:
            queryset: Rows to sum. The queryset is not modified.
            output_field: Result type. Inferred from ``sum_field`` when omitted.
            sum_field: Selected column name, an annotation name, or ``pk``.
            distinct: When true, sum each distinct value once.
            **extra: Template values. ``name`` defaults to ``_sum``.
        """
        self.sum_field = sum_field
        self.distinct = distinct
        extra["name"] = extra.get("name", "_sum")
        super().__init__(
            queryset,
            output_field or _output_field_for_sum(queryset, sum_field),
            **extra,
        )

    def as_sql(self, compiler: Any, connection: Any, **extra_context: Any) -> tuple:
        """Compile the sum for ``connection``."""
        column = quote_selected_column(connection, self.query, self.sum_field)
        extra_context["sum_field"] = f"DISTINCT {column}" if self.distinct else column
        extra_context["name"] = connection.ops.quote_name(self.extra["name"])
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
        distinct: bool = False,
        **extra: Any,
    ) -> None:
        """Initialize the count.

        Args:
            queryset: Rows to count. The queryset is not modified.
            output_field: Result type. Defaults to an integer.
            count_field: Selected column name, or ``pk``.
            distinct: When true, count each distinct value once.
            **extra: Template values. ``name`` defaults to ``_count``.
        """
        self.count_field = count_field
        self.distinct = distinct
        extra["name"] = extra.get("name", "_count")
        super().__init__(queryset, output_field, **extra)

    def as_sql(self, compiler: Any, connection: Any, **extra_context: Any) -> tuple:
        """Compile the count for ``connection``."""
        column = quote_selected_column(connection, self.query, self.count_field)
        extra_context["count_field"] = f"DISTINCT {column}" if self.distinct else column
        extra_context["name"] = connection.ops.quote_name(self.extra["name"])
        return super().as_sql(compiler, connection, **extra_context)


def _output_field_for_sum(queryset: QuerySet, sum_field: str) -> Field:
    return _clone_output(_sum_source_output(queryset, sum_field), "SUM")


def _sum_source_output(queryset: QuerySet, sum_field: str) -> Field | None:
    """Return the annotation output, or the model field, that ``sum_field`` names."""
    annotation = queryset.query.annotations.get(sum_field)
    if annotation is not None:
        return annotation.output_field
    return find_field(queryset.model, sum_field)


def _numeric_default(value: Any) -> str:
    """Return ``value`` as a numeric SQL literal."""
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        raise FieldError("default must be a number.")
    text = format(value, "f") if isinstance(value, Decimal) else str(value)
    return numeric_literal(text, "default")


def _clone_output(source: Field | None, function: str) -> Field:
    """Return the result type of ``function`` over ``source``."""
    if function == "AVG":
        if isinstance(source, DecimalField):
            return DecimalField(
                max_digits=source.max_digits,
                decimal_places=source.decimal_places,
            )
        return FloatField()
    if isinstance(source, DecimalField):
        return DecimalField(
            max_digits=source.max_digits,
            decimal_places=source.decimal_places,
        )
    if isinstance(source, FloatField):
        return FloatField()
    if isinstance(source, DateTimeField):
        return DateTimeField()
    if isinstance(source, DateField):
        return DateField()
    return IntegerField()


class _ColumnAggregateSubquery(Subquery):
    """MIN, MAX, or AVG of one selected column.

    An empty queryset returns SQL NULL. ``default`` is a bound parameter used
    instead, via ``COALESCE``. ``field`` may be a model column, ``pk``, or an
    annotation. ``distinct`` folds duplicate values before the aggregate.
    """

    function = "MIN"
    template: ClassVar[str] = (
        "(SELECT %(function)s(%(field)s) FROM (%(subquery)s) %(name)s)"
    )
    _default_template: ClassVar[str] = (
        "(SELECT COALESCE(%(function)s(%(field)s), %(default)s) "
        "FROM (%(subquery)s) %(name)s)"
    )

    def __init__(
        self,
        queryset: QuerySet,
        output_field: Optional[Field] = None,
        *,
        field: str,
        distinct: bool = False,
        default: Any = None,
        **extra: Any,
    ) -> None:
        self.field_name = field
        self.distinct = distinct
        self.default_value = default
        extra["name"] = extra.get("name", f"_{self.function.lower()}")
        extra["function"] = self.function
        inferred = _clone_output(_sum_source_output(queryset, field), self.function)
        super().__init__(
            queryset,
            output_field or inferred,
            **extra,
        )

    def as_sql(self, compiler: Any, connection: Any, **extra_context: Any) -> tuple:
        column = quote_selected_column(connection, self.query, self.field_name)
        extra_context["field"] = f"DISTINCT {column}" if self.distinct else column
        extra_context["function"] = self.function
        extra_context["name"] = connection.ops.quote_name(self.extra["name"])
        if self.default_value is None:
            return super().as_sql(compiler, connection, **extra_context)
        extra_context["default"] = _numeric_default(self.default_value)
        return super().as_sql(
            compiler,
            connection,
            template=self._default_template,
            **extra_context,
        )


class MinSubquery(_ColumnAggregateSubquery):
    """Minimum of a selected column. An empty queryset is SQL NULL."""

    function = "MIN"


class MaxSubquery(_ColumnAggregateSubquery):
    """Maximum of a selected column. An empty queryset is SQL NULL."""

    function = "MAX"


class AvgSubquery(_ColumnAggregateSubquery):
    """Average of a selected column.

    Integer sources return a float. Decimal sources keep a decimal output.
    An empty queryset is SQL NULL.
    """

    function = "AVG"
