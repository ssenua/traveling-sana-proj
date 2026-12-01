from rest_framework.permissions import SAFE_METHODS, BasePermission

from . import roles


class IsManager(BasePermission):
    def has_permission(self, request, view):
        return roles.is_manager(request.user)


class IsAgencyOrManager(BasePermission):
    def has_permission(self, request, view):
        return roles.is_agency(request.user) or roles.is_manager(request.user)


class IsManagerOrReadOnly(BasePermission):
    def has_permission(self, request, view):
        return request.method in SAFE_METHODS or roles.is_manager(request.user)


class IsAgencyOrManagerOrReadOnly(BasePermission):
    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return True
        return roles.is_agency(request.user) or roles.is_manager(request.user)


class IsOwnerAgencyOrManager(BasePermission):
    def has_object_permission(self, request, view, obj):
        return roles.is_manager(request.user) or obj.agency == request.user
