from typing import ClassVar

from django.db.models import DateField

from django_deep.functions.age import (
    AgeFromDate,
    age_expr_from_date_expr,
    calendar_age_expr_from_date_expr,
    days_expr_from_date_expr,
)
from django_deep.functions.jsonextract import JsonExtract

__all__ = [
    "AgeFromDate",
    "JsonExtract",
    "JsonExtractDate",
    "age_expr_from_date_expr",
    "calendar_age_expr_from_date_expr",
    "days_expr_from_date_expr",
]


class JsonExtractDate(JsonExtract):
    """Extract a JSON path and cast it to a date."""

    output_field = DateField()
    templates: ClassVar[dict[str, str]] = {
        "postgresql": "TO_DATE(%(json_field)s #>> '{%(data_path)s}', 'YYYY-MM-DD')",
        "mysql": (
            "CAST(JSON_UNQUOTE(JSON_EXTRACT(%(json_field)s, '%(data_path)s')) AS DATE)"
        ),
        "sqlite": "date(json_extract(%(json_field)s, '%(data_path)s'))",
        "oracle": (
            "TO_DATE(JSON_VALUE(%(json_field)s, '%(data_path)s'), 'YYYY-MM-DD')"
        ),
    }
