import operator
from typing import Any, Optional

from django.core.exceptions import FieldError
from django.db.models import Count, QuerySet

from . import config as cfg
from .filters.allowlist import FilterAllowlist

_SYNTAX_ERROR = "Invalid syntax of the request interpreter"


class _ExpressionLevel:
    """Filters at one parenthesis level, with the operator before each join."""

    def __init__(self) -> None:
        self.items: list[Any] = []
        self.operators: list[Any] = []

    def add(self, item: Any) -> None:
        """Append an expression. A pending OR binds it; otherwise AND does."""
        if not item:
            return
        if self.items and len(self.operators) == len(self.items):
            self.items.append(item)
            return
        if len(self.operators) != len(self.items) - (1 if self.items else 0):
            raise SyntaxError(_SYNTAX_ERROR)
        if self.items:
            self.operators.append(operator.and_)
        self.items.append(item)

    def mark_or(self) -> None:
        """Record an OR that must be followed by another expression."""
        if not self.items or len(self.operators) != len(self.items) - 1:
            raise SyntaxError(_SYNTAX_ERROR)
        self.operators.append(operator.or_)

    def fold(self) -> Any:
        """Combine this level from left to right."""
        if not self.items:
            if self.operators:
                raise SyntaxError(_SYNTAX_ERROR)
            return False
        if len(self.operators) != len(self.items) - 1:
            raise SyntaxError(_SYNTAX_ERROR)
        result = self.items[0]
        for op, item in zip(self.operators, self.items[1:], strict=True):
            result = op(result, item)
        return result


class DeepParser:
    """Parser for dynamic filter expressions."""

    filters: dict[str, Any]
    include: Optional[Any] = None
    excludes: Optional[Any] = None
    order: Optional[str] = None
    distinct: Optional[Any] = None
    order_enable: bool = False
    order_base: list = []
    order_association: dict = {}
    order_authorized: list = []

    class Param:
        """Parameter keys for parser configuration."""

        _filters: str = "f"
        _include: str = "i"
        _exclude: str = "x"
        _distinct: str = "d"
        _order: str = "o"

    def __init__(
        self,
        queryset: QuerySet,
        params: Optional[dict] = None,
        *args: Any,
        **kwargs: Any,
    ) -> None:
        self.queryset = queryset
        self._reset_expression()
        self.params = params or {}
        self.filters = {fltr.id: fltr for fltr in kwargs.get(self.Param._filters, [])}
        self.allowlist: Optional[FilterAllowlist] = kwargs.get("allowlist")
        self.tokens = cfg._filter + cfg._family + [cfg._split, cfg._or]
        self.include = self.execute(self.params.get(self.Param._include, False))
        self.exclude = self.execute(self.params.get(self.Param._exclude, False))
        self.order = self.params.get(self.Param._order, kwargs.get("order"))
        self.order_base = kwargs.get("order_base", [])
        self.distinct = kwargs.get("distinct", False)
        self.order_enable = kwargs.get("order_enable", False)
        self.order_association = kwargs.get("order_association", {})
        self.order_authorized = kwargs.get("order_authorized", [])
        self.separator = cfg._split

    def execute(self, input_str: Optional[str]) -> Any:
        """Parse input string and build filter expressions."""
        self._reset_expression()
        if not input_str:
            return False
        for char in input_str:
            self._consume(char)
        if self.context:
            raise SyntaxError(_SYNTAX_ERROR)
        compiled = self._levels[-1].fold()
        self._reset_expression()
        return compiled or False

    def _reset_expression(self) -> None:
        """Drop expression state so include and exclude cannot share operators."""
        self.context: list[str] = []
        self.filter_idandargs: list[str] = []
        self.idorarg = ""
        self._levels = [_ExpressionLevel()]

    def _consume(self, char: str) -> None:
        """Handle one character of a filter expression."""
        if char not in self.tokens:
            if not self.context:
                raise SyntaxError("Request interpreter needs a starting condition")
            self.concate_idorarg(char)
            return
        if char == cfg._filter[0]:
            self._open_filter(char)
        elif char in {cfg._filter[1], cfg._family[0]}:
            self._open_group(char)
        elif char in {cfg._filter[2], cfg._family[1]}:
            self._close_group(char)
        elif char == cfg._split and self.context and self.context[-1] == cfg._idorarg:
            self.add_idorarg()
        elif char == cfg._or:
            self._levels[-1].mark_or()

    def _open_filter(self, char: str) -> None:
        if not self.context or self.context[-1] == cfg._family[0]:
            self.context.append(cfg._filter[0])
        else:
            self.concate_idorarg(char)

    def _open_group(self, char: str) -> None:
        if (
            self.context
            and self.context[-1] == cfg._filter[0]
            and char == cfg._filter[1]
        ):
            self.context[-1] = cfg._filter[0] + cfg._filter[1]
        elif char == cfg._family[0]:
            self.context.append(cfg._family[0])
            self._levels.append(_ExpressionLevel())

    def _close_group(self, char: str) -> None:
        if self.context and self.context[-1] == cfg._idorarg:
            self.add_idorarg()
        if (
            char == cfg._filter[2]
            and self.context
            and self.context[-1] == cfg._filter[0] + cfg._filter[1]
        ):
            self.context.pop()
            self.add_filter(self.get_filter_by_idandargs())
        elif (
            char == cfg._family[1]
            and self.context
            and self.context[-1] == cfg._family[0]
        ):
            grouped = self._levels.pop().fold()
            if grouped is False:
                raise SyntaxError(_SYNTAX_ERROR)
            self._levels[-1].add(grouped)
            self.context.pop()
        else:
            raise SyntaxError(_SYNTAX_ERROR)

    def add_idorarg(self) -> None:
        """Add current idorarg to filter_idandargs and reset."""
        self.filter_idandargs.append(self.idorarg)
        self.context.pop()
        self.idorarg = ""

    def concate_idorarg(self, char: str) -> None:
        """Append character to current idorarg."""
        if self.context[-1] != cfg._idorarg:
            self.context.append(cfg._idorarg)
        self.idorarg += char

    def add_filter(self, fltr: Any) -> None:
        """Add one filter to the current parenthesis level."""
        if fltr:
            self._levels[-1].add(fltr)

    def get_filter_by_idandargs(self) -> Any:
        """Resolve one ``f(id,arg)`` call.

        An empty call raises ``SyntaxError``. An unknown id raises
        ``FieldError``.
        """
        if not self.filter_idandargs:
            raise SyntaxError(_SYNTAX_ERROR)
        filter_id = self.filter_idandargs[0]
        if self.allowlist is not None:
            self.allowlist.require_filter(filter_id)
        fltr = self.filters.get(filter_id)
        if fltr is None:
            raise FieldError(f"Unknown filter '{filter_id}'.")
        args = (
            self.filter_idandargs[1]
            if len(self.filter_idandargs) == 2
            else cfg._split.join(self.filter_idandargs[1:])
        )
        self.filter_idandargs = []
        return fltr.sql(self.params, params={fltr.param: args})

    def get_arg_order(self, arg: str) -> Optional[str]:
        """Get order field from argument with direction."""
        assoc = arg.replace("-", "")
        direc = "-" if arg.startswith("-") else ""
        field = self.order_association.get(assoc, assoc)
        if self.allowlist is not None:
            self.allowlist.require_order(assoc)
        elif self.order_authorized and assoc not in self.order_authorized:
            raise FieldError(f"Ordering by '{assoc}' is not allowed.")
        return direc + field

    def order_by(self) -> list:
        args = []
        if self.order:
            args += [o.replace(".", "__") for o in self.order.split(self.separator)]
        args_base = [arg.replace("-", "") for arg in args]
        if self.order_base:
            for ord_base in self.order_base:
                if ord_base.replace("-", "") not in args_base:
                    args.append(ord_base)
        return [
            result for arg in args if (result := self.get_arg_order(arg)) is not None
        ]

    def _apply_include(self) -> None:
        """Apply include filters to queryset."""
        if self.include:
            self.queryset = self.queryset.filter(self.include)

    def _apply_exclude(self) -> None:
        """Apply exclude filters to queryset."""
        if self.exclude:
            self.queryset = self.queryset.exclude(self.exclude)

    def _apply_distinct(self) -> None:
        """Apply distinct to queryset."""
        if not self.distinct:
            return
        if isinstance(self.distinct, str):
            if self.distinct == "count":
                self.queryset = self.queryset.annotate(Count("id"))
            else:
                self.queryset = self.queryset.distinct(self.distinct)
        elif isinstance(self.distinct, bool):
            self.queryset = self.queryset.distinct()
        elif isinstance(self.distinct, (list, tuple)):
            self.queryset = self.queryset.distinct(*self.distinct)

    def _apply_ordering(self) -> None:
        """Apply ordering to queryset."""
        ob = self.order_by()
        if self.order_enable and ob:
            self.queryset = self.queryset.order_by(*ob)

    def get_queryset(self) -> QuerySet:
        self._apply_include()
        self._apply_exclude()
        self._apply_distinct()
        self._apply_ordering()
        return self.queryset
