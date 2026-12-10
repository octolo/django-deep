from typing import Any, ClassVar, NoReturn, Optional

from django.conf import settings
from django.core.exceptions import FieldError
from django.db.models import CharField, QuerySet, Subquery

from django_deep.columns import numeric_literal, quote_selected_column
from django_deep.vendor import connection_vendor


concat_separator = getattr(settings, "CONCAT_SEPARATOR", ":)(:")
concat_symbol = getattr(settings, "CONCAT_SYMBOL", "(::)")


class ConcatValuesSubquery(Subquery):
    """Concatenate field values from a queryset.

    Each row joins the selected columns with ``(::)``. Rows are joined with
    ``:)(:``. Values are not escaped: a field value that contains either
    marker cannot be split again. A null column makes the row expression null,
    and SQLite then skips that row. Pass ``null=["column"]`` to replace that
    column with ``0`` before joining. An empty queryset returns ``NULL``.
    Order follows a sliced queryset. SQLite uses ``group_concat``. Oracle uses
    ``LISTAGG`` and ``TO_NCHAR`` so national-character columns can be joined.
    An empty Oracle result is read back as an empty string.
    """

    separator: ClassVar[str] = concat_separator
    templates: ClassVar[dict] = {
        "postgresql": (
            "(SELECT STRING_AGG(%(string_contact)s, '%(separator)s') "
            "FROM (%(subquery)s) %(name)s)"
        ),
        "mysql": (
            "(SELECT GROUP_CONCAT(%(string_contact)s) FROM (%(subquery)s) %(name)s)"
        ),
        "sqlite": (
            "(SELECT group_concat(%(string_contact)s, '%(separator)s') "
            "FROM (%(subquery)s) %(name)s)"
        ),
        "oracle": (
            "(SELECT LISTAGG(%(string_contact)s, N'%(separator)s') "
            "%(within_group)s FROM (%(subquery)s) %(name)s)"
        ),
    }
    template_ifnull: ClassVar[str] = "COALESCE(%s, %s)"
    concat = f"'{concat_symbol}'"
    output_field = CharField()

    def raise_not_implemented(self, conf: str) -> NoReturn:
        """Raise NotImplementedError for unsupported vendor."""
        raise NotImplementedError(
            f"ConcatValuesSubquery {conf} is not implemented for {self.vendor}"
        )

    def ifnull(self, field: str, **extra: Any) -> str:
        """Replace a listed column with a numeric literal when it is null."""
        bare = field.replace('"', "")
        nulls = {str(name).lower() for name in (extra.get("null") or [])}
        if field.lower() not in nulls and bare.lower() not in nulls:
            return field
        replacement = extra.get(f"{bare}_ifnull", extra.get(f"{field}_ifnull", "0"))
        replacement = numeric_literal(replacement, f"Null replacement for {bare!r}")
        return self.template_ifnull % (field, replacement)

    def get_concat(self, fields: list, **extra: Any) -> str:
        """Generate CONCAT expression for MySQL/SQLite."""
        fs = [self.ifnull(field, **extra) for field in fields]
        concat_str = f"|{self.concat}|".join(fs)
        fs = concat_str.split("|")
        return f"CONCAT({self.separator.join(fs)})"

    def get_postgresql_concat(self, fields: list, **extra: Any) -> str:
        """Generate concatenation expression for PostgreSQL."""
        return f"||{self.concat}||".join(
            [self.ifnull(field, **extra) for field in fields]
        )

    def get_oracle_concat(self, fields: list, **extra: Any) -> str:
        """Join columns as national text. A null column makes the row null."""
        pieces = [f"TO_NCHAR({self.ifnull(field, **extra)})" for field in fields]
        literal = self.concat
        if not literal.upper().startswith("N"):
            literal = f"N{literal}"
        return f" || {literal} || ".join(pieces)

    def get_mysql_concat(self, fields: list, **extra: Any) -> str:
        """Generate concatenation expression for MySQL."""
        return self.get_concat(fields, **extra)

    def get_sqlite_concat(self, fields: list, **extra: Any) -> str:
        """Generate concatenation expression for SQLite."""
        return self.get_postgresql_concat(fields, **extra)

    def __init__(
        self,
        queryset: QuerySet,
        output_field: Optional[CharField] = None,
        *,
        fields: list,
        **extra: Any,
    ) -> None:
        """Initialize the concatenation.

        Args:
            queryset: Rows to concatenate. The queryset is not modified.
            output_field: Result type. Defaults to text.
            fields: Selected column names, in column order.
            **extra: Template values. ``name`` defaults to ``_concat``.
        """
        self.fields = list(fields)
        extra["name"] = extra.get("name", "_concat")
        extra["separator"] = self.separator.replace("'", "''").replace("%", "%%")
        self.concat = extra.get("concat", self.concat)
        super().__init__(queryset, output_field, **extra)

    def as_sql(
        self,
        compiler: Any,
        connection: Any,
        template: Optional[str] = None,
        **extra_context: Any,
    ) -> tuple[str, tuple]:
        """Generate SQL for the connection that compiles this subquery."""
        self.vendor = connection_vendor(connection)
        method_name = f"get_{self.vendor}_concat"
        method = getattr(self, method_name, None)
        if method is None:
            self.raise_not_implemented(method_name)
        context = {**self.extra, **extra_context}
        quoted = [
            quote_selected_column(connection, self.query, field)
            for field in self.fields
        ]
        extra_context["string_contact"] = method(quoted, **context)
        extra_context["name"] = connection.ops.quote_name(str(self.extra["name"]))
        extra_context["within_group"] = ""
        if self.vendor == "oracle":
            extra_context["within_group"] = _oracle_within_group(self.query, connection)
        selected = template or self.templates.get(self.vendor)
        if not selected:
            self.raise_not_implemented("template")
        self.template = selected
        return super().as_sql(
            compiler,
            connection,
            template=selected,
            **extra_context,
        )


def _oracle_within_group(query, connection) -> str:
    """Order ``LISTAGG`` by the queryset ``order_by`` when those columns exist."""
    parts = []
    for item in getattr(query, "order_by", ()):
        if not isinstance(item, str):
            continue
        descending = item.startswith("-")
        name = item[1:] if descending else item
        try:
            column = quote_selected_column(connection, query, name)
        except FieldError:
            continue
        parts.append(f"{column} DESC" if descending else column)
    if not parts:
        return ""
    return "WITHIN GROUP (ORDER BY " + ", ".join(parts) + ")"


def split_concat(stats: str, fields: list, **kwargs: Any) -> Any:
    """Split a ``ConcatValuesSubquery`` string back into rows.

    Args:
        stats: Packed text, or an empty value.
        fields: Column names, in the order they were concatenated.
        **kwargs: ``separator``, ``concat``, and ``int_fields``.

    Returns:
        A list of row dictionaries, or ``stats`` when it is empty.
    """
    if stats:
        concat = kwargs.get("concat", concat_symbol)
        separator = kwargs.get("separator", concat_separator)
        int_fields = kwargs.get("int_fields", ["total"])
        return [
            {
                field: int(s[idx]) if field in int_fields else s[idx]
                for idx, field in enumerate(fields)
            }
            for stat in stats.split(separator)
            for s in [stat.split(concat)]
        ]
    return stats
