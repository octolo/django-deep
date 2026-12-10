"""Characterization tests for the current public API on SQLite."""

from contextlib import contextmanager
from datetime import date

import pytest
from django.core.exceptions import MultipleObjectsReturned, ObjectDoesNotExist
from django.db import connections
from django.db.models import CharField, DateField, IntegerField, OuterRef, Value

from django_deep import DeepManager, DeepParser, __version__
from django_deep.functions import JsonExtract
from django_deep.queryset import MemoryQuerySet
from django_deep.subqueries import (
    ConcatValuesSubquery,
    CountSubquery,
    ExtractMultipleValuesSubquery,
    ExtractValueSubquery,
    JsonAggSubquery,
    JsonExtract as SubqueryJsonExtract,
    JsonExtractDate,
    MethodFromSubquery,
    SumSubquery,
    age_expr_from_date_expr,
    split_concat,
)
from tests.testapp.models import Email, User


class RelatedEmailManager(DeepManager):
    select_related = ("user",)


class RelatedEmail(Email):
    objects = RelatedEmailManager()

    class Meta:
        proxy = True
        app_label = "testapp"


@contextmanager
def vendor(connection, name):
    original = connection.vendor
    connection.vendor = name
    try:
        yield
    finally:
        connection.vendor = original


def compiled_sql(expression, alias="default"):
    queryset = User.objects.using(alias).annotate(value=expression)
    compiler = queryset.query.get_compiler(using=alias)
    annotation = queryset.query.annotations["value"]
    return annotation.as_sql(compiler, connections[alias])


@pytest.mark.django_db
def test_package_exports_and_version():
    assert isinstance(__version__, str)
    assert JsonExtract is SubqueryJsonExtract


def test_split_concat_round_trip():
    stats = "1(::)a:)(:2(::)b"
    assert split_concat(stats, ["total", "name"]) == [
        {"total": 1, "name": "a"},
        {"total": 2, "name": "b"},
    ]
    assert split_concat("", ["total"]) == ""
    assert split_concat(None, ["total"]) is None


def test_memory_queryset_is_limited_to_exact_attribute_matching():
    first = User(username="ada")
    second = User(username="byron")
    queryset = MemoryQuerySet(User, [second, first])

    assert queryset.count() == 2
    assert queryset.filter(username="ada").get().username == "ada"
    assert [item.username for item in queryset.order_by("username")] == [
        "ada",
        "byron",
    ]
    with pytest.raises(AttributeError, match="username__in"):
        queryset.filter(username__in=["ada"])
    with pytest.raises(ObjectDoesNotExist):
        queryset.filter(username="missing").get()
    duplicated = MemoryQuerySet(User, [first, User(username="ada")])
    with pytest.raises(MultipleObjectsReturned):
        duplicated.get(username="ada")


@pytest.mark.django_db
def test_parser_requires_a_starting_token():
    parser = DeepParser(User.objects.all())
    with pytest.raises(SyntaxError, match="starting condition"):
        parser.execute("username")


@pytest.mark.django_db
def test_manager_factories_match_expression_classes():
    direct = SumSubquery(Email.objects.all(), sum_field="id")
    via_manager = DeepManager().get_sum_sub_query(Email.objects.all(), "id")
    assert compiled_sql(direct)[0] == compiled_sql(via_manager)[0]

    manager = DeepManager()
    emails = Email.objects.all()
    extracted = manager.get_json_extract("metadata", "profile__name")
    assert isinstance(extracted, JsonExtract)
    assert isinstance(
        manager.get_count_sub_query(emails, count_field="id"),
        CountSubquery,
    )
    assert isinstance(
        manager.get_concat_values_sub_query(emails, ["email"]),
        ConcatValuesSubquery,
    )
    assert isinstance(manager.get_json_agg_sub_query(emails), JsonAggSubquery)
    assert isinstance(
        manager.get_method_from_sub_query(emails, "email"),
        MethodFromSubquery,
    )


@pytest.mark.django_db
def test_auto_related_uses_manager_configuration():
    queryset = RelatedEmail.objects.auto_related()
    assert "user" in queryset.query.select_related
    manager = RelatedEmailManager()
    manager.prefetch_roles = "roles_to_users"
    assert list(manager.get_prefetch_related(("roles",))) == ["roles_to_users"]


@pytest.mark.django_db(databases=["default", "other"])
def test_count_and_sum_are_correlated_and_empty_safe():
    ada = User.objects.create(username="ada")
    byron = User.objects.create(username="byron")
    User.objects.create(username="empty")
    Email.objects.create(user=ada, email="ada-a@example.com")
    Email.objects.create(user=ada, email="ada-b@example.com")
    Email.objects.create(user=byron, email="byron@example.com")
    ada_ids = list(Email.objects.filter(user=ada).values_list("id", flat=True))

    annotated = User.objects.annotate(
        email_count=CountSubquery(
            Email.objects.filter(user_id=OuterRef("pk")),
            count_field="id",
        ),
        email_id_sum=SumSubquery(
            Email.objects.filter(user_id=OuterRef("pk")),
            sum_field="id",
            output_field=IntegerField(),
        ),
    )
    counts = {row.username: row.email_count for row in annotated}
    sums = {row.username: row.email_id_sum for row in annotated}

    assert counts == {"ada": 2, "byron": 1, "empty": 0}
    assert sums["ada"] == sum(ada_ids)
    assert sums["byron"] == Email.objects.get(user=byron).id
    assert sums["empty"] == 0

    default_pk_counts = {
        row.username: row.email_count
        for row in User.objects.annotate(
            email_count=CountSubquery(Email.objects.filter(user_id=OuterRef("pk")))
        )
    }
    assert default_pk_counts["ada"] == 2
    assert default_pk_counts["empty"] == 0

    on_other = User.objects.using("other").create(username="other")
    assert (
        User.objects.using("other")
        .annotate(
            email_count=CountSubquery(
                Email.objects.filter(user_id=OuterRef("pk")),
                count_field="id",
            )
        )
        .get(pk=on_other.pk)
        .email_count
        == 0
    )


@pytest.mark.django_db
def test_extract_value_orders_rows_and_ignores_default_when_empty():
    user = User.objects.create(username="ada", gender=None)
    Email.objects.create(user=user, email="first@example.com")
    Email.objects.create(user=user, email="second@example.com")

    annotated = User.objects.annotate(
        first_email=ExtractValueSubquery(
            Email.objects.filter(user_id=OuterRef("pk")).order_by("pk"),
            field="email",
            default="missing",
            output_field=CharField(),
        ),
        last_email=ExtractValueSubquery(
            Email.objects.filter(user_id=OuterRef("pk")).order_by("-pk"),
            field="email",
            output_field=CharField(),
        ),
        gender_label=ExtractValueSubquery(
            User.objects.filter(pk=OuterRef("pk")),
            field="gender",
            default="X",
            output_field=CharField(),
        ),
    ).get(pk=user.pk)

    assert annotated.first_email == "first@example.com"
    assert annotated.last_email == "second@example.com"
    assert annotated.gender_label == "X"

    empty = User.objects.create(username="empty")
    missing = (
        User.objects.annotate(
            first_email=ExtractValueSubquery(
                Email.objects.filter(user_id=OuterRef("pk")).order_by("pk"),
                field="email",
                default="missing",
                output_field=CharField(),
            )
        )
        .get(pk=empty.pk)
        .first_email
    )
    assert missing is None


@pytest.mark.django_db
def test_json_extract_returns_text_on_sqlite():
    user = User.objects.create(username="ada")
    email = Email.objects.create(
        user=user,
        email="ada@example.com",
        metadata={"profile": {"name": "Ada"}},
    )
    extracted = (
        Email.objects.annotate(name=JsonExtract("metadata", "profile__name"))
        .get(pk=email.pk)
        .name
    )
    assert extracted == "Ada"
    missing = (
        Email.objects.annotate(name=JsonExtract("metadata", "profile__missing"))
        .get(pk=email.pk)
        .name
    )
    assert missing is None


@pytest.mark.django_db(databases=["default", "other"])
def test_vendor_sql_follows_the_compiling_connection():
    expression = JsonExtract("metadata", "profile__name")
    sqlite_sql, _ = compiled_sql(expression)
    assert "json_extract" in sqlite_sql
    assert "$.profile.name" in sqlite_sql

    other_sql, _ = compiled_sql(expression, alias="other")
    assert "json_extract" in other_sql

    built_on_postgres = None
    connection = connections["default"]
    with vendor(connection, "postgresql"):
        built_on_postgres = JsonExtract("metadata", "profile__name")
    restored_sql, _ = compiled_sql(built_on_postgres)
    assert "json_extract" in restored_sql
    assert "#>>" not in restored_sql

    with vendor(connections["other"], "postgresql"):
        postgres_sql, _ = compiled_sql(expression, alias="other")
    assert "#>>" in postgres_sql
    assert "{profile,name}" in postgres_sql

    date_sql, _ = compiled_sql(JsonExtractDate("metadata", "profile__born"))
    assert "date(json_extract" in date_sql

    with vendor(connections["other"], "mysql"):
        mysql_date_sql, _ = compiled_sql(
            JsonExtractDate("metadata", "profile__born"), alias="other"
        )
    assert "AS DATE" in mysql_date_sql

    age = age_expr_from_date_expr(Value(date(2020, 1, 1), output_field=DateField()))
    age_sql, _ = compiled_sql(age)
    assert "julianday('now')" in age_sql
    with vendor(connections["other"], "postgresql"):
        postgres_age_sql, _ = compiled_sql(age, alias="other")
    assert "EXTRACT(EPOCH" in postgres_age_sql
    with vendor(connections["other"], "unknown"):
        with pytest.raises(NotImplementedError, match="unknown"):
            compiled_sql(age, alias="other")


@pytest.mark.django_db
def test_concat_and_multi_extract_select_vendor_sql_at_compile_time():
    emails = Email.objects.all()
    concat = ConcatValuesSubquery(emails, fields=["email"])
    sqlite_concat_sql, _ = compiled_sql(concat)
    assert "group_concat" in sqlite_concat_sql

    with vendor(connections["default"], "postgresql"):
        postgres_sql, _ = compiled_sql(concat)
    assert "STRING_AGG" in postgres_sql

    with vendor(connections["default"], "mysql"):
        mysql_sql, _ = compiled_sql(concat)
    assert "GROUP_CONCAT" in mysql_sql

    with vendor(connections["default"], "oracle"):
        with pytest.raises(NotImplementedError, match="template"):
            compiled_sql(concat)

    multiple = ExtractMultipleValuesSubquery(emails, fields=["email", "id"])
    sqlite_sql, _ = compiled_sql(multiple)
    assert "||" in sqlite_sql
    with vendor(connections["default"], "postgresql"):
        postgres_sql, _ = compiled_sql(multiple)
    assert "||" in postgres_sql


@pytest.mark.django_db
def test_json_agg_and_method_from_select_sqlite_templates():
    emails = Email.objects.values("email")
    aggregate = JsonAggSubquery(emails)
    sql, _ = compiled_sql(aggregate)
    assert "json_group_array" in sql

    method = MethodFromSubquery(emails, agg_field="email", method_field="email")
    method_sql, _ = compiled_sql(method)
    assert "json_group_array" in method_sql
    assert "json_each" in method_sql

    with vendor(connections["default"], "postgresql"):
        postgres_sql, _ = compiled_sql(aggregate)
    assert "json_agg" in postgres_sql
    with vendor(connections["default"], "unknown"):
        with pytest.raises(NotImplementedError, match="unknown"):
            compiled_sql(JsonExtract("metadata", "profile__name"))
