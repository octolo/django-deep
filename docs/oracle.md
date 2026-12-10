# Oracle container tests

SQLite remains the release backend. This page describes one representative
Oracle run. It does not add Oracle to the Python 3.10–3.12 and Django 5.0–5.2
matrix in `docs/compatibility.md`.

## Image

| Item | Value |
| --- | --- |
| Image | `gvenzl/oracle-free:23.26.4-slim-faststart` |
| Manifest seen by the local pull | `sha256:cebd977833411a42170777d8e9ccf616a028a2bb137ae96498354ab6c7510268` |
| Product banner | Oracle AI Database 26ai Free Release 23.26.4.0.0 |
| Service | `FREEPDB1` |
| Port | `1521`, bound to `127.0.0.1` only |
| Architectures | The tag is multi-arch. The local Apple Silicon pull resolved `linux/arm64`. GitHub-hosted Ubuntu uses `linux/amd64` from the same tag. |

Do not use the floating `latest` tag. The image has no persistent volume.
Compose project name is `django-deep-oracle`. The only container name is
`django-deep-oracle-test`.

The image redistributes Oracle Database Free. Use is under the
[Oracle Free Use Terms and Conditions](https://www.oracle.com/downloads/licenses/oracle-free-license.html).
Image build notes are in the
[gvenzl/oci-oracle-free](https://github.com/gvenzl/oci-oracle-free) repository.
The image does not declare a Docker healthcheck. Compose calls
`/opt/oracle/healthcheck.sh` and waits up to 360 seconds.

## Driver and settings

`oracledb` is the optional extra `oracle` (`oracledb>=2.2,<3`). Thin mode is
sufficient. Instant Client is not required. SQLite tests do not install it.

`tests/settings_oracle.py` raises `ImproperlyConfigured` when
`ORACLE_PASSWORD` is missing. It does not fall back to SQLite. Django treats
`NAME` as a SID when `PORT` is set, so the settings use an easy-connect
string `host:port/FREEPDB1` and leave `HOST` and `PORT` empty.

`default` and `other` are the users `DEEP_DEFAULT` and `DEEP_OTHER` on the
same `FREEPDB1` service. They are isolated schemas, not two database servers.
Django creates those users from `SYSTEM`, grants the test privileges, and
drops them afterwards. Tablespaces stay the existing `USERS` and `TEMP`
(`TEST.CREATE_DB` is false). No password is stored in the repository.

## How to run

SQLite only:

```bash
pytest
```

Oracle contract, then removal of this Compose project even if the tests fail:

```bash
export ORACLE_PASSWORD="$(openssl rand -hex 16)"
make oracle-test
```

`make oracle-down` removes the project if a run was interrupted outside the
script. Set `PYTHON` to override `.venv/bin/python`. Optional variables:
`ORACLE_HOST` (default `127.0.0.1`), `ORACLE_PORT` (default `1521`),
`ORACLE_SERVICE` (default `FREEPDB1`), `ORACLE_USER` (default `SYSTEM`).

`tests/test_oracle_contract.py` is collected only when
`DJANGO_DEEP_DATABASE=oracle`. `make oracle-test` sets that variable and
`--ds=tests.settings_oracle`. Running the file without the variable collects
nothing and pytest exits non-zero. A connection that is not Oracle fails the
tests.

CI job `oracle` in `.github/workflows/ci.yml` is blocking. It uses Python
3.12, Django 5.2, a generated password masked in the log, and the same
Compose file. The SQLite matrix does not install `oracledb` and does not
collect this module. That GitHub job has not been observed yet: it runs when
this change is pushed. The local evidence below is the run that selected the
contract.

## Local result

Command: `scripts/oracle-test.sh` against the pinned image, after
`manage.py check --settings=tests.settings_oracle --database default`.

| Piece | Value |
| --- | --- |
| Python | 3.14.10, the only local interpreter. It is not a supported release version |
| Django | 5.2 |
| Driver | `oracledb` 2.5.1, thin mode |
| Database | Oracle AI Database 26ai Free Release 23.26.4.0.0 |
| Tests | `tests/test_oracle_contract.py`: 6 passed |

The representative CI pair remains Python 3.12 and Django 5.2. Python 3.14
is not declared in `requires-python` classifiers or the release matrix.

## Contract covered by that run

Returned values were checked, not only the SQL text.

| Behavior | Result on this Oracle |
| --- | --- |
| `CountSubquery` | Correlated row count, nulls skipped, empty queryset is `0` |
| `SumSubquery` | Decimal and float sums, a decimal annotation sum, empty queryset is `0` |
| `MinSubquery`, `MaxSubquery`, `AvgSubquery` | Decimal results. Empty `MIN` is `NULL`. A numeric `default` is inlined |
| `ExtractValueSubquery` | `FETCH FIRST 1 ROW ONLY`. A sliced `ORDER BY` keeps the first email. A null decimal uses the bound default. An empty queryset is SQL `NULL` |
| `ExtractMultipleValuesSubquery` | `TO_NCHAR` columns joined by `N'(::)'` |
| `JsonExtract` | Text, boolean, integer, date, decimal, `items__0__email`, a hyphenated key, a related `user_to_emails__metadata` lookup. A missing integer path is `NULL` |
| `age_expr_from_date_expr` | Approximate years, `(reference - date) / 365.25` |
| `days_expr_from_date_expr` | `timedelta` day count |
| `calendar_age_expr_from_date_expr` | Anniversaries, one day before and on the anniversary |
| `JsonAggSubquery` | JSON array of objects, ordered by the queryset. An empty queryset is `[]` |
| `ExtractJsonSubquery` | First row as one JSON object. An empty queryset is `NULL` |
| `ConcatValuesSubquery` | Rows joined by `:)(:`. A null column drops that row. An empty queryset is read back as `""` |
| `MethodFromSubquery` | `JSON_TABLE` groups `{value, total}`, null elements first. Empty JSON input is `[]`. `mode="concat"` uses `:)(:` and an empty result is `""` |
| Filters | `DeepStringFilter` on `username` |
| Aliases | `other` is a second user on the same service and does not see `default` rows |
| Errors | Invalid column and JSON path raise `FieldError` |

Subquery aliases are quoted. Oracle rejects an unquoted identifier that
starts with `_`.

Slice an ordered queryset before extracting a row. Oracle drops `ORDER BY`
inside an unsliced subquery, so the outer `FETCH FIRST` alone does not choose
the ordered row.

## Differences

Text `NULL` is read back as `""`. Django does this because Oracle stores an
empty string as `NULL`. A missing text JSON path, an empty text extract, an
empty `ConcatValuesSubquery`, and an empty `MethodFromSubquery` concat are
therefore `""`. An integer JSON path still returns `None`. An empty
`JsonAggSubquery` and an empty JSON `MethodFromSubquery` stay `[]`.

PostgreSQL and MySQL were not started. Django 5.0 and 5.1 were not run
against Oracle. Python 3.10 and 3.11 were not run against Oracle.
`docs/release-0.1.2.md` does not include this run. The GitHub `oracle` job
is blocking and has not been observed until this change is pushed.
