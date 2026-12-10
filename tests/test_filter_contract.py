"""Allowlist, conversion, negation, and parser grammar for dynamic filters."""

import pytest
from django.core.exceptions import FieldError, PermissionDenied, ValidationError
from django.db.models import Q

from django_deep import DeepParser
import uuid
from datetime import date

from django_deep.filters import (
    DeepBooleanFilter,
    DeepDecimalFilter,
    DeepFilterManager,
    DeepIntegerFilter,
    DeepListFilter,
    DeepMultipleChoiceFilter,
    DeepRangeFilter,
    DeepSearchFilter,
    DeepStringFilter,
    FilterAllowlist,
)
from tests.testapp.models import Role, User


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


class _NamedQ:
    def __init__(self, filter_id, **lookup):
        self.id = filter_id
        self.param = "value"
        self.lookup = lookup

    def sql(self, request_params, params):
        del request_params, params
        return Q(**self.lookup)


@pytest.mark.django_db
def test_parser_or_stays_outside_a_group_and_a_trailing_or_is_rejected():
    filters = [
        _NamedQ("a", username="ada"),
        _NamedQ("b", is_active=True),
        _NamedQ("c", gender="F"),
    ]
    grouped = DeepParser(
        User.objects.all(),
        params={"i": "f(a,1)~(f(b,1)f(c,1))"},
        f=filters,
    )
    assert grouped.include == (Q(username="ada") | (Q(is_active=True) & Q(gender="F")))

    adjacent = DeepParser(
        User.objects.all(),
        params={"i": "f(a,1)~f(b,1)f(c,1)"},
        f=filters,
    )
    assert adjacent.include == ((Q(username="ada") | Q(is_active=True)) & Q(gender="F"))

    with pytest.raises(SyntaxError, match="Invalid syntax"):
        DeepParser(
            User.objects.all(),
            params={"i": "f(a,1)~"},
            f=filters,
        )
    for expression in (")", "f()", "()"):
        with pytest.raises(SyntaxError, match="Invalid syntax"):
            DeepParser(
                User.objects.all(),
                params={"i": expression},
                f=filters,
            )


@pytest.mark.django_db
def test_multiple_choice_filter_applies_a_valid_list():
    User.objects.create(username="ada", gender="M")
    User.objects.create(username="byron", gender="F")
    User.objects.create(username="grace", gender="O")
    selected = DeepMultipleChoiceFilter(field="gender", choices=["M", "F"], value="M,F")
    assert selected.filter() == Q(gender__in=["M", "F"])

    manager = DeepFilterManager(
        filters=[DeepMultipleChoiceFilter(field="gender", choices=["M", "F"], value="")]
    )
    matched = manager.apply_filters(User.objects.all(), {"gender": "M,O"})
    assert list(matched.values_list("username", flat=True)) == ["ada"]
    with pytest.raises(ValidationError, match="choices"):
        manager.apply_filters(User.objects.all(), {"gender": "O"})


@pytest.mark.django_db
def test_manager_keeps_false_zero_and_null_distinct_from_absence():
    User.objects.create(username="off", is_active=False, gender=None)
    User.objects.create(username="on", is_active=True, gender="M")
    Role.objects.create(name="empty", nb_users=0)
    Role.objects.create(name="full", nb_users=3)

    inactive = DeepFilterManager(
        filters=[DeepBooleanFilter(field="is_active", value="")],
        mandatory_filters=["is_active"],
    ).apply_filters(User.objects.all(), {"is_active": False})
    assert list(inactive.values_list("username", flat=True)) == ["off"]

    zeroes = DeepFilterManager(
        filters=[DeepIntegerFilter(field="nb_users", value="")]
    ).apply_filters(Role.objects.all(), {"nb_users": 0})
    assert list(zeroes.values_list("name", flat=True)) == ["empty"]

    text_zero = DeepFilterManager(
        filters=[DeepIntegerFilter(field="nb_users", value="")]
    ).apply_filters(Role.objects.all(), {"nb_users": "0"})
    assert list(text_zero.values_list("name", flat=True)) == ["empty"]

    missing_gender = DeepFilterManager(
        filters=[DeepStringFilter(field="gender", value="")]
    ).apply_filters(User.objects.all(), {"gender": None})
    assert list(missing_gender.values_list("username", flat=True)) == ["off"]

    exact_only = FilterAllowlist({"gender": {"exact"}})
    with pytest.raises(FieldError, match="isnull"):
        DeepFilterManager(
            filters=[DeepStringFilter(field="gender", value="")],
            allowlist=exact_only,
        ).apply_filters(User.objects.all(), {"gender": None})
    nulls_allowed = FilterAllowlist({"gender": {"exact", "isnull"}})
    listed = DeepFilterManager(
        filters=[DeepStringFilter(field="gender", value="")],
        allowlist=nulls_allowed,
    ).apply_filters(User.objects.all(), {"gender": None})
    assert list(listed.values_list("username", flat=True)) == ["off"]

    untouched = DeepFilterManager(
        filters=[DeepStringFilter(field="gender", value="")]
    ).apply_filters(User.objects.all(), {})
    assert untouched.count() == 2
    blank = DeepFilterManager(
        filters=[DeepStringFilter(field="gender", value="")]
    ).apply_filters(User.objects.all(), {"gender": ""})
    assert blank.count() == 2


@pytest.mark.django_db
def test_range_typed_list_and_search_filters():
    Role.objects.create(name="low", nb_users=1)
    Role.objects.create(name="mid", nb_users=3)
    Role.objects.create(name="high", nb_users=5)
    closed = DeepFilterManager(
        filters=[DeepRangeFilter(field="nb_users", converter=int, value="")]
    ).apply_filters(Role.objects.all(), {"nb_users": "1,5"})
    assert set(closed.values_list("name", flat=True)) == {"low", "mid", "high"}
    opened = DeepFilterManager(
        filters=[
            DeepRangeFilter(
                field="nb_users", converter=int, inclusive=(False, False), value=""
            )
        ]
    ).apply_filters(Role.objects.all(), {"nb_users": "1,5"})
    assert list(opened.values_list("name", flat=True)) == ["mid"]

    numbers = DeepListFilter(field="nb_users", converter=int, value="1,3")
    assert numbers.get_value() == [1, 3]
    token = uuid.uuid4()
    parsed = DeepListFilter(field="username", converter=uuid.UUID, value=str(token))
    assert parsed.get_value() == [token]
    with pytest.raises(ValidationError, match="list item"):
        DeepListFilter(field="nb_users", converter=int, value="nope").get_value()

    User.objects.create(username="ada lovelace", date_at=date(2020, 1, 1))
    User.objects.create(username="byron", date_at=date(2020, 1, 2))
    both_terms = DeepFilterManager(
        filters=[
            DeepSearchFilter(
                field="q", fields=("username",), term_operator="and", value=""
            )
        ]
    ).apply_filters(User.objects.all(), {"q": "ada lovelace"})
    assert list(both_terms.values_list("username", flat=True)) == ["ada lovelace"]
    either_term = DeepFilterManager(
        filters=[
            DeepSearchFilter(
                field="q", fields=("username",), term_operator="or", value=""
            )
        ]
    ).apply_filters(User.objects.all(), {"q": "ada byron"})
    assert set(either_term.values_list("username", flat=True)) == {
        "ada lovelace",
        "byron",
    }


@pytest.mark.django_db
def test_filter_manager_keeps_the_configured_mask():
    User.objects.create(username="Ada")
    User.objects.create(username="Byron")
    manager = DeepFilterManager(
        filters=[DeepStringFilter(field="username", mask="icontains", value="")],
    )
    matched = manager.apply_filters(User.objects.all(), {"username": "ada"})
    assert list(matched.values_list("username", flat=True)) == ["Ada"]
