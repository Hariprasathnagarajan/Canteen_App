from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin
from django.db.models import ProtectedError
from django.utils import timezone
from .models import (
    Office, Entity,
    CustomUser, CafeteriaDiner, MenuItem, Order, OrderItem,
    TokenDistribution, PasswordResetRequest,
    CanteenSetting, FinancialTransaction,
    TokenAllocationPreset, MonthlyAllocationSchedule, DinerLeaveAdjustment,
    GroceryClaimRequest, SystemActivityLog
)

# VDart Cafe Branding for Django Admin
admin.site.site_header = "VDart Cafe — Canteen Management System"
admin.site.site_title = "VDart Cafe Admin"
admin.site.index_title = "VDart Cafe Administration"


# ==============================================================================
# INLINE DEFINITIONS
# ==============================================================================

class OrderItemInline(admin.TabularInline):
    """Inline view of order items inside an Order admin page."""
    model = OrderItem
    extra = 0
    raw_id_fields = ['menu_item']
    readonly_fields = ['tokens_per_item']
    can_delete = False


class FinancialTransactionInline(admin.TabularInline):
    """Inline view of financial transactions linked to an Order."""
    model = FinancialTransaction
    extra = 0
    raw_id_fields = ['user', 'created_by']
    readonly_fields = ['created_at']
    can_delete = False


# ==============================================================================
# MASTER DATA: OFFICE, ENTITY
# ==============================================================================

@admin.register(Office)
class OfficeAdmin(admin.ModelAdmin):
    list_display = ['name', 'code', 'location', 'is_active', 'created_at']
    list_filter = ['is_active']
    search_fields = ['name', 'code', 'location']
    ordering = ['name']
    list_per_page = 25


@admin.register(Entity)
class EntityAdmin(admin.ModelAdmin):
    list_display = ['office', 'name', 'code', 'is_active', 'created_at']
    list_filter = ['office', 'is_active']
    search_fields = ['name', 'code', 'office__name']
    raw_id_fields = ['office']
    ordering = ['office__name', 'name']
    list_per_page = 25


# ==============================================================================
# USER MANAGEMENT & PERMISSIONS
# ==============================================================================

@admin.register(CustomUser)
class CustomUserAdmin(UserAdmin):
    list_display = [
        'username', 'email', 'user_id', 'role', 'office',
        'use_default_password', 'password_reset_allowed', 'is_password_changed',
        'is_active', 'is_deleted'
    ]
    list_filter = [
        'role', 'is_active', 'is_deleted', 'is_staff', 'office',
        'use_default_password', 'password_reset_allowed', 'is_password_changed'
    ]
    search_fields = ['username', 'email', 'user_id']
    ordering = ['username']
    list_per_page = 25
    raw_id_fields = ['office']

    fieldsets = (
        (None, {'fields': ('username', 'password')}),
        ('Personal info', {'fields': ('email',)}),
        ('Permissions', {'fields': ('is_active', 'is_deleted', 'deleted_at', 'is_staff', 'is_superuser', 'groups', 'user_permissions')}),
        ('Important dates', {'fields': ('last_login', 'date_joined')}),
        ('Custom Cafeteria Fields', {
            'fields': (
                'role', 'office', 'user_id',
                'use_default_password', 'password_reset_allowed', 'is_password_changed'
            )
        }),
    )
    readonly_fields = ('deleted_at', 'last_login', 'date_joined')
    actions = ['soft_delete_selected_users', 'restore_selected_users', 'grant_password_reset_action']

    @admin.action(description="Safely soft-delete and deactivate selected user(s)")
    def soft_delete_selected_users(self, request, queryset):
        count = 0
        for user in queryset:
            user.delete()  # calls CustomUser.delete() soft-delete
            count += 1
        self.message_user(request, f"Safely soft-deleted and deactivated {count} user(s). Historical order/transaction data was preserved.", messages.SUCCESS)

    @admin.action(description="Restore and reactivate selected soft-deleted user(s)")
    def restore_selected_users(self, request, queryset):
        updated = queryset.update(is_deleted=False, deleted_at=None, is_active=True)
        self.message_user(request, f"Restored {updated} user(s) to active status.", messages.SUCCESS)

    @admin.action(description="Grant one-time password reset permission to selected user(s)")
    def grant_password_reset_action(self, request, queryset):
        updated = queryset.update(password_reset_allowed=True)
        self.message_user(request, f"Granted one-time password reset permission to {updated} user(s).", messages.SUCCESS)

    def delete_model(self, request, obj):
        """Hard delete only unlinked users; preserve historical records through soft deletion."""
        has_history = (
            Order.objects.filter(user=obj).exists()
            or FinancialTransaction.objects.filter(user=obj).exists()
            or TokenDistribution.objects.filter(user=obj).exists()
        )
        if has_history:
            obj.delete(hard=False)
            messages.warning(
                request,
                f"User '{obj.username}' has historical orders or transactions. "
                f"The account was safely soft-deleted and deactivated to preserve audit and accounting records."
            )
            return
        try:
            super().delete_model(request, obj)
            messages.success(request, f"User '{obj.username}' was permanently deleted.")
        except ProtectedError:
            obj.delete(hard=False)
            messages.warning(
                request,
                f"User '{obj.username}' has protected records. "
                f"The account was safely soft-deleted and deactivated to preserve audit and accounting records."
            )

    def delete_queryset(self, request, queryset):
        """Batch safe deletion handling protected records gracefully."""
        hard_deleted = 0
        soft_deleted = 0
        for obj in queryset:
            has_history = (
                Order.objects.filter(user=obj).exists()
                or FinancialTransaction.objects.filter(user=obj).exists()
                or TokenDistribution.objects.filter(user=obj).exists()
            )
            if has_history:
                obj.delete(hard=False)
                soft_deleted += 1
                continue
            try:
                super().delete_model(request, obj)
                hard_deleted += 1
            except ProtectedError:
                obj.delete(hard=False)
                soft_deleted += 1
        msg = []
        if hard_deleted:
            msg.append(f"Permanently deleted {hard_deleted} unlinked user(s).")
        if soft_deleted:
            msg.append(f"Safely soft-deleted/deactivated {soft_deleted} user(s) with historical protected records.")
        messages.info(request, " ".join(msg) if msg else "No users processed.")


@admin.register(CafeteriaDiner)
class CafeteriaDinerAdmin(admin.ModelAdmin):
    list_display = ['badge_id', 'auth_user', 'diner_type', 'office', 'entity', 'work_shift', 'monthly_tokens', 'is_active']
    list_filter = ['diner_type', 'office', 'entity', 'work_shift', 'is_active']
    search_fields = ['badge_id', 'auth_user__username', 'auth_user__email']
    raw_id_fields = ['auth_user', 'office', 'entity']
    list_per_page = 25


# ==============================================================================
# MENU & ORDERS
# ==============================================================================

@admin.register(MenuItem)
class MenuItemAdmin(admin.ModelAdmin):
    list_display = ['name', 'office', 'price', 'category', 'food_type', 'is_available', 'is_deleted', 'created_at']
    list_filter = ['office', 'category', 'food_type', 'is_available', 'is_deleted', 'created_at']
    search_fields = ['name', 'description']
    raw_id_fields = ['office']
    readonly_fields = ['created_at', 'deleted_at']
    ordering = ['office', 'category', 'name']
    list_per_page = 25
    actions = ['soft_delete_selected_items', 'restore_selected_items']

    @admin.action(description="Safely soft-delete selected menu item(s)")
    def soft_delete_selected_items(self, request, queryset):
        count = 0
        for item in queryset:
            item.delete()  # MenuItem.delete() performs soft-delete
            count += 1
        self.message_user(request, f"Safely soft-deleted {count} menu item(s). Past order history remains intact.", messages.SUCCESS)

    @admin.action(description="Restore selected soft-deleted menu item(s)")
    def restore_selected_items(self, request, queryset):
        updated = queryset.update(is_deleted=False, deleted_at=None, is_available=True)
        self.message_user(request, f"Restored {updated} menu item(s).", messages.SUCCESS)

    def delete_model(self, request, obj):
        try:
            super().delete_model(request, obj)
            messages.success(request, f"Menu item '{obj.name}' was permanently deleted.")
        except ProtectedError:
            obj.delete()  # Soft delete
            messages.warning(
                request,
                f"Menu item '{obj.name}' has historical order records. "
                f"It was safely soft-deleted and marked unavailable to preserve order histories."
            )

    def delete_queryset(self, request, queryset):
        hard_deleted = 0
        soft_deleted = 0
        for obj in queryset:
            try:
                super().delete_model(request, obj)
                hard_deleted += 1
            except ProtectedError:
                obj.delete()
                soft_deleted += 1
        msg = []
        if hard_deleted:
            msg.append(f"Permanently deleted {hard_deleted} unlinked menu item(s).")
        if soft_deleted:
            msg.append(f"Safely soft-deleted {soft_deleted} menu item(s) with historical order references.")
        messages.info(request, " ".join(msg) if msg else "No menu items processed.")


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ['order_number', 'id', 'user', 'office', 'status', 'total_tokens', 'created_at']
    list_filter = ['office', 'status', 'created_at']
    search_fields = ['order_number', 'user__username', 'user__user_id']
    raw_id_fields = ['user', 'diner', 'cancelled_by', 'accepted_by']
    readonly_fields = ['created_at', 'updated_at', 'cancelled_at']
    ordering = ['-created_at']
    list_per_page = 25
    inlines = [OrderItemInline, FinancialTransactionInline]


@admin.register(OrderItem)
class OrderItemAdmin(admin.ModelAdmin):
    list_display = ['id', 'order', 'menu_item', 'quantity', 'tokens_per_item']
    list_filter = ['order__status']
    search_fields = ['order__order_number', 'menu_item__name']
    raw_id_fields = ['order', 'menu_item']
    ordering = ['-id']
    list_per_page = 25


# ==============================================================================
# TOKEN ALLOCATION & DISTRIBUTION
# ==============================================================================

@admin.register(TokenDistribution)
class TokenDistributionAdmin(admin.ModelAdmin):
    list_display = ['diner', 'user', 'tokens_allocated', 'allocation_month', 'allocation_date', 'status', 'created_at']
    list_filter = ['status', 'allocation_month']
    search_fields = ['user__username', 'user__user_id', 'notes']
    raw_id_fields = ['user', 'diner', 'created_by', 'updated_by', 'cancelled_by']
    readonly_fields = ['created_at', 'updated_at', 'cancelled_at']
    ordering = ['-allocation_month', '-id']
    list_per_page = 25


# ==============================================================================
# FINANCIAL & TRANSACTION LEDGER
# ==============================================================================

@admin.register(FinancialTransaction)
class FinancialTransactionAdmin(admin.ModelAdmin):
    list_display = [
        'id', 'diner', 'user', 'transaction_type', 'amount_tokens', 'amount_inr',
        'order', 'payment_method', 'payment_reference', 'created_at'
    ]
    list_filter = ['transaction_type', 'payment_method', 'created_at']
    search_fields = ['user__username', 'user__user_id', 'payment_reference', 'notes']
    raw_id_fields = ['user', 'diner', 'order', 'created_by', 'reversal_of']
    readonly_fields = ['created_at']
    ordering = ['-created_at']
    list_per_page = 25


# ==============================================================================
# AUTHENTICATION & SYSTEM SETTINGS
# ==============================================================================

@admin.register(PasswordResetRequest)
class PasswordResetRequestAdmin(admin.ModelAdmin):
    list_display = ['id', 'user', 'status', 'reason', 'reviewed_by', 'reviewed_at', 'created_at']
    list_filter = ['status', 'created_at']
    search_fields = ['user__username', 'user__user_id', 'user__email', 'reason']
    raw_id_fields = ['user', 'reviewed_by']
    readonly_fields = ['created_at', 'reviewed_at', 'reset_completed_at', 'reset_completed_ip']
    ordering = ['-created_at']
    list_per_page = 25
    actions = ['approve_selected_resets', 'reject_selected_resets']

    @admin.action(description="Approve selected password reset request(s) and grant reset permission")
    def approve_selected_resets(self, request, queryset):
        count = 0
        now = timezone.now()
        for req in queryset.filter(status='pending'):
            req.status = 'approved'
            req.reviewed_by = request.user
            req.reviewed_at = now
            req.save(update_fields=['status', 'reviewed_by', 'reviewed_at'])
            if req.user:
                req.user.grant_password_reset_permission()
            count += 1
        self.message_user(request, f"Approved {count} reset request(s) and granted permission.", messages.SUCCESS)

    @admin.action(description="Reject selected password reset request(s)")
    def reject_selected_resets(self, request, queryset):
        now = timezone.now()
        count = queryset.filter(status='pending').update(
            status='rejected',
            reviewed_by=request.user,
            reviewed_at=now,
            admin_notes="Declined by administrator in Django Admin."
        )
        self.message_user(request, f"Declined {count} password reset request(s).", messages.WARNING)


@admin.register(CanteenSetting)
class CanteenSettingAdmin(admin.ModelAdmin):
    list_display = [
        'id', 'monthly_token_allocation_mode', 'token_allocation_day',
        'day_shift_policy_quota', 'mid_shift_policy_quota', 'night_shift_policy_quota',
        'day_shift_daily_limit', 'mid_shift_daily_limit', 'night_shift_daily_limit',
        'max_pending_orders_per_user', 'updated_at'
    ]
    readonly_fields = ['updated_at']
    raw_id_fields = ['updated_by']


@admin.register(TokenAllocationPreset)
class TokenAllocationPresetAdmin(admin.ModelAdmin):
    list_display = ['name', 'tokens_to_allocate', 'priority', 'is_active', 'created_at']
    list_filter = ['is_active']
    search_fields = ['name']


@admin.register(MonthlyAllocationSchedule)
class MonthlyAllocationScheduleAdmin(admin.ModelAdmin):
    list_display = ['cycle_date', 'scheduled_time', 'scheduled_at', 'status', 'total_tokens_allocated', 'total_users_impacted', 'executed_at']
    list_filter = ['status']
    ordering = ['-cycle_date']


@admin.register(GroceryClaimRequest)
class GroceryClaimRequestAdmin(admin.ModelAdmin):
    list_display = ['claim_number', 'title', 'office', 'submitted_by', 'requested_amount_inr', 'total_amount_inr', 'status', 'created_at']
    list_filter = ['status', 'office']
    search_fields = ['claim_number', 'title', 'submitted_by__username']
    readonly_fields = ['created_at', 'updated_at']


@admin.register(SystemActivityLog)
class SystemActivityLogAdmin(admin.ModelAdmin):
    list_display = ['action_category', 'actor', 'description', 'created_at']
    list_filter = ['action_category']
    search_fields = ['actor__username', 'description']
    readonly_fields = ['created_at']


@admin.register(DinerLeaveAdjustment)
class DinerLeaveAdjustmentAdmin(admin.ModelAdmin):
    list_display = ['batch', 'diner', 'leave_days']
    list_filter = ['batch']
    search_fields = ['diner__auth_user__username']
