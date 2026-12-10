"""SQLite contracts for JSON extraction and elapsed-year expressions."""

from datetime import date, datetime, timedelta
from datetime import timezone as dt_timezone
from decimal import Decimal

import pytest
from django.conf import settings
from django.core.exceptions import FieldError
from django.db import connections
from django.utils import timezone
from django.db.models import (
    BooleanField,
    DateField,
    DateTimeField,
    DecimalField,
    DurationField,
    F,
    FloatField,
    IntegerField,
    JSONField,
)

from django_deep import DeepManager
from django_deep.functions import (
    JsonExtract,
    age_expr_from_date_expr,
    calendar_age_expr_from_date_expr,
    days_expr_from_date_expr,
)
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


@pytest.mark.django_db
def test_json_extract_qualifies_the_column_when_a_join_repeats_it():
    user = User.objects.create(username="ada")
    email = Email.objects.create(
        user=user,
        email="ada@example.com",
        metadata={"profile": {"name": "Ada"}},
    )
    Email.objects.create(
        user=user,
        email="other@example.com",
        metadata={"profile": {"name": "Other"}},
    )
    names = list(
        Email.objects.filter(pk=email.pk, user__user_to_emails__pk__isnull=False)
        .annotate(name=JsonExtract("metadata", "profile__name"))
        .values_list("name", flat=True)
    )
    assert names
    assert set(names) == {"Ada"}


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
        output_field=DurationField(),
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


@pytest.mark.django_db
def test_json_extract_reads_indexes_hyphenated_keys_and_related_fields():
    user = User.objects.create(username="ada")
    Email.objects.create(
        user=user,
        email="ada@example.com",
        metadata={
            "items": [{"email": "ada@example.com"}],
            "my-key": "dash",
            "amount": "2.50",
            "when": "2020-01-15T10:30:00",
            "profile": {"name": "Ada"},
        },
    )
    row = Email.objects.annotate(
        contact=JsonExtract("metadata", "items__0__email"),
        dashed=JsonExtract("metadata", "my-key"),
        json_amount=JsonExtract(
            "metadata",
            "amount",
            output_field=DecimalField(max_digits=10, decimal_places=2),
        ),
        when=JsonExtract("metadata", "when", output_field=DateTimeField()),
        profile=JsonExtract("metadata", "profile", output_field=JSONField()),
        via_expression=JsonExtract(F("metadata"), "profile__name"),
    ).get(email="ada@example.com")
    related = User.objects.annotate(
        name=JsonExtract("user_to_emails__metadata", "profile__name")
    ).get(pk=user.pk)

    assert row.contact == "ada@example.com"
    assert row.dashed == "dash"
    assert row.json_amount == Decimal("2.50")
    expected_when = datetime(2020, 1, 15, 10, 30)
    if settings.USE_TZ:
        expected_when = timezone.make_aware(expected_when, dt_timezone.utc)
    assert row.when == expected_when
    assert row.profile == {"name": "Ada"}
    assert row.via_expression == "Ada"
    assert related.name == "Ada"

    with pytest.raises(FieldError, match="Invalid JSON path"):
        JsonExtract("metadata", "items__0__email extra")


@pytest.mark.django_db
def test_days_and_calendar_age_are_distinct_from_approximate_years():
    user = User.objects.create(username="ada", date_at=date(2000, 6, 15))
    aged = User.objects.annotate(
        days=days_expr_from_date_expr(F("date_at"), reference=date(2000, 6, 25)),
        calendar=calendar_age_expr_from_date_expr(
            F("date_at"), reference=date(2020, 6, 14)
        ),
        anniversary=calendar_age_expr_from_date_expr(
            F("date_at"), reference=date(2020, 6, 15)
        ),
        approximate=age_expr_from_date_expr(F("date_at"), reference=date(2020, 6, 14)),
    ).get(pk=user.pk)
    assert aged.days == timedelta(days=10)
    assert aged.calendar == 19
    assert aged.anniversary == 20
    elapsed = (date(2020, 6, 14) - date(2000, 6, 15)).days / 365.25
    assert aged.approximate == pytest.approx(elapsed)


def test_age_rejects_a_non_date_reference():
    with pytest.raises(TypeError, match="date expression"):
        age_expr_from_date_expr("2000-01-01", reference="2020-01-01")
