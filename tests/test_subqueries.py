"""SQLite contracts for the generic subquery helpers."""

from decimal import Decimal

import pytest
from django.core.exceptions import FieldError
from django.db.models import CharField, DecimalField, OuterRef, Value

from django_deep import DeepManager
from django_deep.vendor import first_row_clause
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


@pytest.mark.django_db
def test_sum_preserves_decimal_float_and_integer_results():
    ada = User.objects.create(username="ada")
    empty = User.objects.create(username="empty")
    Email.objects.create(
        user=ada, email="a@example.com", amount=Decimal("10.50"), score=1.5
    )
    Email.objects.create(user=ada, email="b@example.com", amount=None, score=2.25)
    Email.objects.create(user=empty, email="empty@example.com", amount=None, score=None)

    annotated = {
        row.username: row
        for row in User.objects.annotate(
            amount_sum=SumSubquery(
                Email.objects.filter(user_id=OuterRef("pk")),
                sum_field="amount",
            ),
            score_sum=SumSubquery(
                Email.objects.filter(user_id=OuterRef("pk")),
                sum_field="score",
            ),
            id_sum=SumSubquery(
                Email.objects.filter(user_id=OuterRef("pk")),
                sum_field="pk",
            ),
        )
    }

    assert annotated["ada"].amount_sum == Decimal("10.50")
    assert isinstance(annotated["ada"].amount_sum, Decimal)
    assert annotated["ada"].score_sum == pytest.approx(3.75)
    assert isinstance(annotated["ada"].score_sum, float)
    assert annotated["ada"].id_sum == sum(
        Email.objects.filter(user=ada).values_list("id", flat=True)
    )
    assert isinstance(annotated["ada"].id_sum, int)
    assert annotated["empty"].amount_sum == Decimal("0")
    assert annotated["empty"].score_sum == pytest.approx(0.0)
    assert annotated["empty"].id_sum == Email.objects.get(user=empty).id


@pytest.mark.django_db
def test_sum_of_a_decimal_annotation_keeps_the_fraction():
    ada = User.objects.create(username="ada")
    Email.objects.create(user=ada, email="a@example.com")
    Email.objects.create(user=ada, email="b@example.com")
    portion = Value(
        Decimal("1.25"),
        output_field=DecimalField(max_digits=10, decimal_places=2),
    )
    total = User.objects.annotate(
        portion_sum=SumSubquery(
            Email.objects.filter(user_id=OuterRef("pk")).annotate(portion=portion),
            sum_field="portion",
        )
    ).get(pk=ada.pk)
    assert total.portion_sum == Decimal("2.50")
    assert isinstance(total.portion_sum, Decimal)


@pytest.mark.django_db
def test_min_max_avg_and_distinct_follow_the_source_type():
    ada = User.objects.create(username="ada")
    empty = User.objects.create(username="empty")
    Email.objects.create(user=ada, email="a@example.com", amount=Decimal("10.50"))
    Email.objects.create(user=ada, email="b@example.com", amount=Decimal("1.50"))
    Email.objects.create(user=ada, email="c@example.com", amount=Decimal("10.50"))
    stats = User.objects.annotate(
        low=MinSubquery(Email.objects.filter(user_id=OuterRef("pk")), field="amount"),
        high=MaxSubquery(Email.objects.filter(user_id=OuterRef("pk")), field="amount"),
        mean=AvgSubquery(Email.objects.filter(user_id=OuterRef("pk")), field="amount"),
        distinct_sum=SumSubquery(
            Email.objects.filter(user_id=OuterRef("pk")),
            sum_field="amount",
            distinct=True,
        ),
        distinct_count=CountSubquery(
            Email.objects.filter(user_id=OuterRef("pk")),
            count_field="amount",
            distinct=True,
        ),
        filled=MinSubquery(
            Email.objects.filter(user_id=OuterRef("pk")),
            field="amount",
            default=Decimal("0"),
        ),
    )
    ada_row = stats.get(pk=ada.pk)
    empty_row = stats.get(pk=empty.pk)
    assert ada_row.low == Decimal("1.50")
    assert ada_row.high == Decimal("10.50")
    assert ada_row.mean == Decimal("7.50")
    assert isinstance(ada_row.mean, Decimal)
    assert ada_row.distinct_sum == Decimal("12.00")
    assert ada_row.distinct_count == 2
    assert empty_row.low is None
    assert empty_row.filled == Decimal("0")


@pytest.mark.django_db
def test_extract_json_returns_an_object_for_the_first_row():
    user = User.objects.create(username="ada")
    Email.objects.create(user=user, email="ada@example.com")
    row = User.objects.annotate(
        first=ExtractJsonSubquery(
            Email.objects.filter(user_id=OuterRef("pk")).order_by("email"),
            fields=["email"],
        )
    ).get(pk=user.pk)
    assert row.first == {"email": "ada@example.com"}


@pytest.mark.django_db
def test_count_pk_counts_rows_and_nullable_column_skips_nulls():
    user = User.objects.create(username="ada")
    Email.objects.create(user=user, email="a@example.com", score=1.0)
    Email.objects.create(user=user, email="b@example.com", score=None)
    counts = User.objects.annotate(
        rows=CountSubquery(Email.objects.filter(user_id=OuterRef("pk"))),
        scores=CountSubquery(
            Email.objects.filter(user_id=OuterRef("pk")),
            count_field="score",
        ),
        by_name=CountSubquery(
            Email.objects.filter(user__username=OuterRef("username"))
        ),
    ).get(pk=user.pk)
    assert counts.rows == 2
    assert counts.scores == 1
    assert counts.by_name == 2


@pytest.mark.django_db
def test_invalid_columns_fail_before_sql_and_queryset_is_unchanged():
    inner = Email.objects.filter(user_id=OuterRef("pk")).order_by("email")
    before = (
        list(inner.query.order_by),
        inner.query.group_by,
        inner.query.default_cols,
        inner.query.subquery,
    )
    SumSubquery(inner, sum_field="id")
    assert (
        list(inner.query.order_by),
        inner.query.group_by,
        inner.query.default_cols,
        inner.query.subquery,
    ) == before

    with pytest.raises(FieldError, match="Invalid column name"):
        list(
            User.objects.annotate(
                bad=SumSubquery(Email.objects.all(), sum_field="id;drop")
            )
        )
    with pytest.raises(FieldError, match="not a column"):
        list(
            User.objects.annotate(
                bad=SumSubquery(Email.objects.all(), sum_field="missing")
            )
        )
    with pytest.raises(FieldError, match="not selected"):
        list(
            User.objects.annotate(
                bad=SumSubquery(Email.objects.values("email"), sum_field="id")
            )
        )
    with pytest.raises(FieldError, match="deferred"):
        list(
            User.objects.annotate(
                bad=SumSubquery(Email.objects.defer("amount"), sum_field="amount")
            )
        )


@pytest.mark.django_db
def test_extract_orders_slices_and_binds_the_default():
    user = User.objects.create(username="ada", gender=None)
    first = Email.objects.create(user=user, email="a@example.com")
    second = Email.objects.create(user=user, email="b@example.com")
    row = User.objects.annotate(
        first_email=ExtractValueSubquery(
            Email.objects.filter(user_id=OuterRef("pk")).order_by("pk"),
            field="email",
            output_field=CharField(),
        ),
        sliced_email=ExtractValueSubquery(
            Email.objects.filter(user_id=OuterRef("pk")).order_by("-pk")[:1],
            field="email",
            output_field=CharField(),
        ),
        primary_key=ExtractValueSubquery(
            Email.objects.filter(user_id=OuterRef("pk")).order_by("pk"),
            output_field=CharField(),
        ),
        gender_label=DeepManager().get_extract_value_sub_query(
            User.objects.filter(pk=OuterRef("pk")),
            field="gender",
            default="O'Hara",
            output_field=CharField(),
        ),
        packed=ExtractMultipleValuesSubquery(
            Email.objects.filter(user_id=OuterRef("pk")).order_by("pk")[:1],
            fields=["email", "id"],
        ),
    ).get(pk=user.pk)

    assert row.first_email == first.email
    assert row.sliced_email == second.email
    assert int(row.primary_key) == first.id
    assert row.gender_label == "O'Hara"
    assert row.packed == f"{first.email}(::){first.id}"

    empty = User.objects.create(username="empty")
    missing = (
        User.objects.annotate(
            first_email=ExtractValueSubquery(
                Email.objects.filter(user_id=OuterRef("pk")),
                field="email",
                default="O'Hara",
                output_field=CharField(),
            )
        )
        .get(pk=empty.pk)
        .first_email
    )
    assert missing is None


@pytest.mark.django_db
def test_json_agg_returns_objects_in_sliced_order_and_empty_array():
    user = User.objects.create(username="ada")
    Email.objects.create(user=user, email="b@example.com")
    Email.objects.create(user=user, email="a@example.com")
    User.objects.create(username="empty")
    annotated = {
        row.username: row.emails
        for row in User.objects.annotate(
            emails=JsonAggSubquery(
                Email.objects.filter(user_id=OuterRef("pk"))
                .values("email")
                .order_by("email")[:10]
            )
        )
    }
    assert annotated["ada"] == [
        {"email": "a@example.com"},
        {"email": "b@example.com"},
    ]
    assert annotated["empty"] == []


@pytest.mark.django_db
def test_concat_values_round_trip_and_empty_result():
    user = User.objects.create(username="ada")
    first = Email.objects.create(user=user, email="a@example.com")
    second = Email.objects.create(user=user, email="b@example.com")
    User.objects.create(username="empty")
    annotated = {
        row.username: row.packed
        for row in User.objects.annotate(
            packed=ConcatValuesSubquery(
                Email.objects.filter(user_id=OuterRef("pk")).order_by("email")[:10],
                fields=["email", "id"],
            )
        )
    }
    assert split_concat(annotated["ada"], ["email", "id"], int_fields=["id"]) == [
        {"email": first.email, "id": first.id},
        {"email": second.email, "id": second.id},
    ]
    assert annotated["empty"] is None


def test_method_from_rejects_an_unknown_aggregate():
    with pytest.raises(FieldError, match="Invalid aggregate name"):
        MethodFromSubquery(Email.objects.all(), agg_field="email", method="DROP")


@pytest.mark.django_db
def test_extract_factories_match_the_expression_classes():
    manager = DeepManager()
    emails = Email.objects.order_by("pk")
    direct = ExtractValueSubquery(emails, field="email", output_field=CharField())
    via_manager = manager.get_extract_value_sub_query(
        Email.objects.order_by("pk"), field="email", output_field=CharField()
    )
    multiple = manager.get_extract_multiple_values_sub_query(
        Email.objects.order_by("pk"), ["email", "id"]
    )
    assert isinstance(via_manager, ExtractValueSubquery)
    assert isinstance(multiple, ExtractMultipleValuesSubquery)
    assert direct.column_name == via_manager.column_name == "email"


def test_first_row_clause_is_fetch_on_oracle_and_limit_elsewhere():
    class _Connection:
        def __init__(self, vendor):
            self.vendor = vendor

    assert first_row_clause(_Connection("oracle")) == "FETCH FIRST 1 ROW ONLY"
    assert first_row_clause(_Connection("sqlite")) == "LIMIT 1"


@pytest.mark.django_db
def test_sqlite_extract_sql_still_uses_limit():
    sql = str(
        User.objects.annotate(
            first_email=ExtractValueSubquery(
                Email.objects.filter(user_id=OuterRef("pk")),
                field="email",
                output_field=CharField(),
            )
        ).query
    )
    assert "LIMIT 1" in sql
    assert "FETCH FIRST" not in sql
