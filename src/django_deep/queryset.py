from typing import Any, NoReturn, Optional

from django.core.exceptions import MultipleObjectsReturned, ObjectDoesNotExist
from django.db.models import Model
from django.db.models.query import QuerySet
from django.db.models.sql import Query


def _order_key(item: Any, field: str) -> Any:
    return getattr(item, field, None)


class MemoryQuerySet(QuerySet):
    """In-memory cache for tests. It is not a database queryset.

    Supported operations read the instances passed at construction:
    ``all``, ``count``, ``filter`` on exact attributes, ``order_by`` on those
    attributes, ``get``, iteration, and slicing. ``filter`` and ``get`` compare
    attribute values with ``==``. A lookup name such as ``username__in`` raises
    ``AttributeError``. Positional ``Q`` objects raise ``TypeError``.

    ``exclude``, annotations, aggregation, ``values``, relations,
    ``select_related``, ``prefetch_related``, writes, and transactions raise
    ``NotImplementedError``.
    """

    def __init__(
        self,
        model: Optional[Model] = None,
        data: Optional[list] = None,
        query: Optional[Query] = None,
        using: Optional[str] = None,
        hints: Optional[dict] = None,
    ) -> None:
        if query is None and model is not None:
            query = Query(model)
        super().__init__(model=model, query=query, using=using, hints=hints)
        self._result_cache = list(data or [])
        self._prefetch_done = True

    def __len__(self) -> int:
        """Return number of items in result cache."""
        return len(self._result_cache)

    def __getitem__(self, k: int | slice) -> Any:
        """Get item or slice from result cache."""
        if isinstance(k, slice):
            return self.__class__(
                self.model,
                self._result_cache[k],
                self.query.clone(),
                using=self._db,
                hints=self._hints,
            )
        return self._result_cache[k]

    def _clone(self) -> "MemoryQuerySet":
        """Clone queryset with copied result cache."""
        return self.__class__(
            self.model,
            list(self._result_cache),
            self.query.clone(),
            using=self._db,
            hints=self._hints,
        )

    def all(self) -> "MemoryQuerySet":
        """Return all items."""
        return self._clone()

    def count(self) -> int:
        """Return count of items in result cache."""
        return len(self._result_cache)

    def filter(self, *args: Any, **kwargs: Any) -> "MemoryQuerySet":
        """Filter result cache by exact attribute values."""
        if args:
            raise TypeError(
                "MemoryQuerySet.filter does not accept positional arguments."
            )
        rslt = self._result_cache
        for attr, value in kwargs.items():
            rslt = [obj for obj in rslt if getattr(obj, attr) == value]
        return self.__class__(
            self.model,
            rslt,
            self.query.clone(),
            using=self._db,
            hints=self._hints,
        )

    def order_by(self, *fields: str) -> "MemoryQuerySet":
        """Order result cache by fields."""
        rslt = self._result_cache
        for field in reversed(fields):
            reverse = False
            if field.startswith("-"):
                reverse = True
                field = field[1:]  # noqa: PLW2901
            rslt = sorted(
                rslt,
                key=lambda item: _order_key(item, field),
                reverse=reverse,
            )
        return self.__class__(
            self.model,
            rslt,
            self.query.clone(),
            using=self._db,
            hints=self._hints,
        )

    def get(self, **kwargs: Any) -> Any:
        """Get single object matching criteria."""
        rslt = self._result_cache
        for attr, value in kwargs.items():
            rslt = [obj for obj in rslt if getattr(obj, attr) == value]

        if len(rslt) == 1:
            return rslt[0]
        if not rslt:
            raise ObjectDoesNotExist(
                f"{self.model.__name__} matching query does not exist."
            )
        raise MultipleObjectsReturned(
            f"Multiple {self.model.__name__} objects returned."
        )

    def _unsupported(self, name: str) -> NoReturn:
        raise NotImplementedError(f"MemoryQuerySet does not implement {name}.")

    def exclude(self, *args: Any, **kwargs: Any) -> "MemoryQuerySet":
        self._unsupported("exclude")

    def annotate(self, *args: Any, **kwargs: Any) -> "MemoryQuerySet":
        self._unsupported("annotate")

    def alias(self, *args: Any, **kwargs: Any) -> "MemoryQuerySet":
        self._unsupported("alias")

    def aggregate(self, *args: Any, **kwargs: Any) -> dict:
        self._unsupported("aggregate")

    def distinct(self, *field_names: str) -> "MemoryQuerySet":
        self._unsupported("distinct")

    def values(self, *fields: str, **expressions: Any) -> "MemoryQuerySet":
        del expressions
        self._unsupported("values")

    def values_list(self, *fields: str, flat: bool = False, named: bool = False):
        del flat, named
        self._unsupported("values_list")

    def select_related(self, *fields: str) -> "MemoryQuerySet":
        self._unsupported("select_related")

    def prefetch_related(self, *lookups: Any) -> "MemoryQuerySet":
        self._unsupported("prefetch_related")

    def select_for_update(self, *args: Any, **kwargs: Any) -> "MemoryQuerySet":
        self._unsupported("select_for_update")

    def update(self, **kwargs: Any) -> int:
        self._unsupported("update")

    def delete(self) -> tuple:
        self._unsupported("delete")

    def create(self, **kwargs: Any) -> Any:
        self._unsupported("create")

    def bulk_create(self, objs: list, *args: Any, **kwargs: Any) -> list:
        del objs
        self._unsupported("bulk_create")
