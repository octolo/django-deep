# Compatibility

This document is the contract for supported versions, database backends, and
existing public imports. `pyproject.toml`, CI, and this file describe the same
support. Release 0.1.2 records that contract in `docs/release-0.1.2.md`. A
backend is supported only when executable tests cover it.

## Versions

| Component | Supported now | Where it is declared |
| --- | --- | --- |
| Python | 3.10, 3.11, 3.12 | `requires-python`, classifiers, CI matrix |
| Django | 5.0, 5.1, 5.2 | `Django>=5.0,<6.0`, classifiers, CI matrix |
| Database | SQLite | `tests/settings.py` and the test suite |

CI installs each Python and Django pair and runs the suite on SQLite. It does
not start PostgreSQL, MySQL, or Oracle. The `build` job then builds the
package and runs `twine check`.

## Test matrix

| Axis | Values executed |
| --- | --- |
| Python | 3.10, 3.11, 3.12 |
| Django | 5.0, 5.1, 5.2 |
| Database | SQLite, on the `default` and `other` aliases |

`tests/test_matrix.py` checks returned values on both aliases: correlated
counts, decimal and float sums, null and empty inputs, JSON path types,
extract ordering, JSON aggregation, array grouping, and an invalid column
name. A database engine other than SQLite in `tests/settings.py` fails that
module. PostgreSQL, MySQL, and Oracle stay outside the matrix until a job
executes their returned values.

## Database policy

SQLite is the only backend in the release matrix.

PostgreSQL and MySQL templates are experimental. CI does not execute them.

A separate blocking job runs the Oracle contract in `docs/oracle.md` on
Python 3.12 and Django 5.2. That job is one pair, not this matrix, and it
does not make every public helper an Oracle feature.

Vendor-specific SQL is chosen from the connection Django passes to `as_sql`,
including a non-default database alias. Construction does not freeze the
default connection's vendor.

| API | SQLite, executed in tests | Other vendors |
| --- | --- | --- |
| `SumSubquery` | Integer, decimal, and float sums. Empty and all-null sums are 0. `pk` selects the primary key | Oracle contract in `docs/oracle.md`. PostgreSQL and MySQL are not executed |
| `CountSubquery` | `pk` counts rows. A nullable column skips nulls. An empty queryset is 0 | Oracle contract in `docs/oracle.md`. PostgreSQL and MySQL are not executed |
| `ExtractValueSubquery` | First row, slice, and bound `default`. An empty queryset is `NULL` | Oracle uses `FETCH FIRST 1 ROW ONLY`. PostgreSQL and MySQL are not executed |
| `ExtractMultipleValuesSubquery` | SQLite joins columns with `\|\|` | Oracle uses `TO_NCHAR` and a national separator. PostgreSQL uses `\|\|`. MySQL uses `CONCAT` |
| `JsonExtract` | Text, date, boolean, integer, and float values. A missing path is `NULL` | Oracle contract in `docs/oracle.md`. PostgreSQL and MySQL are templates only |
| `JsonExtractDate` | Date values tested | Template only outside SQLite |
| `age_expr_from_date_expr` | Elapsed years against a reference date, or the database current date | Oracle contract covers years, days, and calendar age. PostgreSQL and MySQL templates are not executed |
| `JsonAggSubquery` | JSON array of objects, including null columns. An empty queryset is `[]`. Slice the queryset to keep order | Oracle contract in `docs/oracle.md`. PostgreSQL and MySQL templates are not executed |
| `ConcatValuesSubquery` | Rows joined by `:)(:`, columns by `(::)`. Values are not escaped. A null column drops the row unless `null` supplies a numeric literal. An empty queryset is `NULL`. Slice the queryset to keep order | Oracle uses `LISTAGG` and reads an empty result as `""`. PostgreSQL and MySQL templates are not executed |
| `MethodFromSubquery` | SQLite JSON groups `{value, total}` ordered by element, nulls first. `COUNT` and `SUM` use 0 for all-null inputs. Empty input is `[]`. `mode="concat"` uses the same separators and returns `NULL` when empty | Oracle contract in `docs/oracle.md`. An empty concat is `""`. Other vendors are templates only |

Column names passed to these helpers must already be selected by the queryset.
`pk` means the primary-key column. Any other token with SQL punctuation raises
`FieldError`. `ExtractValueSubquery.default` is a bound parameter and applies
only when a row exists and the selected column is null.

## Public API stability

Changes stay additive until a deprecation policy is published.

- Existing public import paths keep working.
- Existing public class and method names keep their current parameters.
- New helpers may be added.
- A change to a tested result needs an explicit note in this file.

Public imports:

- `django_deep.DeepManager`
- `django_deep.DeepParser`
- `django_deep.__version__`
- `django_deep.functions.JsonExtract`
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
- `django_deep.subqueries.age_expr_from_date_expr`
- `django_deep.queryset.MemoryQuerySet`
- `django_deep.filters.DeepFilterManager` and the typed filter classes
- `django_deep.filters.FilterAllowlist`

`django_deep.functions.JsonExtract` and `django_deep.subqueries.JsonExtract`
are the same class. Expression classes do not require a `DeepManager`.

`MemoryQuerySet` keeps an in-memory result cache for tests. `filter` and
`get` compare attributes for equality. A lookup such as `username__in` raises
`AttributeError`. A positional `Q` object raises `TypeError`. `exclude`,
annotations, aggregation, `values`, relations, writes, and transactions raise
`NotImplementedError`. `get` raises `ObjectDoesNotExist` or
`MultipleObjectsReturned`. The supported operations are listed in
`docs/manager.md`.

`DeepManager.auto_related` applies the manager's `select_related` and
`prefetch_related` tuples. A subclass inherits them. A `prefetch_<name>`
attribute replaces that prefetch name. Keyword arguments override one call.

Dynamic filters are optional. `FilterAllowlist` limits field names, lookups,
and order names. A missing allowlist still runs only the filters passed to
`DeepFilterManager`. Unknown parser filter ids and unauthorized order names
raise `FieldError`. Invalid boolean, integer, float, and decimal text raises
`ValidationError`. A missing mandatory filter raises `PermissionDenied`. The
parser grammar is documented in `docs/filters.md`.

## SQL metadata

Field names, JSON paths, aliases, aggregate names, and vendor function
fragments are validated, then interpolated. They are trusted application
metadata, not bound parameters. Request data must not be passed through them.

A null replacement must be a numeric literal. `ExtractValueSubquery.default`
and the inner queryset's own parameters are bound by Django. The exception
list is in `docs/errors.md`. There are no deprecated public names in this
version.
