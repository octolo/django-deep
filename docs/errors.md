# Errors and deprecations

Release 0.1.2 has no deprecated public names. Imports and method parameters stay
additive until a deprecation note is added here. Upgrade notes are in
`docs/release-0.1.2.md`.

Import `django_deep` after Django has configured settings. Separator defaults
are read from settings at import time.

## SQL values

Column names, JSON paths, aggregate names, aliases, and vendor fragments are
validated, then interpolated. They are not bound parameters. Request data must
not be passed as a field name or a JSON path.

A null replacement (`score_ifnull` and the same pattern on other columns) must
be a numeric literal. Anything else raises `FieldError` before it is placed in
SQL. Queryset parameters, including `ExtractValueSubquery.default`, stay bound
by Django.

## What callers can catch

| Situation | Exception |
| --- | --- |
| Invalid column, path, alias, aggregate, mode, or null replacement | `FieldError` |
| Filter or order name outside `FilterAllowlist` | `FieldError` |
| Unknown `DeepParser` filter id | `FieldError` |
| Boolean, integer, float, or decimal text that cannot be converted | `ValidationError` |
| Missing mandatory filter | `PermissionDenied` |
| Parser text that is not a complete `f(...)` expression | `SyntaxError` |
| Vendor template that does not exist | `NotImplementedError` |
| `MemoryQuerySet` lookup such as `username__in` | `AttributeError` |
| `MemoryQuerySet.filter` positional `Q` object | `TypeError` |
| `MemoryQuerySet` annotation, relation, or write | `NotImplementedError` |
| `MemoryQuerySet.get` with no row or several rows | `ObjectDoesNotExist`, `MultipleObjectsReturned` |

SQLite is the only backend whose returned values are tested. A template for
PostgreSQL, MySQL, or Oracle does not mean that backend is supported.
