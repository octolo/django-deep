import decimal
import logging
from datetime import date, datetime
from typing import Any, Callable, Optional, Sequence, Union

from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_time

logger = logging.getLogger(__name__)


def _convert(
    converter: Callable[[Any], Any], value: Any, field: str | None, kind: str
) -> Any:
    """Convert a request value or raise ValidationError."""
    try:
        return converter(value)
    except (TypeError, ValueError, decimal.InvalidOperation) as exc:
        raise ValidationError(f"Invalid {kind} for '{field}'.") from exc


def secure_datetime(dt: Union[str, datetime], iso: bool = True) -> datetime:
    """Return a timezone-aware datetime.

    Args:
        dt: A datetime, or an ISO string when ``iso`` is false.
        iso: When false, parse ``dt`` with ``fromisoformat``.

    Raises:
        ValidationError: ``dt`` is not a datetime after parsing.
    """
    parsed: datetime
    if iso:
        if not isinstance(dt, datetime):
            raise ValidationError("Invalid datetime.")
        parsed = dt
    else:
        if not isinstance(dt, str):
            raise ValidationError("Invalid datetime.")
        parsed = datetime.fromisoformat(dt)
    if timezone.is_naive(parsed):
        return timezone.make_aware(parsed)
    return parsed


def secure_time(t: str) -> Any:
    """Convert time string to timezone-aware time."""
    today = date.today()
    parsed_time = parse_time(t)
    naive_dt = datetime.combine(today, parsed_time)
    aware_dt = secure_datetime(naive_dt)
    return aware_dt.time()


class DeepBaseFilter:
    """Base class for all deep filters."""

    mask: Optional[str] = None
    field: Optional[str] = None
    value: Any = None

    def __init__(self, **extra: Any) -> None:
        for key, value in extra.items():
            if key != "value":
                setter = getattr(self, f"set_key_{key}", None)
                if setter:
                    setter(key, value)
                else:
                    self.set_key_value(key, value)
        self.value = extra["value"]

    def usable(self) -> bool:
        """Check if filter can be used."""
        return self.get_value() is not None

    def set_key_value(self, key: str, value: Any) -> None:
        """Set attribute value."""
        setattr(self, key, value)

    def get_field(self) -> str:
        """Get field name with mask if applicable."""
        name = self.field or ""
        return f"{name}__{self.mask}" if self.mask else name

    def get_value(self) -> Any:
        """Get filter value."""
        return self.value

    def filter(self) -> Q:
        """Apply filter to queryset."""
        if self.usable():
            qgenerate = Q(**{self.get_field(): self.get_value()})
        else:
            qgenerate = Q()
        logger.debug(f"Q generate : {qgenerate}")
        return qgenerate


class DeepStringFilter(DeepBaseFilter):
    """Filter for string equality."""

    def get_value(self) -> str:
        """Convert value to string."""
        value = super().get_value()
        if isinstance(value, str):
            return value
        return str(value)


class DeepBooleanFilter(DeepBaseFilter):
    """Filter for boolean equality."""

    def check_value(self, value: Any) -> Optional[bool]:
        """Convert value to boolean."""
        if isinstance(value, str):
            value_lower = value.lower()
            if value_lower in ("true", "1", "yes"):
                return True
            if value_lower in ("false", "0", "no"):
                return False
        elif isinstance(value, bool):
            return value
        elif isinstance(value, int):
            return bool(value)
        return None

    def usable(self) -> bool:
        """Check if value is boolean."""
        return isinstance(self.get_value(), bool)

    def get_value(self) -> Optional[bool]:
        """Get boolean value. Unrecognized text raises ValidationError."""
        value = super().get_value()
        if value is None or value == "":
            return None
        checked = self.check_value(value)
        if checked is None:
            raise ValidationError(f"Invalid boolean for '{self.field}'.")
        return checked


class DeepIntegerFilter(DeepBaseFilter):
    """Filter for integer equality."""

    def get_value(self) -> int:
        """Convert value to integer."""
        return _convert(int, super().get_value(), self.field, "integer")


class DeepFloatFilter(DeepBaseFilter):
    """Filter for float equality."""

    def get_value(self) -> float:
        """Convert value to float."""
        value = super().get_value()
        if isinstance(value, bool) or not isinstance(value, (str, int, float)):
            raise ValidationError(f"Invalid float for '{self.field}'.")
        return _convert(float, value, self.field, "float")


class DeepDecimalFilter(DeepBaseFilter):
    """Filter for decimal equality."""

    def get_value(self) -> decimal.Decimal:
        """Convert value to Decimal."""
        value = super().get_value()
        if isinstance(value, bool):
            raise ValidationError(f"Invalid decimal for '{self.field}'.")
        if isinstance(value, float):
            value = str(value)
        if isinstance(value, decimal.Decimal):
            return value
        return _convert(decimal.Decimal, value, self.field, "decimal")


class DeepDateFilter(DeepBaseFilter):
    """Filter for date equality."""

    secure_date: bool = False

    def get_value(self) -> Any:
        """Get date value, optionally secured."""
        value = super().get_value()
        if not self.secure_date:
            return value
        return _convert(
            lambda raw: secure_datetime(raw, False).date(),
            value,
            self.field,
            "date",
        )


class DeepTimeFilter(DeepBaseFilter):
    """Filter for time equality."""

    secure_time: bool = False

    def get_value(self) -> Any:
        """Get time value, optionally secured."""
        value = super().get_value()
        if not self.secure_time:
            return value
        return _convert(secure_time, value, self.field, "time")


class DeepDateTimeFilter(DeepBaseFilter):
    """Filter for datetime equality."""

    secure_datetime: bool = False

    def get_value(self) -> Any:
        """Get datetime value, optionally secured."""
        value = super().get_value()
        if not self.secure_datetime:
            return value
        return _convert(
            lambda raw: secure_datetime(raw, False),
            value,
            self.field,
            "datetime",
        )


def _as_items(value: Any) -> list[Any]:
    """Split a request value into a list. A string splits on commas."""
    if isinstance(value, str):
        return value.split(",")
    if isinstance(value, (list, tuple)):
        return list(value)
    if value is None:
        return []
    return [value]


def _selected_items(filter_obj: DeepBaseFilter) -> list[Any]:
    """Return the accepted list values for a list or multiple-choice filter.

    ``choices`` keeps request tokens. ``association`` then maps those tokens
    to stored values. ``converter`` parses each remaining item.
    """
    items = _as_items(filter_obj.value)
    choices = getattr(filter_obj, "choices", None)
    if choices:
        allowed = set(choices)
        items = [item for item in items if item in allowed]
    association = getattr(filter_obj, "association", None)
    if association:
        items = [association.get(item, item) for item in items]
    converter = getattr(filter_obj, "converter", None)
    if converter is not None:
        items = [
            _convert(converter, item, filter_obj.field, "list item") for item in items
        ]
    return items


class DeepListFilter(DeepBaseFilter):
    """Filter for list membership.

    ``choices`` restricts the request tokens. ``converter`` parses each
    accepted token, for example ``int`` or ``uuid.UUID``. The lookup is
    ``in``.
    """

    mask: str = "in"
    choices: Sequence[Any] = ()
    converter: Optional[Callable[[Any], Any]] = None

    def usable(self) -> bool:
        """Return whether at least one accepted value remains."""
        return bool(self.get_value())

    def get_value(self) -> list[Any]:
        """Return the accepted values.

        A request that contains tokens, none of which are in ``choices``,
        raises ``ValidationError`` instead of building an empty ``Q()``.
        """
        selected = _selected_items(self)
        if selected or not getattr(self, "choices", None):
            return selected
        supplied = [item for item in _as_items(self.value) if item != ""]
        if supplied:
            raise ValidationError(f"Invalid choices for '{self.field}'.")
        return selected


class DeepChoiceFilter(DeepBaseFilter):
    """Filter for single choice equality."""

    choices: list = []
    association: dict = {}

    def usable(self) -> bool:
        """Check if value is in choices."""
        return (self.get_value() in self.choices) if self.choices else True

    def get_value(self) -> Any:
        """Get value, mapped through association if applicable."""
        value = super().get_value()
        return self.association.get(value, value)


class DeepMultipleChoiceFilter(DeepListFilter):
    """Filter several allowed choices with the ``in`` lookup.

    A list is valid when its tokens are in ``choices``. Tokens outside
    ``choices`` are dropped. When every supplied token is outside ``choices``,
    the filter raises ``ValidationError`` instead of matching every row.
    ``association`` maps an accepted token to the stored value.
    """

    choices: Sequence[Any] = ()
    association: dict = {}


class DeepRangeFilter(DeepBaseFilter):
    """Filter an inclusive or exclusive numeric or date range.

    The value is ``low,high``. An empty side leaves that bound open.
    ``inclusive`` is ``(lower, upper)`` and selects ``gte``/``gt`` and
    ``lte``/``lt``. ``converter`` parses each bound, for example ``int`` or
    ``datetime.date.fromisoformat``.
    """

    inclusive: tuple[bool, bool] = (True, True)
    converter: Optional[Callable[[Any], Any]] = None

    def get_bounds(self) -> tuple[Any, Any]:
        """Return the converted lower and upper bounds. Empty sides are None."""
        value = super().get_value()
        if isinstance(value, str):
            lower, _, upper = value.partition(",")
        elif isinstance(value, (list, tuple)) and len(value) == 2:
            lower, upper = value
        else:
            raise ValidationError(f"Invalid range for '{self.field}'.")
        return self._convert_bound(lower), self._convert_bound(upper)

    def _convert_bound(self, raw: Any) -> Any:
        if raw is None or raw == "":
            return None
        if self.converter is None:
            return raw
        return _convert(self.converter, raw, self.field, "range")

    def usable(self) -> bool:
        """Return whether at least one bound is set."""
        lower, upper = self.get_bounds()
        return lower is not None or upper is not None

    def filter(self) -> Q:
        """Apply the bounds with the configured lookups."""
        if not self.usable():
            return Q()
        lower, upper = self.get_bounds()
        lower_lookup = "gte" if self.inclusive[0] else "gt"
        upper_lookup = "lte" if self.inclusive[1] else "lt"
        result = Q()
        if lower is not None:
            result &= Q(**{f"{self.field}__{lower_lookup}": lower})
        if upper is not None:
            result &= Q(**{f"{self.field}__{upper_lookup}": upper})
        return result


class DeepSearchFilter(DeepBaseFilter):
    """Match whitespace-separated terms across several fields.

    Each term must match one of ``fields`` with ``lookup`` (default
    ``icontains``). ``term_operator`` is ``and`` or ``or`` and is the only
    combination applied between terms. It is explicit because callers do not
    share one search semantics.
    """

    fields: tuple[str, ...] = ()
    lookup: str = "icontains"
    term_operator: str = "and"

    def filter(self) -> Q:
        """Build the term combination. An empty query matches nothing extra."""
        text = super().get_value()
        if not isinstance(text, str) or not text.strip() or not self.fields:
            return Q()
        if self.term_operator not in {"and", "or"}:
            raise ValidationError(
                f"Invalid term_operator '{self.term_operator}' for '{self.field}'."
            )
        groups = []
        for term in text.split():
            group = Q()
            for field in self.fields:
                group |= Q(**{f"{field}__{self.lookup}": term})
            groups.append(group)
        result = groups[0]
        for group in groups[1:]:
            result = result | group if self.term_operator == "or" else result & group
        return result
