from typing import Any, ClassVar, NoReturn

from django.core.exceptions import FieldError
from django.db.models import CharField, JSONField, QuerySet, Subquery

from django_deep.columns import (
    numeric_literal,
    quote_selected_column,
    validate_identifier,
)
from django_deep.vendor import connection_vendor

_AGGREGATES = {"COUNT", "SUM", "MIN", "MAX", "AVG"}

json_template = """(SELECT
    %(vendor_data)s AS %(name)s
FROM (SELECT
    %(additional)s
    %(vendor_method)s AS %(valagg)s,
    %(method)s(%(method_field)s) AS %(valmethod)s
FROM (%(subquery)s) as s1
GROUP BY %(group_by)s) as subquery)"""


concat_template = """(SELECT
    %(vendor_data)s AS %(name)s
FROM (SELECT
    %(concat_fields)s AS concatfields
FROM (SELECT
    %(additional)s
    %(vendor_method)s AS %(valagg)s,
    %(method)s(%(method_field)s) AS %(valmethod)s
FROM (%(subquery)s) as s1
GROUP BY %(group_by)s) as subquery) as s2)"""


class MethodFromSubquery(Subquery):
    """Expand a JSON array column, group by each element, then aggregate.

    On SQLite, ``mode="json"`` returns a JSON list of objects ordered by the
    element, with null elements first. Each object has ``value``, ``total``,
    and any ``additional_fields``. ``COUNT`` and ``SUM`` use 0 when every
    aggregated value is null. ``MIN``, ``MAX``, and ``AVG`` keep SQL null.
    A null array, an empty array, and an empty queryset all return ``[]``.
    ``mode="concat"`` joins ``value(::)total`` with ``:)(:``. A null element
    becomes an empty string. No groups returns ``NULL`` on SQLite. Oracle
    reads that empty text result back as ``""``. Oracle expands the array
    with ``JSON_TABLE``. Other vendors stay experimental.
    """

    template_json = json_template
    template_concat = concat_template
    templates: ClassVar[dict] = {
        "postgresql_json": "json_agg(subquery)",
        "mysql_json": "JSON_ARRAYAGG(subquery)",
        "sqlite_json": "json_group_array(subquery)",
        "oracle_json": "JSON_ARRAYAGG(subquery)",
        "postgresql_concat": "STRING_AGG(concatfields, ',')",
        "mysql_concat": "GROUP_CONCAT(concatfields)",
        "sqlite_concat": "GROUP_CONCAT(concatfields)",
        "oracle_concat": "LISTAGG(concatfields, ',')",
        "postgresql_method": "jsonb_array_elements_text(%s)",
        "mysql_method": "JSON_UNQUOTE(JSON_EXTRACT(%s, '$[*]'))",
        "sqlite_method": "json_each(%s).value",
        "oracle_method": "JSON_VALUE(%s, '$[*]')",
    }
    template_ifnull: ClassVar[str] = "COALESCE(%s, %s)"
    concat = "'(::)'"
    output_field = CharField()

    def raise_not_implemented(self, conf: str) -> NoReturn:
        """Raise NotImplementedError for unsupported vendor."""
        raise NotImplementedError(
            f"MethodFromSubquery {conf} is not implemented for {self.vendor}"
        )

    def ifnull(self, field: str, **extra: Any) -> str:
        """Replace a listed column with a numeric literal when it is null."""
        if field not in extra.get("null", []):
            return field
        replacement = numeric_literal(
            extra.get(f"{field}_ifnull", "0"),
            f"Null replacement for {field!r}",
        )
        return self.template_ifnull % (field, replacement)

    def get_concat(self, fields: list, **extra: Any) -> str:
        """Generate CONCAT expression for MySQL/SQLite."""
        fs = [self.ifnull(field, **extra) for field in fields]
        concat_str = f"|{self.concat}|".join(fs)
        fs = concat_str.split("|")
        return f"CONCAT({', '.join(fs)})"

    def get_postgresql_concat(self, fields: list, **extra: Any) -> str:
        """Generate concatenation expression for PostgreSQL."""
        return f"||{self.concat}||".join(
            [self.ifnull(field, **extra) for field in fields]
        )

    def get_oracle_concat(self, fields: list, **extra: Any) -> str:
        """Generate concatenation expression for Oracle."""
        return f"||{self.concat}||".join(
            [self.ifnull(field, **extra) for field in fields]
        )

    def get_mysql_concat(self, fields: list, **extra: Any) -> str:
        """Generate concatenation expression for MySQL."""
        return self.get_concat(fields, **extra)

    def get_sqlite_concat(self, fields: list, **extra: Any) -> str:
        """Generate concatenation expression for SQLite."""
        return self.get_concat(fields, **extra)

    def __init__(self, queryset: QuerySet, agg_field: str, **extra: Any) -> None:
        """Initialize the array grouping.

        Args:
            queryset: Rows whose ``agg_field`` contains a JSON array.
            agg_field: Selected JSON column to expand.
            **extra: ``mode``, ``method``, ``method_field``, and grouping names.
        """
        self.agg_field = validate_identifier(agg_field)
        mode = extra.pop("mode", "json")
        if mode not in {"json", "concat"}:
            raise FieldError(f"Invalid MethodFromSubquery mode: {mode!r}.")
        self._agg_mode = "_" + mode
        self._add_fields = [
            validate_identifier(name) for name in extra.get("additional_fields", [])
        ]
        self._group_by = [
            validate_identifier(name) for name in extra.get("group_by", [])
        ]
        method = extra.get("method", "COUNT")
        validate_identifier(method, kind="aggregate")
        if method.upper() not in _AGGREGATES:
            raise FieldError(f"Invalid aggregate name: {method!r}.")
        extra["method"] = method
        extra["method_field"] = validate_identifier(extra.get("method_field", "id"))
        extra["name"] = validate_identifier(
            extra.get("name", "_method_from"), kind="alias"
        )
        extra["valagg"] = validate_identifier(
            extra.get("valagg", "valagg"), kind="alias"
        )
        extra["valmethod"] = validate_identifier(
            extra.get("valmethod", "total"), kind="alias"
        )
        result_field = JSONField() if mode == "json" else CharField()
        super().__init__(queryset, output_field=result_field, **extra)

    def as_sql(
        self,
        compiler: Any,
        connection: Any,
        template: str | None = None,
        **extra_context: Any,
    ) -> tuple:
        """Compile the method aggregate for ``connection``'s vendor."""
        self.vendor = connection_vendor(connection)
        if self.vendor == "sqlite":
            return self._as_sqlite(compiler, connection)
        if self.vendor == "oracle":
            return self._as_oracle(compiler, connection)
        quote = connection.ops.quote_name
        template_key = f"{self.vendor}_method"
        if template_key not in self.templates:
            self.raise_not_implemented("method")
        extra_context["vendor_method"] = self.templates[template_key] % quote(
            self.agg_field
        )
        extra_context["method_field"] = quote(self.extra["method_field"])
        additional = ", ".join(quote(name) for name in self._add_fields)
        extra_context["additional"] = f"{additional}," if additional else ""
        group_by = ", ".join(quote(name) for name in self._group_by)
        valagg = self.extra["valagg"]
        extra_context["group_by"] = f"{group_by}, {valagg}" if group_by else valagg
        data_key = self.vendor + self._agg_mode
        if data_key not in self.templates:
            self.raise_not_implemented(self._agg_mode)
        extra_context["vendor_data"] = self.templates[data_key]
        selected = template or getattr(self, f"template{self._agg_mode}")
        self.template = selected
        if self._agg_mode == "_concat":
            fields = [
                *[quote(name) for name in self._add_fields],
                quote(valagg),
                quote(self.extra["valmethod"]),
            ]
            method_name = f"get_{self.vendor}_concat"
            self.concat = self.extra.get("concat", self.concat)
            method = getattr(self, method_name, None)
            if method is None:
                self.raise_not_implemented(method_name)
            context = {**self.extra, **extra_context}
            extra_context["concat_fields"] = method(fields, **context)
        return super().as_sql(
            compiler,
            connection,
            template=selected,
            **extra_context,
        )

    def _as_sqlite(self, compiler: Any, connection: Any) -> tuple:
        """Return grouped JSON-array aggregates for SQLite."""
        inner_sql, inner_params = self.query.as_sql(compiler, connection)
        array_column = quote_selected_column(connection, self.query, self.agg_field)
        value_column = quote_selected_column(
            connection, self.query, self.extra["method_field"]
        )
        method = self.extra["method"]
        aggregate = f"{method}(s1.{value_column})"
        if method.upper() in {"COUNT", "SUM"}:
            aggregate = f"COALESCE({aggregate}, 0)"
        group_columns = []
        for name in [*self._add_fields, *self._group_by]:
            quoted = quote_selected_column(connection, self.query, name)
            if quoted not in group_columns:
                group_columns.append(quoted)
        selected_extra = ", ".join(f"s1.{column}" for column in group_columns)
        if selected_extra:
            selected_extra = f"{selected_extra}, "
        group_by = ", ".join([*group_columns, "valagg"])
        grouped = (
            f"SELECT {selected_extra}json_each.value AS valagg, "
            f"{aggregate} AS total "
            f"FROM {inner_sql} AS s1, json_each(s1.{array_column}) "
            f"GROUP BY {group_by}"
        )
        if self._agg_mode == "_concat":
            payload = "group_concat(COALESCE(valagg, '') || '(::)' || total, ':)(:')"
        else:
            pairs = [
                f"'{name}', {quote_selected_column(connection, self.query, name)}"
                for name in self._add_fields
            ]
            pairs.extend(["'value', valagg", "'total', total"])
            payload = (
                "COALESCE(json_group_array(json_object("
                + ", ".join(pairs)
                + ")), json_array())"
            )
        sql = f"(SELECT {payload} FROM ({grouped}) AS grouped ORDER BY valagg)"
        return sql, inner_params

    def _as_oracle(self, compiler: Any, connection: Any) -> tuple:
        """Expand a JSON array with ``JSON_TABLE`` and aggregate each element."""
        inner_sql, inner_params = self.query.as_sql(compiler, connection)
        array_column = quote_selected_column(connection, self.query, self.agg_field)
        value_column = quote_selected_column(
            connection, self.query, self.extra["method_field"]
        )
        method = self.extra["method"].upper()
        aggregate = f"{method}(s1.{value_column})"
        if method in {"COUNT", "SUM"}:
            aggregate = f"COALESCE({aggregate}, 0)"
        group_columns = []
        for name in [*self._add_fields, *self._group_by]:
            quoted = quote_selected_column(connection, self.query, name)
            if quoted not in group_columns:
                group_columns.append(quoted)
        selected_extra = ", ".join(f"s1.{column}" for column in group_columns)
        if selected_extra:
            selected_extra = f"{selected_extra}, "
        group_by = ", ".join([*group_columns, "jt.element_value"])
        grouped = (
            f"SELECT {selected_extra}jt.element_value AS valagg, "
            f"{aggregate} AS total "
            f"FROM ({inner_sql}) s1, "
            f"JSON_TABLE(s1.{array_column}, '$[*]' COLUMNS ("
            "element_value NVARCHAR2(2000) PATH '$' NULL ON ERROR)) jt "
            f"GROUP BY {group_by}"
        )
        if self._agg_mode == "_concat":
            payload = (
                "LISTAGG(COALESCE(TO_NCHAR(valagg), N'') || N'(::)' || "
                "TO_NCHAR(total), N':)(:') "
                "WITHIN GROUP (ORDER BY valagg NULLS FIRST)"
            )
        else:
            extra_pairs = ", ".join(
                f"'{name}' VALUE {quote_selected_column(connection, self.query, name)}"
                for name in self._add_fields
            )
            if extra_pairs:
                extra_pairs = f"{extra_pairs}, "
            payload = (
                "COALESCE(JSON_ARRAYAGG(JSON_OBJECT("
                + extra_pairs
                + "'value' VALUE valagg, 'total' VALUE total "
                "NULL ON NULL RETURNING CLOB) "
                "ORDER BY valagg NULLS FIRST RETURNING CLOB), "
                "JSON_ARRAY(RETURNING CLOB))"
            )
        sql = f"(SELECT {payload} FROM ({grouped}) grouped)"
        return sql, inner_params
