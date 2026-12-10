"""SQLite result shapes for JSON aggregation, concatenation, and array grouping."""

import pytest
from django.core.exceptions import FieldError
from django.db import connections
from django.db.models import OuterRef

from django_deep.subqueries import (
    ConcatValuesSubquery,
    JsonAggSubquery,
    MethodFromSubquery,
    split_concat,
)
from tests.testapp.models import Email, User


@pytest.mark.django_db
def test_json_agg_keeps_null_columns():
    user = User.objects.create(username="ada")
    Email.objects.create(user=user, email="ada@example.com", score=None)
    rows = (
        User.objects.annotate(
            emails=JsonAggSubquery(
                Email.objects.filter(user_id=OuterRef("pk"))
                .values("email", "score")
                .order_by("email")[:10]
            )
        )
        .get(pk=user.pk)
        .emails
    )
    assert rows == [{"email": "ada@example.com", "score": None}]


@pytest.mark.django_db
def test_concat_skips_null_rows_unless_a_numeric_replacement_is_set():
    user = User.objects.create(username="ada")
    Email.objects.create(user=user, email="a@example.com", score=None)
    Email.objects.create(user=user, email="b@example.com", score=2)
    inner = Email.objects.filter(user_id=OuterRef("pk")).order_by("email")[:10]
    skipped = (
        User.objects.annotate(
            packed=ConcatValuesSubquery(inner, fields=["email", "score"])
        )
        .get(pk=user.pk)
        .packed
    )
    replaced = (
        User.objects.annotate(
            packed=ConcatValuesSubquery(
                inner, fields=["email", "score"], null=["score"]
            )
        )
        .get(pk=user.pk)
        .packed
    )
    assert split_concat(skipped, ["email", "score"]) == [
        {"email": "b@example.com", "score": "2.0"}
    ]
    assert split_concat(replaced, ["email", "score"]) == [
        {"email": "a@example.com", "score": "0"},
        {"email": "b@example.com", "score": "2.0"},
    ]
    with pytest.raises(FieldError, match="numeric literal"):
        ConcatValuesSubquery(
            Email.objects.all(),
            fields=["score"],
            null=["score"],
            score_ifnull="nope",
        ).as_sql(
            Email.objects.all().query.get_compiler(using="default"),
            connections["default"],
        )


@pytest.mark.django_db
def test_method_from_groups_json_array_elements():
    ada = User.objects.create(username="ada")
    empty = User.objects.create(username="empty")
    Email.objects.create(
        user=ada, email="a@example.com", metadata=["red", "blue"], score=1.5
    )
    Email.objects.create(
        user=ada, email="b@example.com", metadata=["red", None], score=2.5
    )
    Email.objects.create(user=ada, email="c@example.com", metadata=None, score=9)
    counts = {
        row.username: row.groups
        for row in User.objects.annotate(
            groups=MethodFromSubquery(
                Email.objects.filter(user_id=OuterRef("pk")),
                agg_field="metadata",
                method="COUNT",
                method_field="id",
            )
        )
    }
    assert counts["ada"] == [
        {"value": None, "total": 1},
        {"value": "blue", "total": 1},
        {"value": "red", "total": 2},
    ]
    assert counts["empty"] == []

    sums = (
        User.objects.annotate(
            groups=MethodFromSubquery(
                Email.objects.filter(user_id=OuterRef("pk")),
                agg_field="metadata",
                method="SUM",
                method_field="score",
            )
        )
        .get(pk=ada.pk)
        .groups
    )
    assert sums == [
        {"value": None, "total": 2.5},
        {"value": "blue", "total": 1.5},
        {"value": "red", "total": 4.0},
    ]

    packed = (
        User.objects.annotate(
            groups=MethodFromSubquery(
                Email.objects.filter(user_id=OuterRef("pk")),
                agg_field="metadata",
                method="COUNT",
                method_field="id",
                mode="concat",
            )
        )
        .get(pk=ada.pk)
        .groups
    )
    assert split_concat(packed, ["value", "total"], int_fields=["total"]) == [
        {"value": "", "total": 1},
        {"value": "blue", "total": 1},
        {"value": "red", "total": 2},
    ]
    assert (
        User.objects.annotate(
            groups=MethodFromSubquery(
                Email.objects.filter(user_id=OuterRef("pk")),
                agg_field="metadata",
                mode="concat",
            )
        )
        .get(pk=empty.pk)
        .groups
        is None
    )


def test_method_from_rejects_a_non_numeric_null_replacement():
    subquery = MethodFromSubquery(Email.objects.none(), agg_field="metadata")
    with pytest.raises(FieldError, match="numeric literal"):
        subquery.ifnull("score", null=["score"], score_ifnull="nope")


def test_method_from_rejects_an_unknown_mode():
    with pytest.raises(FieldError, match="Invalid MethodFromSubquery mode"):
        MethodFromSubquery(Email.objects.none(), agg_field="metadata", mode="xml")
