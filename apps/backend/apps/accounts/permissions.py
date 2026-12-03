from rest_framework.permissions import BasePermission

from .roles import Role, roles_for


class IsBusinessAdmin(BasePermission):
    message = "Требуется роль администратора."

    def has_permission(self, request, view):
        return Role.ADMIN in roles_for(request.user)
