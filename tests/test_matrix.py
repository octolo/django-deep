"""Value contract for every database advertised by the test settings.

The settings advertise SQLite twice: ``default`` and ``other``. PostgreSQL,
MySQL, and Oracle are not part of this matrix. The Oracle contract lives in
``tests/test_oracle_contract.py`` and is collected only when
``DJANGO_DEEP_DATABASE=oracle``.
"""

from decimal import Decimal

import pytest
from django.conf import settings
from django.core.exceptions import FieldError
from django.db.models import BooleanField, CharField, IntegerField, OuterRef

from django_deep.functions import JsonExtract
from django_deep.subqueries import (
    CountSubquery,
    ExtractValueSubquery,
    JsonAggSubquery,
    MethodFromSubquery,
    SumSubquery,
)
from tests.testapp.models import Email, User

SQLITE = "django.db.backends.sqlite3"


def test_advertised_databases_are_sqlite_aliases():
    engines = {alias: config["ENGINE"] for alias, config in settings.DATABASES.items()}
    assert engines == {"default": SQLITE, "other": SQLITE}


@pytest.mark.django_db(databases=["default", "other"])
@pytest.mark.parametrize("alias", ["default", "other"])
def test_sqlite_alias_returns_the_documented_values(alias):
    users = User.objects.using(alias)
    emails = Email.objects.using(alias)
    ada = users.create(username="ada")
    empty = users.create(username="empty")
    emails.create(
        user=ada,
        email="ada@example.com",
        amount=Decimal("10.50"),
        score=1.5,
        metadata={"profile": {"name": "Ada", "active": True}, "count": 3},
    )
    emails.create(
        user=ada,
        email="ada-null@example.com",
        amount=None,
        score=None,
        metadata=None,
    )

    row = users.annotate(
        email_count=CountSubquery(
            emails.filter(user_id=OuterRef("pk")),
            count_field="id",
        ),
        amount_sum=SumSubquery(
            emails.filter(user_id=OuterRef("pk")),
            sum_field="amount",
        ),
        score_sum=SumSubquery(
            emails.filter(user_id=OuterRef("pk")),
            sum_field="score",
        ),
        first_email=ExtractValueSubquery(
            emails.filter(user_id=OuterRef("pk")).order_by("pk"),
            field="email",
            output_field=CharField(),
        ),
        packed=JsonAggSubquery(
            emails.filter(user_id=OuterRef("pk")).values("email").order_by("email")[:10]
        ),
    ).get(pk=ada.pk)

    assert row.email_count == 2
    assert isinstance(row.email_count, int)
    assert row.amount_sum == Decimal("10.50")
    assert isinstance(row.amount_sum, Decimal)
    assert row.score_sum == pytest.approx(1.5)
    assert isinstance(row.score_sum, float)
    assert row.first_email == "ada@example.com"
    assert row.packed == [
        {"email": "ada-null@example.com"},
        {"email": "ada@example.com"},
    ]

    tagged = users.create(username="tagged")
    emails.create(user=tagged, email="tagged@example.com", metadata=["red"])
    grouped = users.annotate(
        groups=MethodFromSubquery(
            emails.filter(user_id=OuterRef("pk")),
            agg_field="metadata",
            method="COUNT",
            method_field="id",
        )
    )
    assert grouped.get(pk=tagged.pk).groups == [{"value": "red", "total": 1}]
    assert grouped.get(pk=empty.pk).groups == []

    empty_row = users.annotate(
        email_count=CountSubquery(emails.filter(user_id=OuterRef("pk"))),
        amount_sum=SumSubquery(
            emails.filter(user_id=OuterRef("pk")),
            sum_field="amount",
        ),
        packed=JsonAggSubquery(emails.filter(user_id=OuterRef("pk")).values("email")),
    ).get(pk=empty.pk)
    assert empty_row.email_count == 0
    assert empty_row.amount_sum == Decimal("0")
    assert isinstance(empty_row.amount_sum, Decimal)
    assert empty_row.packed == []

    extracted = emails.annotate(
        name=JsonExtract("metadata", "profile__name"),
        active=JsonExtract("metadata", "profile__active", output_field=BooleanField()),
        count=JsonExtract("metadata", "count", output_field=IntegerField()),
        missing=JsonExtract("metadata", "profile__missing"),
    ).get(email="ada@example.com")
    assert extracted.name == "Ada"
    assert extracted.active is True
    assert extracted.count == 3
    assert isinstance(extracted.count, int)
    assert extracted.missing is None

    with pytest.raises(FieldError):
        users.annotate(
            total=SumSubquery(
                emails.filter(user_id=OuterRef("pk")),
                sum_field="id;drop",
            )
        ).get(pk=ada.pk)
