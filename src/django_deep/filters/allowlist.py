"""Declarative allowlist for optional dynamic filters and ordering."""

from collections.abc import Collection, Mapping

from django.core.exceptions import FieldError


class FilterAllowlist:
    """Names and lookups a caller may request.

    ``filters`` maps a filter id or model field to the lookups that may be
    used with it. ``exact`` means the field itself, with no lookup suffix.
    ``ordering`` lists public order names, without a leading ``-``.
    """

    def __init__(
        self,
        filters: Mapping[str, Collection[str]],
        ordering: Collection[str] = (),
    ) -> None:
        self.filters = {name: frozenset(lookups) for name, lookups in filters.items()}
        self.ordering = frozenset(ordering)

    def require_filter(self, name: str, lookup: str | None = None) -> None:
        """Reject a filter id, or a field and lookup, that was not configured."""
        allowed = self.filters.get(name)
        if allowed is None:
            raise FieldError(f"Filter '{name}' is not allowed.")
        if lookup is not None and lookup not in allowed:
            raise FieldError(f"Lookup '{lookup}' is not allowed for '{name}'.")

    def require_order(self, name: str) -> None:
        """Reject an order name that was not configured."""
        if name not in self.ordering:
            raise FieldError(f"Ordering by '{name}' is not allowed.")
