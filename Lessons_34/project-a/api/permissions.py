"""Права доступу REST API.

Зведення (деталі — у docstring кожного класу та в README):

* читання каталогу — всім; запис у категорії — лише `IsAdminUser`;
* запис у книги — адміністратор (будь-яка книга) АБО користувач із модельними правами
  (група «Бібліотекарі»), але лише для **власних** книг (`IsOwnerOrReadOnly`);
* замовлення й кошик — тільки `IsAuthenticated`, і кожен бачить лише своє.
"""

from __future__ import annotations

from rest_framework.permissions import SAFE_METHODS, BasePermission


class IsOwnerOrReadOnly(BasePermission):
    """Читати можна будь-який об'єкт, змінювати — лише власнику.

    Власник визначається за зовнішнім ключем, ім'я якого береться з атрибута `owner_field` view
    (за замовчуванням `created_by`; для замовлень — `user`). Порівнюється `<owner_field>_id`, тож
    додаткового запиту до БД немає. Якщо власника немає (напр. акаунт автора видалено і поле стало
    NULL) — змінювати такий об'єкт може лише той, хто обходить цю перевірку (адміністратор).
    """

    default_owner_field = "created_by"

    def has_object_permission(self, request, view, obj) -> bool:
        if request.method in SAFE_METHODS:
            return True
        owner_field = getattr(view, "owner_field", self.default_owner_field)
        owner_id = getattr(obj, f"{owner_field}_id", None)
        return bool(request.user and request.user.is_authenticated and owner_id == request.user.pk)


class IsAdminOrReadOnly(BasePermission):
    """Читати — усім (включно з анонімами), змінювати — лише персоналу (`is_staff`)."""

    def has_permission(self, request, view) -> bool:
        if request.method in SAFE_METHODS:
            return True
        return bool(request.user and request.user.is_authenticated and request.user.is_staff)
