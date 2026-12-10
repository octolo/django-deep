"""Elapsed time between a date expression and a reference date.

``age_expr_from_date_expr`` is approximate years, ``(reference - date) /
365.25``. ``days_expr_from_date_expr`` is the day count. ``calendar_age`` is
the number of anniversaries reached, not the 365.25 approximation.
"""

from datetime import date, datetime
from typing import Any

from django.db.models import (
    Case,
    DateField,
    DurationField,
    Expression,
    ExpressionWrapper,
    FloatField,
    IntegerField,
    Value,
    When,
)
from django.db.models.functions import (
    ExtractDay,
    ExtractMonth,
    ExtractYear,
    Now,
    TruncDate,
)
from django.db.models.lookups import LessThan

from django_deep.vendor import connection_vendor

_AGE_SQL: dict[str, str] = {
    "sqlite": "((julianday({reference}) - julianday({date})) / 365.25)",
    "postgresql": "(EXTRACT(EPOCH FROM AGE({reference}, {date})) / 86400.0 / 365.25)",
    "mysql": "(DATEDIFF({reference}, {date}) / 365.25)",
    "oracle": "(({reference} - {date}) / 365.25)",
}
_CURRENT_DATE_SQL: dict[str, str] = {
    "sqlite": "'now'",
    "postgresql": "CURRENT_DATE",
    "mysql": "CURDATE()",
    "oracle": "CURRENT_DATE",
}


class AgeFromDate(Expression):
    """Approximate elapsed years from ``date_expr`` to a reference date.

    The result is ``(reference - date) / 365.25``. It is not a calendar age:
    use ``calendar_age_expr_from_date_expr`` for anniversaries and
    ``days_expr_from_date_expr`` for a day count. When ``reference`` is
    omitted, the database current date is used. Vendor SQL comes from
    ``_AGE_SQL`` and is chosen from the connection that compiles the query.
    """

    def __init__(self, date_expr: Any, reference: Any = None) -> None:
        super().__init__(output_field=FloatField())
        self.date_expr = date_expr
        self.reference = reference

    def get_source_expressions(self) -> list[Any]:
        if self.reference is None:
            return [self.date_expr]
        return [self.date_expr, self.reference]

    def set_source_expressions(self, exprs: list[Any]) -> None:
        self.date_expr = exprs[0]
        if len(exprs) > 1:
            self.reference = exprs[1]

    def as_sql(self, compiler: Any, connection: Any, **extra_context: Any) -> tuple:
        """Compile elapsed years for ``connection``'s vendor."""
        del extra_context
        vendor = connection_vendor(connection)
        template = _AGE_SQL.get(vendor)
        if template is None:
            raise NotImplementedError(f"Age calculation not supported for {vendor}")
        date_sql, date_params = compiler.compile(self.date_expr)
        if self.reference is None:
            reference_sql = _CURRENT_DATE_SQL[vendor]
            reference_params: tuple = ()
        else:
            reference_sql, reference_params = compiler.compile(self.reference)
        sql = template.replace("{reference}", reference_sql).replace("{date}", date_sql)
        return sql, (*reference_params, *date_params)


def age_expr_from_date_expr(date_expr: Any, reference: Any = None) -> AgeFromDate:
    """Return approximate years from ``date_expr`` to ``reference``.

    The divisor is 365.25. This is not the number of anniversaries. ``date_expr``
    and ``reference`` accept a Django expression or a ``datetime.date``. A
    missing reference uses the database current date.

    Args:
        date_expr: Start date.
        reference: End date. Defaults to the database current date.

    Returns:
        Expression that compiles to a float number of approximate years.
    """
    return AgeFromDate(_as_date_expression(date_expr), _as_date_expression(reference))


def days_expr_from_date_expr(
    date_expr: Any, reference: Any = None
) -> ExpressionWrapper:
    """Return the number of days from ``date_expr`` to ``reference``.

    The result is a duration. A missing reference is the database current date.
    """
    return ExpressionWrapper(
        _reference_or_today(reference) - _as_date_expression(date_expr),
        output_field=DurationField(),
    )


def calendar_age_expr_from_date_expr(
    date_expr: Any, reference: Any = None
) -> ExpressionWrapper:
    """Return how many anniversaries of ``date_expr`` have been reached.

    The year difference is reduced by one when ``reference`` falls before the
    anniversary. A missing reference is the database current date.
    """
    start = _as_date_expression(date_expr)
    end = _reference_or_today(reference)
    years = ExtractYear(end) - ExtractYear(start)
    end_key = ExtractMonth(end) * Value(100) + ExtractDay(end)
    start_key = ExtractMonth(start) * Value(100) + ExtractDay(start)
    before_anniversary = Case(
        When(LessThan(end_key, start_key), then=Value(1)),
        default=Value(0),
        output_field=IntegerField(),
    )
    return ExpressionWrapper(years - before_anniversary, output_field=IntegerField())


def _reference_or_today(reference: Any) -> Any:
    if reference is None:
        return TruncDate(Now())
    return _as_date_expression(reference)


def _as_date_expression(value: Any) -> Any:
    if value is None or hasattr(value, "resolve_expression"):
        return value
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        return Value(value, output_field=DateField())
    raise TypeError("A date expression or datetime.date is required.")
