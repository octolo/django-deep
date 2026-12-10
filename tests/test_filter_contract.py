"""Allowlist, conversion, negation, and parser grammar for dynamic filters."""

import pytest
from django.core.exceptions import FieldError, PermissionDenied, ValidationError
from django.db.models import Q

from django_deep import DeepParser
from django_deep.filters import (
    DeepBooleanFilter,
    DeepDecimalFilter,
    DeepFilterManager,
    DeepIntegerFilter,
    DeepStringFilter,
    FilterAllowlist,
)
from tests.testapp.models import User


class _UsernameFilter:
    id = "username"
    param = "username"

    def sql(self, request_params, params):
        return Q(username=params["username"])


@pytest.mark.django_db
def test_filter_manager_allowlist_negation_and_mandatory():
    User.objects.create(username="ada")
    User.objects.create(username="byron")
    allowlist = FilterAllowlist({"username": {"exact"}}, ordering=["username"])
    manager = DeepFilterManager(
        filters=[DeepStringFilter(field="username", value="")],
        mandatory_filters=["username"],
        allowlist=allowlist,
    )
    with pytest.raises(PermissionDenied, match="username"):
        manager.apply_filters(User.objects.all(), {})

    matched = manager.apply_filters(User.objects.all(), {"username": "ada"})
    assert list(matched.values_list("username", flat=True)) == ["ada"]

    negated = manager.apply_filters(User.objects.all(), {"username": "-=ada"})
    assert list(negated.values_list("username", flat=True)) == ["byron"]

    untouched = DeepFilterManager(
        filters=[DeepStringFilter(field="username", value="")]
    ).apply_filters(User.objects.all(), {"username": ""})
    assert untouched.count() == 2

    with pytest.raises(FieldError, match="not allowed"):
        DeepFilterManager(
            filters=[DeepStringFilter(field="email", value="")],
            allowlist=allowlist,
        )


@pytest.mark.django_db
def test_typed_filters_reject_invalid_values():
    with pytest.raises(ValidationError, match="boolean"):
        DeepBooleanFilter(field="is_active", value="maybe").filter()
    assert DeepBooleanFilter(field="is_active", value="yes").get_value() is True
    assert DeepBooleanFilter(field="is_active", value="0").get_value() is False
    assert DeepBooleanFilter(field="is_active", value="").get_value() is None

    with pytest.raises(ValidationError, match="integer"):
        DeepIntegerFilter(field="nb_users", value="nope").filter()
    assert DeepIntegerFilter(field="nb_users", value="4").get_value() == 4

    with pytest.raises(ValidationError, match="decimal"):
        DeepDecimalFilter(field="amount", value="nope").filter()


@pytest.mark.django_db
def test_parser_grammar_allowlist_and_unknown_filter():
    User.objects.create(username="ada")
    User.objects.create(username="byron")
    allowlist = FilterAllowlist({"username": {"exact"}}, ordering=["username"])
    parser = DeepParser(
        User.objects.all(),
        params={"i": "f(username,ada)", "o": "username"},
        f=[_UsernameFilter()],
        order_enable=True,
        allowlist=allowlist,
    )
    assert list(parser.get_queryset().values_list("username", flat=True)) == ["ada"]

    either = DeepParser(
        User.objects.all(),
        params={"i": "f(username,ada)~f(username,byron)"},
        f=[_UsernameFilter()],
        allowlist=allowlist,
    )
    assert set(either.get_queryset().values_list("username", flat=True)) == {
        "ada",
        "byron",
    }

    with pytest.raises(FieldError, match="Unknown filter"):
        DeepParser(
            User.objects.all(),
            params={"i": "f(email,ada)"},
            f=[_UsernameFilter()],
        ).get_queryset()

    with pytest.raises(FieldError, match="not allowed"):
        DeepParser(
            User.objects.all(),
            params={"i": "f(username,ada)"},
            f=[_UsernameFilter()],
            allowlist=FilterAllowlist({"email": {"exact"}}),
        ).get_queryset()

    with pytest.raises(SyntaxError, match="Invalid syntax"):
        DeepParser(
            User.objects.all(),
            params={"i": "f(username,ada"},
            f=[_UsernameFilter()],
        )

    with pytest.raises(FieldError, match="Ordering"):
        DeepParser(
            User.objects.all(),
            params={"o": "email"},
            order_enable=True,
            order_authorized=["username"],
        ).get_queryset()
