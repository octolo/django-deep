"""SQLite contracts for JSON extraction and elapsed-year expressions."""

from datetime import date

import pytest
from django.core.exceptions import FieldError
from django.db import connections
from django.db.models import (
    BooleanField,
    DateField,
    DecimalField,
    F,
    FloatField,
    IntegerField,
)

from django_deep import DeepManager
from django_deep.functions import JsonExtract, age_expr_from_date_expr
from django_deep.subqueries import JsonExtractDate
from tests.testapp.models import Email, User


@pytest.mark.django_db
def test_json_extract_returns_text_date_boolean_integer_and_float():
    user = User.objects.create(username="ada")
    email = Email.objects.create(
        user=user,
        email="ada@example.com",
        metadata={
            "profile": {
                "name": "Ada",
                "active": True,
                "retired": False,
                "score": 1.5,
            },
            "born": "2020-01-15",
            "count": 3,
        },
    )
    row = Email.objects.annotate(
        name=JsonExtract("metadata", "profile__name"),
        born=JsonExtract("metadata", "born", output_field=DateField()),
        born_helper=JsonExtractDate("metadata", "born"),
        active=JsonExtract("metadata", "profile__active", output_field=BooleanField()),
        retired=JsonExtract(
            "metadata", "profile__retired", output_field=BooleanField()
        ),
        count=DeepManager().get_json_extract(
            "metadata", "count", output_field=IntegerField()
        ),
        json_score=JsonExtract("metadata", "profile__score", output_field=FloatField()),
        missing=JsonExtract(
            "metadata", "profile__missing", output_field=IntegerField()
        ),
    ).get(pk=email.pk)

    assert row.name == "Ada"
    assert row.born == date(2020, 1, 15)
    assert row.born_helper == date(2020, 1, 15)
    assert row.active is True
    assert row.retired is False
    assert row.count == 3
    assert isinstance(row.count, int)
    assert row.json_score == pytest.approx(1.5)
    assert isinstance(row.json_score, float)
    assert row.missing is None


def test_json_extract_rejects_unchecked_field_names_and_paths():
    with pytest.raises(FieldError, match="Invalid column name"):
        JsonExtract("metadata;drop", "profile__name")
    with pytest.raises(FieldError, match="Invalid JSON path"):
        JsonExtract("metadata", "profile__name' OR 1=1")
    with pytest.raises(FieldError, match="Invalid JSON path"):
        JsonExtract("metadata", "")


@pytest.mark.django_db
def test_json_extract_rejects_an_unsupported_output_field():
    expression = JsonExtract(
        "metadata",
        "count",
        output_field=DecimalField(max_digits=4, decimal_places=1),
    )
    compiler = Email.objects.all().query.get_compiler(using="default")
    with pytest.raises(FieldError, match="does not support"):
        expression.as_sql(compiler, connections["default"])


@pytest.mark.django_db
def test_age_uses_a_reference_date_and_the_database_current_date():
    user = User.objects.create(username="ada", date_at=date(2000, 1, 1))
    exact = User.objects.annotate(
        years=age_expr_from_date_expr(date(2000, 1, 1), reference=date(2020, 1, 1))
    ).get(pk=user.pk)
    assert exact.years == pytest.approx(20.0)

    from_field = User.objects.annotate(
        years=age_expr_from_date_expr(F("date_at"), reference=date(2020, 1, 1))
    ).get(pk=user.pk)
    assert from_field.years == pytest.approx(20.0)

    current = User.objects.annotate(
        years=age_expr_from_date_expr(date(2000, 1, 1))
    ).get(pk=user.pk)
    assert isinstance(current.years, float)
    assert current.years > 20


def test_age_rejects_a_non_date_reference():
    with pytest.raises(TypeError, match="date expression"):
        age_expr_from_date_expr("2000-01-01", reference="2020-01-01")
