# Dynamic filters

`DeepParser`, `DeepFilterManager`, and the typed filter classes are an optional
query-parameter layer. Expression helpers do not import them. Omit this layer
when a view builds `Q` objects directly.

## Allowlist

`FilterAllowlist` names the filters and order fields a caller may request.

```python
from django_deep.filters import FilterAllowlist

allowlist = FilterAllowlist(
    {"username": {"exact"}, "username_in": {"in"}},
    ordering=["username"],
)
```

`exact` means the model field with no lookup suffix. A manager filter whose
`field` or `mask` is outside the allowlist raises `FieldError` at construction.
Without an allowlist, only the filter instances passed to `DeepFilterManager`
can run. Parameters that do not match one of those fields are ignored.

## DeepFilterManager

Each filter reads `params[filter.field]`.

- A missing or empty value does not apply that filter.
- A value prefixed with `-=` negates the filter with `~Q`.
- A name in `mandatory_filters` that is missing or empty raises
  `PermissionDenied`.
- Boolean text accepts `true`, `false`, `1`, `0`, `yes`, and `no`, without
  case sensitivity. Any other non-empty value raises `ValidationError`.
- Integer, float, and decimal values raise `ValidationError` when conversion
  fails.
- Date, time, and datetime values stay raw strings unless the filter sets
  `secure_date`, `secure_time`, or `secure_datetime`. Those flags parse with
  `fromisoformat` and raise `ValidationError` on invalid text.
- `DeepListFilter` splits on `,` and uses the `in` lookup.

## DeepParser grammar

The default expression syntax is:

```text
f(id,arg)
f(id,arg)~f(other,arg)
(f(id,arg)~f(other,arg))
```

`f(id,arg)` calls the filter object whose `id` is `id`. The object must
provide `sql(request_params, params)`. An unknown id raises `FieldError`.
When an allowlist is set, the id must be one of its filter names.

`~` between filters at the same level is OR. Filters without `~` are AND.
Parentheses group a family. There is no escape syntax: `,`, `(`, `)`, `f`,
and `~` are always tokens.

Request keys are `i` (include), `x` (exclude), and `o` (order). An empty
include or exclude applies no `Q`. Text that does not start with `f` or `(`
raises `SyntaxError`. An unclosed call also raises `SyntaxError`.

Order tokens are separated by `,`. A leading `-` sorts descending. `.` in a
token becomes `__`. `order_enable=True` is required before `order_by` runs.
`order_association` maps a public name to an ORM path. `order_base` appends
fallback fields that were not requested.

Ordering is open when neither an allowlist nor `order_authorized` is set. A
non-empty `order_authorized` list, or an allowlist, rejects every other name
with `FieldError`. An allowlist takes precedence over `order_authorized`.

`DEEP_FILTER`, `DEEP_FAMILY`, `DEEP_OR`, and `DEEP_SPLIT` can change these
tokens. The tested public syntax is the default set above.
