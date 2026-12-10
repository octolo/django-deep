"""Resolve selected queryset columns to quoted SQL identifiers."""

import re

from django.core.exceptions import FieldDoesNotExist, FieldError
from django.db.models import Field

_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*\Z")
_NUMERIC_LITERAL = re.compile(r"-?\d+(?:\.\d+)?\Z")


def validate_identifier(name: str, *, kind: str = "column") -> str:
    """Return ``name`` when it is a plain SQL identifier.

    Args:
        name: Candidate identifier.
        kind: Noun used in the error, such as ``column`` or ``aggregate``.

    Raises:
        FieldError: ``name`` is not a string or contains SQL punctuation.
    """
    if not isinstance(name, str) or _IDENTIFIER.fullmatch(name) is None:
        raise FieldError(f"Invalid {kind} name: {name!r}.")
    return name


def numeric_literal(value: str, label: str) -> str:
    """Return ``value`` when it is a plain number safe to interpolate.

    Args:
        value: Replacement used inside SQL, such as a ``COALESCE`` fallback.
        label: Noun used in the error.

    Raises:
        FieldError: ``value`` is not a numeric literal.
    """
    if not isinstance(value, str) or _NUMERIC_LITERAL.fullmatch(value) is None:
        raise FieldError(f"{label} must be a numeric literal.")
    return value


def find_field(model, name: str) -> Field | None:
    """Return the concrete field addressed by ``name`` or ``pk``."""
    if name == "pk":
        return model._meta.pk
    try:
        field = model._meta.get_field(name)
    except FieldDoesNotExist:
        field = None
    else:
        if getattr(field, "column", None):
            return field
        field = None
    for candidate in model._meta.concrete_fields:
        if name in {candidate.name, candidate.attname, candidate.column}:
            return candidate
    return None


def resolve_selected_column(query, name: str) -> str:
    """Return the selected output name for ``name``.

    ``pk`` addresses the primary-key column. A ``values()`` queryset accepts
    only names it selects. Deferred fields are rejected.

    Raises:
        FieldError: ``name`` is not a selected column of ``query``.
    """
    validate_identifier(name)
    model = query.model
    field = find_field(model, name)
    candidates = {name}
    if name == "pk":
        primary_key = model._meta.pk
        candidates.update({primary_key.name, primary_key.attname, primary_key.column})
    elif field is not None:
        candidates.update({field.name, field.attname, field.column})

    if query.values_select:
        for candidate in candidates:
            if candidate in query.values_select:
                return candidate
        selected = ", ".join(query.values_select)
        raise FieldError(
            f"{name!r} is not selected by this queryset. Selected names: {selected}."
        )

    if name in query.annotations:
        return name
    if field is not None and field.name in query.annotations:
        return field.name
    if field is None:
        raise FieldError(f"{name!r} is not a column of {model._meta.label}.")
    if _field_is_deferred(query, field):
        raise FieldError(f"{name!r} is deferred and is not selected.")
    return field.column


def quote_selected_column(connection, query, name: str) -> str:
    """Quote the selected column addressed by ``name``."""
    return connection.ops.quote_name(resolve_selected_column(query, name))


def selected_output_aliases(query, connection) -> list[str]:
    """Return the names of the columns the queryset selects.

    Raises:
        FieldError: A selected expression has no column name.
    """
    compiler = query.get_compiler(connection=connection)
    selected, _, _ = compiler.get_select()
    aliases: list[str] = []
    for expression, _, alias in selected:
        if alias:
            aliases.append(alias)
            continue
        column = getattr(getattr(expression, "target", None), "column", None)
        if not column:
            raise FieldError(
                "JsonAggSubquery requires every selected expression to have a name."
            )
        aliases.append(column)
    if not aliases:
        raise FieldError("JsonAggSubquery requires at least one selected column.")
    return aliases


def _field_is_deferred(query, field: Field) -> bool:
    field_names, defer = query.deferred_loading
    if not field_names:
        return False
    if defer:
        return field.name in field_names
    return field.name not in field_names
