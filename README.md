# django-deep

Django library for advanced SQL expressions: subqueries (SUM, COUNT, JsonAgg, ConcatValues), JSON extraction, and dynamic filter parsing.

## Features

- **DeepManager** – Custom manager with subquery helpers (`get_sum_sub_query`, `get_count_sub_query`, `get_json_agg_sub_query`, `get_concat_values_sub_query`, `get_method_from_sub_query`) and `JsonExtract` for JSON fields
- **DeepParser** – Parses dynamic filter expressions from string parameters (include, exclude, order, distinct) to build Django Q objects
- **Subqueries** – `SumSubquery`, `CountSubquery`, `JsonAggSubquery`, `ConcatValuesSubquery`, `MethodFromSubquery`, `ExtractValueSubquery`
- **JsonExtract** – JSON path extraction. SQLite is covered by tests; other database templates are experimental
- **MemoryQuerySet** – In-memory cache for tests. Exact attribute matches only. Lookups, `Q` objects, annotations, relations, and writes fail explicitly. See `docs/manager.md`

## Installation

```bash
pip install django-deep
```

## Quick start

```python
from django.db import models
from django.db.models import OuterRef
from django_deep import DeepManager


class Order(models.Model):
    customer = models.ForeignKey("Customer", on_delete=models.CASCADE)
    total = models.DecimalField(max_digits=10, decimal_places=2)


class Customer(models.Model):
    name = models.CharField(max_length=255)
    objects = DeepManager()


# Annotate with subqueries
Customer.objects.annotate(
    order_count=Customer.objects.get_count_sub_query(
        Order.objects.filter(customer_id=OuterRef("pk")),
        count_field="id",
    ),
    order_sum=Customer.objects.get_sum_sub_query(
        Order.objects.filter(customer_id=OuterRef("pk")), sum_field="total"
    ),
)
```

## Subqueries

```python
from django.db.models import OuterRef
from django_deep import DeepManager

# SumSubquery
qs.annotate(total=manager.get_sum_sub_query(Order.objects.filter(...), "total"))

# CountSubquery
qs.annotate(
    cnt=manager.get_count_sub_query(Order.objects.filter(...), count_field="id")
)

# JsonAggSubquery (SQL template depends on the connection vendor)
qs.annotate(items=manager.get_json_agg_sub_query(RelatedModel.objects.filter(...)))
```

Supported Python, Django, and database versions are recorded in
[docs/compatibility.md](docs/compatibility.md). SQLite is the tested backend.
PostgreSQL, MySQL, and Oracle templates are not release support until
executable tests cover them. Upgrade notes for 0.1.2 are in
[docs/release-0.1.2.md](docs/release-0.1.2.md).

## JsonExtract

```python
from django_deep.functions import JsonExtract

# Extract from JSONField
Model.objects.annotate(value=JsonExtract("metadata", "path__to__field"))
```

## Dynamic filters (DeepParser)

Parse include/exclude/order from request params:

```python
parser = DeepParser(
    queryset,
    params={"i": "f(username,ada)", "o": "username"},
    f=[username_filter],
    order_enable=True,
)
qs = parser.get_queryset()
```

`username_filter` is an object with `id`, `param`, and `sql()`. The grammar,
allowlist, and conversion errors are documented in `docs/filters.md`.

## Development

CI checks the Python/Django test matrix, Bandit (medium/high confidence and
severity), runtime dependency advisories, and package builds. Ruff findings are
reported but temporarily non-blocking.

```bash
pip install -e ".[dev]"
pytest
ruff check .
ruff format .
```

## License

GPL-3.0-or-later — see the `LICENSE` file.

## CI packaging check

CI also installs the built wheel(s) in a clean environment and checks their
dependencies and imports without publishing. This installation check is
non-blocking during the initial rollout.

## Local audit

Install the project's development/test dependencies (including both local
packages where applicable), plus the audit tools:

```bash
python -m pip install ruff mypy bandit pip-audit vulture radon xenon pytest pytest-django pytest-cov build twine
make audit
```

Use the activated environment's Python, or pass `make audit PYTHON=/path/to/python`.
On systems without Make, run `python scripts/audit.py` directly. Git is required;
the geoaddress widget tests also require Node.js. The audit reports missing test
suites and runs all available checks even when earlier checks fail.
Xenon checks the absolute C, module B, and average A complexity thresholds. Existing
lint, typing, security, dependency, or test findings can make the audit fail.
CI also runs this audit as a non-blocking job and separately reports Radon maintainability without imposing a threshold.
