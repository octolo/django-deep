# Plan 02: Test Oracle with Temporary Containers

## Objective

Run the `django-deep` database contract against a real Oracle Database Free
instance, locally and in GitHub Actions, without installing an Oracle server
on the host. The server runs in a disposable container; Django and the
Python driver run in the test environment.

Oracle remains experimental until the release criteria below are met. A
successful container startup or SQL compilation alone does not demonstrate
that a feature works.

## Scope and baseline

- The existing Django 5.0–5.2 and Python 3.10–3.12 compatibility policy is
  the initial target. Confirm the selected driver version is compatible with
  every pair before advertising the full matrix.
- SQLite remains supported and its existing test suite must remain intact.
- Test Oracle Database Free using a pinned, documented image version. Verify
  its license, architecture support, and minimum database version required by
  each supported Django version before selecting it.
- Test returned database values and Python types, not only generated SQL.
- Keep credentials ephemeral and outside source control. Do not expose a
  database port beyond localhost during local tests.
- Do not add a mandatory Oracle driver dependency for SQLite-only users.
- Do not modify downstream applications or release automatically.

Current test settings in `tests/settings.py` configure two SQLite aliases;
`tests/test_matrix.py` explicitly asserts that both use SQLite. The suite
therefore needs an explicit Oracle test configuration and backend-aware
selection before it can validate Oracle.

## 01. Define the Oracle support contract

1. Select the Oracle Database Free version and supported image architecture
   for Linux CI and local development, including Apple Silicon where
   available.
2. Record the Django, Python, driver, and database version combinations to
   execute. Start with one representative combination, then expand coverage
   before claiming broader support.
3. Inventory the public subqueries, JSON and date expressions, filtering
   behavior, and multi-database requirements.
4. Define the contract for each feature: returned value and type, null and
   empty results, ordering, parameters, unsupported cases, and errors.
5. Explicitly document unavoidable backend differences rather than silently
   skipping a feature or changing its meaning.

**Acceptance criteria**

- A feature-by-feature matrix identifies what must pass and what remains
  unsupported or unverified.
- The supported version and architecture claims are backed by actual runs.

## 02. Provision an isolated Oracle test service

1. Select a pinned Oracle Database Free container image. One candidate is
   [`gvenzl/oracle-free`](https://hub.docker.com/r/gvenzl/oracle-free);
   evaluate its license and tags rather than relying on `latest`.
2. Provide a repeatable local setup, using a narrowly scoped Compose service
   or equivalent, with a localhost-only port and no persistent data volume.
3. Generate or supply disposable credentials through environment variables
   or CI secrets. Never use real credentials or commit passwords.
4. Create only the privileges and isolated user/schema needed for Django's
   test database lifecycle. Verify Django's Oracle test settings, including
   test-user and tablespace creation or an explicitly pre-created equivalent.
5. Wait for actual database readiness with a timeout before running Django
   checks. A running container is not necessarily a ready database.
6. Stop and remove only the test container and its task-specific resources,
   including after failures.

**Acceptance criteria**

- A clean startup, connection check, test run, and cleanup are repeatable.
- Startup timeouts and insufficient privileges fail explicitly.
- No shared database, unrelated container, or existing data is modified.

## 03. Add an optional Oracle driver and test settings

1. Configure the `oracledb` driver as an optional test or development
   dependency, with constraints compatible with the supported Django and
   Python versions. Verify whether thin mode is sufficient; avoid requiring
   Oracle Instant Client unless testing shows it is necessary.
2. Add explicit test-only settings selected by an environment variable or
   separate settings module. Missing Oracle configuration must fail rather
   than falling back to SQLite.
3. Configure distinct, isolated test schemas for multiple aliases when
   testing independent databases. If an alias is a Django test mirror, label
   it as such and do not claim independent-database coverage.
4. Keep SQLite settings as the default. Refactor backend-specific assertions
   in `tests/test_matrix.py` into appropriately scoped tests instead of
   weakening or deleting SQLite coverage.

**Acceptance criteria**

- SQLite tests run without installing `oracledb`.
- Oracle tests report the actual Oracle vendor and database version, and
  cannot accidentally pass against SQLite.
- Test setup creates and cleans up only isolated test resources.

## 04. Execute the real ORM contract on Oracle

Adapt reusable fixtures and add focused tests against a real Oracle instance:

1. `CountSubquery` and `SumSubquery`: correlated rows, empty inputs, nulls,
   integers, decimals, floating point, selected fields, and expression
   annotations.
2. Scalar and multi-value extraction: field selection, first-row ordering,
   slices, nulls, bound defaults, and empty querysets. Verify Oracle-specific
   row-limiting syntax rather than assuming `LIMIT 1` is portable.
3. `JsonExtract` and date functions: nested paths, supported output types,
   missing/null values, dates and reference dates, joins, and bind parameters.
4. `JsonAggSubquery`, `ConcatValuesSubquery`, and `MethodFromSubquery`:
   documented result shapes, JSON array expansion, ordering, empty results,
   nulls, numeric types, and separator behavior. Where no implementation
   exists, assert an explicit unsupported error until it is implemented.
5. Filtering and ordering: ensure the documented filter contract produces
   correct results on the actual database, including null and empty-string
   differences where relevant.
6. Connection aliases: verify SQL compilation and execution against the
   selected connection, including a non-default Oracle alias when properly
   isolated.
7. Malformed identifiers, paths, and unsupported combinations must fail
   explicitly; values supplied by callers must remain bound parameters.

Use backend-specific expectations only for documented, intentional behavior.
An expected failure must identify a tracked limitation and must not be used
to claim the corresponding feature is supported.

**Acceptance criteria**

- Tests assert real returned values and types for every feature claimed as
  supported.
- Null, empty, ordering, correlation, aliases, and error cases are exercised.
- No test silently switches databases or treats an unexpected failure as a
  pass.

## 05. Fix and document Oracle-specific implementations

Implement only the generic behavior required by the agreed contract:

- Compile SQL for the actual connection and selected Oracle version.
- Replace nonportable row limiting and unsupported SQL constructs.
- Use Django expression compilation and bound parameters for values.
- Validate and quote identifiers and other SQL metadata.
- Preserve existing SQLite behavior and public APIs where feasible.
- Raise a clear exception for operations that cannot be implemented reliably;
  document them as unsupported rather than returning misleading results.

Add a regression test for each fix and run it against Oracle and SQLite when
the behavior is shared. Recheck previously reported expression-composition
issues against the current worktree; do not assume they remain unfixed.

**Acceptance criteria**

- Each claimed Oracle feature has a passing integration test.
- SQLite regressions and API changes are explicitly addressed.
- The compatibility matrix matches actual support, including partial support.

## 06. Add a GitHub Actions Oracle job

1. Start the pinned Oracle image on an isolated Linux runner or as a service.
2. Use ephemeral CI-only credentials and verify database readiness with a
   bounded timeout.
3. Install the optional driver and configure the Oracle test settings.
4. Run Django checks and the Oracle contract suite on a representative
   supported version pair.
5. Expand the version matrix according to the support contract and CI
   resource limits. At minimum, exercise every advertised feature and the
   relevant Django version boundaries.
6. Make the job blocking before declaring Oracle supported. Container
   startup, test failures, and missing drivers must fail the job.
7. Publish actionable failure diagnostics without logging credentials or
   connection secrets.

**Acceptance criteria**

- Oracle tests run in CI against the real service on pushes and pull requests.
- The existing SQLite matrix remains green.
- Oracle support is not declared based on a skipped or non-blocking job.

## 07. Document usage and support status

Update the library's compatibility and development documentation with:

- Local prerequisites, image version, startup, readiness, test commands, and
  targeted cleanup.
- Required environment variables without real passwords.
- A feature/backend matrix with tested Oracle and SQLite versions.
- Oracle's supported and unsupported features, result differences, resource
  requirements, and image/license references.
- How to run the existing SQLite suite independently of Oracle.

Do not edit historical release notes to imply that an earlier release
supported Oracle. Describe new support in the appropriate future release
notes.

**Acceptance criteria**

- A maintainer can reproduce the Oracle run from the documentation.
- Documentation and CI agree on exactly what has been tested.
- The plan records unverified cases and outstanding limitations honestly.

## Instructions for Grok

- Work only in this repository; preserve existing uncommitted changes.
- Execute the numbered steps in order, and report commands, test results,
  feature limitations, and blockers.
- Do not install an Oracle server on the host. Use an isolated container.
- Do not claim Oracle support, or broaden the published support matrix,
  without successful real-database tests and a blocking CI job.
- Do not publish a release or change unrelated code as part of this plan.
- Prefer existing Django functionality over introducing a separate SQL
  engine. Keep all APIs framework-generic and independent of consumer apps.

## Progress

Steps 01–07 are included in version 0.1.3. That version is not published.
The GitHub Oracle job runs when this commit is pushed.

- Image: `gvenzl/oracle-free:23.26.4-slim-faststart`, no volume, localhost
  port 1521, Compose project `django-deep-oracle`.
- Local run: Python 3.14.10, Django 5.2, `oracledb` 2.5.1 thin, banner
  `Oracle AI Database 26ai Free Release 23.26.4.0.0`.
  `tests/test_oracle_contract.py`: 6 passed. The SQLite suite stayed at 56
  passed and does not collect that module.
- CI: blocking job `oracle` for Python 3.12 and Django 5.2. It has not run
  on GitHub until this change is pushed.
- The Oracle contract now executes `JsonAggSubquery`, `ExtractJsonSubquery`,
  `ConcatValuesSubquery`, and `MethodFromSubquery`. An empty text aggregate
  is read back as `""`.
- Not executed: PostgreSQL, MySQL, Django 5.0/5.1 on Oracle, Python 3.10/3.11
  on Oracle. Python 3.14 is not a release version. `default` and `other` are
  two users on one `FREEPDB1`, not two servers. Text `NULL` is read back as
  `""`.
- Release notes for 0.1.2 were not edited. Oracle is not in the release
  support table.
