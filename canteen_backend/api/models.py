from decimal import Decimal
import uuid
from datetime import datetime, date, time
from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError, ValidationError as DjangoValidationError
from django.db import models, transaction
from django.utils import timezone
from django.contrib.auth.hashers import make_password


def default_password_for(user):
    """
    Single source of truth for a user's default password.
    Prefers the user_id (Employee/Staff ID); falls back to the username so
    that every default password is unique and never a shared literal.
    """
    return (user.user_id or '').strip() or user.username


class Office(models.Model):
    name = models.CharField(max_length=120, unique=True)
    code = models.CharField(max_length=20, unique=True, help_text="Short location code, e.g. OFF-01")
    location = models.CharField(max_length=255, blank=True, default='', help_text="Building, campus, or address")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']
        verbose_name = "Office"
        verbose_name_plural = "Offices"

    def __str__(self):
        return f"{self.name} ({self.code})"


class Entity(models.Model):
    office = models.ForeignKey(Office, null=True, blank=True, on_delete=models.SET_NULL, related_name='entities')
    name = models.CharField(max_length=120, unique=True)
    code = models.CharField(max_length=20, blank=True, default='')
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']
        verbose_name = "Entity"
        verbose_name_plural = "Entities"

    def __str__(self):
        if self.office:
            office_code = self.office.code or self.office.name
            return f"{office_code} · {self.name}"
        return self.name


class CustomUser(AbstractUser):
    first_name = models.CharField(max_length=150, blank=True, default='')
    last_name = models.CharField(max_length=150, blank=True, default='')

    WORK_SHIFT_CHOICES = [
        ('day', 'Day'),
        ('mid', 'Mid'),
        ('night', 'Night'),
    ]
    ROLE_CHOICES = [
        ('super_admin', 'Super Admin'),
        ('admin', 'Admin'),
        ('staff_admin', 'Staff Admin'),
        ('staff', 'Staff'),
        ('finance', 'Finance'),
        ('employee', 'Employee'),
        ('intern', 'Intern'),
        ('guest', 'Guest'),
    ]
    OPERATIONS_ROLES = {'super_admin', 'admin', 'staff_admin', 'staff', 'finance'}
    MANAGEMENT_ROLES = OPERATIONS_ROLES
    DINER_ROLES = {'employee', 'intern', 'guest'}
    DINER_FIELDS = {'work_shift', 'entity', 'entity_id', 'monthly_tokens', 'last_token_reset'}
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='employee')
    user_id = models.CharField(max_length=20, unique=True, null=True, blank=True)
    office = models.ForeignKey(Office, on_delete=models.SET_NULL, null=True, blank=True, related_name='staff_members')
    is_deleted = models.BooleanField(default=False)
    deleted_at = models.DateTimeField(null=True, blank=True)
    password_reset_allowed = models.BooleanField(
        default=False,
        help_text="One-time permission to set a new password. Granted by a Super Admin on approval, consumed on use.",
    )
    is_password_changed = models.BooleanField(
        default=False,
        help_text="Tracks if the user has changed their default password to a custom one.",
    )
    use_default_password = models.BooleanField(
        default=True,
        help_text="Boolean state indicating whether user is using the default password (Employee ID).",
    )

    def __init__(self, *args, **kwargs):
        self._pending_diner_fields = {}
        for field in self.DINER_FIELDS:
            if field in kwargs:
                self._pending_diner_fields[field] = kwargs.pop(field)
        super().__init__(*args, **kwargs)

    def _diner_profile_or_none(self):
        if not self.pk or self.role in self.OPERATIONS_ROLES:
            return None
        try:
            return self.diner_profile
        except CafeteriaDiner.DoesNotExist:
            return None

    @property
    def work_shift(self):
        if self.role in self.OPERATIONS_ROLES:
            return None
        pending = self._pending_diner_fields
        if 'work_shift' in pending:
            return pending['work_shift']
        profile = self._diner_profile_or_none()
        return profile.work_shift if profile else 'day'

    @work_shift.setter
    def work_shift(self, value):
        if self.role not in self.OPERATIONS_ROLES:
            self._pending_diner_fields['work_shift'] = value

    @property
    def entity(self):
        if self.role in self.OPERATIONS_ROLES:
            return None
        pending = self._pending_diner_fields
        if 'entity' in pending:
            return pending['entity']
        if 'entity_id' in pending:
            return Entity.objects.filter(pk=pending['entity_id']).first()
        profile = self._diner_profile_or_none()
        return profile.entity if profile else None

    @entity.setter
    def entity(self, value):
        if self.role not in self.OPERATIONS_ROLES:
            self._pending_diner_fields['entity'] = value
            self._pending_diner_fields.pop('entity_id', None)

    @property
    def entity_id(self):
        if self.role in self.OPERATIONS_ROLES:
            return None
        pending = self._pending_diner_fields
        if 'entity_id' in pending:
            return pending['entity_id']
        if 'entity' in pending:
            return getattr(pending['entity'], 'pk', None)
        profile = self._diner_profile_or_none()
        return profile.entity_id if profile else None

    @entity_id.setter
    def entity_id(self, value):
        if self.role not in self.OPERATIONS_ROLES:
            self._pending_diner_fields['entity_id'] = value
            self._pending_diner_fields.pop('entity', None)

    @property
    def monthly_tokens(self):
        if self.role in self.OPERATIONS_ROLES or self.role not in self.DINER_ROLES:
            return 0
        if 'monthly_tokens' in self._pending_diner_fields:
            return self._pending_diner_fields['monthly_tokens']
        profile = self._diner_profile_or_none()
        return profile.monthly_tokens if profile else 0

    @monthly_tokens.setter
    def monthly_tokens(self, value):
        if self.role not in self.OPERATIONS_ROLES:
            self._pending_diner_fields['monthly_tokens'] = value

    @property
    def last_token_reset(self):
        if self.role in self.OPERATIONS_ROLES or self.role not in self.DINER_ROLES:
            return None
        if 'last_token_reset' in self._pending_diner_fields:
            return self._pending_diner_fields['last_token_reset']
        profile = self._diner_profile_or_none()
        return profile.last_token_reset if profile else None

    @last_token_reset.setter
    def last_token_reset(self, value):
        if self.role not in self.OPERATIONS_ROLES:
            self._pending_diner_fields['last_token_reset'] = value

    def _sync_diner_profile(self, update_fields):
        if self.role in self.OPERATIONS_ROLES or self.role not in self.DINER_ROLES:
            self._pending_diner_fields.clear()
            try:
                profile = getattr(self, 'diner_profile', None)
                if profile:
                    profile.delete()
            except Exception:
                pass
            return

        profile = self._diner_profile_or_none()
        if profile is None:
            if self.is_deleted:
                self._pending_diner_fields.clear()
                return
            office = self.office
            if not office:
                raise ValueError(f"Diner account '{self.username}' must be assigned an office before it is saved.")
            values = {
                'diner_type': self.role,
                'badge_id': (self.user_id or self.username).strip(),
                'office': office,
                'entity': self.entity,
                'work_shift': 'day',
                'monthly_tokens': 0,
                'last_token_reset': None,
                'is_active': self.is_active,
            }
            values.update(self._pending_diner_fields)
            if 'entity_id' in values:
                values['entity'] = None
                values['entity_id'] = values.pop('entity_id')
            profile = CafeteriaDiner.objects.create(auth_user=self, **values)
            self._pending_diner_fields.clear()
            return

        profile_fields = {}
        if update_fields is None or 'role' in update_fields:
            profile.diner_type = self.role
            profile_fields['diner_type'] = self.role
        if update_fields is None or 'is_active' in update_fields:
            profile.is_active = self.is_active
            profile_fields['is_active'] = self.is_active
        if update_fields is None or 'office' in update_fields:
            if self.office_id:
                profile.office_id = self.office_id
                profile_fields['office_id'] = self.office_id

        field_map = {
            'work_shift': 'work_shift',
            'monthly_tokens': 'monthly_tokens',
            'last_token_reset': 'last_token_reset',
            'entity': 'entity',
            'entity_id': 'entity',
        }
        for source, target in field_map.items():
            if source not in self._pending_diner_fields:
                continue
            if source in {'entity', 'entity_id'}:
                if source == 'entity':
                    profile.entity = self._pending_diner_fields[source]
                else:
                    profile.entity_id = self._pending_diner_fields[source]
            else:
                setattr(profile, target, self._pending_diner_fields[source])
            profile_fields[target] = profile.entity_id if target == 'entity' else getattr(profile, target)

        if profile_fields:
            profile.save(update_fields=list(profile_fields))
        self._pending_diner_fields.clear()

    @property
    def must_change_password(self):
        """Returns True if user is still on their default password (Employee ID) or has not created a custom one."""
        if self.use_default_password:
            return True
        if not self.is_password_changed:
            return True
        if self.check_password(default_password_for(self)):
            return True
        return False


    def save(self, *args, **kwargs):
        if not self.pk:
            total_active_users = CustomUser.objects.filter(is_deleted=False).count()
            if total_active_users == 0:
                self.role = 'super_admin'
                self.is_superuser = True
                self.is_staff = True
        if self.role == 'super_admin':
            self.is_superuser = True
            self.is_staff = True
        # Only set a default password if creating and no password has been set
        if not self.pk and (not self.password or not self.has_usable_password()):
            self.password = make_password(default_password_for(self))
            self.is_password_changed = False
            self.use_default_password = True
        if self.is_deleted:
            self.is_active = False
        update_fields = kwargs.get('update_fields')
        saved_update_fields = None
        if update_fields is not None:
            saved_update_fields = set(update_fields) - self.DINER_FIELDS
            if saved_update_fields:
                kwargs['update_fields'] = saved_update_fields
        with transaction.atomic():
            if update_fields is None or saved_update_fields or self._state.adding:
                super().save(*args, **kwargs)
            self._sync_diner_profile(update_fields)

    def get_full_name(self):
        return self.username

    def get_short_name(self):
        return self.username

    def default_password(self):
        """The default password for this user: user_id, else username."""
        return default_password_for(self)

    def delete(self, *args, hard=True, **kwargs):
        if hard or kwargs.pop('hard_delete', False):
            return super().delete(*args, **kwargs)
        # Non-destructive soft-delete
        self.is_deleted = True
        self.deleted_at = timezone.now()
        self.is_active = False
        self.save(update_fields=['is_deleted', 'deleted_at', 'is_active'])

    def current_tokens(self):
        # Admin, staff_admin, and staff don't use tokens
        if self.role in ['admin', 'super_admin', 'finance', 'staff_admin', 'staff']:
            return 0

        # Tokens are only ever set explicitly by an administrator through the
        # Token Allocation page. There are no implicit defaults or mock resets.
        return self.monthly_tokens

    def grant_password_reset_permission(self):
        """Grant the one-time permission to set a new password."""
        self.password_reset_allowed = True
        self.save(update_fields=['password_reset_allowed'])
        return True

    def consume_password_reset_permission(self, new_password):
        """Atomically consume the one-time reset permission and set the new password.

        Returns True only when the permission was still granted. Uses a single
        conditional UPDATE (SQLite-safe) instead of select_for_update(), which
        is a no-op on SQLite.
        """
        consumed = CustomUser.objects.filter(
            pk=self.pk, password_reset_allowed=True
        ).update(password_reset_allowed=False, is_password_changed=True, use_default_password=False)
        if not consumed:
            return False
        self.set_password(new_password)
        self.is_password_changed = True
        self.use_default_password = False
        self.password_reset_allowed = False
        self.save(update_fields=['password', 'is_password_changed', 'use_default_password'])
        return True

    def __str__(self):
        return self.username


class CafeteriaDinerQuerySet(models.QuerySet):
    def _normalize_params(self, kwargs):
        normalized = {}
        for k, v in kwargs.items():
            if k == 'user':
                normalized['auth_user'] = v
            elif k == 'user_id':
                normalized['auth_user_id'] = v
            elif k.startswith('user__'):
                normalized['auth_user__' + k[6:]] = v
            else:
                normalized[k] = v
        return normalized

    def filter(self, *args, **kwargs):
        return super().filter(*args, **self._normalize_params(kwargs))

    def exclude(self, *args, **kwargs):
        return super().exclude(*args, **self._normalize_params(kwargs))

    def get(self, *args, **kwargs):
        return super().get(*args, **self._normalize_params(kwargs))

    def get_or_create(self, defaults=None, **kwargs):
        defaults = dict(defaults or {})
        normalized_defaults = self._normalize_params(defaults)
        normalized_kwargs = self._normalize_params(kwargs)
        auth_user = normalized_kwargs.get('auth_user') or normalized_defaults.get('auth_user')
        if auth_user and auth_user.role in CustomUser.OPERATIONS_ROLES:
            raise DjangoValidationError(f"Management role '{auth_user.role}' cannot have a CafeteriaDiner profile.")
        if 'badge_id' not in normalized_defaults and 'badge_id' not in normalized_kwargs:
            if auth_user:
                badge = getattr(auth_user, 'user_id', None) or getattr(auth_user, 'username', '')
                normalized_defaults['badge_id'] = badge
        return super().get_or_create(defaults=normalized_defaults, **normalized_kwargs)

    def update_or_create(self, defaults=None, **kwargs):
        defaults = dict(defaults or {})
        normalized_defaults = self._normalize_params(defaults)
        normalized_kwargs = self._normalize_params(kwargs)
        auth_user = normalized_kwargs.get('auth_user') or normalized_defaults.get('auth_user')
        if auth_user and auth_user.role in CustomUser.OPERATIONS_ROLES:
            raise DjangoValidationError(f"Management role '{auth_user.role}' cannot have a CafeteriaDiner profile.")
        if 'badge_id' not in normalized_defaults and 'badge_id' not in normalized_kwargs:
            if auth_user:
                badge = getattr(auth_user, 'user_id', None) or getattr(auth_user, 'username', '')
                normalized_defaults['badge_id'] = badge
        return super().update_or_create(defaults=normalized_defaults, **normalized_kwargs)

    def create(self, **kwargs):
        normalized = self._normalize_params(kwargs)
        auth_user = normalized.get('auth_user')
        if auth_user and auth_user.role in CustomUser.OPERATIONS_ROLES:
            raise DjangoValidationError(f"Management role '{auth_user.role}' cannot have a CafeteriaDiner profile.")
        if 'badge_id' not in normalized:
            if auth_user:
                normalized['badge_id'] = getattr(auth_user, 'user_id', None) or getattr(auth_user, 'username', '')
        return super().create(**normalized)


class CafeteriaDiner(models.Model):
    DINER_TYPE_CHOICES = [
        ('employee', 'Employee'),
        ('intern', 'Intern'),
        ('guest', 'Guest'),
    ]
    SHIFT_CHOICES = [
        ('day', 'Day Shift'),
        ('mid', 'Mid Shift'),
        ('night', 'Night Shift'),
    ]

    objects = CafeteriaDinerQuerySet.as_manager()

    auth_user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='diner_profile',
    )
    diner_type = models.CharField(max_length=20, choices=DINER_TYPE_CHOICES, db_index=True)
    badge_id = models.CharField(max_length=50, unique=True, db_index=True)
    office = models.ForeignKey(Office, on_delete=models.PROTECT, related_name='diners')
    entity = models.ForeignKey(
        Entity,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='diners',
    )
    work_shift = models.CharField(max_length=20, choices=SHIFT_CHOICES, default='day', db_index=True)
    monthly_tokens = models.PositiveIntegerField(default=0)
    last_token_reset = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'cafeteria_diners'
        ordering = ['auth_user__username']

    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        if user is not None and 'auth_user' not in kwargs:
            kwargs['auth_user'] = user
        super().__init__(*args, **kwargs)

    def clean(self):
        super().clean()
        user = getattr(self, 'auth_user', None)
        if user:
            if user.role in CustomUser.OPERATIONS_ROLES:
                raise DjangoValidationError(
                    f"Management role '{user.role}' cannot have a CafeteriaDiner profile."
                )
            if user.role not in CustomUser.DINER_ROLES:
                raise DjangoValidationError(
                    f"User role '{user.role}' is not eligible for a CafeteriaDiner profile."
                )
        if self.diner_type not in {'employee', 'intern', 'guest'}:
            raise DjangoValidationError(f"Invalid diner_type '{self.diner_type}'. Must be employee, intern, or guest.")

    def save(self, *args, **kwargs):
        user = getattr(self, 'auth_user', None)
        if user:
            if user.role in CustomUser.OPERATIONS_ROLES:
                raise DjangoValidationError(
                    f"Management role '{user.role}' cannot have a CafeteriaDiner profile."
                )
            if user.role not in CustomUser.DINER_ROLES:
                raise DjangoValidationError(
                    f"User role '{user.role}' is not eligible for a CafeteriaDiner profile."
                )
        if self.diner_type not in {'employee', 'intern', 'guest'}:
            raise DjangoValidationError(f"Invalid diner_type '{self.diner_type}'. Must be employee, intern, or guest.")
        if not self.badge_id and self.auth_user:
            self.badge_id = getattr(self.auth_user, 'user_id', None) or getattr(self.auth_user, 'username', '')
        super().save(*args, **kwargs)

    @property
    def user(self):
        return self.auth_user

    @user.setter
    def user(self, val):
        self.auth_user = val

    @property
    def username(self):
        return self.auth_user.username

    @property
    def role(self):
        return self.diner_type

    @property
    def user_id(self):
        return self.badge_id

    def __str__(self):
        return f"{self.badge_id} · {self.get_diner_type_display()}"


class MenuItem(models.Model):
    CATEGORY_CHOICES = [
        ('meal', 'Meals / Food'),
        ('snack', 'Snacks'),
        ('beverage', 'Beverages'),
    ]
    FOOD_TYPE_CHOICES = [
        ('veg', 'Vegetarian'),
        ('non_veg', 'Non-Vegetarian'),
    ]
    office = models.ForeignKey('Office', on_delete=models.CASCADE, related_name='menu_items')
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True, default='')
    price = models.PositiveIntegerField(help_text="Token cost")
    price_inr = models.DecimalField(max_digits=8, decimal_places=2, default=0.00, help_text="Rupee price")
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default='meal')
    is_veg = models.BooleanField(default=True, help_text="True for Veg, False for Non-Veg")
    food_type = models.CharField(max_length=10, choices=FOOD_TYPE_CHOICES, default='veg')
    is_available = models.BooleanField(default=True)
    is_deleted = models.BooleanField(default=False)
    deleted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['office', 'name'], name='uniq_menuitem_office_name'),
        ]

    def save(self, *args, **kwargs):
        name_lower = (self.name or '').lower()

        # Non-veg keywords auto-detection
        non_veg_words = ['chicken', 'mutton', 'fish', 'egg', 'prawn', 'meat', 'beef', 'pork', 'crab', 'omlette', 'omelette', 'non veg', 'non-veg']
        if any(w in name_lower for w in non_veg_words):
            # Check if name explicitly indicates veg (e.g. Soya Chicken (Veg))
            if 'veg' in name_lower and not any(nv in name_lower for nv in ['non-veg', 'non veg', 'nonveg']):
                self.is_veg = True
                self.food_type = 'veg'
            else:
                self.is_veg = False
                self.food_type = 'non_veg'
        elif not self.is_veg or self.food_type == 'non_veg':
            self.is_veg = False
            self.food_type = 'non_veg'
        else:
            self.is_veg = True
            self.food_type = 'veg'

        explicit_category = getattr(self, '_category_explicit', False)
        if not explicit_category and (not self.category or self.category == 'meal'):
            if any(w in name_lower for w in ['coffee', 'tea', 'lassi', 'buttermilk', 'beverage', 'juice', 'shake', 'water', 'soda']):
                self.category = 'beverage'
            elif any(w in name_lower for w in ['samosa', 'vada', 'snack', 'bajji', 'pakoda', 'puff', 'bonda', 'biscuit', 'cookie']):
                self.category = 'snack'
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        # Non-destructive soft-delete
        self.is_deleted = True
        self.deleted_at = timezone.now()
        self.is_available = False
        self.save(update_fields=['is_deleted', 'deleted_at', 'is_available'])

    def __str__(self):
        return f"{self.name} ({self.get_category_display()})"


class Order(models.Model):
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('preparing', 'Preparing'),
        ('ready', 'Ready'),
        ('approved', 'Approved (Legacy)'),
        ('declined', 'Declined'),
        ('completed', 'Completed'),
        ('cancelled', 'Cancelled'),
    ]

    order_number = models.CharField(max_length=50, blank=True, null=True, db_index=True)
    office = models.ForeignKey('Office', on_delete=models.PROTECT, related_name='orders', null=True, blank=True)
    user = models.ForeignKey(CustomUser, null=True, blank=True, on_delete=models.SET_NULL, related_name='orders')
    diner = models.ForeignKey(
        CafeteriaDiner,
        on_delete=models.SET_NULL,
        related_name='orders',
        null=True,
        blank=True,
    )
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='pending')
    total_tokens = models.PositiveIntegerField(default=0)
    total_amount_inr = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    tokens_refunded = models.BooleanField(default=False)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = models.ForeignKey(CustomUser, on_delete=models.SET_NULL, null=True, blank=True, related_name='cancelled_orders')
    accepted_by = models.ForeignKey(CustomUser, on_delete=models.SET_NULL, null=True, blank=True, related_name='accepted_orders')
    cancellation_reason = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def clean(self):
        super().clean()
        if self.user_id:
            user = self.user
            if user.role in CustomUser.OPERATIONS_ROLES:
                raise DjangoValidationError("Management and operations accounts cannot place orders.")
            if user.role not in CustomUser.DINER_ROLES:
                raise DjangoValidationError("Only cafeteria diners can place orders.")

    def save(self, *args, **kwargs):
        if self.user_id:
            user = self.user
            if user.role in CustomUser.OPERATIONS_ROLES:
                raise DjangoValidationError("Management and operations accounts cannot place orders.")
            if user.role not in CustomUser.DINER_ROLES:
                raise DjangoValidationError("Only cafeteria diners can place orders.")
        if not self.diner_id and self.user_id and self.user.role in CustomUser.DINER_ROLES:
            try:
                self.diner = self.user.diner_profile
            except CafeteriaDiner.DoesNotExist as exc:
                raise ValueError(f"Diner account '{self.user.username}' has no diner profile.") from exc
        if not self.office_id and self.user_id:
            try:
                diner = self.user.diner_profile
                self.office_id = diner.office_id
            except CafeteriaDiner.DoesNotExist:
                pass
        super().save(*args, **kwargs)

    class Meta:
        ordering = ['-created_at']

    @property
    def total_amount(self):
        """Calculate total amount from order items"""
        return sum(item.tokens_per_item * item.quantity for item in self.order_items.all())

    def refund_tokens(self, reason=None):
        """Safely refund deducted tokens to user if order is declined/cancelled (idempotent, row-locked)"""
        actor_role = self.user.role if self.user else (self.diner.diner_type if self.diner else None)
        if not self.tokens_refunded and self.total_tokens > 0 and (self.user_id or self.diner_id) and actor_role not in ['admin', 'super_admin', 'finance', 'staff_admin', 'staff']:
            with transaction.atomic():
                try:
                    diner = CafeteriaDiner.objects.select_for_update().get(
                        pk=self.diner_id
                    ) if self.diner_id else CafeteriaDiner.objects.select_for_update().get(auth_user_id=self.user_id)
                except CafeteriaDiner.DoesNotExist as exc:
                    actor_label = self.user.username if self.user else f"order:{self.pk}"
                    raise ValueError(f"Diner account '{actor_label}' has no diner profile.") from exc
                diner.monthly_tokens += self.total_tokens
                diner.save(update_fields=['monthly_tokens'])
                self.tokens_refunded = True
                self.save(update_fields=['tokens_refunded'])
                refund_note = reason or f"Refund for cancelled/declined Order #{self.formatted_order_number}"
                FinancialTransaction.objects.get_or_create(
                    order=self,
                    transaction_type='refund',
                    defaults={
                        'user': self.user,
                        'diner': diner,
                        'amount_tokens': self.total_tokens,
                        'amount_inr': self.total_amount_inr if self.total_amount_inr is not None else Decimal('0.00'),
                        'payment_method': 'token_transfer',
                        'payment_reference': f"REFUND-{self.formatted_order_number}",
                        'notes': refund_note,
                    },
                )
                return True
        return False

    @property
    def formatted_order_number(self):
        if self.order_number:
            return self.order_number
        emp_id = (self.user.user_id if (self.user and self.user.user_id) else (self.user.username if self.user else f"USR{self.user_id}"))
        return f"{emp_id}-{self.id:03d}"

    def __str__(self):
        return f"Order #{self.formatted_order_number} - {self.user.username if self.user else 'Unknown'}"


class OrderItem(models.Model):
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('fulfilled', 'Fulfilled'),
        ('out_of_stock', 'Out of Stock'),
    ]
    order = models.ForeignKey('Order', on_delete=models.CASCADE, related_name='order_items')
    menu_item = models.ForeignKey(MenuItem, on_delete=models.PROTECT)
    quantity = models.PositiveIntegerField(default=1)
    tokens_per_item = models.PositiveIntegerField()
    price_inr_per_item = models.DecimalField(max_digits=8, decimal_places=2, default=0.00)
    status = models.CharField(max_length=25, choices=STATUS_CHOICES, default='fulfilled')

    @property
    def total_tokens(self):
        return self.tokens_per_item * self.quantity

    @property
    def total_price_inr(self):
        return self.price_inr_per_item * self.quantity

    def __str__(self):
        return f"{self.menu_item.name} x {self.quantity} ({self.status})"


class TokenDistribution(models.Model):
    DISTRIBUTION_TYPES = [
        ('monthly_allocation', 'Monthly Allocation'),
        ('top_up', 'Token Top-Up'),
        ('adjustment', 'Adjustment'),
    ]
    STATUS_CHOICES = [
        ('completed', 'Completed'),
        ('active', 'Active'),
        ('upcoming', 'Upcoming'),
        ('modified', 'Modified'),
        ('cancelled', 'Cancelled'),
    ]

    user = models.ForeignKey(CustomUser, on_delete=models.SET_NULL, related_name='token_distributions', null=True, blank=True)
    diner = models.ForeignKey(
        CafeteriaDiner,
        on_delete=models.SET_NULL,
        related_name='token_distributions',
        null=True,
        blank=True,
    )
    distribution_type = models.CharField(max_length=30, choices=DISTRIBUTION_TYPES, default='monthly_allocation')
    base_allocated_tokens = models.PositiveIntegerField(default=0)
    top_up_tokens = models.PositiveIntegerField(default=0)
    total_tokens = models.PositiveIntegerField(default=0)
    top_up_count = models.PositiveIntegerField(default=0)
    tokens_allocated = models.PositiveIntegerField(default=0)
    allocation_month = models.DateField(default=timezone.now, db_index=True)
    allocation_date = models.DateField(null=True, blank=True, db_index=True, help_text="Specific calendar date for allocation")
    allocation_time = models.TimeField(default='09:00:00', help_text="Time of day scheduled for allocation")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='completed', db_index=True)
    notes = models.TextField(blank=True, default='')
    created_by = models.ForeignKey(CustomUser, null=True, blank=True, on_delete=models.SET_NULL, related_name='created_token_distributions')
    updated_by = models.ForeignKey(CustomUser, null=True, blank=True, on_delete=models.SET_NULL, related_name='updated_token_distributions')
    cancelled_by = models.ForeignKey(CustomUser, null=True, blank=True, on_delete=models.SET_NULL, related_name='cancelled_token_distributions')
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancellation_reason = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True, null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True, null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=['user', 'allocation_month']),
            models.Index(fields=['allocation_date']),
            models.Index(fields=['status']),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['user', 'allocation_month'],
                name='uniq_tokendistribution_user_month',
            ),
            models.UniqueConstraint(
                fields=['diner', 'allocation_month'],
                name='uniq_tokendistribution_diner_month',
            ),
        ]

    def clean(self):
        super().clean()
        if self.user_id:
            user = self.user
            if user.role in CustomUser.OPERATIONS_ROLES:
                raise DjangoValidationError("Operations accounts cannot receive token distributions.")
            if user.role not in CustomUser.DINER_ROLES:
                raise DjangoValidationError("Only cafeteria diners can receive token distributions.")

    def save(self, *args, **kwargs):
        if self.user_id:
            user = self.user
            if user.role in CustomUser.OPERATIONS_ROLES:
                raise DjangoValidationError("Operations accounts cannot receive token distributions.")
            if user.role not in CustomUser.DINER_ROLES:
                raise DjangoValidationError("Only cafeteria diners can receive token distributions.")
        if self.diner_id and not self.user_id:
            self.user_id = self.diner.auth_user_id
        elif self.user_id and not self.diner_id and self.user.role in CustomUser.DINER_ROLES:
            try:
                self.diner = self.user.diner_profile
            except CafeteriaDiner.DoesNotExist as exc:
                raise ValueError(f"Diner account '{self.user.username}' has no diner profile.") from exc

        previous = None
        if self.pk:
            previous = type(self).objects.filter(pk=self.pk).values(
                'tokens_allocated', 'base_allocated_tokens', 'top_up_tokens'
            ).first()
        previous_total = previous['tokens_allocated'] if previous else 0
        previous_base = previous['base_allocated_tokens'] if previous else 0
        previous_top_up = previous['top_up_tokens'] if previous else 0
        total_changed = self.tokens_allocated != previous_total
        breakdown_changed = (
            self.base_allocated_tokens != previous_base or self.top_up_tokens != previous_top_up
        )

        if total_changed and not breakdown_changed:
            self.base_allocated_tokens = self.tokens_allocated
            self.top_up_tokens = 0
            self.top_up_count = 0
            self.total_tokens = self.tokens_allocated
        else:
            self.total_tokens = (self.base_allocated_tokens or 0) + (self.top_up_tokens or 0)
            self.tokens_allocated = self.total_tokens

        if not self.allocation_date and self.allocation_month:
            self.allocation_date = self.allocation_month
        elif self.allocation_date and not self.allocation_month:
            self.allocation_month = self.allocation_date
        super().save(*args, **kwargs)

    def assign_tokens(self, amount, month=None):
        from .token_service import get_current_cycle_start
        month = month or get_current_cycle_start()
        with transaction.atomic():
            diner_id = self.diner_id
            if not diner_id and self.user_id:
                try:
                    diner_id = self.user.diner_profile.pk
                except CafeteriaDiner.DoesNotExist as exc:
                    raise ValueError(f"Diner account '{self.user.username}' has no diner profile.") from exc
            if not diner_id:
                raise ValueError('A token distribution must be linked to a diner.')
            diner = CafeteriaDiner.objects.select_for_update().get(pk=diner_id)
            self.diner = diner
            self.user = diner.auth_user
            self.tokens_allocated = amount
            self.allocation_month = month
            self.allocation_date = month
            self.status = 'completed'
            self.save(update_fields=['diner', 'user', 'tokens_allocated', 'allocation_month', 'allocation_date', 'status'])

            diner.monthly_tokens = amount
            diner.last_token_reset = month
            diner.save(update_fields=['monthly_tokens', 'last_token_reset'])

    def __str__(self):
        user_display = self.user.username if self.user else 'Unknown User'
        date_str = (self.allocation_date or self.allocation_month).strftime('%b %d, %Y')
        return f"{user_display} - {self.tokens_allocated} tokens ({date_str}) [{self.status}]"


class PasswordResetRequest(models.Model):
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
    ]

    user = models.ForeignKey(CustomUser, on_delete=models.SET_NULL, null=True, blank=True, related_name='password_reset_requests')
    reason = models.TextField(blank=True, default='')
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default='pending')
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(CustomUser, on_delete=models.SET_NULL, null=True, blank=True, related_name='reviewed_password_resets')
    admin_notes = models.TextField(blank=True, default='')
    reset_completed_at = models.DateTimeField(null=True, blank=True)
    reset_completed_ip = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']

    def approve(self, admin_user):
        """Approve the request: reset user's password to their default Employee ID and allow new password setup."""
        if not self.user:
            raise ValueError('Cannot approve password reset request: target user account has been removed.')
        self.status = 'approved'
        self.reviewed_at = timezone.now()
        self.reviewed_by = admin_user
        default_pwd = default_password_for(self.user)
        self.admin_notes = f'Approved by {admin_user.username}. Password reset to default Employee ID ({default_pwd}).'
        self.save(update_fields=['status', 'reviewed_at', 'reviewed_by', 'admin_notes'])
        self.user.grant_password_reset_permission()
        self.user.set_password(default_pwd)
        self.user.is_password_changed = False
        self.user.use_default_password = True
        self.user.save(update_fields=['password', 'is_password_changed', 'use_default_password'])

    def reject(self, admin_user, notes=''):
        self.status = 'rejected'
        self.reviewed_at = timezone.now()
        self.reviewed_by = admin_user
        self.admin_notes = notes or f'Rejected by {admin_user.username}.'
        self.save(update_fields=['status', 'reviewed_at', 'reviewed_by', 'admin_notes'])
        if self.user_id:
            CustomUser.objects.filter(pk=self.user_id).update(password_reset_allowed=False)

    def mark_consumed(self, ip_address=None):
        self.reset_completed_at = timezone.now()
        self.reset_completed_ip = ip_address
        self.save(update_fields=['reset_completed_at', 'reset_completed_ip'])

    def __str__(self):
        username = self.user.username if self.user else f"Deleted User #{self.user_id}"
        return f"Password Reset: {username} ({self.status})"


def default_category_daily_limits():
    return {'meal': 300, 'snack': 150, 'beverage': 100}


class CanteenSetting(models.Model):
    """Configurable system settings, including daily ordering limits and shift reset schedule"""
    SHIFT_RESET_CHOICES = [
        ('shift_based', 'Employee Shift Schedule'),
        ('daily_window', 'Daily Window (00:00 IST)'),
    ]
    max_orders_per_user_per_day = models.PositiveIntegerField(
        null=True, blank=True,
        help_text="Maximum total orders an employee/guest may place per day. Leave blank to disable limit."
    )
    max_qty_per_item_per_day = models.PositiveIntegerField(
        null=True, blank=True,
        help_text="Maximum quantity of any single dish an employee/guest may order per day. Leave blank to disable limit."
    )
    max_pending_orders_per_user = models.PositiveIntegerField(
        null=True, blank=True, default=2,
        help_text="Maximum number of pending (not yet approved) orders a user may have at once. Leave blank or set 0 to disable."
    )
    shift_reset_mode = models.CharField(
        max_length=30,
        choices=SHIFT_RESET_CHOICES,
        default='shift_based',
        help_text="Reset boundary logic: shift_based resets quota according to employee shift interval."
    )
    day_shift_daily_limit = models.PositiveIntegerField(
        null=True, blank=True, default=300,
        help_text="Per-day token spending limit for Day Shift users (default 300 tk)."
    )
    mid_shift_daily_limit = models.PositiveIntegerField(
        null=True, blank=True, default=250,
        help_text="Per-day token spending limit for Mid Shift users (default 250 tk)."
    )
    night_shift_daily_limit = models.PositiveIntegerField(
        null=True, blank=True, default=300,
        help_text="Per-day token spending limit for Night Shift users (default 300 tk)."
    )
    category_daily_limits = models.JSONField(
        default=default_category_daily_limits, blank=True,
        help_text="Per-category daily token caps keyed by meal, snack, and beverage."
    )
    ALLOCATION_MODE_CHOICES = [
        ('automatic', 'Automatic'),
        ('manual', 'Manual'),
    ]
    monthly_token_allocation_mode = models.CharField(
        max_length=20,
        choices=ALLOCATION_MODE_CHOICES,
        default='automatic',
        help_text="Routine monthly token allocation mode: automatic or manual."
    )
    day_shift_policy_quota = models.PositiveIntegerField(
        default=100,
        help_text="Standard monthly policy quota per diner for Day Shift."
    )
    mid_shift_policy_quota = models.PositiveIntegerField(
        default=100,
        help_text="Standard monthly policy quota per diner for Mid Shift."
    )
    night_shift_policy_quota = models.PositiveIntegerField(
        default=100,
        help_text="Standard monthly policy quota per diner for Night Shift."
    )
    token_allocation_day = models.PositiveIntegerField(
        null=True, blank=True, default=None,
        help_text="Legacy recurring day setting; current batch execution uses the saved monthly schedule."
    )
    token_allocation_date = models.DateField(
        null=True, blank=True,
        help_text="Specific calendar date scheduled for next monthly token allocation."
    )
    token_allocation_time = models.TimeField(
        null=True, blank=True, default=None,
        help_text="Time of day when monthly tokens are scheduled to be allocated (e.g. 00:00:00 or 09:30:00)."
    )
    timezone_name = models.CharField(
        max_length=50,
        default='Asia/Kolkata',
        help_text="Timezone for scheduled monthly token allocation (e.g. Asia/Kolkata)."
    )
    next_cycle_tokens_configured = models.BooleanField(
        default=False,
        help_text="Whether admin has configured/approved token quotas for next cycle."
    )
    reminder_days_before_reset = models.PositiveIntegerField(
        default=3,
        help_text="Number of days before monthly token reset day to alert/remind admin to review past month consumption and approve distribution."
    )
    allow_token_carryover = models.BooleanField(
        default=False,
        help_text="Add a monthly allocation to a remaining wallet balance instead of replacing it."
    )
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(CustomUser, on_delete=models.SET_NULL, null=True, blank=True)

    @property
    def unspent_token_policy(self):
        return 'carryover' if self.allow_token_carryover else 'reset'

    @unspent_token_policy.setter
    def unspent_token_policy(self, value):
        self.allow_token_carryover = (str(value).lower() == 'carryover')

    def get_shift_policy_quota(self, shift):
        shift = (shift or 'day').lower().replace('_shift', '')
        if shift == 'mid':
            return self.mid_shift_policy_quota
        elif shift == 'night':
            return self.night_shift_policy_quota
        return self.day_shift_policy_quota

    def get_daily_token_limit_for_user(self, user):
        shift = (getattr(user, 'work_shift', None) or 'day').lower().replace('_shift', '')
        if shift == 'mid':
            return self.mid_shift_daily_limit
        elif shift == 'night':
            return self.night_shift_daily_limit
        return self.day_shift_daily_limit

    def get_category_daily_limit(self, category):
        limits = self.category_daily_limits if isinstance(self.category_daily_limits, dict) else {}
        raw = limits.get((category or 'meal').lower(), 0)
        try:
            return max(0, int(raw))
        except (TypeError, ValueError):
            return 0

    def __str__(self):
        return f"Canteen Settings (Mode: {self.monthly_token_allocation_mode}, Day Limit: {self.day_shift_daily_limit}, Mid: {self.mid_shift_daily_limit}, Night: {self.night_shift_daily_limit}, Allocation Day: {self.token_allocation_day})"

    @classmethod
    def get_settings(cls):
        obj, _ = cls.objects.get_or_create(id=1)
        return obj


class FinancialTransaction(models.Model):
    """Cafeteria transaction ledger tracking token allocations, debits, reversals, and adjustments (no real currency)"""
    TRANSACTION_TYPES = [
        ('manual_payment', 'Token Allocation / Payment'),
        ('top_up', 'Token Top-Up'),
        ('advance', 'Employee Advance'),
        ('deduction', 'Payroll Deduction'),
        ('order_debit', 'Order Debit'),
        ('refund', 'Refund / Reversal'),
        ('adjustment', 'Admin Adjustment'),
        ('expense_claim', 'Expense Claim'),
    ]
    user = models.ForeignKey(CustomUser, on_delete=models.SET_NULL, related_name='financial_transactions', null=True, blank=True)
    diner = models.ForeignKey(
        CafeteriaDiner,
        on_delete=models.SET_NULL,
        related_name='financial_transactions',
        null=True,
        blank=True,
    )
    transaction_type = models.CharField(max_length=20, choices=TRANSACTION_TYPES)
    amount_tokens = models.PositiveIntegerField(default=0, help_text="Transaction value in cafeteria tokens")
    amount_inr = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, null=True, blank=True)
    order = models.ForeignKey(Order, on_delete=models.SET_NULL, null=True, blank=True, related_name='financial_transactions')
    payment_method = models.CharField(max_length=50, blank=True, default='token_transfer')
    payment_reference = models.CharField(max_length=100, blank=True, default='')
    notes = models.TextField(blank=True, default='')
    created_by = models.ForeignKey(CustomUser, on_delete=models.SET_NULL, null=True, blank=True, related_name='recorded_financial_transactions')
    created_at = models.DateTimeField(auto_now_add=True)
    reversal_of = models.OneToOneField('self', on_delete=models.SET_NULL, null=True, blank=True, related_name='reversed_by')

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['order', 'transaction_type'],
                name='uniq_financialtransaction_order_type',
                condition=models.Q(order__isnull=False),
            ),
        ]

    def clean(self):
        super().clean()
        if self.transaction_type in ['manual_payment', 'top_up', 'order_debit'] and self.user_id:
            user = self.user
            if user.role in CustomUser.OPERATIONS_ROLES:
                raise DjangoValidationError("Operations accounts cannot have diner wallet transactions.")

    def save(self, *args, **kwargs):
        if self.transaction_type in ['manual_payment', 'top_up', 'order_debit'] and self.user_id:
            user = self.user
            if user.role in CustomUser.OPERATIONS_ROLES:
                raise DjangoValidationError("Operations accounts cannot have diner wallet transactions.")
        if self.diner_id and not self.user_id:
            self.user_id = self.diner.auth_user_id
        elif self.user_id and not self.diner_id and self.user.role in CustomUser.DINER_ROLES:
            try:
                self.diner = self.user.diner_profile
            except CafeteriaDiner.DoesNotExist as exc:
                raise ValueError(f"Diner account '{self.user.username}' has no diner profile.") from exc
        if not self.amount_tokens and self.amount_inr is not None:
            self.amount_tokens = int(self.amount_inr)
        elif self.amount_tokens and self.amount_inr is None:
            self.amount_inr = Decimal(self.amount_tokens)
        super().save(*args, **kwargs)

    def __str__(self):
        user_display = self.user.username if self.user else 'Company'
        return f"[{self.get_transaction_type_display()}] {self.amount_tokens} tokens - {user_display} ({self.created_at.strftime('%Y-%m-%d %H:%M')})"


class GroceryClaimRequest(models.Model):
    STATUS_CHOICES = [
        ('pending', 'Pending Finance Review'),
        ('pending_admin', 'Pending Finance Review'),
        ('approved', 'Approved - Pending Payout'),
        ('rejected', 'Rejected by Finance'),
        ('paid', 'Paid / Disbursed'),
    ]
    claim_number = models.CharField(max_length=30, unique=True, editable=False)
    office = models.ForeignKey('Office', on_delete=models.PROTECT, related_name='claims')
    submitted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='submitted_claims')
    title = models.CharField(max_length=150)
    category = models.CharField(max_length=80, blank=True, default='General')
    bill_date = models.DateField(null=True, blank=True)
    items_summary = models.JSONField(default=list, blank=True)
    requested_amount_inr = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    total_amount_inr = models.DecimalField(max_digits=10, decimal_places=2)
    receipt_file = models.FileField(upload_to='claim_receipts/%Y/%m/', null=True, blank=True)
    notes = models.TextField(blank=True, default='')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending', db_index=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='reviewed_claims')
    reviewed_at = models.DateTimeField(null=True, blank=True)
    admin_remarks = models.TextField(blank=True, default='')
    paid_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='settled_claims')
    paid_at = models.DateTimeField(null=True, blank=True)
    payment_mode = models.CharField(max_length=50, blank=True, default='')
    payment_reference = models.CharField(max_length=100, blank=True, default='')
    finance_remarks = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = "Claim"
        verbose_name_plural = "Claims"

    def save(self, *args, **kwargs):
        if not self.claim_number:
            date_str = timezone.now().strftime('%Y%m%d')
            candidate = f"CLM-{date_str}-{uuid.uuid4().hex[:6].upper()}"
            while GroceryClaimRequest.objects.filter(claim_number=candidate).exists():
                candidate = f"CLM-{date_str}-{uuid.uuid4().hex[:6].upper()}"
            self.claim_number = candidate
        if not self.requested_amount_inr and self.total_amount_inr is not None:
            self.requested_amount_inr = self.total_amount_inr
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.claim_number} - {self.title}"


class SystemActivityLog(models.Model):
    ACTOR_ROLE_CHOICES = CustomUser.ROLE_CHOICES + [('system', 'System')]
    ACTION_CATEGORIES = [
        ('claim_submitted', 'Claim Submitted'),
        ('claim_reviewed', 'Claim Reviewed'),
        ('claim_paid', 'Claim Paid'),
        ('token_allocated', 'Token Allocated'),
        ('token_topup', 'Token Top-Up'),
        ('token_allocation', 'Token Allocation'),
        ('mode_change', 'Mode Change'),
        ('schedule_set', 'Schedule Set'),
        ('user_updated', 'User Updated'),
        ('user_deleted', 'User Deleted'),
        ('diner_deleted', 'Diner Deleted'),
        ('menu_updated', 'Menu Updated'),
        ('order_processed', 'Order Processed'),
    ]
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='activity_logs')
    actor_role = models.CharField(max_length=30, choices=ACTOR_ROLE_CHOICES, db_index=True)
    action_category = models.CharField(max_length=50, choices=ACTION_CATEGORIES, db_index=True)
    description = models.TextField()
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        actor_name = self.actor.username if self.actor else 'System'
        return f"{actor_name} - {self.action_category}"


def log_system_activity(user, category, description, metadata=None):
    actor = user if user and getattr(user, 'is_authenticated', False) else None
    actor_role = getattr(user, 'role', 'system') if user else 'system'
    return SystemActivityLog.objects.create(
        actor=actor,
        actor_role=actor_role,
        action_category=category,
        description=description,
        metadata=metadata or {},
    )



class TokenAllocationPresetQuerySet(models.QuerySet):
    def update_or_create(self, defaults=None, **kwargs):
        defaults = dict(defaults or {})
        office = kwargs.pop('office', None)
        office_id = kwargs.pop('office_id', None)
        if not office and office_id not in (None, '', 'all', 'null', 0, '0'):
            try:
                office = Office.objects.filter(pk=int(office_id)).first()
            except (ValueError, TypeError):
                office = None

        entity = kwargs.pop('entity', None)
        entity_id = kwargs.pop('entity_id', None)
        if not entity and entity_id not in (None, '', 'all', 'null', 0, '0'):
            try:
                entity = Entity.objects.filter(pk=int(entity_id)).first()
            except (ValueError, TypeError):
                entity = None

        diner_type = kwargs.pop('diner_type', None)
        work_shift = kwargs.pop('work_shift', None)

        roles = kwargs.pop('roles', None)
        if diner_type:
            roles = [str(diner_type).lower().strip()]
        shifts = kwargs.pop('shifts', None)
        if work_shift:
            shifts = [str(work_shift).lower().strip()]

        candidates = list(self.all().prefetch_related('offices', 'entities'))
        matched = None
        for cand in candidates:
            cand_offices = set(cand.offices.values_list('id', flat=True))
            if office is not None:
                if office.id not in cand_offices:
                    continue
            else:
                if 'office' in kwargs and cand_offices:
                    continue

            cand_entities = set(cand.entities.values_list('id', flat=True))
            if entity is not None:
                if entity.id not in cand_entities:
                    continue
            else:
                if cand_entities:
                    continue

            if roles is not None:
                cand_roles = [str(r).lower().strip() for r in (cand.roles or [])]
                if set(cand_roles) != set(roles):
                    continue

            if shifts is not None:
                cand_shifts = [str(s).lower().strip() for s in (cand.shifts or [])]
                if set(cand_shifts) != set(shifts):
                    continue

            mismatch = False
            for k, v in kwargs.items():
                if getattr(cand, k, None) != v:
                    mismatch = True
                    break
            if mismatch:
                continue

            matched = cand
            break

        if matched:
            for k, v in defaults.items():
                setattr(matched, k, v)
            matched.save()
            return matched, False
        else:
            create_params = dict(kwargs)
            create_params.update(defaults)
            if roles is not None:
                create_params['roles'] = roles
            if shifts is not None:
                create_params['shifts'] = shifts
            obj = self.create(**create_params)
            if office:
                obj.office = office
                obj.offices.add(office)
                obj.save(update_fields=['office'])
            if entity:
                obj.entities.add(entity)
            return obj, True

    def get_or_create(self, defaults=None, **kwargs):
        defaults = dict(defaults or {})
        office = kwargs.pop('office', None)
        office_id = kwargs.pop('office_id', None)
        if not office and office_id not in (None, '', 'all', 'null', 0, '0'):
            try:
                office = Office.objects.filter(pk=int(office_id)).first()
            except (ValueError, TypeError):
                office = None

        entity = kwargs.pop('entity', None)
        entity_id = kwargs.pop('entity_id', None)
        if not entity and entity_id not in (None, '', 'all', 'null', 0, '0'):
            try:
                entity = Entity.objects.filter(pk=int(entity_id)).first()
            except (ValueError, TypeError):
                entity = None

        diner_type = kwargs.pop('diner_type', None)
        work_shift = kwargs.pop('work_shift', None)

        roles = kwargs.pop('roles', None)
        if diner_type:
            roles = [str(diner_type).lower().strip()]
        shifts = kwargs.pop('shifts', None)
        if work_shift:
            shifts = [str(work_shift).lower().strip()]

        candidates = list(self.all().prefetch_related('offices', 'entities'))
        for cand in candidates:
            cand_offices = set(cand.offices.values_list('id', flat=True))
            if office is not None and office.id not in cand_offices:
                continue
            cand_entities = set(cand.entities.values_list('id', flat=True))
            if entity is not None and entity.id not in cand_entities:
                continue
            if not entity and cand_entities:
                continue
            if roles is not None:
                cand_roles = [str(r).lower().strip() for r in (cand.roles or [])]
                if set(cand_roles) != set(roles):
                    continue
            if shifts is not None:
                cand_shifts = [str(s).lower().strip() for s in (cand.shifts or [])]
                if set(cand_shifts) != set(shifts):
                    continue
            return cand, False

        create_params = dict(kwargs)
        create_params.update(defaults)
        if roles is not None:
            create_params['roles'] = roles
        if shifts is not None:
            create_params['shifts'] = shifts
        obj = self.create(**create_params)
        if office:
            obj.office = office
            obj.offices.add(office)
            obj.save(update_fields=['office'])
        if entity:
            obj.entities.add(entity)
        return obj, True

    def create(self, **kwargs):
        office = kwargs.pop('office', None)
        office_id = kwargs.pop('office_id', None)
        if not office and office_id not in (None, '', 'all', 'null', 0, '0'):
            try:
                office = Office.objects.filter(pk=int(office_id)).first()
            except (ValueError, TypeError):
                office = None

        entity = kwargs.pop('entity', None)
        entity_id = kwargs.pop('entity_id', None)
        if not entity and entity_id not in (None, '', 'all', 'null', 0, '0'):
            try:
                entity = Entity.objects.filter(pk=int(entity_id)).first()
            except (ValueError, TypeError):
                entity = None

        diner_type = kwargs.pop('diner_type', None)
        work_shift = kwargs.pop('work_shift', None)
        if diner_type and 'roles' not in kwargs:
            kwargs['roles'] = [str(diner_type).lower().strip()]
        if work_shift and 'shifts' not in kwargs:
            kwargs['shifts'] = [str(work_shift).lower().strip()]
        if office and 'office' not in kwargs:
            kwargs['office'] = office
        obj = super().create(**kwargs)
        if office:
            obj.office = office
            obj.offices.add(office)
            obj.save(update_fields=['office'])
        if entity:
            obj.entities.add(entity)
        return obj


class TokenAllocationPreset(models.Model):
    DINER_ROLE_CHOICES = [
        ('', 'All Diner Roles'),
        ('employee', 'Employee'),
        ('intern', 'Intern'),
        ('guest', 'Guest'),
    ]

    name = models.CharField(max_length=120, blank=True, default='')
    office = models.ForeignKey(Office, null=True, blank=True, on_delete=models.CASCADE, related_name='allocation_presets')
    diner_type = models.CharField(max_length=20, blank=True, default='', choices=DINER_ROLE_CHOICES, db_index=True)
    offices = models.ManyToManyField(Office, blank=True, related_name='m2m_allocation_presets')
    entities = models.ManyToManyField(Entity, blank=True, related_name='allocation_presets')
    shifts = models.JSONField(default=list, blank=True, help_text="Subset of ['day', 'mid', 'night']. Empty means all shifts.")
    roles = models.JSONField(default=list, blank=True, help_text="Subset of ['employee', 'intern', 'guest']. Empty means all eligible roles.")
    tokens_to_allocate = models.PositiveIntegerField()
    priority = models.PositiveIntegerField(default=1)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(CustomUser, null=True, blank=True, on_delete=models.SET_NULL, related_name='created_presets')
    batch = models.ForeignKey(
        'MonthlyAllocationSchedule', null=True, blank=True,
        on_delete=models.CASCADE, related_name='rules',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = TokenAllocationPresetQuerySet.as_manager()

    class Meta:
        ordering = ['-created_at']

    @property
    def entity(self):
        return self.entities.first()

    @entity.setter
    def entity(self, val):
        if self.pk:
            self.entities.clear()
            if val:
                self.entities.add(val)
        else:
            self._initial_entity = val

    @property
    def entity_id(self):
        ent = self.entities.first()
        return ent.id if ent else getattr(self, '_initial_entity_id', None)

    @entity_id.setter
    def entity_id(self, val):
        if val in (None, '', 'all', 'null', 0, '0'):
            if self.pk:
                self.entities.clear()
            self._initial_entity = None
            self._initial_entity_id = None
        else:
            try:
                eid = int(val)
                if self.pk:
                    self.entities.clear()
                    self.entities.add(Entity.objects.get(pk=eid))
                else:
                    self._initial_entity_id = eid
            except (Entity.DoesNotExist, ValueError, TypeError):
                pass

    @property
    def work_shift(self):
        return self.shifts[0] if self.shifts else None

    @work_shift.setter
    def work_shift(self, val):
        self.shifts = [str(val).lower().strip()] if val else []

    def __init__(self, *args, **kwargs):
        office = kwargs.pop('office', None)
        office_id = kwargs.pop('office_id', None)
        entity = kwargs.pop('entity', None)
        entity_id = kwargs.pop('entity_id', None)
        diner_type = kwargs.pop('diner_type', None)
        work_shift = kwargs.pop('work_shift', None)
        if diner_type:
            roles = kwargs.get('roles', [])
            if not roles:
                kwargs['roles'] = [str(diner_type).lower().strip()]
        if work_shift:
            shifts = kwargs.get('shifts', [])
            if not shifts:
                kwargs['shifts'] = [str(work_shift).lower().strip()]
        super().__init__(*args, **kwargs)
        if office:
            self._initial_office = office
        elif office_id not in (None, '', 'all', 'null', 0, '0'):
            try:
                self._initial_office_id = int(office_id)
            except (ValueError, TypeError):
                pass
        if entity:
            self._initial_entity = entity
        elif entity_id not in (None, '', 'all', 'null', 0, '0'):
            try:
                self._initial_entity_id = int(entity_id)
            except (ValueError, TypeError):
                pass

    def __str__(self):
        return f"{self.name} ({self.tokens_to_allocate} tokens)"

    def save(self, *args, **kwargs):
        # Sync diner_type and roles
        if self.diner_type:
            dt = str(self.diner_type).lower().strip()
            if dt in {'employee', 'intern', 'guest'}:
                self.roles = [dt]
                self.diner_type = dt
            else:
                self.diner_type = ''
                self.roles = []
        elif self.roles:
            valid_roles = [str(r).lower().strip() for r in self.roles if str(r).lower().strip() in {'employee', 'intern', 'guest'}]
            if len(valid_roles) == 1:
                self.diner_type = valid_roles[0]
                self.roles = valid_roles
            else:
                self.diner_type = ''
        else:
            self.diner_type = ''
            self.roles = []

        if not self.name or not self.name.strip():
            sh_str = "_".join(self.shifts).upper() if self.shifts else "ALL_SHIFTS"
            ro_str = "_".join(self.roles).upper() if self.roles else "ALL_ROLES"
            tok = self.tokens_to_allocate or 0
            self.name = f"RULE-{ro_str}-{sh_str}-{tok}TK"[:120]
        super().save(*args, **kwargs)
        if self.office:
            self.offices.add(self.office)
        elif self.pk and not self.office and self.offices.exists():
            self.offices.clear()

        if hasattr(self, '_initial_office') and self._initial_office:
            self.office = self._initial_office
            self.offices.add(self._initial_office)
            self._initial_office = None
        elif hasattr(self, '_initial_office_id') and self._initial_office_id:
            try:
                off_obj = Office.objects.get(pk=self._initial_office_id)
                self.office = off_obj
                self.offices.add(off_obj)
            except Office.DoesNotExist:
                pass
            self._initial_office_id = None

        if hasattr(self, '_initial_entity') and self._initial_entity:
            self.entities.add(self._initial_entity)
            self._initial_entity = None
        elif hasattr(self, '_initial_entity_id') and self._initial_entity_id:
            try:
                self.entities.add(Entity.objects.get(pk=self._initial_entity_id))
            except Entity.DoesNotExist:
                pass
            self._initial_entity_id = None


class MonthlyAllocationSchedule(models.Model):
    STATUS_CHOICES = [
        ('drafting', 'Drafting'),
        ('unscheduled', 'Unscheduled - Awaiting Admin Setup'),
        ('scheduled', 'Scheduled / Open'),
        ('locked', 'Locked - Imminent'),
        ('processing', 'Processing Batch'),
        ('completed', 'Completed'),
        ('failed', 'Failed'),
        ('cancelled', 'Cancelled'),
        # Backwards compatibility choices
        ('open', 'Scheduled / Open'),
        ('draft', 'Scheduled / Open'),
        ('frozen', 'Locked - Imminent'),
    ]
    ALLOCATION_KIND_CHOICES = [
        ('rule', 'Rule Based'),
        ('direct', 'Direct Allocation'),
    ]

    batch_name = models.CharField(max_length=120, blank=True, default='')
    office = models.ForeignKey(Office, null=True, blank=True, on_delete=models.CASCADE, related_name='token_batches')
    group_rules = models.ManyToManyField(TokenAllocationPreset, blank=True, related_name='monthly_batches')
    cycle_month = models.DateField(db_index=True, null=True, blank=True)
    cycle_date = models.DateField(db_index=True, null=True, blank=True)
    scheduled_datetime = models.DateTimeField(db_index=True, null=True, blank=True)
    scheduled_time = models.TimeField(default=None, null=True, blank=True)
    scheduled_at = models.DateTimeField(db_index=True, null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='unscheduled', db_index=True)
    total_rules_count = models.PositiveIntegerField(default=0)
    total_users_impacted = models.PositiveIntegerField(default=0)
    total_tokens_allocated = models.PositiveIntegerField(default=0)
    allocation_kind = models.CharField(
        max_length=16,
        choices=ALLOCATION_KIND_CHOICES,
        default='rule',
        db_index=True,
    )
    direct_office = models.CharField(max_length=32, blank=True, default='')
    direct_entity = models.CharField(max_length=32, blank=True, default='')
    direct_work_shift = models.CharField(max_length=32, blank=True, default='')
    direct_diner_type = models.CharField(max_length=32, blank=True, default='')
    direct_tokens_per_user = models.PositiveIntegerField(null=True, blank=True)
    direct_rule_summary = models.CharField(max_length=255, blank=True, default='')
    executed_at = models.DateTimeField(null=True, blank=True)
    updated_by = models.ForeignKey(
        'CustomUser', null=True, blank=True, on_delete=models.SET_NULL, related_name='updated_schedules'
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-cycle_month', '-scheduled_datetime', '-created_at']

    def __str__(self):
        return f"{self.batch_name or 'Monthly Allocation Batch'} [{self.get_status_display()}]"

    def save(self, *args, **kwargs):
        if isinstance(self.cycle_month, str):
            val = self.cycle_month.strip()
            from datetime import datetime as dt
            if len(val) == 7:
                self.cycle_month = dt.strptime(val + '-01', '%Y-%m-%d').date()
            elif len(val) >= 10:
                self.cycle_month = dt.strptime(val[:10], '%Y-%m-%d').date()

        # Sync cycle_month and cycle_date
        if not self.cycle_month and self.cycle_date:
            self.cycle_month = self.cycle_date.replace(day=1)

        # Auto-generate batch_name if empty
        if not self.batch_name:
            target_date = self.cycle_month or self.cycle_date or timezone.now().date()
            self.batch_name = f"{target_date.strftime('%B %Y')} Monthly Allocation Batch"

        # Sync scheduled_datetime and scheduled_at
        if self.scheduled_datetime and not self.scheduled_at:
            self.scheduled_at = self.scheduled_datetime
        elif self.scheduled_at and not self.scheduled_datetime:
            self.scheduled_datetime = self.scheduled_at
        super().save(*args, **kwargs)


class DinerLeaveAdjustment(models.Model):
    batch = models.ForeignKey(MonthlyAllocationSchedule, on_delete=models.CASCADE, related_name='leave_adjustments')
    diner = models.ForeignKey(CafeteriaDiner, on_delete=models.CASCADE, related_name='token_leave_adjustments')
    leave_days = models.PositiveIntegerField()

    class Meta:
        unique_together = ('batch', 'diner')



