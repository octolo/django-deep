from typing import Any, Optional

from django.core.exceptions import PermissionDenied
from django.db.models import Q, QuerySet

from django_deep.filters.allowlist import FilterAllowlist

_PRESERVED_FILTER_OPTIONS = (
    "field",
    "mask",
    "secure_date",
    "secure_time",
    "secure_datetime",
    "choices",
    "association",
    "converter",
    "inclusive",
    "fields",
    "lookup",
    "term_operator",
)


class DeepFilterManager:
    """
    Manager for handling and applying filters to querysets.

    Provides functionality to activate filters based on params, check for
    mandatory filters, and apply active filters to a queryset.
    """

    def __init__(
        self,
        filters: Optional[list] = None,
        mandatory_filters: Optional[list] = None,
        allowlist: Optional[FilterAllowlist] = None,
    ):
        """
        Initialize the filter manager.

        :param filters: List of filter instances to apply
        :param mandatory_filters: List of mandatory filter names
        :param allowlist: Optional field and lookup allowlist
        """
        self.filters = filters or []
        self.mandatory_filters = mandatory_filters or []
        self.allowlist = allowlist
        if allowlist is not None:
            for filter_instance in self.filters:
                allowlist.require_filter(
                    filter_instance.field, filter_instance.mask or "exact"
                )

    def activate_filter(self, params: dict, filter_instance: Any) -> Optional[Any]:
        """
        Activate a filter based on URL parameter.

        A missing key or an empty string does not apply the filter. ``False``
        and ``0`` do. ``None`` means SQL NULL and uses ``isnull`` when that
        lookup is allowed. A ``-=`` prefix negates the value.
        """
        param_name = filter_instance.field
        if param_name not in params:
            return None
        filter_value = params[param_name]

        negate = False
        if isinstance(filter_value, str) and filter_value.startswith("-="):
            negate = True
            filter_value = filter_value[2:]

        if filter_value == "":
            return None
        if filter_value is None:
            if self.allowlist is not None:
                self.allowlist.require_filter(filter_instance.field, "isnull")
            null_filter = Q(**{f"{filter_instance.field}__isnull": True})
            return ~null_filter if negate else null_filter

        extra = {"value": filter_value}
        for key in _PRESERVED_FILTER_OPTIONS:
            if key in vars(filter_instance):
                extra[key] = getattr(filter_instance, key)
        activated_filter = filter_instance.__class__(**extra)

        if negate:
            activated_filter = self.apply_negation(activated_filter)

        return activated_filter

    def apply_negation(self, filter_instance: Any) -> Q:
        """
        Apply negation logic to a filter.

        Uses ~ operator to invert filter effect in Django ORM.
        """
        return Q(~filter_instance.filter())

    def check_mandatory_filters(self, params: dict) -> bool:
        """Check if all mandatory filters are present in request."""
        for mandatory_filter in self.mandatory_filters:
            if mandatory_filter not in params or params[mandatory_filter] == "":
                raise PermissionDenied(
                    f"Mandatory filter '{mandatory_filter}' is missing."
                )
        return True

    def get_active_filters(self, params: dict) -> list:
        """
        Return list of activated filters based on request parameters.
        """
        self.check_mandatory_filters(params)

        active_filters = []
        for filter_instance in self.filters:
            activated_filter = self.activate_filter(params, filter_instance)
            if activated_filter:
                active_filters.append(activated_filter)
        return active_filters

    def apply_filters(self, queryset: QuerySet, params: dict) -> QuerySet:
        """Apply all activated filters to a queryset."""
        active_filters = self.get_active_filters(params)
        if active_filters:
            combined_filter = Q()
            for filter_instance in active_filters:
                combined_filter &= self._as_q(filter_instance)
            queryset = queryset.filter(combined_filter)
        return queryset

    def _as_q(self, filter_instance: Any) -> Q:
        """Return a Q object from a filter or from an already negated Q."""
        if isinstance(filter_instance, Q):
            return filter_instance
        return filter_instance.filter()
