from typing import Any

from django.db.models import Field, Manager, QuerySet

from .functions import JsonExtract
from .subqueries import (
    ConcatValuesSubquery,
    AvgSubquery,
    CountSubquery,
    ExtractJsonSubquery,
    ExtractMultipleValuesSubquery,
    ExtractValueSubquery,
    JsonAggSubquery,
    MaxSubquery,
    MethodFromSubquery,
    MinSubquery,
    SumSubquery,
)


class DeepManager(Manager):
    """Convenience façade over the standalone expression classes.

    Subquery and JSON helpers delegate to those classes. A model can use the
    default Django manager and call the classes directly.

    ``select_related`` and ``prefetch_related`` are tuples of relation names.
    A subclass inherits them. ``auto_related`` applies that configuration to
    one queryset. A ``prefetch_<name>`` attribute replaces the name ``name``
    with another lookup or a ``Prefetch`` object.
    """

    select_related: tuple = ()
    prefetch_related: tuple = ()

    def get_subquery(
        self, queryset: QuerySet, subquery_class: type, **extra: Any
    ) -> Any:
        """Generic method to create subqueries."""
        return subquery_class(queryset, **extra)

    def get_json_extract(
        self,
        json_field: str,
        data_path: str,
        output_field: Field | None = None,
    ) -> JsonExtract:
        """Create a JsonExtract expression.

        Args:
            json_field: JSON column name.
            data_path: ``__`` separated JSON path.
            output_field: Text, date, boolean, integer, or float field.
        """
        return JsonExtract(json_field, data_path, output_field=output_field)

    def get_prefetch_related(self, prefetch_related: tuple) -> Any:
        """Resolve prefetch names through ``prefetch_<name>`` attributes."""
        return (getattr(self, f"prefetch_{pr}", pr) for pr in prefetch_related)

    def auto_related(self, **kwargs: Any) -> QuerySet:
        """Return a queryset using this manager's relation configuration.

        Keyword arguments override ``select_related`` and ``prefetch_related``
        for this call. They do not change the manager class attributes.
        """
        qs = super().get_queryset()
        select_related = kwargs.get("select_related", self.select_related)
        prefetch_related = kwargs.get("prefetch_related", self.prefetch_related)
        if select_related:
            qs = qs.select_related(*select_related)
        if prefetch_related:
            qs = qs.prefetch_related(*self.get_prefetch_related(prefetch_related))
        return qs

    def get_sum_sub_query(
        self, queryset: QuerySet, sum_field: str, **extra: Any
    ) -> Any:
        """Create SumSubquery."""
        return self.get_subquery(queryset, SumSubquery, sum_field=sum_field, **extra)

    def get_count_sub_query(
        self, queryset: QuerySet, count_field: str = "pk", **extra: Any
    ) -> Any:
        """Create CountSubquery."""
        return self.get_subquery(
            queryset, CountSubquery, count_field=count_field, **extra
        )

    def get_min_sub_query(self, queryset: QuerySet, field: str, **extra: Any) -> Any:
        """Create MinSubquery."""
        return self.get_subquery(queryset, MinSubquery, field=field, **extra)

    def get_max_sub_query(self, queryset: QuerySet, field: str, **extra: Any) -> Any:
        """Create MaxSubquery."""
        return self.get_subquery(queryset, MaxSubquery, field=field, **extra)

    def get_avg_sub_query(self, queryset: QuerySet, field: str, **extra: Any) -> Any:
        """Create AvgSubquery."""
        return self.get_subquery(queryset, AvgSubquery, field=field, **extra)

    def get_concat_values_sub_query(
        self, queryset: QuerySet, fields: list, **extra: Any
    ) -> Any:
        """Create ConcatValuesSubquery."""
        return self.get_subquery(queryset, ConcatValuesSubquery, fields=fields, **extra)

    def get_method_from_sub_query(
        self, queryset: QuerySet, agg_field: str, **extra: Any
    ) -> Any:
        """Create MethodFromSubquery."""
        return self.get_subquery(
            queryset,
            MethodFromSubquery,
            agg_field=agg_field,
            **extra,
        )

    def get_json_agg_sub_query(self, queryset: QuerySet, **extra: Any) -> Any:
        """Create JsonAggSubquery."""
        return self.get_subquery(queryset, JsonAggSubquery, **extra)

    def get_extract_value_sub_query(
        self, queryset: QuerySet, field: str = "pk", **extra: Any
    ) -> Any:
        """Create ExtractValueSubquery for one selected column."""
        return self.get_subquery(queryset, ExtractValueSubquery, field=field, **extra)

    def get_extract_multiple_values_sub_query(
        self, queryset: QuerySet, fields: list, **extra: Any
    ) -> Any:
        """Create ExtractMultipleValuesSubquery for the first row."""
        return self.get_subquery(
            queryset, ExtractMultipleValuesSubquery, fields=fields, **extra
        )

    def get_extract_json_sub_query(
        self, queryset: QuerySet, fields: list, **extra: Any
    ) -> Any:
        """Create ExtractJsonSubquery for the first row."""
        return self.get_subquery(queryset, ExtractJsonSubquery, fields=fields, **extra)
