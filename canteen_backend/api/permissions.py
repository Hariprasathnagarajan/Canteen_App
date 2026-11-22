from rest_framework import permissions

class IsSuperAdmin(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(
            request.user and request.user.is_authenticated and not getattr(request.user, 'is_deleted', False)
            and (request.user.role == 'super_admin' or request.user.is_superuser)
        )

class IsAdmin(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(
            request.user and request.user.is_authenticated and not getattr(request.user, 'is_deleted', False)
            and (request.user.role in ['admin', 'super_admin'] or request.user.is_superuser or request.user.is_staff)
        )

class IsAdminOrSuperAdmin(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(
            request.user and request.user.is_authenticated and not getattr(request.user, 'is_deleted', False)
            and (request.user.role in ['admin', 'super_admin'] or request.user.is_superuser)
        )

class IsKitchenStaff(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(
            request.user and request.user.is_authenticated and not getattr(request.user, 'is_deleted', False)
            and (request.user.role in ['staff', 'staff_admin', 'super_admin'] or request.user.is_superuser)
        )

class IsIntern(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(
            request.user and request.user.is_authenticated and not getattr(request.user, 'is_deleted', False)
            and request.user.role == 'intern'
        )

class IsEmployeeOrIntern(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(
            request.user and request.user.is_authenticated and not getattr(request.user, 'is_deleted', False)
            and request.user.role in ['employee', 'intern']
        )

class IsEmployeeOrInternOrGuest(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(
            request.user and request.user.is_authenticated and not getattr(request.user, 'is_deleted', False)
            and request.user.role in ['employee', 'intern', 'guest']
        )

class IsFinance(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(
            request.user and request.user.is_authenticated and not getattr(request.user, 'is_deleted', False)
            and (request.user.role in ['finance', 'admin', 'super_admin'] or request.user.is_superuser)
        )

class IsStaffAdmin(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(
            request.user and request.user.is_authenticated and not getattr(request.user, 'is_deleted', False)
            and (request.user.role in ['staff_admin', 'super_admin'] or request.user.is_superuser)
        )

class IsStaff(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(
            request.user and request.user.is_authenticated and not getattr(request.user, 'is_deleted', False)
            and (request.user.role in ['staff', 'staff_admin', 'super_admin'] or request.user.is_superuser)
        )

class IsEmployee(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(
            request.user and request.user.is_authenticated and not getattr(request.user, 'is_deleted', False)
            and request.user.role == 'employee'
        )

class IsGuest(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(
            request.user and request.user.is_authenticated and not getattr(request.user, 'is_deleted', False)
            and request.user.role == 'guest'
        )

class IsStaffOrAdmin(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(
            request.user and request.user.is_authenticated and not getattr(request.user, 'is_deleted', False)
            and (request.user.role in ['staff', 'staff_admin', 'admin', 'super_admin'] or request.user.is_superuser or request.user.is_staff)
        )

class IsStaffAdminOrAdmin(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(
            request.user and request.user.is_authenticated and not getattr(request.user, 'is_deleted', False)
            and (request.user.role in ['staff_admin', 'admin', 'super_admin'] or request.user.is_superuser or request.user.is_staff)
        )

class IsFinanceOrAdmin(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(
            request.user and request.user.is_authenticated and not getattr(request.user, 'is_deleted', False)
            and (request.user.role in ['finance', 'admin', 'super_admin'] or request.user.is_superuser)
        )

class IsStaffOrAdminOrFinance(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(
            request.user and request.user.is_authenticated and not getattr(request.user, 'is_deleted', False)
            and (request.user.role in ['staff', 'staff_admin', 'admin', 'super_admin', 'finance'] or request.user.is_superuser)
        )

class IsStaffOrStaffAdmin(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(
            request.user and request.user.is_authenticated and not getattr(request.user, 'is_deleted', False)
            and (request.user.role in ['staff', 'staff_admin', 'super_admin'] or request.user.is_superuser)
        )

class IsFinanceOrSuperAdmin(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(
            request.user and request.user.is_authenticated and not getattr(request.user, 'is_deleted', False)
            and (request.user.role in ['finance', 'super_admin'] or request.user.is_superuser)
        )

class IsStaffOrStaffAdminOrFinance(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(
            request.user and request.user.is_authenticated and not getattr(request.user, 'is_deleted', False)
            and (request.user.role in ['staff', 'staff_admin', 'finance', 'super_admin'] or request.user.is_superuser)
        )

class IsStrictlyFinance(permissions.BasePermission):
    """Allows access strictly and exclusively to authenticated users with role == 'finance'."""
    def has_permission(self, request, view):
        return bool(
            request.user and request.user.is_authenticated and not getattr(request.user, 'is_deleted', False)
            and request.user.role == 'finance'
        )

