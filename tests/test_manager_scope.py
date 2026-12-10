"""DeepManager relation configuration and MemoryQuerySet boundaries."""

import pytest
from django.db.models import OuterRef, Prefetch, Q

from django_deep import DeepManager
from django_deep.queryset import MemoryQuerySet
from django_deep.subqueries import CountSubquery
from tests.testapp.models import Email, Role, User


class EmailManager(DeepManager):
    select_related = ("user",)


class ScopeEmail(Email):
    objects = EmailManager()

    class Meta:
        proxy = True
        app_label = "testapp"


class InheritedEmailManager(EmailManager):
    pass


class InheritedScopeEmail(Email):
    objects = InheritedEmailManager()

    class Meta:
        proxy = True
        app_label = "testapp"


class RoleUserManager(DeepManager):
    prefetch_related = ("roles",)
    prefetch_roles = Prefetch("roles", queryset=Role.objects.order_by("-name"))


class RoleScopeUser(User):
    objects = RoleUserManager()

    class Meta:
        proxy = True
        app_label = "testapp"


@pytest.mark.django_db
def test_expressions_work_without_deep_manager():
    ada = User.objects.create(username="ada")
    Email.objects.create(user=ada, email="ada@example.com")
    annotated = User.objects.annotate(
        email_count=CountSubquery(
            Email.objects.filter(user_id=OuterRef("pk")),
            count_field="id",
        )
    )
    assert annotated.get(username="ada").email_count == 1
    assert not isinstance(User.objects, DeepManager)


@pytest.mark.django_db
def test_auto_related_inherits_and_accepts_a_one_call_override():
    ada = User.objects.create(username="ada")
    Email.objects.create(user=ada, email="ada@example.com")

    email = InheritedScopeEmail.objects.auto_related().get()
    assert email.user.username == "ada"
    assert "user" in InheritedScopeEmail.objects.auto_related().query.select_related

    plain = ScopeEmail.objects.auto_related(select_related=())
    assert not plain.query.select_related
    assert EmailManager.select_related == ("user",)


@pytest.mark.django_db
def test_auto_related_resolves_prefetch_attributes():
    first = Role.objects.create(name="admin")
    second = Role.objects.create(name="staff")
    ada = User.objects.create(username="ada")
    ada.roles.add(first, second)

    loaded = RoleScopeUser.objects.auto_related().get(username="ada")
    assert [role.name for role in loaded.roles.all()] == ["staff", "admin"]

    manager = RoleUserManager()
    manager.prefetch_roles = "roles"
    assert list(manager.get_prefetch_related(("roles",))) == ["roles"]


def test_memory_queryset_rejects_database_operations():
    ada = User(username="ada")
    byron = User(username="byron")
    queryset = MemoryQuerySet(User, [byron, ada])

    assert [item.username for item in queryset[:1]] == ["byron"]
    with pytest.raises(TypeError, match="positional"):
        queryset.filter(Q(username="ada"))
    for name in (
        "exclude",
        "annotate",
        "aggregate",
        "values",
        "select_related",
        "update",
        "delete",
    ):
        with pytest.raises(NotImplementedError, match=name):
            getattr(queryset, name)()
