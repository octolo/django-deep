# Plan 01: Preparing django-deep as a Reusable Django Toolkit

## Status and objective

This plan prepares `django-deep` as an agnostic, open-source library of
reusable Django ORM services. The target is a stable API, verified behavior,
documented backend support, and a release that passes the library's quality
gates.

### Progress

Steps 01–10 are done. The support contract is `docs/compatibility.md` and
`docs/release-0.1.2.md`. PyPI already published 0.1.0 and 0.1.1 from the
earlier tag `v0.1.1`, so this work is released as 0.1.2. The tag `v0.1.2`
runs `.github/workflows/release.yml`.

**Step 01 — done.** Python 3.10–3.12, Django 5.0–5.2, and SQLite are the
supported set in `pyproject.toml`, CI, and the docs. PostgreSQL, MySQL, and
Oracle templates are experimental until executable tests cover them. Public
imports stay additive. Vendor SQL is chosen from the connection passed to
`as_sql`, including a non-default alias.

**Step 02 — done.** `tests/test_baseline.py` characterizes the current public
API on SQLite. The suite is 15 tests, all passing, with Ruff clean on `src`
and `tests`. Local run used Python 3.14 because 3.10–3.12 are not installed
on this machine. CI remains the 3.10–3.12 matrix.

**Step 03 — done.** `tests/test_subqueries.py` covers SQLite result types.
`pk` resolves to the primary-key column. Sums infer integer, decimal, or float
output. Empty and all-null sums are 0. `COUNT` on a nullable column skips
nulls. `ExtractValueSubquery` and `ExtractMultipleValuesSubquery` have manager
factories. JSON aggregation returns a list of objects, or `[]` when empty.
`ConcatValuesSubquery` round-trips through `split_concat` on SQLite. Invalid
column names raise `FieldError`. Helpers clone the inner query and leave its
grouping, ordering, and selected columns unchanged.

**Step 04 — done.** `tests/test_functions.py` covers SQLite JSON values and
elapsed years. `JsonExtract` accepts text, date, boolean, integer, and float
output fields. JSON paths must be `__` separated identifiers. A missing path
returns `NULL`. `age_expr_from_date_expr(date_expr, reference=None)` measures
`(reference - date) / 365.25`. The default reference is the database current
date. `now` is no longer resolved as a model field. Vendor templates are
selected from the compiling connection; a missing template raises
`NotImplementedError`.

**Step 05 — done.** `tests/test_aggregates.py` locks the SQLite shapes.
`JsonAggSubquery` keeps null columns. `ConcatValuesSubquery` drops a row when
a selected column is null, unless `null` names that column and replaces it
with a numeric literal. Separators are not escaped. `MethodFromSubquery`
expands a JSON array, groups by element, and returns `[{value, total}]` ordered
with null elements first. `COUNT` and `SUM` return 0 when every aggregated
value is null. Empty input is `[]` in JSON mode and `NULL` in `concat` mode.
An unknown mode raises `FieldError`.

**Step 06 — done.** Dynamic filters stay optional. `FilterAllowlist` names the
fields, lookups, and order keys a caller may request. `DeepFilterManager`
ignores a missing or empty parameter, negates a `-=` prefix, and raises
`PermissionDenied` when a mandatory name is absent. Invalid boolean, integer,
float, and decimal text raises `ValidationError`. `DeepParser` accepts
`f(id,arg)`, AND by default, OR with `~`, and parentheses. An unknown filter
id or a disallowed order name raises `FieldError`. The grammar has no escape
syntax. See `docs/filters.md`.

**Step 07 — done.** Expression classes annotate a queryset whose manager is
Django's default `Manager`. `DeepManager` stays a façade. `auto_related`
inherits `select_related` and `prefetch_related`, resolves `prefetch_<name>`,
and accepts a one-call override. `MemoryQuerySet` filters, orders, and gets
cached instances. Lookups, `Q` objects, annotations, relations, and writes
fail explicitly. See `docs/manager.md`.

**Step 08 — done.** The advertised matrix is Python 3.10–3.12, Django 5.0–5.2,
and SQLite on `default` and `other`. CI runs that version matrix, then builds
the package and checks the distribution. `tests/test_matrix.py` asserts the
SQLite value contract on both aliases, including counts, decimal and float
sums, null and empty inputs, JSON types, ordering, aggregation, and invalid
columns. PostgreSQL, MySQL, and Oracle are not jobs and are not release
support.

**Step 09 — done.** Interpolated null replacements must be numeric literals
on both concatenation and method-from helpers. Public subquery constructors
use Google-style docstrings. `docs/errors.md` lists the exceptions callers
can catch and records that this version has no deprecated names. The local
release candidate is the wheel built in a clean environment and imported
after Django settings are configured. Publishing that artifact is step 10.

**Step 10 — done.** `docs/release-0.1.2.md` records Python 3.10–3.12,
Django 5.0–5.2, SQLite, the public imports, the result changes since 0.1.1,
and the unsupported backends. `django_deep.__version__` and the distribution
name are both `0.1.2`. No public name was removed. The tag `v0.1.2` publishes
this artifact. `v0.1.1` stays on the earlier PyPI release.

Recorded limits, left for later steps:

- `ConcatValuesSubquery` has no Oracle template. PostgreSQL and MySQL templates
  are not executed in CI.
- `MemoryQuerySet` matches exact attributes. A lookup such as `username__in`
  raises `AttributeError`. `Q` objects, annotations, relations, and writes
  raise `TypeError` or `NotImplementedError`.

## Scope boundaries

### In scope

- Typed, composable Django ORM expressions and subqueries.
- Database-specific compilation behind a stable, documented public API.
- Reusable JSON extraction and aggregation.
- Generic scalar and aggregate query helpers.
- Safe, explicit dynamic filter primitives where their behavior is reusable.
- Tests, compatibility guarantees, documentation, and packaging for an
  independent open-source release.

### Out of scope

- Application-specific policies, domain rules, and model-specific query
  behavior.
- Authentication, authorization, tenant access, or application data snapshots.
- Transactional workflows such as ledger locking, balance reconstruction, or
  immutable-period enforcement.
- Integrating or migrating downstream applications.

## Initial library inventory

`django-deep` already contains `DeepManager`, `DeepParser`, filter classes,
subquery expressions, JSON extraction, and `MemoryQuerySet`. The implementation
plan should first reconcile the public API with what exists in source:

- `DeepManager` exposes sum, count, JSON aggregation, concatenation,
  method-from-JSON, and JSON extraction helpers.
- Scalar and multi-value extraction subquery classes exist, but the manager
  does not expose a matching factory API.
- JSON date extraction and reusable age-at-reference-date expressions are not
  available through the current public manager API.
- `DeepParser` and its filter classes define a separate filter DSL. They do
  not automatically replace a consumer's application-specific request
  semantics.
- Existing vendor selection is made from the default database connection at
  expression construction time. Multi-database behavior must be evaluated.

The library must remain independent of consumer applications and their models.

## Numbered implementation plan

### 01. Define supported versions, databases, and compatibility policy

Before expanding the API:

1. Select the Python and Django versions that the project will support.
2. Verify the advertised support against CI and package metadata.
3. Decide which database backends are required for a release. Keep a backend
   listed as supported only when its behavior is covered by executable tests.
4. Define the compatibility policy for existing public imports and method
   names. Prefer additive changes until a deprecation policy exists.
5. Test expressions against the connection passed to compilation, including
   non-default database aliases; do not assume the default connection
   represents every query.

**Acceptance criteria**

- `pyproject.toml`, CI, and documentation state the same supported Python,
  Django, and database versions.
- Existing public APIs have a recorded compatibility policy.
- Unsupported or unverified backend claims are removed or clearly marked.

### 02. Establish a reliable baseline for the existing API

Inventory every exported class and manager method. For each, record expected
input types, output field, empty-query behavior, ordering requirements,
database support, and exceptions.

Add characterization tests before changing implementation. Cover the existing
subquery, parser, filter, JSON, and in-memory queryset behavior. Fix
documentation examples that do not match tested APIs.

**Acceptance criteria**

- Every public API has at least one focused test of its current documented
  behavior.
- The package builds and imports in a clean environment.
- Tests identify which backend each behavior requires.

### 03. Standardize generic subquery primitives

Review and make consistent the reusable subquery expressions:

1. `SumSubquery` and `CountSubquery`.
2. `JsonAggSubquery`.
3. `ConcatValuesSubquery`.
4. `MethodFromSubquery`.
5. `ExtractValueSubquery` and `ExtractMultipleValuesSubquery`.

The API must preserve Django's expression composition: callers should be able
to use `OuterRef`, `Subquery`, `Exists`, `F`, `Q`, and annotations normally.
It should not hide or replace Django's ORM query-building model.

Define and test:

- `output_field` behavior for integers, decimals, floats, strings, JSON, and
  other supported result types.
- Empty results and `NULL` handling, including whether zero or another default
  is appropriate.
- Correlated and grouped subquery behavior.
- Ordering and slicing when extracting a first row.
- Which field expressions are accepted and how invalid fields fail.

Expose scalar and multiple-value extraction through documented public
factories, or document why those classes intentionally remain class-only APIs.

**Acceptance criteria**

- Result types are correct for realistic aggregate inputs, including decimal
  sums.
- Empty and null semantics are explicit and tested.
- Correlated-query tests cover the patterns the helpers promise to support.
- No helper silently changes queryset grouping, ordering, or selected columns.

### 04. Build a safe, composable database-function layer

Review the JSON and date expression APIs and add only generic functions backed
by real use cases:

1. JSON path extraction with explicit text, date, boolean, or other supported
   output types.
2. JSON date conversion where the backend requires a special SQL function.
3. Age or elapsed-time calculations parameterized by a reference-date
   expression, rather than a domain-specific threshold or model field.
4. A documented method for adding backend-specific SQL compilation while
   keeping the public expression API stable.

Use Django `Func`, `Expression`, and parameter binding wherever possible.
Treat identifiers and JSON paths as validated metadata, not as bound values.
Do not claim that template context is parameter-bound merely because the
surrounding queryset uses Django.

**Acceptance criteria**

- Values are represented as Django expressions and bound parameters where
  applicable.
- Field names, paths, function names, and SQL fragments cannot be supplied as
  unchecked request data.
- Backend-specific compilation tests verify generated SQL and returned values.
- Unsupported vendor operations raise explicit, documented errors.

### 05. Make aggregate serialization deterministic and portable

For JSON aggregation, concatenation, and method-from-JSON operations, specify:

- The exact result shape and result field type.
- Behavior for no rows, null values, and null fields.
- Whether element ordering is guaranteed and how callers request it.
- Separator and escaping semantics for concatenated results.
- Backend-specific limitations and minimum database versions.

Prefer Django's built-in expressions when they provide the required portable
behavior. Keep custom SQL only where it provides a needed capability and has
tests on every advertised backend.

**Acceptance criteria**

- Equivalent fixtures produce the documented shape on each supported backend.
- Ordering, null, separator, and empty-set behavior are tested.
- Unsupported combinations fail explicitly instead of returning a
  success-shaped fallback.

### 06. Specify dynamic filter primitives as an optional component

Keep dynamic filtering separate from SQL expression helpers. Review
`DeepParser`, `DeepFilterManager`, and the typed filter classes as an optional
query-parameter component.

Define:

- A declarative allowlist for filter IDs, ORM fields, lookups, and ordering.
- Parsing and conversion behavior for invalid, empty, boolean, numeric, date,
  and list values.
- Whether invalid input raises a validation error or is reported to the
  caller; it must not be silently ignored without a documented contract.
- Mandatory-filter behavior and negation semantics.
- The parser's grammar, escaping rules, and stable public syntax.

Do not add application-specific filters such as participant presence,
transaction date-source policy, or mandate inactivity rules. Callers should
compose those rules with ordinary Django `Q` expressions around the optional
generic component.

**Acceptance criteria**

- Only explicitly configured fields and lookups can be requested.
- Parser syntax, invalid-input behavior, and conversion rules are documented
  and tested.
- The component can be omitted by users who do not need a dynamic filter DSL.

### 07. Clarify manager helpers and in-memory queryset limits

Keep `DeepManager` as a convenience façade over standalone expression classes.
Decide whether `auto_related` belongs in the core package; retain it only if
its configuration and inheritance behavior can be documented and tested
without imposing an application architecture.

Keep `MemoryQuerySet` explicitly scoped to supported in-memory testing use
cases. Document operations it does not emulate, especially expression,
relationship, database, and transaction behavior. Do not present it as a
drop-in replacement for a database-backed queryset.

**Acceptance criteria**

- Expression classes remain usable without inheriting `DeepManager`.
- Manager helper behavior and related-object configuration are covered by
  tests.
- `MemoryQuerySet` documentation lists its intended scope and limitations.

### 08. Add backend and compatibility test coverage

Build a test matrix for the declared Python, Django, and database support.
Prioritize PostgreSQL, SQLite, and MySQL if they are intended release targets.
Include Oracle only if CI or an equivalent repeatable test environment can
verify its implementation.

Test returned values, not only generated SQL. Include correlated subqueries,
null and empty cases, decimals, JSON path types, ordering, invalid inputs, and
multi-database aliases.

**Acceptance criteria**

- Every advertised database has executable tests for every feature claimed
  to support it.
- CI runs the supported Python/Django matrix and package build checks.
- Tests fail when result values or result types differ from the documented
  contract.

### 09. Complete security, typing, documentation, and release readiness

Before declaring the library ready:

1. Review every custom SQL template and every value interpolated into it.
2. Remove inaccurate security claims and document the boundary between
   bound values and validated SQL metadata.
3. Add type hints and Google-style docstrings to public APIs.
4. Document installation, imports, examples, compatibility, backend support,
   errors, and deprecations.
5. Run lint, type, test, build, and dependency checks used by the project.
6. Publish a release candidate and validate it from a clean installation.

**Acceptance criteria**

- The release candidate passes the project audit and clean-install checks.
- Public APIs have consistent, tested documentation.
- Security and backend support statements match the implementation.

### 10. Publish and maintain a stable library release

After Steps 01–09 pass:

1. Publish a release candidate and validate it from a clean installation.
2. Record the supported API, Python and Django versions, and database
   backends in release notes.
3. Document migration and deprecation guidance for users of earlier
   `django-deep` releases.
4. Track unsupported backend features and known limitations explicitly.

**Acceptance criteria**

- The release artifact installs and imports in a clean environment.
- Release metadata and documentation agree on supported behavior.
- Upgrade guidance explains API changes without relying on consumer-specific
  implementation details.

## Recommended execution order

Implement Steps 01–02 first. Then complete Steps 03–05, followed by the
optional filter component in Step 06. Finish manager scope, CI, and release
readiness in Steps 07–10.

Each numbered step should be a reviewable change with focused tests and
updated documentation. Avoid combining a broad API redesign and a release in
one change.

## Instructions for Grok

- Work only in the `django-deep` repository.
- Treat this plan as the scope boundary: implement reusable Django behavior,
  not consumer-specific business rules.
- Inspect existing tests and prior art before introducing a new abstraction.
- Preserve existing public APIs unless a documented deprecation is approved.
- Do not claim a backend or security property without executable evidence.
- Report completed plan steps, tests run, unsupported cases, and remaining
  blockers.
