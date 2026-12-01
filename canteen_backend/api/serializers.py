from decimal import Decimal
from django.utils import timezone
from django.db import transaction
from django.db.models import Q
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from django.contrib.auth import authenticate
from .models import (
    Office, Entity,
    CustomUser, CafeteriaDiner, MenuItem, Order, OrderItem,
    TokenDistribution, PasswordResetRequest,
    CanteenSetting, FinancialTransaction, GroceryClaimRequest, SystemActivityLog,
    TokenAllocationPreset, MonthlyAllocationSchedule,
    default_password_for
)


class EntitySerializer(serializers.ModelSerializer):
    office = serializers.PrimaryKeyRelatedField(queryset=Office.objects.all(), required=False, allow_null=True)
    office_name = serializers.CharField(source='office.name', read_only=True, default=None)
    office_code = serializers.CharField(source='office.code', read_only=True, default=None)
    user_count = serializers.SerializerMethodField()
    day_count = serializers.SerializerMethodField()
    mid_count = serializers.SerializerMethodField()
    night_count = serializers.SerializerMethodField()

    class Meta:
        model = Entity
        fields = [
            'id', 'name', 'code', 'is_active', 'office', 'office_name', 'office_code',
            'user_count', 'day_count', 'mid_count', 'night_count', 'created_at'
        ]

    def _base_qs(self, obj):
        return obj.diners.filter(is_active=True, auth_user__is_deleted=False)

    def get_user_count(self, obj):
        return self._base_qs(obj).count()

    def get_day_count(self, obj):
        return self._base_qs(obj).filter(work_shift='day').count()

    def get_mid_count(self, obj):
        return self._base_qs(obj).filter(work_shift='mid').count()

    def get_night_count(self, obj):
        return self._base_qs(obj).filter(work_shift='night').count()


class OfficeSerializer(serializers.ModelSerializer):
    address = serializers.CharField(source='location', required=False, allow_blank=True)
    user_count = serializers.SerializerMethodField()
    menu_item_count = serializers.SerializerMethodField()
    entities = EntitySerializer(many=True, read_only=True)
    entity_ids = serializers.PrimaryKeyRelatedField(
        queryset=Entity.objects.all(),
        many=True,
        write_only=True,
        required=False
    )

    class Meta:
        model = Office
        fields = [
            'id', 'name', 'code', 'location', 'address', 'is_active',
            'user_count', 'menu_item_count',
            'entities', 'entity_ids', 'created_at'
        ]

    def get_user_count(self, obj):
        operations_roles = ['super_admin', 'admin', 'staff_admin', 'staff', 'finance']
        return (
            obj.staff_members.filter(is_deleted=False, role__in=operations_roles).count()
            + obj.diners.filter(is_active=True, auth_user__is_deleted=False).count()
        )

    def get_menu_item_count(self, obj):
        return obj.menu_items.filter(is_deleted=False).count()

    @transaction.atomic
    def create(self, validated_data):
        entity_ids = validated_data.pop('entity_ids', None)
        office = super().create(validated_data)
        if entity_ids:
            selected_ids = [e.id for e in entity_ids]
            Entity.objects.filter(id__in=selected_ids).update(office=office)
        return office

    def update(self, instance, validated_data):
        entity_ids = validated_data.pop('entity_ids', None)
        office = super().update(instance, validated_data)
        if entity_ids is not None:
            selected_ids = [e.id for e in entity_ids]
            instance.entities.exclude(id__in=selected_ids).update(office=None)
            Entity.objects.filter(id__in=selected_ids).update(office=office)
        return office


class CustomUserCreateSerializer(serializers.ModelSerializer):
    role = serializers.ChoiceField(choices=CustomUser.ROLE_CHOICES, default='employee')
    work_shift = serializers.ChoiceField(choices=CustomUser.WORK_SHIFT_CHOICES, required=False, default='day')
    user_id = serializers.CharField(required=False, allow_null=True, allow_blank=True, max_length=20)
    email = serializers.EmailField(required=False, allow_blank=True, allow_null=True)
    name = serializers.CharField(required=False, allow_blank=True, write_only=True)
    office = serializers.PrimaryKeyRelatedField(queryset=Office.objects.all(), required=False, allow_null=True)
    entity = serializers.PrimaryKeyRelatedField(queryset=Entity.objects.all(), required=False, allow_null=True)

    class Meta:
        model = CustomUser
        fields = [
            'username', 'name', 'user_id', 'email', 'role',
            'work_shift', 'office', 'entity'
        ]
        extra_kwargs = {
            'username': {'validators': []},
            'user_id': {'validators': []},
        }

    def validate(self, attrs):
        request = self.context.get('request')
        user = getattr(request, 'user', None) if request else None
        if user and user.is_authenticated:
            if not (user.is_superuser or getattr(user, 'role', None) == 'super_admin'):
                if not getattr(user, 'office', None):
                    raise PermissionDenied("Your account is not assigned to an Office.")
                attrs['office'] = user.office
        entity = attrs.get('entity')
        office = attrs.get('office')
        if entity:
            if office and office != entity.office:
                raise serializers.ValidationError({'entity': 'Entity does not belong to the selected office.'})
            if not office:
                attrs['office'] = entity.office
                office = entity.office
        role = attrs.get('role', self.instance.role if self.instance else 'employee')
        if role in {'employee', 'intern', 'guest', 'staff_admin', 'staff'}:
            if not office:
                raise serializers.ValidationError({'office': 'An active office is required for this role.'})
            if not office.is_active:
                raise serializers.ValidationError({'office': 'Select an active office.'})
        return attrs

    def validate_username(self, value):
        val = (value or '').strip()
        if not val:
            raise serializers.ValidationError('Username is required.')
        existing = CustomUser.objects.filter(username__iexact=val).first()
        if existing:
            if existing.is_deleted:
                raise serializers.ValidationError(
                    'A deactivated account with this username exists in the archive. '
                    'Please restore the user rather than creating a duplicate.'
                )
            raise serializers.ValidationError('A user with that username already exists.')
        return val

    def validate_user_id(self, value):
        if not value or not str(value).strip():
            return None
        val = str(value).strip()
        existing = CustomUser.objects.filter(user_id__iexact=val).first()
        if existing:
            if existing.is_deleted:
                raise serializers.ValidationError(
                    'A deactivated account with this User ID exists in the archive. '
                    'Please restore the user rather than creating a duplicate.'
                )
            raise serializers.ValidationError('A user with this User ID already exists.')
        return val

    def create(self, validated_data):
        validated_data.pop('name', None)

        user_id = validated_data.get('user_id')
        if not user_id:
            user_id = None
            validated_data['user_id'] = None

        user = CustomUser(**validated_data)

        # Default password = user_id (Employee/Staff ID), else username.
        user.set_password(default_password_for(user))
        user.is_password_changed = False
        user.use_default_password = True

        # Tokens are never auto-allocated. New users start at 0 and an
        # administrator assigns tokens explicitly via Token Allocation.
        user.monthly_tokens = 0
        # A brand-new account has never been credited: no cycle marker.
        user.last_token_reset = None

        if user.role in ['staff', 'staff_admin']:
            user.is_staff = True
        if user.role == 'super_admin':
            user.is_staff = True
            user.is_superuser = True

        user.save()
        return user


class CustomUserSerializer(serializers.ModelSerializer):
    tokens = serializers.SerializerMethodField()
    monthly_tokens = serializers.SerializerMethodField()
    name = serializers.SerializerMethodField()
    work_shift = serializers.SerializerMethodField()
    diner_profile = serializers.SerializerMethodField()
    must_change_password = serializers.BooleanField(read_only=True)
    is_password_changed = serializers.BooleanField(read_only=True)
    use_default_password = serializers.BooleanField(read_only=True)
    is_superuser = serializers.BooleanField(read_only=True)
    user_id = serializers.CharField(required=False, allow_null=True, allow_blank=True, max_length=20)
    email = serializers.EmailField(required=False, allow_blank=True, allow_null=True)
    office_id = serializers.IntegerField(source='office.id', read_only=True, allow_null=True)
    office_name = serializers.CharField(source='office.name', read_only=True, allow_null=True)
    office_code = serializers.CharField(source='office.code', read_only=True, allow_null=True)
    entity = serializers.PrimaryKeyRelatedField(queryset=Entity.objects.all(), required=False, allow_null=True)
    entity_id = serializers.IntegerField(source='entity.id', read_only=True, allow_null=True)
    entity_name = serializers.CharField(source='entity.name', read_only=True, allow_null=True)
    entity_code = serializers.CharField(source='entity.code', read_only=True, allow_null=True)

    class Meta:
        model = CustomUser
        fields = [
            'id', 'username', 'name', 'email', 'role',
            'work_shift', 'diner_profile', 'user_id', 'tokens', 'monthly_tokens', 'office', 'office_id', 'office_name',
            'office_code', 'entity', 'entity_id', 'entity_name', 'entity_code',
            'must_change_password', 'is_password_changed', 'use_default_password',
            'is_active', 'is_deleted', 'deleted_at', 'is_superuser'
        ]
        extra_kwargs = {
            'tokens': {'read_only': True},
            'monthly_tokens': {'read_only': True},
            'username': {'validators': []},
            'user_id': {'validators': []},
        }

    def validate(self, attrs):
        entity = attrs.get('entity')
        office = attrs.get('office')
        if entity is not None:
            effective_office = office or (self.instance.office if self.instance else None)
            if effective_office and effective_office != entity.office:
                raise serializers.ValidationError({'entity': 'Entity does not belong to the selected office.'})
            if not office and not (self.instance and self.instance.office):
                attrs['office'] = entity.office
                office = entity.office
        role = attrs.get('role', self.instance.role if self.instance else None)
        office = office or (self.instance.office if self.instance else None)
        if role in {'employee', 'intern', 'guest', 'staff_admin', 'staff'}:
            if not office:
                raise serializers.ValidationError({'office': 'An active office is required for this role.'})
            if not office.is_active:
                raise serializers.ValidationError({'office': 'Select an active office.'})
        return attrs

    def update(self, instance, validated_data):
        instance = super().update(instance, validated_data)
        if 'role' in validated_data:
            if instance.role == 'super_admin':
                instance.is_staff = True
                instance.is_superuser = True
            elif instance.is_superuser:
                instance.is_superuser = False
            instance.save(update_fields=['is_staff', 'is_superuser'])
        return instance

    def validate_user_id(self, value):
        if not value or not str(value).strip():
            return None
        val = str(value).strip()
        user_pk = self.instance.pk if self.instance else None
        existing = CustomUser.objects.filter(user_id__iexact=val).exclude(pk=user_pk).first()
        if existing:
            if existing.is_deleted:
                raise serializers.ValidationError(
                    'A deactivated account with this User ID exists in the archive.'
                )
            raise serializers.ValidationError('A user with this User ID already exists.')
        return val

    def get_name(self, obj):
        return obj.username

    def get_tokens(self, obj):
        if obj.role not in CustomUser.DINER_ROLES:
            return None
        try:
            return obj.diner_profile.monthly_tokens
        except CafeteriaDiner.DoesNotExist:
            return 0

    def get_monthly_tokens(self, obj):
        if obj.role not in CustomUser.DINER_ROLES:
            return None
        try:
            return obj.diner_profile.monthly_tokens
        except CafeteriaDiner.DoesNotExist:
            return 0

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if instance.role in CustomUser.DINER_ROLES:
            try:
                diner = instance.diner_profile
            except CafeteriaDiner.DoesNotExist:
                diner = None
            if diner:
                data.update({
                    'user_id': diner.badge_id,
                    'office': diner.office_id,
                    'office_id': diner.office_id,
                    'office_name': diner.office.name if diner.office else None,
                    'office_code': diner.office.code if diner.office else None,
                    'entity': diner.entity_id,
                    'entity_id': diner.entity_id,
                    'entity_name': diner.entity.name if diner.entity else None,
                    'entity_code': diner.entity.code if diner.entity else None,
                    'work_shift': diner.work_shift,
                    'tokens': diner.monthly_tokens,
                    'monthly_tokens': diner.monthly_tokens,
                })
            else:
                data.update({
                    'tokens': 0,
                    'monthly_tokens': 0,
                })
        else:
            data['tokens'] = None
            data['monthly_tokens'] = None
            data['diner_profile'] = None
            data['work_shift'] = None
        return data

    def get_work_shift(self, obj):
        if obj.role not in CustomUser.DINER_ROLES:
            return None
        try:
            return obj.diner_profile.work_shift
        except CafeteriaDiner.DoesNotExist:
            return None

    def get_diner_profile(self, obj):
        if obj.role not in CustomUser.DINER_ROLES:
            return None
        try:
            diner = obj.diner_profile
        except CafeteriaDiner.DoesNotExist:
            return None

        from .token_service import get_diner_wallet_metrics
        metrics = get_diner_wallet_metrics(diner)

        return {
            'id': diner.id,
            'diner_type': diner.diner_type,
            'badge_id': diner.badge_id,
            'office_id': diner.office_id,
            'office_name': diner.office.name if diner.office else None,
            'entity_id': diner.entity_id,
            'entity_name': diner.entity.name if diner.entity else None,
            'work_shift': diner.work_shift,
            'monthly_tokens': diner.monthly_tokens,
            'daily_limit': metrics['daily_limit'],
            'tokens_used_today': metrics['tokens_used_today'],
            'daily_remaining': metrics['daily_remaining'],
            'category_limits': metrics['category_limits'],
            'category_usage': metrics['category_usage'],
            'category_remaining': metrics['category_remaining'],
        }


class OperationsUserSerializer(serializers.ModelSerializer):
    OPERATIONS_ROLES = ('super_admin', 'admin', 'staff_admin', 'staff', 'finance')

    password = serializers.CharField(write_only=True, required=False, allow_blank=False)
    full_name = serializers.CharField(write_only=True, required=False, allow_blank=True)
    office_name = serializers.CharField(source='office.name', read_only=True, allow_null=True)

    class Meta:
        model = CustomUser
        fields = [
            'id', 'username', 'email', 'full_name', 'role', 'office', 'office_name',
            'is_active', 'is_deleted', 'password',
        ]
        read_only_fields = ['is_deleted']

    def validate_role(self, value):
        if value not in self.OPERATIONS_ROLES:
            raise serializers.ValidationError('Select an operations role.')
        return value

    def validate(self, attrs):
        request = self.context.get('request')
        user = getattr(request, 'user', None) if request else None
        if user and user.is_authenticated:
            if not (user.is_superuser or getattr(user, 'role', None) == 'super_admin'):
                if not getattr(user, 'office', None):
                    raise PermissionDenied("Your account is not assigned to an Office.")
                attrs['office'] = user.office
        full_name = attrs.pop('full_name', None)
        if full_name is not None:
            name_parts = full_name.strip().split(maxsplit=1)
            attrs['first_name'] = name_parts[0] if name_parts else ''
            attrs['last_name'] = name_parts[1] if len(name_parts) > 1 else ''
        role = attrs.get('role', self.instance.role if self.instance else None)
        office = attrs.get('office', self.instance.office if self.instance else None)
        if role in {'staff', 'staff_admin'} and not office:
            raise serializers.ValidationError({'office': 'An office is required for staff.'})
        if office and not office.is_active:
            raise serializers.ValidationError({'office': 'Select an active office.'})
        return attrs

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data['full_name'] = ' '.join(part for part in [instance.first_name, instance.last_name] if part).strip() or instance.username
        return data

    def create(self, validated_data):
        password = validated_data.pop('password', '')
        role = validated_data['role']
        user = CustomUser(**validated_data)
        user.set_password(password or default_password_for(user))
        user.use_default_password = not bool(password)
        user.is_password_changed = bool(password)
        if role in {'staff', 'staff_admin'}:
            user.is_staff = True
        if role == 'super_admin':
            user.is_staff = True
            user.is_superuser = True
        user.save()
        return user

    def update(self, instance, validated_data):
        password = validated_data.pop('password', None)
        role_changed = 'role' in validated_data
        for field, value in validated_data.items():
            setattr(instance, field, value)
        if instance.role in {'staff', 'staff_admin'}:
            if not instance.office:
                raise serializers.ValidationError({'office': 'An office is required for staff.'})
        if password:
            instance.set_password(password)
            instance.is_password_changed = True
            instance.use_default_password = False
        if role_changed:
            if instance.role == 'super_admin':
                instance.is_staff = True
                instance.is_superuser = True
            else:
                instance.is_superuser = False
                if instance.role in {'staff', 'staff_admin'}:
                    instance.is_staff = True
        instance.save()
        return instance


class CafeteriaDinerSerializer(serializers.ModelSerializer):
    username = serializers.CharField(write_only=True, required=True)
    email = serializers.EmailField(write_only=True, required=False, allow_blank=True)
    full_name = serializers.CharField(write_only=True, required=False, allow_blank=True)
    password = serializers.CharField(write_only=True, required=False, allow_blank=False)
    office_id = serializers.IntegerField(source='office.id', read_only=True, allow_null=True)
    office_name = serializers.CharField(source='office.name', read_only=True)
    entity_id = serializers.IntegerField(source='entity.id', read_only=True, allow_null=True)
    entity_name = serializers.CharField(source='entity.name', read_only=True, allow_null=True)

    class Meta:
        model = CafeteriaDiner
        fields = [
            'id', 'username', 'email', 'password', 'full_name', 'diner_type', 'badge_id',
            'office', 'office_id', 'office_name', 'entity', 'entity_id',
            'entity_name', 'work_shift', 'monthly_tokens', 'is_active',
            'created_at', 'updated_at',
        ]
        read_only_fields = ['office_id', 'office_name', 'entity_id', 'entity_name', 'monthly_tokens', 'created_at', 'updated_at']

    def validate(self, attrs):
        request = self.context.get('request')
        user = getattr(request, 'user', None) if request else None
        if user and user.is_authenticated:
            if not (user.is_superuser or getattr(user, 'role', None) == 'super_admin'):
                if not getattr(user, 'office', None):
                    raise PermissionDenied("Your account is not assigned to an Office.")
                attrs['office'] = user.office
        office = attrs.get('office', self.instance.office if self.instance else None)
        entity = attrs.get('entity', self.instance.entity if self.instance else None)
        username = str(attrs.get('username') or '').strip()
        if not username and not self.instance:
            raise serializers.ValidationError({'username': 'Username is required.'})
        if username:
            existing_username = CustomUser.objects.filter(username__iexact=username)
            if self.instance:
                existing_username = existing_username.exclude(pk=self.instance.auth_user_id)
            if existing_username.exists():
                raise serializers.ValidationError({'username': 'A user with that username already exists.'})
        badge_id = str(attrs.get('badge_id') or '').strip()
        if badge_id and len(badge_id) <= 20:
            existing_user_id = CustomUser.objects.filter(user_id__iexact=badge_id)
            if self.instance:
                existing_user_id = existing_user_id.exclude(pk=self.instance.auth_user_id)
            if existing_user_id.exists():
                raise serializers.ValidationError({'badge_id': 'This badge ID is already assigned to another account.'})
        if not office:
            raise serializers.ValidationError({'office': 'An office is required for every cafeteria diner.'})
        if not office.is_active:
            raise serializers.ValidationError({'office': 'Select an active office.'})
        if entity and entity.office_id != office.id:
            raise serializers.ValidationError({'entity': 'Entity must belong to the selected office.'})
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        username = validated_data.pop('username').strip()
        email = validated_data.pop('email', '').strip()
        password = validated_data.pop('password', '')
        full_name = validated_data.pop('full_name', '')
        diner_type = validated_data['diner_type']
        badge_id = validated_data['badge_id'].strip()
        office = validated_data['office']
        entity = validated_data.get('entity')
        work_shift = validated_data.get('work_shift', 'day')

        user_id = badge_id if len(badge_id) <= 20 else None
        user = CustomUser(
            username=username,
            email=email,
            user_id=user_id,
            role=diner_type,
            office=office,
            work_shift=work_shift,
            entity=entity,
        )
        name_parts = full_name.strip().split(maxsplit=1)
        user.first_name = name_parts[0] if name_parts else ''
        user.last_name = name_parts[1] if len(name_parts) > 1 else ''
        user.set_password(password or badge_id)
        user.use_default_password = not bool(password)
        user.is_password_changed = bool(password)
        user.save()

        diner = user.diner_profile
        diner.badge_id = badge_id
        diner.diner_type = diner_type
        diner.office = office
        diner.entity = entity
        diner.work_shift = work_shift
        diner.is_active = user.is_active
        diner.save()
        return diner

    def update(self, instance, validated_data):
        username = validated_data.pop('username', None)
        email = validated_data.pop('email', None)
        password = validated_data.pop('password', None)
        full_name = validated_data.pop('full_name', None)
        user = instance.auth_user
        if username is not None:
            user.username = username.strip()
        if email is not None:
            user.email = email.strip()
        if password:
            user.set_password(password)
            user.use_default_password = False
            user.is_password_changed = True
        if full_name is not None:
            name_parts = full_name.strip().split(maxsplit=1)
            user.first_name = name_parts[0] if name_parts else ''
            user.last_name = name_parts[1] if len(name_parts) > 1 else ''

        changed_fields = []
        for field, value in validated_data.items():
            setattr(instance, field, value)
            changed_fields.append(field)
        if 'diner_type' in validated_data:
            user.role = instance.diner_type
        if 'badge_id' in validated_data:
            user.user_id = instance.badge_id if len(instance.badge_id) <= 20 else None
        if 'office' in validated_data:
            user.office = instance.office
        if 'work_shift' in validated_data:
            user.work_shift = instance.work_shift
        if 'entity' in validated_data:
            user.entity = instance.entity
        if 'is_active' in validated_data:
            user.is_active = instance.is_active
        if changed_fields or username is not None or email is not None or password or full_name is not None:
            user_fields = ['role', 'office', 'work_shift', 'entity', 'user_id', 'is_active', 'username', 'email', 'password', 'use_default_password', 'is_password_changed', 'first_name', 'last_name']
            user.save(update_fields=user_fields)
            instance.save(update_fields=changed_fields or None)
        return instance

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data['username'] = instance.auth_user.username
        data['email'] = instance.auth_user.email
        data['name'] = ' '.join(part for part in [instance.auth_user.first_name, instance.auth_user.last_name] if part).strip() or instance.auth_user.username
        data['full_name'] = data['name']
        data['user_id'] = instance.badge_id
        return data


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField(write_only=True)

    def validate(self, attrs):
        identifier = attrs.get('username', '').strip()
        password = attrs.get('password')

        if identifier and password:
            # All roles can log in using username
            user_obj = CustomUser.objects.filter(username__iexact=identifier, is_deleted=False).first()

            # Regular users (employee, intern, guest) can also log in using Employee ID (user_id) or email.
            # Admin, staff, and staff_admin are restricted to logging in only with username.
            if not user_obj:
                user_obj = (
                    CustomUser.objects.filter(user_id__iexact=identifier, role__in=['employee', 'intern', 'guest'], is_deleted=False).first()
                    or CustomUser.objects.filter(diner_profile__badge_id__iexact=identifier, is_deleted=False).first()
                    or CustomUser.objects.filter(email__iexact=identifier, role__in=['employee', 'intern', 'guest'], is_deleted=False).first()
                )

            if not user_obj:
                raise serializers.ValidationError('Invalid credentials: User does not exist.')

            username_to_auth = user_obj.username
            user = authenticate(username=username_to_auth, password=password)
            if not user:
                raise serializers.ValidationError('Invalid credentials: Username or password does not match.')
            if not user.is_active or getattr(user, 'is_deleted', False):
                raise serializers.ValidationError('User account is disabled or deactivated.')
            attrs['user'] = user
            return attrs
        raise serializers.ValidationError('Username and password are required.')


class MenuItemSerializer(serializers.ModelSerializer):
    office = serializers.PrimaryKeyRelatedField(queryset=Office.objects.filter(is_active=True), required=False, allow_null=True)
    office_id = serializers.IntegerField(source='office.id', read_only=True, allow_null=True)
    office_name = serializers.CharField(source='office.name', read_only=True, allow_null=True)

    class Meta:
        model = MenuItem
        fields = [
            'id', 'office', 'office_id', 'office_name',
            'name', 'description', 'price', 'price_inr', 'category', 'is_veg',
            'food_type', 'is_available', 'is_deleted', 'created_at'
        ]

    def validate(self, attrs):
        request = self.context.get('request')
        user = getattr(request, 'user', None) if request else None
        if user and user.is_authenticated:
            if not (user.is_superuser or getattr(user, 'role', None) == 'super_admin'):
                if not getattr(user, 'office', None):
                    raise PermissionDenied("Your account is not assigned to an Office.")
                attrs['office'] = user.office
            else:
                if 'office' not in attrs and not self.instance:
                    raise serializers.ValidationError({'office': 'Office is required.'})
        return super().validate(attrs)

    def _flag_explicit_category(self, instance):
        if 'category' in self.initial_data:
            instance._category_explicit = True
        return instance

    def create(self, validated_data):
        instance = MenuItem(**validated_data)
        self._flag_explicit_category(instance)
        instance.save()
        return instance

    def update(self, instance, validated_data):
        self._flag_explicit_category(instance)
        return super().update(instance, validated_data)


class OrderItemSerializer(serializers.ModelSerializer):
    menu_item = MenuItemSerializer(read_only=True)
    menu_item_id = serializers.IntegerField(write_only=True)

    class Meta:
        model = OrderItem
        fields = ['id', 'menu_item', 'menu_item_id', 'quantity', 'tokens_per_item', 'price_inr_per_item', 'total_tokens', 'total_price_inr', 'status']


class OrderSerializer(serializers.ModelSerializer):
    order_items = OrderItemSerializer(many=True, read_only=True)
    items = serializers.ListField(child=serializers.DictField(), write_only=True, required=False)
    user_details = serializers.SerializerMethodField()
    order_number = serializers.CharField(source='formatted_order_number', read_only=True)
    office_id = serializers.IntegerField(source='office.id', read_only=True, allow_null=True)
    office_name = serializers.CharField(source='office.name', read_only=True, allow_null=True)
    accepted_by = serializers.PrimaryKeyRelatedField(read_only=True)
    accepted_by_name = serializers.SerializerMethodField()

    class Meta:
        model = Order
        fields = [
            'id', 'order_number', 'user', 'user_details', 'office_id', 'office_name',
            'accepted_by', 'accepted_by_name',
            'status', 'total_tokens', 'total_amount_inr',
            'tokens_refunded', 'created_at', 'updated_at', 'cancelled_at', 'cancellation_reason',
            'order_items', 'items'
        ]
        read_only_fields = ['user', 'total_tokens', 'total_amount_inr', 'tokens_refunded', 'cancelled_at', 'accepted_by']

    def get_accepted_by_name(self, obj):
        if obj.accepted_by:
            return obj.accepted_by.get_full_name() or obj.accepted_by.username
        return None

    def get_user_details(self, obj):
        diner = obj.diner
        user = obj.user
        diner_name = (
            (diner.auth_user.get_full_name() or diner.auth_user.username)
            if (diner and diner.auth_user_id and diner.auth_user)
            else (diner.badge_id if diner else 'Deleted User')
        )
        return {
            'username': user.username if user else (diner.badge_id if diner else 'Deleted User'),
            'name': (user.get_full_name() or user.username) if user else diner_name,
            'user_id': diner.badge_id if diner else (user.user_id if user else None),
            'role': user.role if user else (diner.diner_type if diner else 'diner'),
            'work_shift': diner.work_shift if diner else (user.work_shift if user else None),
            'office_name': diner.office.name if (diner and diner.office) else (user.office.name if (user and user.office) else None),
        }

    def create(self, validated_data):
        items_data = validated_data.pop('items', [])
        user = self.context['request'].user
        try:
            diner = user.diner_profile
            office = diner.office
        except CafeteriaDiner.DoesNotExist:
            raise serializers.ValidationError({'detail': 'No Office assigned to your profile.'})
        if not office or not office.is_active:
            raise serializers.ValidationError({'detail': 'Your profile is not assigned to an active Office.'})

        order = Order.objects.create(user=user, office=office, **validated_data)
        total_tokens = 0
        total_inr = 0

        for item_data in items_data:
            try:
                menu_item = MenuItem.objects.get(
                    id=item_data['menu_item_id'],
                    office=office,
                    is_deleted=False,
                    is_available=True,
                )
            except MenuItem.DoesNotExist:
                raise serializers.ValidationError(
                    {'items': 'Each order item must be available in your assigned Office.'}
                )
            quantity = item_data['quantity']
            tokens_per_item = menu_item.price
            price_inr = getattr(menu_item, 'price_inr', 0.00) or 0.00

            OrderItem.objects.create(
                order=order,
                menu_item=menu_item,
                quantity=quantity,
                tokens_per_item=tokens_per_item,
                price_inr_per_item=price_inr,
                status='fulfilled'
            )
            total_tokens += tokens_per_item * quantity
            total_inr += float(price_inr) * quantity

        order.total_tokens = total_tokens
        order.total_amount_inr = total_inr
        order.save()

        return order




class TokenDistributionSerializer(serializers.ModelSerializer):
    user_username = serializers.CharField(source='user.username', read_only=True, default='', allow_null=True)
    user_name = serializers.SerializerMethodField()
    diner_badge_id = serializers.CharField(source='diner.badge_id', read_only=True, allow_null=True)
    user_shift = serializers.CharField(source='diner.work_shift', read_only=True, allow_null=True)
    created_by_username = serializers.CharField(source='created_by.username', read_only=True)
    updated_by_username = serializers.CharField(source='updated_by.username', read_only=True)
    cancelled_by_username = serializers.CharField(source='cancelled_by.username', read_only=True)
    status_display = serializers.CharField(source='get_status_display', read_only=True)

    class Meta:
        model = TokenDistribution
        fields = [
            'id', 'user', 'diner', 'diner_badge_id', 'user_username', 'user_name', 'user_shift', 'tokens_allocated',
            'distribution_type', 'base_allocated_tokens', 'top_up_tokens', 'total_tokens', 'top_up_count',
            'allocation_month', 'allocation_date', 'allocation_time',
            'status', 'status_display', 'notes',
            'created_by', 'created_by_username',
            'updated_by', 'updated_by_username',
            'cancelled_by', 'cancelled_by_username',
            'cancelled_at', 'cancellation_reason',
            'created_at', 'updated_at'
        ]

    def get_user_name(self, obj):
        if obj.user:
            return obj.user.get_full_name() or obj.user.username
        if obj.diner and obj.diner.auth_user:
            return obj.diner.auth_user.get_full_name() or obj.diner.auth_user.username
        if obj.diner:
            return obj.diner.badge_id or 'Deleted User'
        return 'Deleted User'


class PasswordResetRequestSerializer(serializers.ModelSerializer):
    user_details = serializers.SerializerMethodField()
    reviewed_by_username = serializers.CharField(source='reviewed_by.username', read_only=True)
    reset_permission_granted = serializers.SerializerMethodField()

    class Meta:
        model = PasswordResetRequest
        fields = [
            'id', 'user', 'user_details', 'reason', 'status',
            'created_at', 'reviewed_at', 'reviewed_by_username', 'admin_notes',
            'reset_permission_granted', 'reset_completed_at'
        ]
        read_only_fields = ['status', 'created_at', 'reviewed_at', 'reviewed_by_username', 'admin_notes', 'reset_permission_granted', 'reset_completed_at']

    def get_user_details(self, obj):
        if not obj.user:
            return {
                'username': 'Deleted User',
                'name': 'Deleted User',
                'email': '',
                'role': '',
                'work_shift': '',
                'user_id': None,
            }
        return {
            'username': obj.user.username,
            'name': obj.user.get_full_name() or obj.user.username,
            'email': obj.user.email,
            'role': obj.user.role,
            'work_shift': obj.user.work_shift,
            'user_id': obj.user.user_id,
        }

    def get_reset_permission_granted(self, obj):
        return bool(obj.user.password_reset_allowed) if obj.user else False


class CanteenSettingSerializer(serializers.ModelSerializer):
    class Meta:
        model = CanteenSetting
        fields = [
            'id', 
            'max_orders_per_user_per_day', 
            'max_qty_per_item_per_day', 
            'max_pending_orders_per_user',
            'shift_reset_mode', 
            'monthly_token_allocation_mode',
            'day_shift_policy_quota',
            'mid_shift_policy_quota',
            'night_shift_policy_quota',
            'day_shift_daily_limit',
            'mid_shift_daily_limit',
            'night_shift_daily_limit',
            'category_daily_limits',
            'token_allocation_day',
            'token_allocation_date',
            'token_allocation_time',
            'next_cycle_tokens_configured',
            'reminder_days_before_reset',
            'updated_at'
        ]





class SystemActivityLogSerializer(serializers.ModelSerializer):
    actor_name = serializers.CharField(source='actor.username', read_only=True, default='System')

    class Meta:
        model = SystemActivityLog
        fields = [
            'id', 'actor', 'actor_name', 'actor_role', 'action_category',
            'description', 'metadata', 'created_at'
        ]
        read_only_fields = ['id', 'actor', 'actor_name', 'created_at']


class GroceryClaimRequestSerializer(serializers.ModelSerializer):
    submitted_by_name = serializers.CharField(source='submitted_by.username', read_only=True, default='', allow_null=True)
    reviewed_by_name = serializers.CharField(source='reviewed_by.username', read_only=True, default='')
    paid_by_name = serializers.CharField(source='paid_by.username', read_only=True, default='')
    office = serializers.PrimaryKeyRelatedField(read_only=True)
    office_id = serializers.IntegerField(source='office.id', read_only=True, allow_null=True)
    office_name = serializers.CharField(source='office.name', read_only=True, default='')
    receipt_file = serializers.FileField(required=False, allow_null=True)
    receipt_url = serializers.SerializerMethodField()
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    approved_amount = serializers.DecimalField(source='total_amount_inr', read_only=True, max_digits=10, decimal_places=2)

    class Meta:
        model = GroceryClaimRequest
        fields = [
            'id', 'claim_number', 'office', 'office_id', 'office_name', 'submitted_by',
            'submitted_by_name', 'title', 'bill_date', 'requested_amount_inr', 'total_amount_inr',
            'approved_amount', 'receipt_file', 'receipt_url', 'status', 'status_display', 'reviewed_by',
            'reviewed_by_name', 'reviewed_at', 'admin_remarks', 'paid_by', 'paid_by_name', 'paid_at',
            'payment_mode', 'payment_reference', 'finance_remarks', 'created_at', 'updated_at'
        ]
        read_only_fields = [
            'claim_number', 'office', 'submitted_by', 'status', 'reviewed_by', 'reviewed_at', 'paid_by',
            'paid_at', 'requested_amount_inr', 'created_at', 'updated_at'
        ]

    def validate(self, attrs):
        request = self.context.get('request')
        user = getattr(request, 'user', None) if request else None
        if user and user.is_authenticated:
            if not (user.is_superuser or getattr(user, 'role', None) == 'super_admin'):
                if not getattr(user, 'office', None):
                    raise PermissionDenied("Your account is not assigned to an Office.")
        return super().validate(attrs)

    def get_receipt_url(self, obj):
        request = self.context.get('request')
        if not obj.receipt_file:
            return None
        if request is not None:
            return request.build_absolute_uri(obj.receipt_file.url)
        return obj.receipt_file.url


class FinancialTransactionSerializer(serializers.ModelSerializer):
    user_username = serializers.CharField(source='user.username', read_only=True, default='', allow_null=True)
    user_name = serializers.SerializerMethodField()
    user_id_code = serializers.CharField(source='user.user_id', read_only=True, default='', allow_null=True)
    diner_badge_id = serializers.CharField(source='diner.badge_id', read_only=True, allow_null=True)
    created_by_username = serializers.CharField(source='created_by.username', read_only=True, default='', allow_null=True)
    amount_tokens = serializers.IntegerField(required=False)

    class Meta:
        model = FinancialTransaction
        fields = [
            'id', 'user', 'diner', 'diner_badge_id', 'user_username', 'user_name', 'user_id_code',
            'transaction_type', 'amount_tokens', 'amount_inr', 'order',
            'payment_method', 'payment_reference', 'notes',
            'created_by', 'created_by_username', 'created_at', 'reversal_of'
        ]
        read_only_fields = ['created_at', 'created_by']
        validators = []
        extra_kwargs = {
            'order': {'required': False, 'allow_null': True},
        }

    def validate(self, attrs):
        # Sync amount_tokens and amount_inr seamlessly
        if 'amount_tokens' in attrs and attrs['amount_tokens'] is not None:
            if not attrs.get('amount_inr'):
                attrs['amount_inr'] = Decimal(attrs['amount_tokens'])
        elif 'amount_inr' in attrs and attrs['amount_inr'] is not None:
            if not attrs.get('amount_tokens'):
                attrs['amount_tokens'] = int(attrs['amount_inr'])
        return attrs

    def get_user_name(self, obj):
        if obj.user:
            return obj.user.get_full_name() or obj.user.username
        if obj.diner and obj.diner.auth_user:
            return obj.diner.auth_user.get_full_name() or obj.diner.auth_user.username
        if obj.diner:
            return obj.diner.badge_id or 'Company / General'
        return 'Company / General'


class TokenAllocationPresetSerializer(serializers.ModelSerializer):
    name = serializers.CharField(required=False, allow_blank=True, default='')
    offices_details = OfficeSerializer(source='offices', many=True, read_only=True)
    entities_details = EntitySerializer(source='entities', many=True, read_only=True)
    created_by_username = serializers.CharField(source='created_by.username', read_only=True)

    class Meta:
        model = TokenAllocationPreset
        fields = [
            'id', 'name', 'offices', 'offices_details', 'entities', 'entities_details',
            'shifts', 'roles', 'tokens_to_allocate', 'priority', 'is_active',
            'created_by', 'created_by_username', 'created_at', 'updated_at'
        ]
        read_only_fields = ['created_at', 'updated_at', 'created_by']

    def validate(self, attrs):
        request = self.context.get('request')
        user = getattr(request, 'user', None) if request else None
        if user and user.is_authenticated:
            if not (user.is_superuser or getattr(user, 'role', None) == 'super_admin'):
                if not getattr(user, 'office', None):
                    raise PermissionDenied("Your account is not assigned to an Office.")
                attrs['offices'] = [user.office]
        return super().validate(attrs)


class MonthlyAllocationScheduleSerializer(serializers.ModelSerializer):
    office_id = serializers.IntegerField(source='office.id', read_only=True, allow_null=True)
    office_name = serializers.CharField(source='office.name', read_only=True, default='')
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    updated_by_username = serializers.CharField(source='updated_by.username', read_only=True, default=None)
    rule_summary = serializers.SerializerMethodField()
    tokens_per_user = serializers.SerializerMethodField()
    office_scope = serializers.SerializerMethodField()

    class Meta:
        model = MonthlyAllocationSchedule
        fields = [
            'id', 'batch_name', 'office', 'office_id', 'office_name', 'office_scope', 'cycle_month', 'cycle_date',
            'scheduled_datetime', 'scheduled_time', 'scheduled_at', 'status', 'status_display',
            'total_rules_count', 'total_users_impacted', 'total_tokens_allocated',
            'allocation_kind', 'direct_office', 'direct_entity', 'direct_work_shift',
            'direct_diner_type', 'direct_tokens_per_user', 'direct_rule_summary',
            'rule_summary', 'tokens_per_user',
            'executed_at', 'updated_by', 'updated_by_username', 'created_at', 'updated_at'
        ]
        read_only_fields = ['created_at', 'updated_at']

    def get_rule_summary(self, obj):
        return obj.direct_rule_summary or obj.batch_name or 'Rule based allocation'

    def get_tokens_per_user(self, obj):
        if obj.direct_tokens_per_user:
            return obj.direct_tokens_per_user
        if obj.total_users_impacted:
            return round(obj.total_tokens_allocated / obj.total_users_impacted)
        return 0

    def get_office_scope(self, obj):
        return obj.office.name if obj.office_id else 'All Offices'

    def validate(self, attrs):
        request = self.context.get('request')
        user = getattr(request, 'user', None) if request else None
        if user and user.is_authenticated:
            if not (user.is_superuser or getattr(user, 'role', None) == 'super_admin'):
                if not getattr(user, 'office', None):
                    raise PermissionDenied("Your account is not assigned to an Office.")
                attrs['office'] = user.office
        return super().validate(attrs)


class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    def validate(self, attrs):
        identifier = attrs.get('username', '').strip()
        password = attrs.get('password')

        if identifier and password:
            user_obj = CustomUser.objects.filter(username__iexact=identifier, is_deleted=False).first()
            if not user_obj:
                user_obj = (
                    CustomUser.objects.filter(user_id__iexact=identifier, role__in=['employee', 'intern', 'guest'], is_deleted=False).first()
                    or CustomUser.objects.filter(diner_profile__badge_id__iexact=identifier, is_deleted=False).first()
                    or CustomUser.objects.filter(email__iexact=identifier, role__in=['employee', 'intern', 'guest'], is_deleted=False).first()
                )
            if user_obj:
                attrs['username'] = user_obj.username

        data = super().validate(attrs)

        user = self.user
        user_payload = dict(CustomUserSerializer(user).data)
        user_payload.update({
            'is_staff': user.is_staff,
            'is_superuser': user.is_superuser,
            'must_change_password': user.must_change_password,
            'is_password_changed': user.is_password_changed,
            'use_default_password': user.use_default_password,
        })
        if user.role in CustomUser.DINER_ROLES:
            diner = user._diner_profile_or_none()
            balance = diner.monthly_tokens if diner else 0
            user_payload.update({
                'tokens': balance,
                'monthly_tokens': balance,
                'tokens_remaining': balance,
            })
        data['user'] = user_payload
        for k, v in user_payload.items():
            data[k] = v
        return data




