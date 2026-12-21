"""
Рольова модель контролю доступу (RBAC) — Етап 6.
Забезпечує коректне розмежування 401 Unauthorized та 403 Forbidden.
"""
from rest_framework.permissions import BasePermission

from marketplace.models import UserRole


class IsAuthenticatedJWT(BasePermission):
    """Доступ лише для автентифікованих користувачів (інакше 401)."""

    def has_permission(self, request, view) -> bool:
        return bool(request.user and getattr(request.user, "is_authenticated", False))


class IsSellerOrAdmin(BasePermission):
    """Доступ лише для ролей seller або admin (інакше 403)."""

    message = "Ця дія доступна лише продавцям або адміністраторам."

    def has_permission(self, request, view) -> bool:
        if not (request.user and getattr(request.user, "is_authenticated", False)):
            return False
        return request.user.role in (UserRole.SELLER, UserRole.ADMIN)


class IsAdminRole(BasePermission):
    """Доступ лише для ролі admin (інакше 403)."""

    message = "Ця дія доступна лише адміністратору платформи."

    def has_permission(self, request, view) -> bool:
        if not (request.user and getattr(request.user, "is_authenticated", False)):
            return False
        return request.user.role == UserRole.ADMIN
