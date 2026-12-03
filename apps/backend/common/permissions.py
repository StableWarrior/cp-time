from rest_framework.permissions import SAFE_METHODS, BasePermission

from apps.accounts.roles import Role, roles_for


class BusinessUser(BasePermission):
    def has_permission(self, request, view):
        return bool(roles_for(request.user))


class BusinessReadAdminWrite(BasePermission):
    def has_permission(self, request, view):
        roles = roles_for(request.user)
        return bool(roles) if request.method in SAFE_METHODS else Role.ADMIN in roles
