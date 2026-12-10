# Manager helpers and MemoryQuerySet

`DeepManager` is a façade. Every expression class can be constructed and
annotated without it. A model that keeps Django's default manager can still
use `CountSubquery`, `SumSubquery`, `JsonExtract`, and the other expression
classes.

## Relation configuration

`auto_related` applies two class attributes:

- `select_related`: tuple of foreign-key names passed to `select_related`.
- `prefetch_related`: tuple of names passed to `prefetch_related`.

A subclass inherits both tuples. `auto_related(select_related=...,
prefetch_related=...)` replaces them for that call and leaves the class
attributes unchanged. An empty tuple applies neither clause.

For each prefetch name `roles`, `get_prefetch_related` uses the manager
attribute `prefetch_roles` when it exists. That attribute may be another
lookup string or a Django `Prefetch` object. Otherwise the original name is
used. This is relation configuration on the manager, not an application
workflow.

## MemoryQuerySet

`MemoryQuerySet` holds instances already in memory. Tests use it to check
exact attribute filters without a database round-trip. It is not a substitute
for a database queryset.

Supported:

- `all`, `count`, iteration, and slicing over the cached instances.
- `filter` and `get` with exact attribute equality.
- `order_by` on direct attributes, with a leading `-` for descending order.

Rejected:

- A lookup such as `username__in` raises `AttributeError`.
- A positional `Q` object raises `TypeError`.
- `exclude`, `annotate`, `alias`, `aggregate`, `distinct`, `values`,
  `values_list`, `select_related`, `prefetch_related`, `select_for_update`,
  `update`, `delete`, `create`, and `bulk_create` raise `NotImplementedError`.

Relations, SQL expressions, and transactions are outside this cache.
