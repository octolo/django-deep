# django-deep 0.1.2

Release 0.1.2 matches `pyproject.toml` and `django_deep.__version__`.

PyPI already has 0.1.0 and 0.1.1. The git tag `v0.1.1` points at that earlier
publication, so this plan is released as 0.1.2. The distribution is
`django_deep-0.1.2`. Import it after Django has configured settings. The git
tag `v0.1.2` runs `.github/workflows/release.yml` and publishes that artifact
to PyPI. A tag whose name contains `rc` publishes to TestPyPI instead.

## Supported set

| Component | Supported |
| --- | --- |
| Python | 3.10, 3.11, 3.12 |
| Django | 5.0, 5.1, 5.2 (`Django>=5.0,<6.0`) |
| Database | SQLite, including a non-default alias |

PostgreSQL, MySQL, and Oracle are not supported. Some SQL templates name
those vendors. CI does not execute them and does not check their returned
values.

## Public API

Expression classes do not require `DeepManager`.

- `django_deep.DeepManager`
- `django_deep.DeepParser`
- `django_deep.__version__`
- `django_deep.functions.JsonExtract`
- `django_deep.functions.age_expr_from_date_expr`
- `django_deep.subqueries.SumSubquery`
- `django_deep.subqueries.CountSubquery`
- `django_deep.subqueries.JsonAggSubquery`
- `django_deep.subqueries.ConcatValuesSubquery`
- `django_deep.subqueries.split_concat`
- `django_deep.subqueries.MethodFromSubquery`
- `django_deep.subqueries.ExtractValueSubquery`
- `django_deep.subqueries.ExtractMultipleValuesSubquery`
- `django_deep.subqueries.JsonExtract`
- `django_deep.subqueries.JsonExtractDate`
- `django_deep.queryset.MemoryQuerySet`
- `django_deep.filters.DeepFilterManager`
- `django_deep.filters.FilterAllowlist`
- the typed filter classes exported from `django_deep.filters`

`django_deep.functions.JsonExtract` and `django_deep.subqueries.JsonExtract`
are the same class. The SQLite result contracts are in
`docs/compatibility.md`. Exceptions are in `docs/errors.md`.

## Upgrade from 0.1.1

No public import or method name was removed. Callers should still check these
result and error changes:

- `CountSubquery` resolves `pk` to the primary-key column. `COUNT` on a
  nullable column skips nulls. The result field is an `IntegerField`. An
  empty queryset is 0.
- `SumSubquery` returns 0 when the queryset is empty or every value is null.
  The numeric type follows the model field.
- `ExtractValueSubquery.default` is a bound parameter. It applies when a row
  exists and the selected column is null. An empty queryset stays SQL NULL.
- On SQLite, `JsonAggSubquery` returns `[]` when there are no rows and keeps
  null columns. Slice the inner queryset to keep order.
- On SQLite, `ConcatValuesSubquery` joins columns with `(::)` and rows with
  `:)(:`. A null column drops that row unless `null` names it and the
  replacement is a numeric literal. Values are not escaped. An empty queryset
  is NULL.
- On SQLite, `MethodFromSubquery` returns objects `{value, total}`, with null
  elements first. `COUNT` and `SUM` use 0 when every aggregated value is null.
  Empty input is `[]` in JSON mode and NULL in `concat` mode. An unknown mode
  raises `FieldError`.
- `JsonExtract` accepts text, date, boolean, integer, and float output. A JSON
  path is `__` separated identifiers. A missing path is NULL.
- `age_expr_from_date_expr(date_expr, reference=None)` divides the elapsed
  days by 365.25. The default reference is the database current date.
- Vendor SQL is chosen from the connection that compiles the query.
- An unknown `DeepParser` filter id raises `FieldError`. When
  `order_authorized` is non-empty, any other order name raises `FieldError`.
- Boolean, integer, float, and decimal filters raise `ValidationError` when
  the text cannot be converted. A missing mandatory filter raises
  `PermissionDenied`.
- `MemoryQuerySet` compares exact attributes. Lookups raise `AttributeError`.
  A positional `Q` object raises `TypeError`. Annotations, relations, and
  writes raise `NotImplementedError`.

## Known limitations

- PostgreSQL, MySQL, and Oracle templates are experimental.
- `ConcatValuesSubquery` has no Oracle template.
- `ExtractValueSubquery` uses `LIMIT 1`, which is not valid on every backend.
- Concatenation markers are not escaped. A stored value that contains `:)(:`
  or `(::)` cannot be split reliably.
- `MemoryQuerySet` is an in-memory cache for tests, not a database queryset.
- The parser grammar has no escape syntax. `DEEP_FILTER`, `DEEP_FAMILY`,
  `DEEP_OR`, and `DEEP_SPLIT` can change the tokens. The tested syntax is the
  default.
- There are no deprecated public names in 0.1.2.
