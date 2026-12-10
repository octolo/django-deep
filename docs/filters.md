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

Each filter reads `params[filter.field]`. Activation keeps the configured
`mask` and the other options set on that filter instance.

- A missing key does not apply that filter. An empty string does not either.
  `False` and `0` do apply. A present `None` filters with `isnull` when the
  allowlist permits that lookup. An allowlist of `exact` alone rejects it.
- A value prefixed with `-=` negates the filter with `~Q`.
- A name in `mandatory_filters` that is missing or an empty string raises
  `PermissionDenied`. `False`, `0`, and `None` count as present.
- Boolean text accepts `true`, `false`, `1`, `0`, `yes`, and `no`, without
  case sensitivity. Any other non-empty value raises `ValidationError`.
- Integer, float, and decimal values raise `ValidationError` when conversion
  fails.
- Date, time, and datetime values stay raw strings unless the filter sets
  `secure_date`, `secure_time`, or `secure_datetime`. Those flags parse with
  `fromisoformat` and raise `ValidationError` on invalid text.
- `DeepListFilter` splits on `,` and uses the `in` lookup. `choices` keeps
  the request tokens. `converter` parses each token, for example `int` or
  `uuid.UUID`.
- `DeepMultipleChoiceFilter` is the same list filter with an `association`
  from the accepted token to the stored value. It is exported from
  `django_deep.filters`. When `choices` is set and every supplied token falls
  outside it, the filter raises `ValidationError`.
- `DeepRangeFilter` reads `low,high`. An empty side is an open bound.
  `inclusive=(True, True)` uses `gte` and `lte`. `converter` parses each bound.
- `DeepSearchFilter` splits the text on whitespace. Each term matches any of
  `fields` with `lookup` (default `icontains`). `term_operator` is `and` or
  `or` and is the only combination between terms.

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
Parentheses group a family, and a `~` inside a group does not change the
operator outside it. A `~` that does not stand between two expressions raises
`SyntaxError`. There is no escape syntax: `,`, `(`, `)`, `f`, and `~` are
always tokens.

Request keys are `i` (include), `x` (exclude), and `o` (order). An empty
include or exclude applies no `Q`. Text that does not start with `f` or `(`
raises `SyntaxError`. An unclosed call, a closing parenthesis with nothing
open, an empty group, and `f()` with no id also raise `SyntaxError`.

Order tokens are separated by `,`. A leading `-` sorts descending. `.` in a
token becomes `__`. `order_enable=True` is required before `order_by` runs.
`order_association` maps a public name to an ORM path. `order_base` appends
fallback fields that were not requested.

Ordering is open when neither an allowlist nor `order_authorized` is set. A
non-empty `order_authorized` list, or an allowlist, rejects every other name
with `FieldError`. An allowlist takes precedence over `order_authorized`.

`DEEP_FILTER`, `DEEP_FAMILY`, `DEEP_OR`, and `DEEP_SPLIT` can change these
tokens. The tested public syntax is the default set above.
