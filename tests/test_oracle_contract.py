"""Oracle Database Free contract.

Collected only when ``DJANGO_DEEP_DATABASE=oracle``. The settings module must
be ``tests.settings_oracle``. These tests fail if the connection is SQLite.

``default`` and ``other`` are two users on one pluggable database. They are
not two database servers. On this Oracle release a text NULL is read back as
an empty string, because Django undoes Oracle's empty-string storage.
"""

import os
from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.conf import settings
from django.core.exceptions import FieldError
from django.db import connections
from django.db.models import (
    BooleanField,
    CharField,
    DateField,
    DecimalField,
    F,
    IntegerField,
    OuterRef,
    Value,
)

from django_deep.filters import DeepFilterManager, DeepStringFilter
from django_deep.functions import (
    JsonExtract,
    age_expr_from_date_expr,
    calendar_age_expr_from_date_expr,
    days_expr_from_date_expr,
)
from django_deep.subqueries import (
    AvgSubquery,
    ConcatValuesSubquery,
    CountSubquery,
    ExtractJsonSubquery,
    ExtractMultipleValuesSubquery,
    ExtractValueSubquery,
    JsonAggSubquery,
    MaxSubquery,
    MethodFromSubquery,
    MinSubquery,
    SumSubquery,
    split_concat,
)
from tests.testapp.models import Email, User

pytestmark = pytest.mark.django_db(databases=["default", "other"])


def test_oracle_driver_and_version():
    assert os.environ.get("DJANGO_DEEP_DATABASE") == "oracle"
    connection = connections["default"]
    other = connections["other"]
    assert connection.vendor == "oracle"
    assert other.vendor == "oracle"
    assert connection.settings_dict["ENGINE"] == "django.db.backends.oracle"
    assert settings.DATABASES["default"]["NAME"] == settings.DATABASES["other"]["NAME"]
    assert (
        settings.DATABASES["default"]["TEST"]["USER"]
        != settings.DATABASES["other"]["TEST"]["USER"]
    )
    assert connection.oracle_version[0] >= 23, connection.oracle_version
    assert connection.connection.thin is True


def _seed(alias):
    users = User.objects.using(alias)
    emails = Email.objects.using(alias)
    ada = users.create(username="ada", gender="")
    empty = users.create(username="empty")
    emails.create(
        user=ada,
        email="ada@example.com",
        amount=Decimal("1.00"),
        score=1.5,
        metadata={
            "profile": {"name": "Ada", "active": True},
            "count": 3,
            "amount": "1.25",
            "born": "2000-06-15",
            "items": [{"email": "ada@example.com"}],
            "my-key": "hyphen",
        },
    )
    emails.create(
        user=ada,
        email="zed@example.com",
        amount=Decimal("3.00"),
        score=0.5,
        metadata=None,
    )
    emails.create(
        user=ada,
        email="null@example.com",
        amount=None,
        score=None,
        metadata=None,
    )
    return ada, empty


def test_counts_sums_and_decimal_annotations():
    ada, empty = _seed("default")
    emails = Email.objects.filter(user_id=OuterRef("pk"))
    doubled = emails.annotate(doubled=F("amount") + F("amount"))
    stats = User.objects.annotate(
        email_count=CountSubquery(emails, count_field="id"),
        score_count=CountSubquery(emails, count_field="score"),
        amount_sum=SumSubquery(emails, sum_field="amount"),
        score_sum=SumSubquery(emails, sum_field="score"),
        doubled_sum=SumSubquery(doubled, sum_field="doubled"),
        distinct_amounts=CountSubquery(emails, count_field="amount", distinct=True),
        low=MinSubquery(emails, field="amount"),
        high=MaxSubquery(emails, field="amount"),
        mean=AvgSubquery(emails, field="amount"),
        empty_min=MinSubquery(
            emails.filter(email="missing@example.com"),
            field="amount",
            default=Decimal("0"),
        ),
    )
    ada_row = stats.get(pk=ada.pk)
    empty_row = stats.get(pk=empty.pk)
    assert ada_row.email_count == 3
    assert isinstance(ada_row.email_count, int)
    assert ada_row.score_count == 2
    assert empty_row.email_count == 0
    assert ada_row.amount_sum == Decimal("4.00")
    assert isinstance(ada_row.amount_sum, Decimal)
    assert empty_row.amount_sum == Decimal("0")
    assert ada_row.score_sum == pytest.approx(2.0)
    assert ada_row.doubled_sum == Decimal("8.00")
    assert isinstance(ada_row.doubled_sum, Decimal)
    assert ada_row.distinct_amounts == 2
    assert ada_row.low == Decimal("1.00")
    assert ada_row.high == Decimal("3.00")
    assert ada_row.mean == Decimal("2.00")
    assert empty_row.low is None
    assert ada_row.empty_min == Decimal("0")


def test_extract_orders_limits_and_binds_defaults():
    ada, empty = _seed("default")
    emails = Email.objects.filter(user_id=OuterRef("pk"))
    labeled = emails.annotate(label=Value("row", output_field=CharField()))
    rows = User.objects.annotate(
        first_email=ExtractValueSubquery(
            emails.order_by("email")[:1],
            field="email",
            output_field=CharField(),
        ),
        null_amount=ExtractValueSubquery(
            emails.filter(email="null@example.com").order_by("pk")[:1],
            field="amount",
            default=Decimal("0"),
            output_field=DecimalField(max_digits=10, decimal_places=2),
        ),
        missing=ExtractValueSubquery(
            emails.filter(email="missing@example.com").order_by("pk")[:1],
            field="email",
            default="fallback",
            output_field=CharField(),
        ),
        packed=ExtractMultipleValuesSubquery(
            labeled.order_by("email")[:1],
            fields=["email", "label"],
        ),
    )
    ada_row = rows.get(pk=ada.pk)
    empty_row = rows.get(pk=empty.pk)
    assert ada_row.first_email == "ada@example.com"
    assert ada_row.null_amount == Decimal("0")
    assert ada_row.missing == ""
    assert ada_row.packed == "ada@example.com(::)row"
    assert empty_row.first_email == ""
    sql = str(
        User.objects.annotate(
            first_email=ExtractValueSubquery(
                emails.order_by("email")[:1],
                field="email",
                output_field=CharField(),
            )
        ).query
    )
    assert "FETCH FIRST 1 ROW ONLY" in sql
    assert "LIMIT 1" not in sql


def test_json_paths_dates_and_age():
    ada, _empty = _seed("default")
    row = (
        Email.objects.filter(email="ada@example.com")
        .annotate(
            profile_name=JsonExtract(
                "metadata", "profile__name", output_field=CharField()
            ),
            active=JsonExtract(
                "metadata", "profile__active", output_field=BooleanField()
            ),
            count=JsonExtract("metadata", "count", output_field=IntegerField()),
            born=JsonExtract("metadata", "born", output_field=DateField()),
            item_email=JsonExtract(
                "metadata", "items__0__email", output_field=CharField()
            ),
            hyphen=JsonExtract("metadata", "my-key", output_field=CharField()),
            missing=JsonExtract("metadata", "missing", output_field=CharField()),
            missing_count=JsonExtract(
                "metadata", "missing", output_field=IntegerField()
            ),
            json_amount=JsonExtract(
                "metadata",
                "amount",
                output_field=DecimalField(max_digits=10, decimal_places=2),
            ),
        )
        .get()
    )
    assert row.profile_name == "Ada"
    assert row.count == 3
    assert isinstance(row.count, int)
    assert row.item_email == "ada@example.com"
    assert row.hyphen == "hyphen"
    assert row.missing == ""
    assert row.missing_count is None
    assert row.json_amount == Decimal("1.25")
    assert row.born == date(2000, 6, 15)
    assert row.active is True

    joined = (
        User.objects.filter(user_to_emails__email="ada@example.com")
        .annotate(
            profile_name=JsonExtract(
                "user_to_emails__metadata",
                "profile__name",
                output_field=CharField(),
            )
        )
        .get(pk=ada.pk)
    )
    assert joined.profile_name == "Ada"

    aged = User.objects.annotate(
        years=age_expr_from_date_expr(Value(date(2000, 1, 1)), date(2020, 1, 1)),
        days=days_expr_from_date_expr(Value(date(2000, 6, 15)), date(2000, 6, 25)),
        before=calendar_age_expr_from_date_expr(
            Value(date(2000, 6, 15)), date(2020, 6, 14)
        ),
        on_day=calendar_age_expr_from_date_expr(
            Value(date(2000, 6, 15)), date(2020, 6, 15)
        ),
    ).get(pk=ada.pk)
    assert aged.years == pytest.approx(20.0)
    assert aged.days == timedelta(days=10)
    assert aged.before == 19
    assert aged.on_day == 20


def test_filters_empty_string_and_other_alias():
    _seed("default")
    ada = User.objects.get(username="ada")
    ada.refresh_from_db()
    assert ada.gender == ""
    matched = DeepFilterManager(
        filters=[DeepStringFilter(field="username", value="")]
    ).apply_filters(User.objects.all(), {"username": "ada"})
    assert list(matched.values_list("username", flat=True)) == ["ada"]

    other_user = User.objects.using("other").create(username="other-ada")
    assert User.objects.using("other").count() == 1
    assert other_user.username == "other-ada"
    assert not User.objects.filter(username="other-ada").exists()
    other_count = (
        User.objects.using("other")
        .annotate(
            email_count=CountSubquery(
                Email.objects.using("other").filter(user_id=OuterRef("pk")),
                count_field="id",
            )
        )
        .get(pk=other_user.pk)
        .email_count
    )
    assert other_count == 0


def test_json_concat_extract_and_array_grouping():
    """Oracle equivalents of the four helpers that SQLite already returns."""
    ada, empty = _seed("default")
    Email.objects.filter(email="ada@example.com").update(metadata=["red", "blue"])
    Email.objects.filter(email="zed@example.com").update(
        metadata=["red", None], score=2.5
    )
    emails = Email.objects.filter(user_id=OuterRef("pk"))
    packed = {
        row.username: row.emails
        for row in User.objects.annotate(
            emails=JsonAggSubquery(emails.values("email").order_by("email")[:10])
        )
    }
    assert packed["ada"] == [
        {"email": "ada@example.com"},
        {"email": "null@example.com"},
        {"email": "zed@example.com"},
    ]
    assert packed["empty"] == []

    first = (
        User.objects.annotate(
            row=ExtractJsonSubquery(
                emails.order_by("email")[:1],
                fields=["email"],
            )
        )
        .get(pk=ada.pk)
        .row
    )
    assert first == {"email": "ada@example.com"}
    assert (
        User.objects.annotate(
            row=ExtractJsonSubquery(emails.order_by("email")[:1], fields=["email"])
        )
        .get(pk=empty.pk)
        .row
        is None
    )

    concatenated = {
        row.username: row.packed
        for row in User.objects.annotate(
            packed=ConcatValuesSubquery(
                emails.order_by("email")[:10],
                fields=["email"],
            )
        )
    }
    assert concatenated["ada"] == (
        "ada@example.com:)(:null@example.com:)(:zed@example.com"
    )
    assert concatenated["empty"] == ""

    groups = (
        User.objects.annotate(
            groups=MethodFromSubquery(
                emails,
                agg_field="metadata",
                method="COUNT",
                method_field="id",
            )
        )
        .get(pk=ada.pk)
        .groups
    )
    assert groups == [
        {"value": None, "total": 1},
        {"value": "blue", "total": 1},
        {"value": "red", "total": 2},
    ]
    assert (
        User.objects.annotate(
            groups=MethodFromSubquery(emails, agg_field="metadata", method="COUNT")
        )
        .get(pk=empty.pk)
        .groups
        == []
    )
    packed_groups = (
        User.objects.annotate(
            groups=MethodFromSubquery(
                emails,
                agg_field="metadata",
                method="COUNT",
                method_field="id",
                mode="concat",
            )
        )
        .get(pk=ada.pk)
        .groups
    )
    assert split_concat(packed_groups, ["value", "total"], int_fields=["total"]) == [
        {"value": "", "total": 1},
        {"value": "blue", "total": 1},
        {"value": "red", "total": 2},
    ]
    assert (
        User.objects.annotate(
            groups=MethodFromSubquery(emails, agg_field="metadata", mode="concat")
        )
        .get(pk=empty.pk)
        .groups
        == ""
    )
    with pytest.raises(FieldError, match="Invalid column"):
        User.objects.annotate(
            bad=ExtractValueSubquery(
                Email.objects.all(),
                field="email;drop",
                output_field=CharField(),
            )
        ).get(pk=ada.pk)
    with pytest.raises(FieldError, match="Invalid JSON path"):
        JsonExtract("metadata", "profile__name'")
