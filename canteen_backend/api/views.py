from decimal import Decimal
import csv
import io
import json
import os
import re
import threading
from datetime import timedelta, date, datetime, time
from concurrent.futures import ThreadPoolExecutor, as_completed
from zoneinfo import ZoneInfo
from django.conf import settings
from django.db import connection, transaction
from django.db.models import Q, Count, Sum, F, IntegerField, ExpressionWrapper
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.contrib.auth import login, logout
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import HttpResponse
from django.views.decorators.csrf import ensure_csrf_cookie
from django.middleware.csrf import get_token
from rest_framework import status, viewsets
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework.decorators import api_view, permission_classes, action, renderer_classes, throttle_classes, parser_classes
from rest_framework.renderers import JSONRenderer, BaseRenderer
from rest_framework.throttling import AnonRateThrottle, ScopedRateThrottle
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.exceptions import PermissionDenied, ValidationError as DRFValidationError
from .ws_events import broadcast_claim_event, broadcast_menu_event, broadcast_order_event


class AuthAttemptThrottle(AnonRateThrottle):
    scope = 'auth_attempt'


def run_in_thread(func, *args, **kwargs):
    """
    Executes a callable in a daemon worker thread and guarantees thread-local Django
    database connections are closed upon completion to prevent connection leaks.
    """
    def wrapper():
        try:
            return func(*args, **kwargs)
        finally:
            connection.close()

    thread = threading.Thread(target=wrapper, daemon=True)
    thread.start()
    return thread


class CSVExportRenderer(BaseRenderer):
    media_type = 'text/csv'
    format = 'csv'

    def render(self, data, accepted_media_type=None, renderer_context=None):
        if isinstance(data, bytes):
            return data
        if isinstance(data, str):
            return data.encode('utf-8')
        return json.dumps(data, default=str).encode('utf-8')


class XLSXExportRenderer(BaseRenderer):
    media_type = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    format = 'xlsx'

    def render(self, data, accepted_media_type=None, renderer_context=None):
        if isinstance(data, bytes):
            return data
        if isinstance(data, str):
            return data.encode('utf-8')
        return json.dumps(data, default=str).encode('utf-8')


GLOBAL_OFFICE_ROLES = {'super_admin'}
OFFICE_LOCKED_ROLES = {'admin', 'staff_admin', 'staff', 'finance'}


def resolve_scoped_office_id(request):
    """Return a selected global office or the caller's immutable office scope."""
    user = getattr(request, 'user', None)
    if not user or not user.is_authenticated:
        return None
    role = getattr(user, 'role', None)
    if user.is_superuser or role == 'super_admin':
        raw_office_id = request.query_params.get('office_id')
        if not raw_office_id or raw_office_id == 'all':
            return None
        try:
            office_id = int(raw_office_id)
        except (TypeError, ValueError):
            raise DRFValidationError({'office_id': 'Select a valid office.'})
        if office_id < 1:
            raise DRFValidationError({'office_id': 'Select a valid office.'})
        return office_id

    if role in OFFICE_LOCKED_ROLES:
        if not user.office_id:
            raise PermissionDenied("Your account is not assigned to an Office.")
        return user.office_id

    if role in {'employee', 'intern', 'guest'}:
        diner = getattr(user, 'diner_profile', None)
        if not diner or not diner.office_id:
            raise DRFValidationError({'detail': 'No Office assigned to your profile.'})
        return diner.office_id

    return None


def filter_queryset_by_office(queryset, request, lookup='office_id'):
    office_id = resolve_scoped_office_id(request)
    return queryset if office_id is None else queryset.filter(**{lookup: office_id})


def assert_order_office_access(request, order):
    office_id = resolve_scoped_office_id(request)
    if office_id is not None and order.office_id != office_id:
        raise PermissionDenied('You can only access orders for your assigned Office.')


def filter_users_by_office(queryset, request):
    office_id = resolve_scoped_office_id(request)
    if office_id is None:
        return queryset
    return queryset.filter(Q(office_id=office_id) | Q(diner_profile__office_id=office_id)).distinct()


class PDFExportRenderer(BaseRenderer):
    media_type = 'application/pdf'
    format = 'pdf'

    def render(self, data, accepted_media_type=None, renderer_context=None):
        return data


from django.shortcuts import get_object_or_404
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView
from rest_framework_simplejwt.tokens import RefreshToken, TokenError
from .permissions import (
    IsAdmin, IsSuperAdmin, IsFinance, IsStaffOrAdmin, IsEmployee, IsGuest,
    IsStaffAdmin, IsStaffAdminOrAdmin, IsFinanceOrAdmin, IsStaffOrAdminOrFinance,
    IsStaffOrStaffAdmin, IsFinanceOrSuperAdmin, IsStaffOrStaffAdminOrFinance,
    IsAdminOrSuperAdmin, IsIntern, IsEmployeeOrIntern, IsEmployeeOrInternOrGuest
)
from .models import (
    Office, Entity,
    CustomUser, CafeteriaDiner, MenuItem, Order, OrderItem, TokenDistribution,
    PasswordResetRequest, CanteenSetting, FinancialTransaction, GroceryClaimRequest, SystemActivityLog,
    TokenAllocationPreset, MonthlyAllocationSchedule, DinerLeaveAdjustment, default_password_for,
    log_system_activity
)
from django.contrib.auth.tokens import default_token_generator
from django.utils.http import urlsafe_base64_encode, urlsafe_base64_decode
from django.utils.encoding import force_bytes, force_str
from .email_service import (
    send_password_reset_request_email,
    send_password_reset_approved_email,
    send_password_reset_rejected_email,
    send_password_reset_completed_email,
    send_password_reset_link_email,
)
from .serializers import (
    OfficeSerializer, EntitySerializer,
    CustomUserSerializer, CustomUserCreateSerializer, OperationsUserSerializer, CafeteriaDinerSerializer, LoginSerializer,
    MenuItemSerializer, OrderSerializer, TokenDistributionSerializer,
    PasswordResetRequestSerializer, CanteenSettingSerializer, FinancialTransactionSerializer,
    GroceryClaimRequestSerializer, SystemActivityLogSerializer,
    TokenAllocationPresetSerializer, MonthlyAllocationScheduleSerializer, CustomTokenObtainPairSerializer
)


@api_view(['GET'])
@permission_classes([IsStaffAdminOrAdmin])
def admin_filter_options_view(request):
    active_users = filter_users_by_office(
        CustomUser.objects.filter(is_active=True, is_deleted=False), request
    )
    active_roles = list(active_users.order_by('role').values_list('role', flat=True).distinct())
    active_shifts = filter_queryset_by_office(
        CafeteriaDiner.objects.filter(is_active=True, auth_user__is_active=True, auth_user__is_deleted=False),
        request,
    ).order_by('work_shift').values_list('work_shift', flat=True).distinct()
    role_labels = dict(CustomUser.ROLE_CHOICES)
    shift_labels = dict(CustomUser.WORK_SHIFT_CHOICES)
    role_options = [
        {'value': value, 'label': role_labels.get(value, value.replace('_', ' ').title())}
        for value in active_roles if value
    ]
    return Response({
        'offices': list(filter_queryset_by_office(
            Office.objects.filter(is_active=True), request
        ).values('id', 'name', 'code')),
        'entities': list(filter_queryset_by_office(
            Entity.objects.filter(is_active=True), request
        ).values('id', 'name', 'code', 'office_id')),
        'roles': role_options,
        'token_roles': [role for role in role_options if role['value'] in {'employee', 'intern', 'guest'}],
        'work_shifts': [
            {'value': value, 'label': shift_labels.get(value, value.replace('_', ' ').title())}
            for value in active_shifts if value
        ],
    })


class OfficeViewSet(viewsets.ModelViewSet):
    queryset = Office.objects.all()
    serializer_class = OfficeSerializer
    permission_classes = [IsStaffOrAdmin]

    def get_permissions(self):
        if self.action in ('create', 'update', 'partial_update', 'destroy'):
            return [IsAdminOrSuperAdmin()]
        return [IsFinanceOrAdmin()]

    def get_queryset(self):
        qs = Office.objects.all()
        active_only = self.request.query_params.get('active')
        if active_only is not None and str(active_only).lower() in ['true', '1']:
            qs = qs.filter(is_active=True)
        return qs

    def perform_destroy(self, instance):
        instance.is_active = False
        instance.save(update_fields=['is_active'])


class EntityViewSet(viewsets.ModelViewSet):
    queryset = Entity.objects.select_related('office').all()
    serializer_class = EntitySerializer
    permission_classes = [IsStaffOrAdmin]

    def get_permissions(self):
        if self.action in ('create', 'update', 'partial_update', 'destroy'):
            return [IsAdminOrSuperAdmin()]
        return [IsStaffOrAdmin()]

    def get_queryset(self):
        qs = Entity.objects.select_related('office').all()
        qs = filter_queryset_by_office(qs, self.request)
        office = self.request.query_params.get('office')
        active = self.request.query_params.get('active')
        search = self.request.query_params.get('search')
        if office and office != 'all':
            qs = qs.filter(office_id=office)
        if active is not None:
            qs = qs.filter(is_active=(str(active).lower() in ['true', '1']))
        if search:
            qs = qs.filter(Q(name__icontains=search) | Q(code__icontains=search))
        return qs

    def perform_destroy(self, instance):
        instance.is_active = False
        instance.save(update_fields=['is_active'])

class GroceryClaimRequestViewSet(viewsets.ModelViewSet):
    queryset = GroceryClaimRequest.objects.select_related('office', 'submitted_by', 'reviewed_by', 'paid_by').all()
    serializer_class = GroceryClaimRequestSerializer
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    permission_classes = [IsAuthenticated]

    def get_permissions(self):
        if self.action == 'create':
            return [IsStaffAdmin()]
        if self.action in ['review', 'mark_paid', 'disburse']:
            return [IsFinanceOrSuperAdmin()]
        return [IsAuthenticated()]

    def get_queryset(self):
        user = self.request.user
        qs = GroceryClaimRequest.objects.select_related('office', 'submitted_by', 'reviewed_by', 'paid_by').all()
        qs = filter_queryset_by_office(qs, self.request, 'office_id')
        if user.role == 'staff_admin' and not _is_super_admin(user):
            if user.office_id:
                qs = qs.filter(Q(submitted_by=user) | Q(office_id=user.office_id))
            else:
                qs = qs.none()
        return qs

    def perform_create(self, serializer):
        user = self.request.user
        if user.role == 'staff_admin':
            office = getattr(user, 'office', None)
            if not office or not office.is_active:
                raise PermissionDenied("Your account is not assigned to an Office.")
        elif user.role == 'super_admin':
            office_id = self.request.data.get('office_id')
            if office_id in (None, ''):
                raise DRFValidationError({'office_id': 'Select an active office.'})
            try:
                office = Office.objects.get(pk=office_id, is_active=True)
            except (Office.DoesNotExist, TypeError, ValueError):
                raise DRFValidationError({'office_id': 'Select an active office.'})
        else:
            raise PermissionDenied('Your role cannot submit claims.')
        total_amt = serializer.validated_data.get('total_amount_inr')
        instance = serializer.save(
            office=office,
            submitted_by=user,
            requested_amount_inr=total_amt,
            status='pending'
        )
        log_system_activity(
            user,
            'claim_submitted',
            f"Claim {instance.claim_number} submitted for {instance.title} (₹{instance.total_amount_inr}).",
            {
                'claim_id': instance.pk,
                'amount_inr': str(instance.total_amount_inr),
                'requested_amount_inr': str(instance.requested_amount_inr)
            }
        )
        transaction.on_commit(lambda: broadcast_claim_event('claim_submitted', instance))

    def create(self, request, *args, **kwargs):
        if request.user.role not in ['staff_admin', 'super_admin']:
            return Response({'detail': 'Your role cannot submit claims.'}, status=status.HTTP_403_FORBIDDEN)
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        return Response(
            GroceryClaimRequestSerializer(serializer.instance, context={'request': request}).data,
            status=status.HTTP_201_CREATED
        )

    @action(detail=True, methods=['post', 'patch'])
    def review(self, request, *args, **kwargs):
        if getattr(request.user, 'role', None) not in ['finance', 'super_admin']:
            return Response({'detail': 'Only Finance or Super Admin can approve or reject claims.'}, status=status.HTTP_403_FORBIDDEN)
        claim = self.get_object()
        action = str(request.data.get('action', '')).lower()
        if claim.status not in ['pending', 'pending_admin']:
            return Response({'detail': 'Only pending claims can be reviewed.'}, status=status.HTTP_400_BAD_REQUEST)
        if action not in ['approve', 'reject']:
            return Response({'detail': 'Action must be approve or reject.'}, status=status.HTTP_400_BAD_REQUEST)

        update_fields = ['status', 'reviewed_by', 'reviewed_at', 'admin_remarks', 'finance_remarks']
        remarks = request.data.get('finance_remarks') or request.data.get('admin_remarks') or request.data.get('remarks', '')
        reviewer_role = request.user.get_role_display()

        if action == 'approve':
            claim.status = 'approved'
            # Check for an editable approved amount.
            new_amount = request.data.get('approved_amount') or request.data.get('approved_amount_inr') or request.data.get('total_amount_inr')
            if new_amount is not None:
                try:
                    parsed_amount = Decimal(str(new_amount))
                    if parsed_amount <= Decimal('0.00'):
                        return Response({'detail': 'Approved claim amount must be greater than zero.'}, status=status.HTTP_400_BAD_REQUEST)
                    if parsed_amount != claim.total_amount_inr:
                        old_amount = claim.total_amount_inr
                        claim.total_amount_inr = parsed_amount
                        update_fields.append('total_amount_inr')
                        log_system_activity(
                            request.user,
                            'claim_amount_adjusted',
                            f"{reviewer_role} adjusted Claim {claim.claim_number} amount from ₹{old_amount} to ₹{parsed_amount}.",
                            {
                                'claim_id': claim.pk,
                                'old_amount_inr': str(old_amount),
                                'new_amount_inr': str(parsed_amount),
                                'requested_amount_inr': str(claim.requested_amount_inr)
                            }
                        )
                except (ArithmeticError, ValueError, TypeError):
                    return Response({'detail': 'Invalid approved amount specified.'}, status=status.HTTP_400_BAD_REQUEST)
        else:
            if not str(remarks).strip():
                return Response({'detail': 'Enter a reason for rejecting the claim.'}, status=status.HTTP_400_BAD_REQUEST)
            claim.status = 'rejected'

        claim.reviewed_by = request.user
        claim.reviewed_at = timezone.now()
        claim.admin_remarks = str(remarks).strip()
        claim.finance_remarks = str(remarks).strip()
        claim.save(update_fields=update_fields)
        outcome = 'approved' if action == 'approve' else 'rejected'
        log_system_activity(
            request.user,
            'claim_reviewed',
            f"Claim {claim.claim_number} was {outcome} by {reviewer_role}.",
            {
                'claim_id': claim.pk,
                'action': action,
                'total_amount_inr': str(claim.total_amount_inr),
                'remarks': claim.finance_remarks
            }
        )
        transaction.on_commit(lambda: broadcast_claim_event(f"claim_{outcome}", claim, {'status': claim.status}))
        return Response(GroceryClaimRequestSerializer(claim, context={'request': request}).data)

    @action(detail=True, methods=['post', 'patch'], url_path='mark-paid')
    def mark_paid(self, request, *args, **kwargs):
        if getattr(request.user, 'role', None) not in ['finance', 'super_admin']:
            return Response({'detail': 'Only Finance or Super Admin can mark claims as paid.'}, status=status.HTTP_403_FORBIDDEN)
        claim = self.get_object()
        if claim.status != 'approved':
            return Response({'detail': 'Only approved claims can be marked as paid.'}, status=status.HTTP_400_BAD_REQUEST)
        payment_reference = str(request.data.get('payment_reference') or request.data.get('utr') or '').strip()
        payment_mode = str(request.data.get('payment_mode') or 'bank_transfer').strip()
        if not payment_reference:
            return Response({'detail': 'Payment reference / UTR is required.'}, status=status.HTTP_400_BAD_REQUEST)

        # Check for an editable payout amount.
        new_amount = request.data.get('disbursed_amount_inr') or request.data.get('approved_amount') or request.data.get('total_amount_inr')
        amount_adjusted = False
        old_amount = claim.total_amount_inr
        if new_amount is not None:
            try:
                parsed_amount = Decimal(str(new_amount))
                if parsed_amount <= Decimal('0.00'):
                    return Response({'detail': 'Disbursed amount must be greater than zero.'}, status=status.HTTP_400_BAD_REQUEST)
                if parsed_amount != claim.total_amount_inr:
                    claim.total_amount_inr = parsed_amount
                    amount_adjusted = True
            except (ArithmeticError, ValueError, TypeError):
                return Response({'detail': 'Invalid disbursed amount specified.'}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            claim.status = 'paid'
            claim.reviewed_by = request.user
            claim.reviewed_at = timezone.now()
            claim.paid_by = request.user
            claim.paid_at = timezone.now()
            claim.payment_mode = payment_mode
            claim.payment_reference = payment_reference
            claim.finance_remarks = request.data.get('finance_remarks') or request.data.get('remarks', '')
            update_fields = [
                'status', 'reviewed_by', 'reviewed_at', 'paid_by', 'paid_at',
                'payment_mode', 'payment_reference', 'finance_remarks'
            ]
            if amount_adjusted:
                update_fields.append('total_amount_inr')
            claim.save(update_fields=update_fields)

            FinancialTransaction.objects.create(
                user=claim.submitted_by,
                transaction_type='expense_claim',
                amount_inr=Decimal(str(claim.total_amount_inr)),
                payment_method=payment_mode,
                payment_reference=payment_reference,
                notes=f"Grocery Claim {claim.claim_number}: {claim.title}",
                created_by=request.user,
            )

        if amount_adjusted:
            log_system_activity(
                request.user,
                'claim_amount_adjusted',
                f"{request.user.get_role_display()} adjusted Claim {claim.claim_number} payout from ₹{old_amount} to ₹{claim.total_amount_inr}.",
                {
                    'claim_id': claim.pk,
                    'old_amount_inr': str(old_amount),
                    'new_amount_inr': str(claim.total_amount_inr),
                    'requested_amount_inr': str(claim.requested_amount_inr)
                }
            )

        log_system_activity(
            request.user,
            'claim_paid',
            f"Claim {claim.claim_number} was disbursed for ₹{claim.total_amount_inr}.",
            {
                'claim_id': claim.pk,
                'payment_reference': payment_reference,
                'payment_mode': payment_mode,
                'amount_inr': str(claim.total_amount_inr)
            }
        )
        transaction.on_commit(lambda: broadcast_claim_event('claim_paid', claim, {
            'status': claim.status,
            'payment_reference': payment_reference,
        }))
        return Response(GroceryClaimRequestSerializer(claim, context={'request': request}).data)

    @action(detail=True, methods=['post', 'patch'], url_path='disburse')
    def disburse(self, request, *args, **kwargs):
        return self.mark_paid(request, *args, **kwargs)


from .token_service import (
    ensure_user_monthly_tokens,
    get_user_token_metrics,
    get_current_cycle_start,
    get_shift_monthly_quota,
    get_billing_cycle_dates,
    get_past_cycle_token_metrics,
    get_token_reset_status_and_reminder,
    distribute_approved_monthly_tokens,
    reject_token_reset,
    get_monthly_allocation_history,
    get_allocation_proposal,
    schedule_next_cycle_allocation,
    normalize_shift,
    normalize_role,
    resolve_preset_for_diner,
    resolve_tokens_for_diner,
    _parse_time,
    get_matched_diners_for_rule,
    get_direct_preview,
    allocate_direct_tokens,
    execute_direct_allocation_batch,
    cancel_direct_allocation_batch,
    broadcast_diner_wallet_update,
    compute_grouped_plan,
    create_grouped_batch,
    update_grouped_batch,
    cancel_grouped_batch,
    serialize_grouped_batch,
    normalize_grouped_rule,
)


# ---------------------------------------------------------------------------
# Bulk import helpers — accept CSV, JSON or Excel (.xlsx) file uploads,
# pasted text, or a plain JSON array so admins can load data in any format.
# ---------------------------------------------------------------------------
def _normalize_key(value):
    return str(value or '').strip().lstrip('\ufeff').lower().replace('-', '_').replace(' ', '_')


def _default_password_label(user):
    """Human-readable name of the credential used as a user's default password."""
    return 'Employee ID' if (user.user_id or '').strip() else 'username'


def _row_lookup(row, *aliases):
    for alias in aliases:
        value = row.get(alias)
        if value is not None and str(value).strip() != '':
            return value
    return None


def _rows_from_json_text(text):
    data = json.loads(text)
    if isinstance(data, dict):
        data = data.get('users') or data.get('items') or data.get('data') or []
    if not isinstance(data, list):
        raise ValueError('JSON payload must be a list of objects.')
    return [
        {_normalize_key(k): v for k, v in row.items()}
        for row in data if isinstance(row, dict)
    ]


def _sniff_delimiter(text):
    sample = '\n'.join(line for line in text.splitlines() if line.strip())[:2048]
    if not sample:
        return ','
    try:
        return csv.Sniffer().sniff(sample, delimiters=',;\t|').delimiter
    except csv.Error:
        return ','


def _looks_like_console_dump(text):
    return 'disabled:' in text and ('name:' in text or 'price:' in text)


def _rows_from_console_dump(text):
    """Parse a JS-style console menu dump into import rows.

    Mirrors the token convention used by the TXT confirm-import view: use the
    parsed token value when present, otherwise default new items to 10 tokens.
    """
    rows = []
    for item in _parse_foodmenu_txt(text):
        name = str(item.get('name') or '').strip()
        if not name:
            continue
        price = item.get('tokens') or item.get('price')
        if not price:
            price = 10
        rows.append({
            'name': name,
            'price': price,
            'description': item.get('description', ''),
            'category': item.get('category', 'meal'),
            'is_available': item.get('is_available', True),
        })
    return rows


def _rows_from_csv_text(text):
    delimiter = _sniff_delimiter(text)
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    return [
        {_normalize_key(k): v for k, v in row.items() if k is not None}
        for row in reader
        if any(v is not None and str(v).strip() != '' for v in row.values())
    ]


def _is_header_row(row):
    """A header row carries a recognizable menu or user column set."""
    keys = {_normalize_key(c) for c in row if c is not None and str(c).strip() != ''}

    # Menu headers: a name-ish column plus a price-ish column.
    menu_name = {'name', 'item', 'item_name', 'dish'}
    menu_price = {'price', 'tokens', 'cost', 'price_tokens', 'price_inr'}
    if keys & menu_name and keys & menu_price:
        return True

    # User headers: a username-ish column, optionally with role/email/shift.
    user_name = {'username', 'user_name', 'user', 'login', 'employee_id', 'emp_id'}
    user_extra = {'role', 'user_role', 'email', 'work_shift', 'shift'}
    return bool(keys & user_name) and bool(keys & (menu_price | user_extra))


def _rows_from_matrix(matrix):
    """Turn a list of rows (lists/tuples) into dict rows, auto-detecting the header."""
    cleaned = [
        row for row in matrix
        if any(cell is not None and str(cell).strip() != '' for cell in row)
    ]
    if not cleaned:
        return []

    header_index = None
    for index, row in enumerate(cleaned[:15]):
        if _is_header_row(row):
            header_index = index
            break

    if header_index is None:
        # No recognizable header; assume the first row is the header.
        header_index = 0

    headers = [
        _normalize_key(cell) if cell is not None and str(cell).strip() != '' else f'column_{i}'
        for i, cell in enumerate(cleaned[header_index])
    ]
    return [
        dict(zip(headers, row))
        for row in cleaned[header_index + 1:]
    ]


def _xlsx_rows(raw):
    try:
        from openpyxl import load_workbook
    except ImportError:
        raise ValueError('Excel support is not available on the server. Upload CSV or JSON instead.')

    workbook = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    best = []
    # Prefer the first sheet that produces usable rows (data may not be on the active tab).
    for sheet in workbook.worksheets:
        rows = _rows_from_matrix([list(r) for r in sheet.iter_rows(values_only=True)])
        if rows:
            return rows
        if not best:
            best = rows
    return best


def _rows_from_uploaded_file(uploaded):
    name = str(uploaded.name or '').lower()
    raw = uploaded.read()

    if name.endswith('.xlsx'):
        return _xlsx_rows(raw)

    if name.endswith('.xls'):
        raise ValueError('Legacy .xls files are not supported. Save the sheet as .xlsx or CSV and try again.')

    text = raw.decode('utf-8-sig', errors='replace')
    if name.endswith('.json'):
        return _rows_from_json_text(text)
    return _rows_from_csv_text(text)


def _extract_bulk_rows(request, list_keys):
    """Extract tabular rows from a multipart file, pasted text, or JSON body."""
    upload = request.FILES.get('file')
    if upload:
        return _rows_from_uploaded_file(upload)

    payload = request.data

    if isinstance(payload, list):
        return [
            {_normalize_key(k): v for k, v in row.items()}
            for row in payload if isinstance(row, dict)
        ]

    if isinstance(payload, dict):
        text = payload.get('text')
        if text and str(text).strip():
            text_str = str(text).strip()
            fmt = str(payload.get('format') or '').strip().lower()
            if fmt == 'json':
                return _rows_from_json_text(text_str)
            if text_str[:1] in ('[', '{'):
                # Looks like JSON — try it, but fall back to the console-dump
                # parser and then CSV so JS-style dumps don't hard-fail.
                try:
                    return _rows_from_json_text(text_str)
                except (ValueError, json.JSONDecodeError):
                    pass
                if _looks_like_console_dump(text_str):
                    return _rows_from_console_dump(text_str)
            return _rows_from_csv_text(text_str)

        for key in list_keys:
            data = payload.get(key)
            if isinstance(data, list):
                return [
                    {_normalize_key(k): v for k, v in row.items()}
                    for row in data if isinstance(row, dict)
                ]
    return []


def _parse_boolish(value, default=True):
    if value is None or str(value).strip() == '':
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ['true', '1', 'yes', 'y', 'available', 'active']


class CustomTokenObtainPairView(TokenObtainPairView):
    serializer_class = CustomTokenObtainPairSerializer

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        if response.status_code == 200:
            remember_me = request.data.get('remember_me', False)
            username = request.data.get('username')
            if username and hasattr(request, 'session'):
                user = CustomUser.objects.filter(username=username).first()
                if not user:
                    user = CustomUser.objects.filter(user_id=username).first()
                if user:
                    from django.contrib.auth import login as django_login
                    from django.conf import settings
                    django_login(request, user)
                    if remember_me:
                        request.session.set_expiry(1209600)
                    else:
                        request.session.set_expiry(0)
                    response.set_cookie(
                        settings.SESSION_COOKIE_NAME,
                        request.session.session_key,
                        max_age=1209600 if remember_me else None,
                        path='/',
                        domain=settings.SESSION_COOKIE_DOMAIN or None,
                        secure=settings.SESSION_COOKIE_SECURE,
                        httponly=settings.SESSION_COOKIE_HTTPONLY,
                        samesite=settings.SESSION_COOKIE_SAMESITE,
                    )
        return response


@api_view(['POST'])
@permission_classes([AllowAny])
def jwt_logout_view(request):
    """Blacklist refresh token upon logout"""
    refresh_token = request.data.get('refresh') or request.data.get('refresh_token')
    if refresh_token:
        try:
            token = RefreshToken(refresh_token)
            token.blacklist()
        except (TokenError, Exception):
            pass
    response = Response({'message': 'Logged out successfully'}, status=status.HTTP_200_OK)
    return response


# CSRF token view (stateless JWT compatibility stub)
@api_view(['GET'])
@permission_classes([AllowAny])
def csrf_token_view(request):
    return Response({'message': 'CSRF is deprecated in stateless JWT mode', 'csrftoken': ''})


# Login view (supports JWT response and backwards-compatibility)
@api_view(['POST', 'OPTIONS'])
@permission_classes([AllowAny])
@throttle_classes([AuthAttemptThrottle])
def login_view(request):
    if request.method == 'OPTIONS':
        return Response(status=status.HTTP_200_OK)
        
    serializer = LoginSerializer(data=request.data, context={'request': request})
    if not serializer.is_valid():
        errors = serializer.errors
        error_msg = 'Invalid credentials'
        if 'non_field_errors' in errors and errors['non_field_errors']:
            error_msg = str(errors['non_field_errors'][0])
        elif 'detail' in errors:
            error_msg = str(errors['detail'])
        elif 'username' in errors and errors['username']:
            error_msg = f"Username: {errors['username'][0]}"
        elif 'password' in errors and errors['password']:
            error_msg = f"Password: {errors['password'][0]}"
        elif isinstance(errors, dict) and errors:
            first_val = next(iter(errors.values()))
            error_msg = str(first_val[0]) if isinstance(first_val, list) and first_val else str(first_val)
        return Response({
            'detail': error_msg,
            'error': error_msg,
            'message': error_msg,
            'non_field_errors': [error_msg]
        }, status=status.HTTP_400_BAD_REQUEST)

    user = serializer.validated_data['user']
    
    # Generate JWT tokens
    refresh = RefreshToken.for_user(user)
    access_token = str(refresh.access_token)
    refresh_token = str(refresh)

    user_payload = dict(CustomUserSerializer(user).data)
    user_payload.update({
        'is_staff': user.is_staff,
        'is_superuser': user.is_superuser,
        'must_change_password': user.must_change_password,
        'is_password_changed': user.is_password_changed,
        'use_default_password': user.use_default_password,
    })
    if user.role in CustomUser.DINER_ROLES:
        diner = user.diner_profile
        user_payload.update({
            'tokens': diner.monthly_tokens,
            'monthly_tokens': diner.monthly_tokens,
            'tokens_remaining': diner.monthly_tokens,
        })

    response_data = {
        'access': access_token,
        'refresh': refresh_token,
        'user': user_payload,
        **user_payload
    }

    return Response(response_data, status=status.HTTP_200_OK)


# Logout view
@api_view(['POST', 'OPTIONS'])
@permission_classes([IsAuthenticated])
@ensure_csrf_cookie
def logout_view(request):
    # Handle OPTIONS preflight request
    if request.method == 'OPTIONS':
        return Response(status=status.HTTP_200_OK)
    
    # Get session key before logging out
    session_key = request.session.session_key
    
    # Logout the user
    logout(request)
    
    # Delete the session from the database
    if session_key:
        from django.contrib.sessions.models import Session
        try:
            Session.objects.get(session_key=session_key).delete()
        except (Session.DoesNotExist, AttributeError):
            pass
    
    # Create response (corsheaders middleware manages Access-Control headers)
    response = Response({'message': 'Logout successful'}, status=200)
    response['Vary'] = 'Origin, Cookie'
    response['Content-Type'] = 'application/json'
    
    # Delete the session cookie
    response.delete_cookie(
        settings.SESSION_COOKIE_NAME,
        path='/',
        domain=settings.SESSION_COOKIE_DOMAIN or None,
        samesite=settings.SESSION_COOKIE_SAMESITE,
    )
    
    # Set an expired CSRF cookie to clear it
    response.set_cookie(
        settings.CSRF_COOKIE_NAME,
        '',
        max_age=0,
        path='/',
        domain=settings.CSRF_COOKIE_DOMAIN or None,
        secure=settings.CSRF_COOKIE_SECURE,
        httponly=False,
        samesite=settings.CSRF_COOKIE_SAMESITE
    )
    
    # Also clear any other auth-related cookies
    response.delete_cookie(
        'auth_token',
        path='/',
        domain=settings.SESSION_COOKIE_DOMAIN or None,
        samesite=settings.SESSION_COOKIE_SAMESITE,
    )
    
    return response


# Profile view
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def profile_view(request):
    if ensure_user_monthly_tokens(request.user):
        request.user.refresh_from_db()
    serializer = CustomUserSerializer(request.user)
    return Response(serializer.data)


PRIVILEGED_ROLES = {'super_admin', 'admin', 'finance'}
SUPER_ADMIN_ONLY_ROLES = {'super_admin', 'admin'}
MANAGEABLE_ROLES = {'employee', 'intern', 'guest', 'staff', 'staff_admin', 'finance', 'admin', 'super_admin'}


def _is_super_admin(user):
    return bool(user and (user.role == 'super_admin' or user.is_superuser))


def _is_admin(user):
    return bool(user and (user.role in ['admin', 'super_admin'] or user.is_superuser))


def _privileged_change_denied(actor, target_role=None, new_role=None):
    """Admin and Super Admin accounts may only be granted or modified by a Super Admin."""
    if _is_super_admin(actor):
        return False
    return bool(
        (target_role and target_role in SUPER_ADMIN_ONLY_ROLES)
        or (new_role and new_role in SUPER_ADMIN_ONLY_ROLES)
    )


# Admin user management
class AdminUserViewSet(viewsets.ModelViewSet):
    queryset = CustomUser.objects.filter(is_deleted=False)
    permission_classes = [IsStaffAdminOrAdmin]

    def get_permissions(self):
        # Bootstrap Super Admin Guard:
        # If no active users exist, permit creation of the first account ONLY if role == 'super_admin'
        if self.action == 'create' and CustomUser.objects.filter(is_deleted=False).count() == 0:
            return [AllowAny()]
        return [permission() for permission in self.permission_classes]

    def get_queryset(self):
        user = self.request.user
        include_deleted = self.request.query_params.get('status') == 'deleted'
        qs = CustomUser.objects.filter(is_deleted=include_deleted).select_related(
            'office', 'diner_profile__office', 'diner_profile__entity'
        )

        if user.role == 'staff_admin' and not _is_super_admin(user):
            # Staff Admins can ONLY see staff crew assigned to their office
            # They CANNOT view other staff admins, staff of other offices, or general users
            qs = qs.filter(role='staff')
            if user.office_id:
                qs = qs.filter(office_id=user.office_id)
            else:
                qs = qs.none()
            return qs

        # Regular Admins cannot see or manage privileged accounts.
        if not _is_super_admin(user):
            qs = qs.exclude(role__in=SUPER_ADMIN_ONLY_ROLES).exclude(is_superuser=True)

        # Filter by category if supplied (staff_admin | staff_crew | users)
        category = self.request.query_params.get('category')
        if category == 'staff_admin':
            qs = qs.filter(role='staff_admin')
        elif category in ['staff_crew', 'staff']:
            qs = qs.filter(role='staff')
        elif category == 'users':
            qs = qs.filter(role__in=['employee', 'intern', 'guest'])
        elif category and category != 'all':
            qs = qs.filter(role=category)

        # Filter by specific role if provided
        role_param = self.request.query_params.get('role')
        if role_param and role_param != 'all':
            qs = qs.filter(role=role_param)

        # Filter by office
        scoped_office_id = resolve_scoped_office_id(self.request)
        if scoped_office_id is not None:
            qs = filter_users_by_office(qs, self.request)
        else:
            office_id = self.request.query_params.get('office') or self.request.query_params.get('office_id')
            if office_id and office_id != 'all':
                qs = qs.filter(office_id=office_id)

        # Filter by entity
        entity_filter = self.request.query_params.get('entity') or self.request.query_params.get('entity_id')
        if entity_filter == 'unassigned':
            qs = qs.filter(
                role__in=CustomUser.DINER_ROLES,
                diner_profile__entity__isnull=True,
            )
        elif entity_filter and entity_filter != 'all':
            try:
                qs = qs.filter(
                    role__in=CustomUser.DINER_ROLES,
                    diner_profile__entity_id=int(entity_filter),
                )
            except (ValueError, TypeError):
                pass

        return qs

    def get_serializer_class(self):
        if self.action == 'create':
            return CustomUserCreateSerializer
        return CustomUserSerializer

    def create(self, request, *args, **kwargs):
        data = request.data.copy()
        requested_role = str(data.get('role') or 'employee').strip().lower()

        # Bootstrap Super Admin Guard: system only permits creation of SUPER_ADMIN when no accounts exist
        if CustomUser.objects.filter(is_deleted=False).count() == 0:
            if requested_role != 'super_admin':
                return Response(
                    {'error': 'First user in the system must be a Super Admin.'},
                    status=status.HTTP_403_FORBIDDEN
                )
            serializer = self.get_serializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            user = serializer.save()
            return Response(CustomUserSerializer(user).data, status=status.HTTP_201_CREATED)

        if not _is_super_admin(request.user):
            if not request.user.office_id:
                return Response({'error': 'Your account is not assigned to an Office.'}, status=status.HTTP_403_FORBIDDEN)
            data['office'] = request.user.office_id
        else:
            scoped_office_id = resolve_scoped_office_id(request)
            if scoped_office_id is not None:
                submitted_office_id = data.get('office') or data.get('office_id')
                if submitted_office_id and str(submitted_office_id) != str(scoped_office_id):
                    return Response(
                        {'office': 'The new user must belong to the selected office.'},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                data['office'] = scoped_office_id

        # Staff admin can only create staff users and they are pinned to their own office
        user_role = getattr(request.user, 'role', None)
        if user_role == 'staff_admin' and not _is_super_admin(request.user):
            if requested_role != 'staff':
                return Response(
                    {'error': 'Staff Admins are only permitted to manage staff accounts.'},
                    status=status.HTTP_403_FORBIDDEN
                )
            staff_office = getattr(request.user, 'office', None)
            data = request.data.copy()
            data['role'] = 'staff'
            if staff_office:
                data['office'] = staff_office.id
            serializer = self.get_serializer(data=data)
            serializer.is_valid(raise_exception=True)
            user = serializer.save()
            return Response(CustomUserSerializer(user).data, status=status.HTTP_201_CREATED)

        if _privileged_change_denied(request.user, new_role=requested_role):
            return Response(
                {'error': 'Only a Super Admin can create Admin or Super Admin accounts.'},
                status=status.HTTP_403_FORBIDDEN
            )

        serializer = self.get_serializer(data=data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()

        # Tokens are managed through the monthly_tokens field in CustomUser model
        output_serializer = CustomUserSerializer(user)
        return Response(output_serializer.data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        instance = self.get_object()
        requested_role = request.data.get('role')
        new_role = str(requested_role).strip().lower() if requested_role is not None else instance.role

        if _privileged_change_denied(request.user, target_role=instance.role, new_role=new_role):
            return Response(
                {'error': 'Only a Super Admin can modify Admin or Super Admin accounts.'},
                status=status.HTTP_403_FORBIDDEN
            )

        if _is_super_admin(request.user) and (instance.role == 'super_admin' or instance.is_superuser) and new_role != 'super_admin':
            remaining_super_admins = CustomUser.objects.filter(
                Q(role='super_admin') | Q(is_superuser=True), is_deleted=False
            ).exclude(pk=instance.pk).count()
            if remaining_super_admins == 0:
                return Response(
                    {'error': 'At least one Super Admin account must remain.'},
                    status=status.HTTP_400_BAD_REQUEST
                )

        if request.user.role == 'staff_admin' and not _is_super_admin(request.user):
            if instance.role != 'staff' or new_role != 'staff':
                return Response(
                    {'error': 'Staff Admins can only update staff accounts.'},
                    status=status.HTTP_403_FORBIDDEN
                )
            staff_office = getattr(request.user, 'office', None)
            if staff_office and instance.office != staff_office:
                return Response(
                    {'error': 'Staff Admins cannot manage staff of another office.'},
                    status=status.HTTP_403_FORBIDDEN
                )
            data = request.data.copy()
            data['role'] = 'staff'
            if staff_office:
                data['office'] = staff_office.id
            serializer = self.get_serializer(instance, data=data, partial=kwargs.get('partial', False))
            serializer.is_valid(raise_exception=True)
            user = serializer.save()
            return Response(CustomUserSerializer(user).data)
        return super().update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        user = self.get_object()
        if user.id == request.user.id:
            return Response({"detail": "You cannot delete your own active account."}, status=status.HTTP_400_BAD_REQUEST)
        if (user.role == "super_admin" or user.is_superuser) and not _is_super_admin(request.user):
            return Response({"detail": "Only Super Admin can delete a Super Admin account."}, status=status.HTTP_403_FORBIDDEN)
        if not _is_super_admin(request.user) and user.office_id != request.user.office_id:
            return Response({"detail": "Cross-office deletion is forbidden."}, status=status.HTTP_403_FORBIDDEN)
        if _is_super_admin(request.user) and (user.role == 'super_admin' or user.is_superuser):
            remaining_super_admins = CustomUser.objects.filter(
                Q(role='super_admin') | Q(is_superuser=True), is_deleted=False
            ).exclude(pk=user.pk).count()
            if remaining_super_admins == 0:
                return Response({"detail": "At least one Super Admin account must remain."}, status=status.HTTP_400_BAD_REQUEST)

        username = user.username
        role = user.role
        user_id = user.id
        with transaction.atomic():
            user.delete(hard=False)
            log_system_activity(
                request.user,
                'user_deleted',
                f"Soft-deleted user '{username}'",
                {'user_id': user_id, 'username': username, 'role': role}
            )
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=['post'], url_path='restore')
    def restore(self, request, pk=None):
        try:
            target_user = CustomUser.objects.get(pk=pk, is_deleted=True)
        except CustomUser.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)

        if _privileged_change_denied(request.user, target_role=target_user.role):
            return Response(
                {'error': 'Only a Super Admin can restore Admin or Super Admin accounts.'},
                status=status.HTTP_403_FORBIDDEN
            )

        if request.user.role == 'staff_admin' and not _is_super_admin(request.user):
            if target_user.role != 'staff':
                return Response(
                    {'error': 'Staff Admins are only permitted to restore staff accounts.'},
                    status=status.HTTP_403_FORBIDDEN
                )
            staff_office = getattr(request.user, 'office', None)
            if staff_office and target_user.office != staff_office:
                return Response(
                    {'error': 'Staff Admins cannot restore staff of another office.'},
                    status=status.HTTP_403_FORBIDDEN
                )

        target_user.is_deleted = False
        target_user.deleted_at = None
        target_user.is_active = True
        target_user.save(update_fields=['is_deleted', 'deleted_at', 'is_active'])

        return Response(CustomUserSerializer(target_user).data)

    @action(detail=True, methods=['post'], url_path='reset-password')
    def reset_password(self, request, pk=None):
        """
        Authorise the target user to set their own password.

        The admin never sets, generates or sees a password: the target receives
        a single-use permission and chooses the password themselves from the
        public reset page.
        """
        try:
            target_user = CustomUser.objects.get(pk=pk, is_deleted=False)
        except CustomUser.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)

        if _privileged_change_denied(request.user, target_role=target_user.role):
            return Response(
                {'error': 'Only a Super Admin can reset passwords for Admin or Super Admin accounts.'},
                status=status.HTTP_403_FORBIDDEN
            )

        if request.user.role == 'staff_admin' and not _is_super_admin(request.user):
            if target_user.role != 'staff':
                return Response(
                    {'error': 'Staff Admins are only permitted to reset passwords for staff accounts.'},
                    status=status.HTTP_403_FORBIDDEN
                )
            staff_office = getattr(request.user, 'office', None)
            if staff_office and target_user.office != staff_office:
                return Response(
                    {'error': 'Staff Admins cannot reset passwords for staff of another office.'},
                    status=status.HTTP_403_FORBIDDEN
                )

        if target_user.is_superuser and not request.user.is_superuser:
            return Response({'error': "Only superusers can reset another superuser's password."}, status=status.HTTP_403_FORBIDDEN)

        target_user.grant_password_reset_permission()
        default_pwd = default_password_for(target_user)
        target_user.set_password(default_pwd)
        target_user.is_password_changed = False
        target_user.use_default_password = True
        target_user.save(update_fields=['password', 'is_password_changed', 'password_reset_allowed', 'use_default_password'])
        return Response({
            'status': 'success',
            'message': f"Password for {target_user.username} has been reset to default Employee ID ({default_pwd}). The user can log in with their Employee ID.",
            'default_password': default_pwd,
            'use_default_password': True,
            'user': CustomUserSerializer(target_user).data,
        })

    @action(detail=True, methods=['post'], url_path='toggle-default-password')
    def toggle_default_password(self, request, pk=None):
        try:
            target_user = CustomUser.objects.get(pk=pk, is_deleted=False)
        except CustomUser.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)

        if _privileged_change_denied(request.user, target_role=target_user.role):
            return Response(
                {'error': 'Only a Super Admin can manage passwords for Admin or Super Admin accounts.'},
                status=status.HTTP_403_FORBIDDEN
            )

        if request.user.role == 'staff_admin' and not _is_super_admin(request.user):
            if target_user.role != 'staff':
                return Response(
                    {'error': 'Staff Admins are only permitted to manage staff accounts.'},
                    status=status.HTTP_403_FORBIDDEN
                )
            staff_office = getattr(request.user, 'office', None)
            if staff_office and target_user.office != staff_office:
                return Response(
                    {'error': 'Staff Admins cannot manage staff of another office.'},
                    status=status.HTTP_403_FORBIDDEN
                )

        if target_user.is_superuser and not request.user.is_superuser:
            return Response({'error': "Only superusers can modify another superuser's password state."}, status=status.HTTP_403_FORBIDDEN)

        requested_state = request.data.get('use_default_password')
        if requested_state is not None:
            if isinstance(requested_state, str):
                new_state = requested_state.strip().lower() not in ('false', '0', 'off', 'no', '')
            else:
                new_state = bool(requested_state)
        else:
            new_state = not target_user.use_default_password

        default_pwd = default_password_for(target_user)
        if new_state:
            target_user.set_password(default_pwd)
            target_user.is_password_changed = False
            target_user.use_default_password = True
            target_user.grant_password_reset_permission()
            target_user.save(update_fields=['password', 'is_password_changed', 'use_default_password', 'password_reset_allowed'])
            msg = f"Default password enabled for {target_user.username} ({default_pwd})."
        else:
            target_user.use_default_password = False
            target_user.is_password_changed = True
            target_user.save(update_fields=['use_default_password', 'is_password_changed'])
            msg = f"Default password disabled for {target_user.username}."

        return Response({
            'status': 'success',
            'message': msg,
            'use_default_password': target_user.use_default_password,
            'default_password': default_pwd if new_state else None,
            'user': CustomUserSerializer(target_user).data,
        })

    @action(detail=False, methods=['post'], url_path='bulk-update')
    def bulk_update(self, request):
        raw_ids = request.data.get('user_ids') or []
        changes = request.data.get('changes') or {}
        if not isinstance(raw_ids, list) or not raw_ids:
            return Response({'error': 'Select at least one user.'}, status=status.HTTP_400_BAD_REQUEST)
        if not isinstance(changes, dict) or not changes:
            return Response({'error': 'Provide at least one field to update.'}, status=status.HTTP_400_BAD_REQUEST)
        if len(raw_ids) > 500:
            return Response({'error': 'A maximum of 500 users can be updated at once.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            user_ids = sorted({int(value) for value in raw_ids})
        except (TypeError, ValueError):
            return Response({'error': 'user_ids must contain numeric user IDs.'}, status=status.HTTP_400_BAD_REQUEST)

        allowed_fields = {'role', 'work_shift', 'office', 'entity', 'is_active'}
        unknown_fields = set(changes) - allowed_fields
        if unknown_fields:
            return Response(
                {'error': f"Unsupported fields: {', '.join(sorted(unknown_fields))}."},
                status=status.HTTP_400_BAD_REQUEST
            )

        clean_changes = {}
        if 'role' in changes:
            role = str(changes.get('role') or '').strip().lower()
            if role not in MANAGEABLE_ROLES:
                return Response({'error': 'Invalid role.'}, status=status.HTTP_400_BAD_REQUEST)
            clean_changes['role'] = role
        if 'work_shift' in changes:
            work_shift = str(changes.get('work_shift') or '').strip().lower()
            if work_shift not in ['day', 'mid', 'night']:
                return Response({'error': 'work_shift must be day, mid or night.'}, status=status.HTTP_400_BAD_REQUEST)
            clean_changes['work_shift'] = work_shift
        if 'office' in changes:
            office_value = changes.get('office')
            if office_value in [None, '', 'unassigned', 'null']:
                clean_changes['office'] = None
            else:
                try:
                    clean_changes['office'] = Office.objects.get(pk=int(office_value), is_active=True)
                except (Office.DoesNotExist, TypeError, ValueError):
                    return Response({'error': 'Select an active office.'}, status=status.HTTP_400_BAD_REQUEST)
        if 'entity' in changes:
            ent_val = changes.get('entity')
            if ent_val in [None, '', 'unassigned', 'null']:
                clean_changes['entity'] = None
            else:
                try:
                    clean_changes['entity'] = Entity.objects.get(pk=int(ent_val))
                except (ValueError, TypeError):
                    return Response({'error': 'Select a valid entity.'}, status=status.HTTP_400_BAD_REQUEST)
                except Entity.DoesNotExist:
                    return Response({'error': 'Select a valid entity.'}, status=status.HTTP_400_BAD_REQUEST)

        if 'is_active' in changes:
            is_active = changes.get('is_active')
            if isinstance(is_active, str):
                is_active = is_active.strip().lower() not in ('false', '0', 'off', 'no', '')
            clean_changes['is_active'] = bool(is_active)

        targets = list(CustomUser.objects.filter(pk__in=user_ids, is_deleted=False).select_related(
            'office', 'diner_profile__office', 'diner_profile__entity'
        ))
        if len(targets) != len(user_ids):
            return Response({'error': 'One or more selected users no longer exist.'}, status=status.HTTP_404_NOT_FOUND)

        new_role = clean_changes.get('role')
        if request.user.role != 'staff_admin' and not _is_super_admin(request.user):
            if any(target.role in SUPER_ADMIN_ONLY_ROLES for target in targets):
                return Response(
                    {'error': 'Only a Super Admin can update Admin or Super Admin accounts.'},
                    status=status.HTTP_403_FORBIDDEN
                )
            if new_role in SUPER_ADMIN_ONLY_ROLES:
                return Response(
                    {'error': 'Only a Super Admin can grant Admin or Super Admin roles.'},
                    status=status.HTTP_403_FORBIDDEN
                )

        diner_targets = []
        for target in targets:
            if target.role in CustomUser.DINER_ROLES:
                try:
                    target.diner_profile
                    diner_targets.append(target)
                except CafeteriaDiner.DoesNotExist:
                    return Response(
                        {'error': f'Diner profile for {target.username} is missing; repair the profile before updating it.'},
                        status=status.HTTP_409_CONFLICT,
                    )

        if request.user.role == 'staff_admin' and not _is_super_admin(request.user):
            if new_role and new_role != 'staff':
                return Response(
                    {'error': 'Staff Admins can only update staff accounts.'},
                    status=status.HTTP_403_FORBIDDEN
                )
            staff_office = getattr(request.user, 'office', None)
            for target in targets:
                if target.role != 'staff':
                    return Response(
                        {'error': 'Staff Admins can only update staff accounts.'},
                        status=status.HTTP_403_FORBIDDEN
                    )
                if staff_office and target.office != staff_office:
                    return Response(
                        {'error': 'Staff Admins cannot update staff of another office.'},
                        status=status.HTTP_403_FORBIDDEN
                    )
            clean_changes.pop('office', None)
            if staff_office:
                clean_changes['office'] = staff_office
        else:
            if not _is_super_admin(request.user):
                if any(target.role in SUPER_ADMIN_ONLY_ROLES for target in targets):
                    return Response(
                        {'error': 'Only a Super Admin can update Admin or Super Admin accounts.'},
                        status=status.HTTP_403_FORBIDDEN
                    )
                if new_role in SUPER_ADMIN_ONLY_ROLES:
                    return Response(
                        {'error': 'Only a Super Admin can grant Admin or Super Admin roles.'},
                        status=status.HTTP_403_FORBIDDEN
                    )
            if new_role and new_role != 'super_admin':
                removing_super_admins = [target.pk for target in targets if target.role == 'super_admin' or target.is_superuser]
                if removing_super_admins:
                    remaining = CustomUser.objects.filter(
                        Q(role='super_admin') | Q(is_superuser=True), is_deleted=False
                    ).exclude(pk__in=removing_super_admins).count()
                    if remaining == 0:
                        return Response(
                            {'error': 'At least one Super Admin account must remain.'},
                            status=status.HTTP_400_BAD_REQUEST
                        )

        scoped_target_ids = set(
            self.get_queryset().filter(pk__in=user_ids, is_deleted=False).values_list('pk', flat=True)
        )
        if scoped_target_ids != set(user_ids):
            return Response(
                {'error': 'One or more selected accounts are outside your office or role scope.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        if {'work_shift', 'entity'} & clean_changes.keys() and len(diner_targets) != len(targets):
            return Response(
                {'error': 'Work shift and entity can only be changed for cafeteria diners.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if new_role:
            for target in targets:
                changing_to_diner = new_role in CustomUser.DINER_ROLES
                is_diner = target.role in CustomUser.DINER_ROLES
                if changing_to_diner and not is_diner:
                    return Response(
                        {'error': 'Bulk role changes cannot move operations staff to cafeteria diners.'},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

        effective_office = clean_changes.get('office')
        effective_entity = clean_changes.get('entity')
        for target in diner_targets:
            office = effective_office if 'office' in clean_changes else target.diner_profile.office
            entity = effective_entity if 'entity' in clean_changes else target.diner_profile.entity
            if 'office' in clean_changes and not office:
                return Response(
                    {'error': 'Every cafeteria diner must remain assigned to an office.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if entity and entity.office_id != office.id:
                return Response(
                    {'error': 'The selected entity does not belong to every selected diner’s office.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        for target in targets:
            target_office = effective_office if 'office' in clean_changes else target.office
            if target.role in {'staff', 'staff_admin'} and 'office' in clean_changes and not target_office:
                return Response(
                    {'error': 'Staff Admin and Staff accounts must remain assigned to an office.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        with transaction.atomic():
            for target in targets:
                update_fields = []
                for field in ('role', 'office', 'is_active'):
                    if field in clean_changes:
                        setattr(target, field, clean_changes[field])
                        update_fields.append(field)
                if 'role' in clean_changes:
                    target.is_superuser = clean_changes['role'] == 'super_admin'
                    if target.is_superuser or clean_changes['role'] in {'staff', 'staff_admin'}:
                        target.is_staff = True
                    update_fields.extend(['is_superuser', 'is_staff'])
                if 'work_shift' in clean_changes and target.role in CustomUser.DINER_ROLES:
                    target.work_shift = clean_changes['work_shift']
                    update_fields.append('work_shift')
                if 'entity' in clean_changes and target.role in CustomUser.DINER_ROLES:
                    target.entity = clean_changes['entity']
                    update_fields.append('entity')
                target.save(update_fields=update_fields)
            updated = len(targets)

        return Response({
            'status': 'success',
            'updated': updated,
            'message': f'Updated {updated} user{"s" if updated != 1 else ""}.',
        })

    @action(detail=False, methods=['post'], url_path='bulk-import')
    def bulk_import(self, request):
        try:
            rows = _extract_bulk_rows(request, ['users'])
        except (ValueError, json.JSONDecodeError) as exc:
            return Response({'error': f'Could not parse the uploaded data: {exc}'}, status=status.HTTP_400_BAD_REQUEST)

        if not rows:
            upload = request.FILES.get('file')
            received = []
            if upload is not None:
                received.append(f"file '{upload.name}' ({upload.size} bytes)")
            if isinstance(request.data, dict) and str(request.data.get('text') or '').strip():
                received.append(f"{len(str(request.data.get('text')))} chars of pasted text")
            detail = ', '.join(received) if received else 'no file and no pasted text'
            return Response(
                {'error': (
                    'No user rows found. '
                    f'The server received {detail}. '
                    'If you uploaded a file, make sure it has a header row with at least a "username" '
                    'column, and that the data is on the first non-empty sheet.'
                )},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Staff admin isolation: strictly prohibited from bulk-importing non-staff accounts
        if request.user.role == 'staff_admin':
            for index, row in enumerate(rows, start=1):
                role = str(_row_lookup(row, 'role', 'user_role') or 'employee').strip().lower()
                if role != 'staff':
                    return Response(
                        {'error': f'Row {index}: Staff Admins are strictly prohibited from importing non-staff accounts (found role "{role}").'},
                        status=status.HTTP_403_FORBIDDEN
                    )

        created_count = 0
        updated_count = 0
        errors = []
        warnings = []

        # Multi-threaded validation and persistence across rows
        def _process_user_row(item):
            index, row = item
            try:
                username = str(_row_lookup(row, 'username', 'user_name', 'login') or '').strip()
                if not username:
                    return {'error': f'Row {index}: username is required.'}
                existing = CustomUser.objects.filter(username__iexact=username).first()

                role = str(_row_lookup(row, 'role', 'user_role') or 'employee').strip().lower()
                if role not in ['employee', 'intern', 'guest', 'staff']:
                    return {'error': f'Row {index}: role must be employee, intern, guest or staff.'}

                work_shift = str(_row_lookup(row, 'work_shift', 'shift') or 'day').strip().lower()
                work_shift = work_shift.replace(' shift', '').replace('_shift', '').strip()
                if work_shift not in ['day', 'mid', 'night']:
                    return {'error': f'Row {index}: work_shift must be day, mid or night.'}

                user_id_raw = _row_lookup(row, 'user_id', 'userid', 'employee_id', 'emp_id', 'employee_code')
                user_id = str(user_id_raw).strip() if user_id_raw is not None else None

                email = str(_row_lookup(row, 'email', 'mail', 'email_address') or '').strip()

                tokens_raw = _row_lookup(row, 'monthly_tokens', 'tokens', 'token', 'token_balance')
                tokens = None
                if tokens_raw is not None:
                    try:
                        tokens = int(float(str(tokens_raw).strip()))
                        if tokens < 0:
                            raise ValueError
                    except (ValueError, TypeError):
                        return {'error': f'Row {index}: tokens must be a non-negative number.'}

                # Resolve office
                office_obj = None
                office_raw = _row_lookup(row, 'office', 'office_name', 'office_code', 'office_id')
                if office_raw is not None and str(office_raw).strip():
                    val = str(office_raw).strip()
                    office_obj = Office.objects.filter(Q(code__iexact=val) | Q(name__iexact=val)).first()
                    if not office_obj:
                        try:
                            office_obj = Office.objects.filter(pk=int(val)).first()
                        except (ValueError, TypeError):
                            pass
                elif existing:
                    office_obj = existing.office

                # Resolve entity within office
                entity_obj = None
                warning_msg = None
                entity_raw = _row_lookup(row, 'entity', 'entity_name', 'entity_code')
                if entity_raw is not None and str(entity_raw).strip():
                    eval_str = str(entity_raw).strip()
                    if eval_str.lower() not in ['unassigned', 'none', 'null', '']:
                        ent_qs = Entity.objects.filter(office=office_obj) if office_obj else Entity.objects.all()
                        entity_obj = ent_qs.filter(code__iexact=eval_str).first() or ent_qs.filter(name__iexact=eval_str).first()
                        if not entity_obj:
                            try:
                                entity_obj = ent_qs.filter(pk=int(eval_str)).first()
                            except (ValueError, TypeError):
                                pass
                        if not entity_obj:
                            warning_msg = f'Row {index}: Entity "{eval_str}" not found. User created as Unassigned.'
                        elif not office_obj and entity_obj.office:
                            office_obj = entity_obj.office

                if role in CustomUser.DINER_ROLES | {'staff'} and not office_obj:
                    if request.user.role == 'staff_admin':
                        office_obj = getattr(request.user, 'office', None)
                    if not office_obj:
                        return {'error': f'Row {index}: an active office is required for {role} accounts.'}
                if office_obj and not office_obj.is_active:
                    return {'error': f'Row {index}: select an active office.'}

                if user_id and CustomUser.objects.filter(user_id__iexact=user_id).exclude(username__iexact=username).exists():
                    return {'error': f'Row {index}: User ID "{user_id}" is already assigned to another user.'}

                if existing:
                    if request.user.role == 'staff_admin':
                        if request.user.office_id and existing.office_id != request.user.office_id:
                            return {'error': f'Row {index}: Staff Admins cannot modify staff outside their assigned office.'}
                    if user_id:
                        existing.user_id = user_id
                    existing.email = email
                    existing.role = role
                    existing.work_shift = work_shift
                    existing.is_staff = role == 'staff' or existing.is_staff
                    if office_obj:
                        existing.office = office_obj
                    if entity_raw is not None:
                        existing.entity = entity_obj
                    if tokens is not None:
                        existing.monthly_tokens = tokens
                    existing.save()
                    return {'updated': True, 'warning': warning_msg}
                else:
                    password_raw = _row_lookup(row, 'password', 'initial_password')
                    password = str(password_raw).strip() if password_raw is not None else ''
                    user = CustomUser(
                        username=username,
                        user_id=user_id,
                        email=email,
                        role=role,
                        work_shift=work_shift,
                        monthly_tokens=tokens if tokens is not None else 0,
                        last_token_reset=timezone.now().date().replace(day=1),
                    )
                    if office_obj:
                        user.office = office_obj
                    if entity_obj:
                        user.entity = entity_obj
                    if request.user.role == 'staff_admin':
                        if request.user.office:
                            user.office = request.user.office
                    user.set_password(password or default_password_for(user))
                    user.use_default_password = not bool(password)
                    user.is_password_changed = bool(password)
                    if role == 'staff':
                        user.is_staff = True
                    user.save()
                    return {'created': True, 'warning': warning_msg}
            except Exception as exc:
                return {'error': f'Row {index}: {exc}'}
            finally:
                if not connection.in_atomic_block:
                    connection.close()

        if connection.in_atomic_block or len(rows) <= 1:
            row_results = [_process_user_row(item) for item in enumerate(rows, start=1)]
        else:
            workers = min(8, max(2, (os.cpu_count() or 4)))
            with ThreadPoolExecutor(max_workers=workers) as executor:
                row_results = list(executor.map(_process_user_row, enumerate(rows, start=1)))

        for res in row_results:
            if 'error' in res:
                errors.append(res['error'])
            elif res.get('created'):
                created_count += 1
            elif res.get('updated'):
                updated_count += 1
            if res.get('warning'):
                warnings.append(res['warning'])

        return Response({
            'status': 'success',
            'created': created_count,
            'updated': updated_count,
            'total': len(rows),
            'errors': errors,
            'warnings': warnings,
            'message': f'Imported {created_count} new and updated {updated_count} existing users.'
        })


class OperationsUserViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAdminOrSuperAdmin]
    serializer_class = OperationsUserSerializer
    queryset = CustomUser.objects.none()

    def get_queryset(self):
        queryset = CustomUser.objects.filter(
            role__in=OperationsUserSerializer.OPERATIONS_ROLES,
            is_deleted=False,
        ).select_related('office')
        if not _is_super_admin(self.request.user):
            queryset = queryset.exclude(role__in=SUPER_ADMIN_ONLY_ROLES).exclude(is_superuser=True)
        return filter_users_by_office(queryset, self.request)

    def create(self, request, *args, **kwargs):
        data = request.data.copy()
        if not _is_super_admin(request.user):
            if not request.user.office_id:
                return Response({'error': 'Your account is not assigned to an Office.'}, status=status.HTTP_403_FORBIDDEN)
            data['office'] = request.user.office_id
        else:
            if 'office_id' in data and 'office' not in data:
                data['office'] = data.pop('office_id')
        role = str(data.get('role') or '').strip().lower()
        if _privileged_change_denied(request.user, new_role=role):
            return Response(
                {'error': 'Only a Super Admin can create Admin or Super Admin accounts.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        serializer = self.get_serializer(data=data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        user = serializer.instance
        return Response(self.get_serializer(user).data, status=status.HTTP_201_CREATED)

    def perform_create(self, serializer):
        role = serializer.validated_data.get('role')
        office = serializer.validated_data.get('office')
        if role in {'staff', 'staff_admin'} and (not office or not office.is_active):
            raise DRFValidationError({'office': 'An active office is required for Staff and Staff Admin accounts.'})
        serializer.save()

    def perform_update(self, serializer):
        role = serializer.validated_data.get('role', serializer.instance.role)
        office = serializer.validated_data.get('office', serializer.instance.office)
        if role in {'staff', 'staff_admin'} and (not office or not office.is_active):
            raise DRFValidationError({'office': 'An active office is required for Staff and Staff Admin accounts.'})
        serializer.save()

    def update(self, request, *args, **kwargs):
        instance = self.get_object()
        requested_role = request.data.get('role')
        new_role = str(requested_role).strip().lower() if requested_role is not None else instance.role
        if _privileged_change_denied(request.user, target_role=instance.role, new_role=new_role):
            return Response(
                {'error': 'Only a Super Admin can modify Admin or Super Admin accounts.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        return super().update(request, *args, **kwargs)

    @action(detail=True, methods=['patch'], url_path='assign-office')
    def assign_office(self, request, pk=None):
        user = self.get_object()
        raw_office_id = request.data.get('office_id')
        office = None
        if raw_office_id not in (None, ''):
            try:
                office = Office.objects.get(pk=raw_office_id, is_active=True)
            except (Office.DoesNotExist, TypeError, ValueError):
                return Response({'office_id': 'Select an active office or null.'}, status=status.HTTP_400_BAD_REQUEST)
        if user.role in {'staff_admin', 'staff'} and office is None:
            return Response(
                {'office_id': 'Staff Admin and Staff accounts must be assigned to an active office.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        user.office = office
        user.save(update_fields=['office'])
        log_system_activity(
            request.user,
            'office_assignment',
            f"Assigned {user.username} to {office.name if office else 'All Offices / Unassigned'}.",
            {'user_id': user.id, 'office_id': office.id if office else None},
        )
        return Response(self.get_serializer(user).data)

    def destroy(self, request, *args, **kwargs):
        try:
            user = CustomUser.objects.filter(is_deleted=False).get(pk=kwargs.get('pk'))
        except (CustomUser.DoesNotExist, ValueError):
            return Response({"detail": "No CustomUser matches the given query."}, status=status.HTTP_404_NOT_FOUND)

        if user.id == request.user.id:
            return Response({"detail": "You cannot delete your own active account."}, status=status.HTTP_400_BAD_REQUEST)
        if (user.role == "super_admin" or user.is_superuser) and not _is_super_admin(request.user):
            return Response({"detail": "Only Super Admin can delete a Super Admin account."}, status=status.HTTP_403_FORBIDDEN)
        if not _is_super_admin(request.user) and user.office_id != request.user.office_id:
            return Response({"detail": "Cross-office deletion is forbidden."}, status=status.HTTP_403_FORBIDDEN)
        if _is_super_admin(request.user) and (user.role == 'super_admin' or user.is_superuser):
            remaining_super_admins = CustomUser.objects.filter(
                Q(role='super_admin') | Q(is_superuser=True), is_deleted=False
            ).exclude(pk=user.pk).count()
            if remaining_super_admins == 0:
                return Response({"detail": "At least one Super Admin account must remain."}, status=status.HTTP_400_BAD_REQUEST)

        username = user.username
        role = user.role
        user_id = user.id
        with transaction.atomic():
            user.delete()
            log_system_activity(
                request.user,
                'user_deleted',
                f"Deleted operations user '{username}'",
                {'user_id': user_id, 'username': username, 'role': role}
            )
        return Response({"detail": f"User '{username}' deleted successfully."}, status=status.HTTP_200_OK)


class CafeteriaDinerViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAdminOrSuperAdmin]
    serializer_class = CafeteriaDinerSerializer
    queryset = CafeteriaDiner.objects.none()

    def get_queryset(self):
        queryset = CafeteriaDiner.objects.select_related(
            'auth_user', 'office', 'entity',
        ).filter(auth_user__is_deleted=False)
        office_id = resolve_scoped_office_id(self.request)
        if office_id is not None:
            queryset = queryset.filter(office_id=office_id)
        entity_id = self.request.query_params.get('entity_id')
        if entity_id and entity_id != 'all':
            queryset = queryset.filter(entity_id=entity_id)
        diner_type = self.request.query_params.get('diner_type')
        if diner_type and diner_type != 'all':
            queryset = queryset.filter(diner_type=diner_type)
        work_shift = self.request.query_params.get('work_shift')
        if work_shift and work_shift != 'all':
            queryset = queryset.filter(work_shift=work_shift)
        is_active = self.request.query_params.get('is_active')
        if is_active in {'true', 'false'}:
            queryset = queryset.filter(is_active=(is_active == 'true'))
        search = self.request.query_params.get('search', '').strip()
        if search:
            queryset = queryset.filter(
                Q(badge_id__icontains=search)
                | Q(auth_user__username__icontains=search)
                | Q(auth_user__email__icontains=search)
            )
        return queryset.order_by('auth_user__username', 'id')

    def _normalize_assignment_data(self, request_data):
        data = request_data.copy()
        if not _is_super_admin(self.request.user):
            if not self.request.user.office_id:
                raise PermissionDenied("Your account is not assigned to an Office.")
            data['office'] = self.request.user.office_id
            data.pop('office_id', None)
        else:
            if 'office_id' in data:
                data['office'] = data.pop('office_id')
        if 'entity_id' in data:
            data['entity'] = data.pop('entity_id')
        return data

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=self._normalize_assignment_data(request.data))
        serializer.is_valid(raise_exception=True)
        diner = serializer.save()
        return Response(self.get_serializer(diner).data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop('partial', False)
        instance = self.get_object()
        serializer = self.get_serializer(
            instance,
            data=self._normalize_assignment_data(request.data),
            partial=partial,
        )
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            diner = serializer.save()
        return Response(self.get_serializer(diner).data)

    @action(detail=True, methods=['patch'], url_path='assign-office')
    def assign_office(self, request, pk=None):
        diner = self.get_object()
        if 'office_id' not in request.data:
            return Response({'office_id': 'This field is required.'}, status=status.HTTP_400_BAD_REQUEST)
        data = self._normalize_assignment_data(request.data)
        serializer = self.get_serializer(diner, data=data, partial=True)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            diner = serializer.save()
            log_system_activity(
                request.user,
                'diner_office_assignment',
                f"Assigned diner {diner.badge_id} to {diner.office.name}.",
                {
                    'diner_id': diner.id,
                    'auth_user_id': diner.auth_user_id,
                    'office_id': diner.office_id,
                    'entity_id': diner.entity_id,
                    'work_shift': diner.work_shift,
                },
            )
        return Response(self.get_serializer(diner).data)

    @action(detail=False, methods=['patch'], url_path='bulk-update')
    def bulk_update(self, request):
        raw_ids = request.data.get('diner_ids')
        if not isinstance(raw_ids, list) or not raw_ids:
            return Response({'diner_ids': 'Select at least one diner.'}, status=400)
        if len(raw_ids) > 500:
            return Response({'diner_ids': 'Update at most 500 diners at once.'}, status=400)
        diners = list(self.get_queryset().filter(pk__in=raw_ids).select_related('auth_user', 'office', 'entity'))
        if len(diners) != len(set(raw_ids)):
            return Response({'diner_ids': 'One or more diners are outside your office scope.'}, status=404)
        changes = {}
        office = None
        if 'office_id' in request.data and request.data.get('office_id') not in (None, ''):
            office = Office.objects.filter(pk=request.data['office_id'], is_active=True).first()
            if not office:
                return Response({'office_id': 'Select an active office.'}, status=400)
            scoped_office = resolve_scoped_office_id(request)
            if scoped_office is not None and office.id != scoped_office:
                return Response({'office_id': 'The selected office is outside your office scope.'}, status=403)
            changes['office'] = office
        if 'entity_id' in request.data:
            entity_id = request.data.get('entity_id') or None
            entity = Entity.objects.filter(pk=entity_id, is_active=True).first() if entity_id else None
            if entity_id and (not entity or (office and entity.office_id != office.id)):
                return Response({'entity_id': 'Select an entity assigned to the target office.'}, status=400)
            changes['entity'] = entity
        if request.data.get('work_shift'):
            value = str(request.data['work_shift'])
            if value not in dict(CafeteriaDiner.SHIFT_CHOICES):
                return Response({'work_shift': 'Select a valid work shift.'}, status=400)
            changes['work_shift'] = value
        if request.data.get('diner_type'):
            value = str(request.data['diner_type'])
            if value not in dict(CafeteriaDiner.DINER_TYPE_CHOICES):
                return Response({'diner_type': 'Select a valid diner type.'}, status=400)
            changes['diner_type'] = value
        if 'is_active' in request.data and request.data.get('is_active') not in ('', None):
            raw_active = request.data.get('is_active')
            changes['is_active'] = raw_active if isinstance(raw_active, bool) else str(raw_active).lower() in ('true', '1', 'yes')
        if not changes:
            return Response({'detail': 'Choose at least one change to apply.'}, status=400)
        target_office = changes.get('office')
        target_entity = changes.get('entity')
        if target_entity:
            target_office_ids = {target_office.id} if target_office else {diner.office_id for diner in diners}
            if any(target_entity.office_id not in (None, office_id) for office_id in target_office_ids):
                return Response({'entity_id': 'Entity must belong to the office of every selected diner.'}, status=400)
        if target_office and 'entity' not in changes:
            for diner in diners:
                if diner.entity_id and diner.entity.office_id not in (None, target_office.id):
                    diner.entity = None
        elif target_entity and target_office and target_entity.office_id not in (None, target_office.id):
            return Response({'entity_id': 'Entity must belong to the target office.'}, status=400)
        with transaction.atomic():
            for diner in diners:
                for field, value in changes.items():
                    setattr(diner, field, value)
                diner.save()
                user = diner.auth_user
                user.role = diner.diner_type
                user.office = diner.office
                user.work_shift = diner.work_shift
                user.entity = diner.entity
                user.is_active = diner.is_active
                user.save(update_fields=['role', 'office', 'work_shift', 'entity', 'is_active'])
        return Response({'updated': len(diners), 'diners': self.get_serializer(diners, many=True).data})

    def destroy(self, request, *args, **kwargs):
        try:
            diner = CafeteriaDiner.objects.select_related('auth_user').get(pk=kwargs.get('pk'))
        except (CafeteriaDiner.DoesNotExist, ValueError):
            return Response({"detail": "No CafeteriaDiner matches the given query."}, status=status.HTTP_404_NOT_FOUND)

        user = diner.auth_user
        if user and user.id == request.user.id:
            return Response({"detail": "You cannot delete your own active account."}, status=status.HTTP_400_BAD_REQUEST)
        if user and (user.role == "super_admin" or user.is_superuser) and not _is_super_admin(request.user):
            return Response({"detail": "Only Super Admin can delete a Super Admin account."}, status=status.HTTP_403_FORBIDDEN)
        if not _is_super_admin(request.user) and diner.office_id != request.user.office_id:
            return Response({"detail": "Cross-office deletion is forbidden."}, status=status.HTTP_403_FORBIDDEN)

        badge_id = diner.badge_id
        username = user.username if user else badge_id
        diner_id = diner.id
        with transaction.atomic():
            if user:
                user.delete()
            else:
                diner.delete()
            log_system_activity(
                request.user,
                'diner_deleted',
                f"Deleted cafeteria diner '{badge_id}' ({username})",
                {'diner_id': diner_id, 'badge_id': badge_id, 'username': username}
            )
        return Response({"detail": f"Diner '{badge_id}' deleted successfully."}, status=status.HTTP_200_OK)


# Helper for parsing foodmenu.txt DevTools format
def _parse_foodmenu_txt(text):
    lines = [l.strip() for l in text.splitlines()]
    blocks = []
    i = 0
    while i < len(lines):
        if lines[i] and i + 2 < len(lines) and lines[i+1] == ':':
            blocks.append((lines[i], lines[i+2]))
            i += 3
        else:
            i += 1

    items = []
    seen_names = set()

    for title, content in blocks:
        name_m = re.search(r'name:\s*"([^"]+)"', content)
        price_m = re.search(r'price:\s*"([^"]+)"', content)
        type_m = re.search(r'type:\s*"([^"]+)"', content)
        disabled_m = re.search(r'disabled:\s*(true|false)', content)

        if not name_m:
            continue

        name = name_m.group(1).strip()
        if name.lower() in seen_names:
            continue
        seen_names.add(name.lower())

        is_available = (disabled_m.group(1).lower() != 'true') if disabled_m else True

        if price_m:
            try:
                price_inr = float(price_m.group(1).replace(',', '').strip())
            except (ValueError, TypeError):
                price_inr = 10.0
        else:
            price_inr = 10.0

        existing = MenuItem.objects.filter(name__iexact=name, is_deleted=False).first()
        tokens = existing.price if existing else None

        type_lower = type_m.group(1).lower().strip() if type_m else 'veg'
        name_lower = name.lower()

        # Parse veg vs non-veg
        is_veg = True
        food_type = 'veg'
        if any(w in type_lower for w in ['non-veg', 'nonveg', 'non_veg']):
            is_veg = False
            food_type = 'non_veg'
        elif 'veg' in type_lower:
            is_veg = True
            food_type = 'veg'
        elif any(w in name_lower for w in ['chicken', 'mutton', 'fish', 'egg', 'prawn', 'meat', 'beef', 'pork', 'crab', 'omlette', 'omelette']):
            is_veg = False
            food_type = 'non_veg'

        # Parse category
        if any(w in type_lower for w in ['juice', 'tea', 'coffee', 'beverage', 'drink', 'milk', 'shake', 'soda', 'water']):
            category = 'beverage'
        elif any(w in name_lower for w in ['juice', 'tea', 'coffee', 'milk', 'shake', 'water', 'coke', 'sprite', 'drinks', 'soda', 'lassi', 'sarbath']):
            category = 'beverage'
        elif any(w in type_lower for w in ['snack', 'dessert', 'chaat', 'sweet', 'bakery', 'biscuit']):
            category = 'snack'
        elif any(w in name_lower for w in ['samosa', 'vada', 'vadai', 'snack', 'puff', 'bonda', 'biscuit', 'cutlet', 'pakoda', 'paniyaram', 'fries', 'chaat', 'chat', 'poori', 'maggi', 'sandwich', 'corn', 'halwa', 'toast', 'lapa', 'mass', 'baji', 'curry']):
            category = 'snack'
        else:
            category = 'meal'

        items.append({
            'name': name,
            'price_inr': price_inr,
            'tokens': tokens,
            'price': tokens,
            'category': category,
            'is_veg': is_veg,
            'food_type': food_type,
            'is_available': is_available
        })

    # Fallback to regex if 3-line block structure wasn't present
    if not items:
        pattern = re.compile(
            r'\{[^{}]*?disabled:\s*(true|false)[^{}]*?name:\s*"([^"]+)"[^{}]*?price:\s*"([^"]+)"(?:[^{}]*?type:\s*"([^"]+)")?[^{}]*?\}',
            re.DOTALL
        )
        for match in pattern.finditer(text):
            disabled_str, name, price_str, type_str = match.groups()
            name = name.strip()
            if name.lower() in seen_names:
                continue
            seen_names.add(name.lower())
            is_available = (disabled_str.lower() != 'true')
            try:
                price_inr = float(price_str.replace(',', '').strip())
            except (ValueError, TypeError):
                price_inr = 10.0

            existing = MenuItem.objects.filter(name__iexact=name, is_deleted=False).first()
            tokens = existing.price if existing else None

            type_lower = (type_str or 'veg').lower().strip()
            name_lower = name.lower()

            is_veg = True
            food_type = 'veg'
            if any(w in type_lower for w in ['non-veg', 'nonveg', 'non_veg']):
                is_veg = False
                food_type = 'non_veg'
            elif any(w in name_lower for w in ['chicken', 'mutton', 'fish', 'egg', 'prawn', 'meat', 'beef', 'pork', 'crab', 'omlette', 'omelette']):
                is_veg = False
                food_type = 'non_veg'

            if any(w in type_lower for w in ['juice', 'tea', 'coffee', 'beverage', 'drink', 'milk', 'shake', 'soda', 'water']) or any(w in name_lower for w in ['juice', 'tea', 'coffee', 'milk', 'shake', 'water', 'coke', 'sprite']):
                category = 'beverage'
            elif any(w in type_lower for w in ['snack', 'dessert', 'chaat', 'sweet']) or any(w in name_lower for w in ['samosa', 'vada', 'snack', 'puff', 'bonda']):
                category = 'snack'
            else:
                category = 'meal'

            items.append({
                'name': name,
                'price_inr': price_inr,
                'tokens': tokens,
                'price': tokens,
                'category': category,
                'is_veg': is_veg,
                'food_type': food_type,
                'is_available': is_available
            })
    return items


# Staff: Menu management
def _resolve_menu_office(request, require_payload=False):
    user = request.user
    if user.is_superuser or user.role == 'super_admin':
        scoped_office_id = resolve_scoped_office_id(request)
        office_id = request.data.get('office_id') or request.data.get('office')
        if not require_payload:
            office_id = office_id or request.query_params.get('office_id')
        if not office_id:
            raise DRFValidationError({'office_id': 'Select an office for this menu item.'})
        try:
            office_id = int(office_id)
            if scoped_office_id is not None and office_id != scoped_office_id:
                raise DRFValidationError({'office_id': 'The menu item must match the selected office.'})
            office = Office.objects.get(pk=office_id, is_active=True)
        except (TypeError, ValueError, Office.DoesNotExist):
            raise DRFValidationError({'office_id': 'Select an active office.'})
        return office

    office_id = user.office_id
    if not office_id:
        raise PermissionDenied("Your account is not assigned to an Office.")
    try:
        office = Office.objects.get(pk=office_id, is_active=True)
    except Office.DoesNotExist:
        raise PermissionDenied("Your account is not assigned to an active Office.")
    return office


class StaffMenuViewSet(viewsets.ModelViewSet):
    queryset = MenuItem.objects.filter(is_deleted=False)
    serializer_class = MenuItemSerializer
    permission_classes = [IsStaffOrAdmin]

    def get_permissions(self):
        if self.action in ('create', 'update', 'partial_update', 'destroy', 'bulk_import', 'restore', 'confirm_txt_import'):
            return [IsStaffOrAdmin()]
        return [permission() for permission in self.permission_classes]

    def get_queryset(self):
        user = self.request.user
        include_deleted = self.request.query_params.get('status') == 'deleted'
        qs = MenuItem.objects.filter(is_deleted=include_deleted)
        qs = filter_queryset_by_office(qs, self.request, 'office_id')

        food_type = self.request.query_params.get('food_type')
        if food_type in ['veg', 'non_veg']:
            qs = qs.filter(food_type=food_type)
        is_veg = self.request.query_params.get('is_veg')
        if is_veg is not None:
            if str(is_veg).lower() in ['true', '1']:
                qs = qs.filter(is_veg=True)
            elif str(is_veg).lower() in ['false', '0']:
                qs = qs.filter(is_veg=False)
        return qs

    def create(self, request, *args, **kwargs):
        office = _resolve_menu_office(request, require_payload=True)
        data = request.data.copy()
        data['office'] = office.pk
        serializer = self.get_serializer(data=data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        headers = self.get_success_headers(serializer.data)
        return Response(serializer.data, status=status.HTTP_201_CREATED, headers=headers)

    def perform_create(self, serializer):
        instance = serializer.save()
        transaction.on_commit(lambda: broadcast_menu_event('menu_item_created', instance))

    def perform_update(self, serializer):
        instance = serializer.save()
        transaction.on_commit(lambda: broadcast_menu_event('menu_item_updated', instance))

    def perform_destroy(self, instance):
        # Non-destructive soft-delete
        instance.is_deleted = True
        instance.deleted_at = timezone.now()
        instance.is_available = False
        instance.save(update_fields=['is_deleted', 'deleted_at', 'is_available'])
        transaction.on_commit(lambda: broadcast_menu_event('menu_item_deleted', instance))

    @action(detail=True, methods=['post'], url_path='restore')
    def restore(self, request, pk=None):
        try:
            item = filter_queryset_by_office(
                MenuItem.objects.select_related('office').filter(is_deleted=True),
                request,
                'office_id',
            ).get(pk=pk)
        except MenuItem.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
        item.is_deleted = False
        item.deleted_at = None
        item.is_available = True
        item.save(update_fields=['is_deleted', 'deleted_at', 'is_available'])
        transaction.on_commit(lambda: broadcast_menu_event('menu_item_restored', item))
        return Response(MenuItemSerializer(item).data, status=status.HTTP_200_OK)

    @action(detail=False, methods=['post'], url_path='bulk-import')
    def bulk_import(self, request):
        try:
            rows = _extract_bulk_rows(request, ['items', 'menu', 'menu_items'])
        except (ValueError, json.JSONDecodeError) as exc:
            return Response({'error': f'Could not parse the uploaded data: {exc}'}, status=status.HTTP_400_BAD_REQUEST)

        if not rows:
            upload = request.FILES.get('file')
            received = []
            if upload is not None:
                received.append(f"file '{upload.name}' ({upload.size} bytes)")
            if isinstance(request.data, dict) and str(request.data.get('text') or '').strip():
                received.append(f"{len(str(request.data.get('text')))} chars of pasted text")
            detail = ', '.join(received) if received else 'no file and no pasted text'
            return Response(
                {'error': (
                    'No menu rows found. '
                    f'The server received {detail}. '
                    'If you uploaded a file, make sure it has a header row with at least a "name" '
                    'and a "price" column, and that the menu data is on the first non-empty sheet.'
                )},
                status=status.HTTP_400_BAD_REQUEST
            )

        user_office = _resolve_menu_office(request)
        if not user_office:
            return Response({'detail': 'Please create an Office first'}, status=status.HTTP_400_BAD_REQUEST)
        created_count = 0
        updated_count = 0
        errors = []

        for index, row in enumerate(rows, start=1):
            try:
                name = str(_row_lookup(row, 'name', 'item', 'item_name', 'dish') or '').strip()
                if not name:
                    errors.append(f'Row {index}: item name is required.')
                    continue

                price_raw = _row_lookup(row, 'price', 'tokens', 'cost', 'price_tokens')
                if price_raw is None:
                    errors.append(f'Row {index}: price (tokens) is required.')
                    continue
                try:
                    price = int(float(str(price_raw).strip()))
                    if price < 1:
                        raise ValueError
                except (ValueError, TypeError):
                    errors.append(f'Row {index}: price must be a positive whole number of tokens.')
                    continue

                description = str(_row_lookup(row, 'description', 'details', 'notes') or '').strip()
                category_raw = str(_row_lookup(row, 'category', 'type') or '').strip().lower()
                category = category_raw if category_raw in ['meal', 'snack', 'beverage'] else None
                is_available = _parse_boolish(_row_lookup(row, 'is_available', 'available', 'status'), default=True)

                existing = MenuItem.objects.filter(name__iexact=name, office=user_office).first()
                if existing:
                    existing.price = price
                    existing.description = description
                    existing.is_available = is_available
                    existing.is_deleted = False
                    if category:
                        existing.category = category
                    existing.save()
                    updated_count += 1
                else:
                    item = MenuItem(
                        name=name,
                        office=user_office,
                        price=price,
                        description=description,
                        is_available=is_available,
                        category=category or 'meal',
                    )
                    item.save()
                    created_count += 1
            except Exception as exc:
                errors.append(f'Row {index}: {exc}')

        transaction.on_commit(lambda: broadcast_menu_event(
            'menu_item_bulk_import', user_office, {'office_id': user_office.id}
        ))
        return Response({
            'status': 'success',
            'created': created_count,
            'updated': updated_count,
            'total': len(rows),
            'errors': errors,
            'message': f'Imported {created_count} new and updated {updated_count} existing menu items.'
        })

    @action(detail=False, methods=['post'], url_path='preview-txt-import')
    def preview_txt_import(self, request):
        upload = request.FILES.get('file')
        if upload:
            content = upload.read().decode('utf-8', errors='replace')
        else:
            content = request.data.get('text') or request.data.get('content') or ''

        if not content.strip():
            return Response({'error': 'No content provided for TXT import preview.'}, status=status.HTTP_400_BAD_REQUEST)

        parsed_items = _parse_foodmenu_txt(content)
        if not parsed_items:
            return Response({'error': 'No valid menu items could be parsed from the provided text.'}, status=status.HTTP_400_BAD_REQUEST)

        user_office = _resolve_menu_office(request)
        preview_list = []
        new_count = 0
        update_count = 0

        for item in parsed_items:
            existing = MenuItem.objects.filter(name__iexact=item['name'], office=user_office).first()
            if existing:
                update_count += 1
                action_type = 'update'
                existing_info = {
                    'existing_id': existing.id,
                    'current_price_tokens': existing.price,
                    'current_price_inr': float(existing.price_inr or 0.0),
                    'current_available': existing.is_available
                }
            else:
                new_count += 1
                action_type = 'create'
                existing_info = None

            preview_list.append({
                **item,
                'action': action_type,
                'existing_details': existing_info
            })

        return Response({
            'total_parsed': len(parsed_items),
            'new_items': new_count,
            'updating_items': update_count,
            'items': preview_list
        })

    @action(detail=False, methods=['post'], url_path='confirm-txt-import')
    def confirm_txt_import(self, request):
        items_payload = request.data.get('items')
        remove_existing = bool(request.data.get('remove_existing', False))

        if not items_payload:
            # Check if file or text was sent directly
            upload = request.FILES.get('file')
            if upload:
                content = upload.read().decode('utf-8', errors='replace')
            else:
                content = request.data.get('text') or request.data.get('content') or ''
            if content:
                items_payload = _parse_foodmenu_txt(content)

        if not items_payload or not isinstance(items_payload, list):
            return Response({'error': 'No items to import.'}, status=status.HTTP_400_BAD_REQUEST)

        user_office = _resolve_menu_office(request)
        created_count = 0
        updated_count = 0

        with transaction.atomic():
            if remove_existing:
                MenuItem.objects.filter(is_deleted=False, office=user_office).update(
                    is_deleted=True,
                    is_available=False,
                    deleted_at=timezone.now()
                )

            for it in items_payload:
                name = str(it.get('name') or '').strip()
                if not name:
                    continue

                try:
                    price_inr = float(it.get('price_inr') or it.get('price') or 0.0)
                except (ValueError, TypeError):
                    price_inr = 0.0

                existing = MenuItem.objects.filter(name__iexact=name, office=user_office).first()

                token_val_raw = it.get('tokens')
                if token_val_raw is not None:
                    try:
                        token_val = int(token_val_raw)
                        if token_val < 1:
                            token_val = 1
                    except (ValueError, TypeError):
                        token_val = existing.price if existing else 10
                elif existing:
                    token_val = existing.price
                else:
                    token_val = 10

                category = it.get('category') or 'meal'
                if category not in ['meal', 'snack', 'beverage']:
                    category = 'meal'
                is_available = bool(it.get('is_available', True))

                is_veg = it.get('is_veg')
                food_type = it.get('food_type')
                if food_type is None and is_veg is not None:
                    food_type = 'veg' if is_veg else 'non_veg'
                if is_veg is None and food_type is not None:
                    is_veg = (food_type == 'veg')

                if existing:
                    existing.price = token_val
                    existing.price_inr = price_inr
                    existing.category = category
                    if food_type:
                        existing.food_type = food_type
                    if is_veg is not None:
                        existing.is_veg = is_veg
                    existing.is_available = is_available
                    existing.is_deleted = False
                    existing.deleted_at = None
                    existing.save()
                    updated_count += 1
                else:
                    kwargs = {
                        'name': name,
                        'office': user_office,
                        'price': token_val,
                        'price_inr': price_inr,
                        'category': category,
                        'is_available': is_available,
                        'is_deleted': False
                    }
                    if food_type:
                        kwargs['food_type'] = food_type
                    if is_veg is not None:
                        kwargs['is_veg'] = is_veg
                    MenuItem.objects.create(**kwargs)
                    created_count += 1

        transaction.on_commit(lambda: broadcast_menu_event(
            'menu_item_bulk_import', user_office, {'office_id': user_office.id}
        ))
        return Response({
            'status': 'success',
            'created': created_count,
            'updated': updated_count,
            'total': created_count + updated_count,
            'message': f'Successfully imported {created_count} new and updated {updated_count} menu items from TXT.'
        })



# Staff: Order management
class StaffOrderViewSet(viewsets.ModelViewSet):
    def destroy(self, request, *args, **kwargs):
        return Response(
            {'error': 'Orders cannot be deleted for auditing and token integrity purposes.'},
            status=status.HTTP_405_METHOD_NOT_ALLOWED
        )

    queryset = Order.objects.select_related('user', 'office').prefetch_related('order_items__menu_item').all()
    serializer_class = OrderSerializer
    permission_classes = [IsStaffOrAdmin]

    def get_queryset(self):
        user = self.request.user
        queryset = Order.objects.select_related('user', 'office').prefetch_related('order_items__menu_item').all()
        queryset = filter_queryset_by_office(queryset, self.request, 'office_id')
        if user.is_authenticated and user.role in ['staff', 'staff_admin']:
            if user.office_id:
                queryset = queryset.filter(office_id=user.office_id)
            else:
                queryset = queryset.none()

        search = self.request.query_params.get('search')
        if search:
            query = Q(user__username__icontains=search) | Q(user__user_id__icontains=search)
            if str(search).isdigit():
                try:
                    query = query | Q(id=int(search))
                except ValueError:
                    pass
            queryset = queryset.filter(query)

        status_param = self.request.query_params.get('status')
        if status_param and status_param != 'all':
            if status_param == 'completed':
                queryset = queryset.filter(status__in=['approved', 'completed'])
            else:
                queryset = queryset.filter(status=status_param)

        category_param = self.request.query_params.get('category')
        if category_param and category_param != 'all':
            queryset = queryset.filter(order_items__menu_item__category=category_param).distinct()

        return queryset

    @action(detail=False, methods=['get'])
    def live_feed(self, request):
        """
        Lightweight status polling endpoint for Order Display.
        Minimizes DB queries using prefetching and aggregate counts.
        """
        user = request.user
        today = timezone.now().date()
        today_orders = filter_queryset_by_office(
            Order.objects.filter(created_at__date=today),
            request,
            'office_id',
        )
        if user.is_authenticated and user.role in ['staff', 'staff_admin']:
            if user.office_id:
                today_orders = today_orders.filter(office_id=user.office_id)
            else:
                today_orders = today_orders.none()

        counts = {
            'pending': today_orders.filter(status='pending').count(),
            'approved': today_orders.filter(status='approved').count(),
            'completed': today_orders.filter(status__in=['approved', 'completed']).count(),
            'declined': today_orders.filter(status='declined').count(),
            'total': today_orders.count(),
        }

        scoped_orders = filter_queryset_by_office(Order.objects.all(), request, 'office_id')
        if user.role in ['staff', 'staff_admin']:
            if user.office_id:
                scoped_orders = scoped_orders.filter(office_id=user.office_id)
            else:
                scoped_orders = scoped_orders.none()
        latest_order = scoped_orders.order_by('-id').first()
        latest_order_id = latest_order.id if latest_order else 0

        since_id = request.query_params.get('since_id')
        new_orders = []
        if since_id and str(since_id).isdigit():
            qs = scoped_orders.filter(id__gt=int(since_id)).select_related('user').prefetch_related('order_items__menu_item').order_by('-id')[:20]
            new_orders = OrderSerializer(qs, many=True).data

        return Response({
            'counts': counts,
            'latest_order_id': latest_order_id,
            'server_time': timezone.now().isoformat(),
            'new_orders': new_orders,
        })

    @action(detail=True, methods=['patch', 'post'])
    def update_status(self, request, pk=None):
        order = get_object_or_404(
            Order.objects.select_related('user', 'office'),
            pk=pk,
        )
        assert_order_office_access(request, order)
        self.check_object_permissions(request, order)

        new_status = request.data.get('status')
        if not new_status:
            return Response({'error': 'Status field is required'}, status=status.HTTP_400_BAD_REQUEST)

        canonical_status = 'completed' if new_status == 'approved' else new_status
        current_status = 'completed' if order.status == 'approved' else order.status
        valid_transitions = {
            'pending': ['preparing', 'completed', 'declined'],
            'preparing': ['ready', 'declined'],
            'ready': ['completed', 'declined'],
            'completed': [],
            'declined': [],
            'cancelled': [],
        }

        allowed = valid_transitions.get(current_status, [])
        legacy_completion = order.status == 'approved' and canonical_status == 'completed'
        if canonical_status not in allowed and not legacy_completion:
            if current_status in ['completed', 'declined', 'cancelled']:
                return Response(
                    {'error': f'Order #{order.id} is already {current_status} and cannot be modified.'},
                    status=status.HTTP_400_BAD_REQUEST
                )
            allowed_display = ', '.join(allowed) if allowed else 'none'
            return Response(
                {'error': f'Cannot transition order #{order.id} from "{current_status}" to "{canonical_status}". Allowed transitions: {allowed_display}'},
                status=status.HTTP_400_BAD_REQUEST
            )

        with transaction.atomic():
            refunded = False
            if canonical_status == 'declined':
                refunded = order.refund_tokens()
            elif canonical_status in ['preparing', 'ready', 'completed']:
                if request.user.is_authenticated and not order.accepted_by:
                    order.accepted_by = request.user

            order.status = canonical_status
            order.save(update_fields=['status', 'accepted_by', 'updated_at'])

            if refunded:
                diner = order.diner
                if not diner and order.user_id:
                    diner = getattr(order.user, 'diner_profile', None)
                if diner:
                    transaction.on_commit(lambda: broadcast_diner_wallet_update(
                        diner,
                        credited_tokens=order.total_tokens,
                        reason=f'Refund for declined Order #{order.formatted_order_number}',
                    ))
            transaction.on_commit(lambda: broadcast_order_event(
                f'order_{canonical_status}',
                order,
                {'office_id': order.office_id, 'refunded': refunded},
            ))

            serializer = self.get_serializer(order)
            data = dict(serializer.data)
            if refunded:
                data['refund_message'] = f'{order.total_tokens} tokens have been refunded to {order.user.username}.'
            return Response(data)


# Admin: Per-user token distributions
class TokenDistributionViewSet(viewsets.ModelViewSet):
    queryset = TokenDistribution.objects.select_related('user', 'diner').all().order_by('-allocation_month')
    serializer_class = TokenDistributionSerializer
    permission_classes = [IsSuperAdmin]
    
    def get_queryset(self):
        qs = super().get_queryset()
        office_id = resolve_scoped_office_id(self.request)
        if office_id is not None:
            qs = qs.filter(diner__office_id=office_id)
        user_id = self.request.query_params.get('user')
        month = self.request.query_params.get('month')  # format YYYY-MM or YYYY-MM-01
        if user_id:
            qs = qs.filter(user_id=user_id)
        if month:
            try:
                # Accept YYYY-MM or full date; normalize to first of month
                from datetime import datetime
                if len(month) == 7:
                    month = f"{month}-01"
                dt = datetime.strptime(month, "%Y-%m-%d").date().replace(day=1)
                qs = qs.filter(allocation_month=dt)
            except Exception:
                pass
        return qs


def _diner_office(user):
    try:
        diner = user.diner_profile
    except CafeteriaDiner.DoesNotExist:
        return None
    if not diner.office_id:
        return None
    try:
        office = Office.objects.get(pk=diner.office_id, is_active=True)
    except Office.DoesNotExist:
        return None
    return office


# Employee: View menu
@api_view(['GET'])
@permission_classes([IsEmployeeOrIntern])
def employee_menu(request):
    user_office = _diner_office(request.user)
    if not user_office:
        return Response(
            {'error': 'Your profile is not assigned to an active Office.'},
            status=status.HTTP_400_BAD_REQUEST,
        )
    ensure_user_monthly_tokens(request.user)
    menu_items = MenuItem.objects.filter(
        office=user_office,
        is_deleted=False,
        is_available=True,
    )
    food_type = request.query_params.get('food_type')
    if food_type in ['veg', 'non_veg']:
        menu_items = menu_items.filter(food_type=food_type)
    is_veg = request.query_params.get('is_veg')
    if is_veg is not None:
        if str(is_veg).lower() in ['true', '1']:
            menu_items = menu_items.filter(is_veg=True)
        elif str(is_veg).lower() in ['false', '0']:
            menu_items = menu_items.filter(is_veg=False)
    serializer = MenuItemSerializer(menu_items, many=True)
    return Response(serializer.data)


def _get_shift_boundary_start(user, now_kolkata, mode='shift_based'):
    """
    Computes 24-hour Canteen Operational Day reset boundary for Asia/Kolkata:
    06:00:00 AM IST to next day 06:00:00 AM IST.
    Accommodates Day, Mid, and especially Night Shift (6:00 PM to 4:00 AM)
    so night shift workers operate under a single continuous per-day spending limit
    without having their limit split or reset at midnight.
    """
    tz = ZoneInfo("Asia/Kolkata")
    today = now_kolkata.date()
    if now_kolkata.hour >= 6:
        return datetime.combine(today, time(6, 0)).replace(tzinfo=tz)
    else:
        yesterday = today - timedelta(days=1)
        return datetime.combine(yesterday, time(6, 0)).replace(tzinfo=tz)



def _process_order_placement(request):
    """
    Unified transactional order placement with:
    - Shift-based order limit and item quota checks (Asia/Kolkata timezone)
    - Row-level lock on user (select_for_update) to prevent concurrency double-spending
    - Strict validation: menu_item exists, is_deleted=False, is_available=True, quantity is positive int >= 1
    - Server-side total calculation (never trusts client totals)
    - INR valuation alongside token cost
    - Atomic token deduction and Order + OrderItem creation
    """
    if request.user.role in CustomUser.OPERATIONS_ROLES or request.user.role not in CustomUser.DINER_ROLES:
        return Response(
            {'error': 'Management and operations accounts cannot place cafeteria orders.'},
            status=status.HTTP_403_FORBIDDEN,
        )
    order_office = _diner_office(request.user)
    if not order_office:
        return Response(
            {'error': 'Your profile is not assigned to an active Office.'},
            status=status.HTTP_400_BAD_REQUEST,
        )
    items = request.data.get('items', [])
    if not isinstance(items, list) or len(items) == 0:
        return Response({'error': 'No items provided for the order'}, status=status.HTTP_400_BAD_REQUEST)

    # Timezone-aware date for Asia/Kolkata
    kolkata_tz = ZoneInfo("Asia/Kolkata")
    now_kolkata = timezone.now().astimezone(kolkata_tz)

    # Daily Limits from CanteenSetting
    setting = CanteenSetting.get_settings()
    shift_start_dt = _get_shift_boundary_start(request.user, now_kolkata, setting.shift_reset_mode)

    validated_items = []
    total_tokens_needed = 0
    total_amount_inr = 0.0

    with transaction.atomic():
        # Lock the wallet row to prevent concurrent double-spending.
        try:
            diner = CafeteriaDiner.objects.select_for_update().select_related(
                'auth_user', 'office'
            ).get(auth_user_id=request.user.id, is_active=True)
        except CafeteriaDiner.DoesNotExist:
            return Response(
                {'error': 'Your profile is not assigned to an active Office.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        user = diner.auth_user
        if diner.office_id != order_office.id or not order_office.is_active:
            return Response(
                {'error': 'Your profile is not assigned to an active Office.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        ensure_user_monthly_tokens(user)

        # Cap the number of unsettled orders a diner can have at once.
        if diner.diner_type in ['employee', 'guest'] and setting.max_pending_orders_per_user and setting.max_pending_orders_per_user > 0:
            pending_count = Order.objects.filter(diner=diner, status='pending').count()
            if pending_count >= setting.max_pending_orders_per_user:
                return Response(
                    {'error': (
                        f'You already have {pending_count} pending order'
                        f'{"s" if pending_count != 1 else ""}. '
                        f'The maximum is {setting.max_pending_orders_per_user}. '
                        'Please wait for approval or cancel an existing order before placing another.'
                    )},
                    status=status.HTTP_400_BAD_REQUEST
                )

        # Enforce max orders per user per shift
        if setting.max_orders_per_user_per_day and setting.max_orders_per_user_per_day > 0:
            orders_today_count = Order.objects.filter(
                diner=diner,
                created_at__gte=shift_start_dt
            ).exclude(status__in=['cancelled', 'declined']).count()
            if orders_today_count >= setting.max_orders_per_user_per_day:
                return Response(
                    {'error': f'Daily order limit reached. You can place a maximum of {setting.max_orders_per_user_per_day} orders per shift/day.'},
                    status=status.HTTP_400_BAD_REQUEST
                )

        for item in items:
            if not isinstance(item, dict):
                return Response({'error': 'Malformed item payload'}, status=status.HTTP_400_BAD_REQUEST)

            item_id = item.get('menu_item_id')
            if not item_id:
                return Response({'error': 'Each item must specify a menu_item_id'}, status=status.HTTP_400_BAD_REQUEST)

            try:
                quantity = int(item.get('quantity', 0))
            except (ValueError, TypeError):
                return Response({'error': 'Quantity must be a valid integer'}, status=status.HTTP_400_BAD_REQUEST)

            if quantity <= 0:
                return Response({'error': 'Quantity must be at least 1'}, status=status.HTTP_400_BAD_REQUEST)

            try:
                menu_item = MenuItem.objects.get(id=item_id, is_deleted=False)
            except MenuItem.DoesNotExist:
                return Response({'error': f'Menu item #{item_id} does not exist or has been removed'}, status=status.HTTP_400_BAD_REQUEST)

            if not menu_item.is_available:
                return Response({'error': f'"{menu_item.name}" is currently unavailable'}, status=status.HTTP_400_BAD_REQUEST)
            if menu_item.office_id != order_office.id:
                return Response(
                    {'error': 'All menu items must belong to your assigned Office.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # Enforce max quantity per item per shift
            if setting.max_qty_per_item_per_day and setting.max_qty_per_item_per_day > 0:
                ordered_item_qty_today = OrderItem.objects.filter(
                    order__diner=diner,
                    order__created_at__gte=shift_start_dt,
                    menu_item=menu_item
                ).exclude(order__status__in=['cancelled', 'declined']).aggregate(total=Sum('quantity'))['total'] or 0

                if ordered_item_qty_today + quantity > setting.max_qty_per_item_per_day:
                    return Response(
                        {
                            'error': f'Daily limit exceeded for "{menu_item.name}". '
                                     f'Maximum allowed is {setting.max_qty_per_item_per_day} per shift/day '
                                     f'(already ordered: {ordered_item_qty_today}).'
                        },
                        status=status.HTTP_400_BAD_REQUEST
                    )

            tokens_for_item = menu_item.price * quantity
            total_tokens_needed += tokens_for_item
            item_inr = (float(menu_item.price_inr) if menu_item.price_inr else 0.0) * quantity
            total_amount_inr += item_inr
            validated_items.append((menu_item, quantity, menu_item.price, menu_item.price_inr or 0.0))

        # Enforce shift-wise daily token spending limit (Day: 300, Mid: 250, Night: 300 tk default)
        shift_daily_limit = setting.get_daily_token_limit_for_user(user)
        if shift_daily_limit and shift_daily_limit > 0:
            tokens_spent_today = Order.objects.filter(
                diner=diner,
                created_at__gte=shift_start_dt
            ).exclude(status__in=['cancelled', 'declined']).aggregate(total=Sum('total_tokens'))['total'] or 0

            if tokens_spent_today + total_tokens_needed > shift_daily_limit:
                shift_name = (diner.work_shift or 'Day').replace('_shift', '').capitalize()
                remaining_limit = max(0, shift_daily_limit - tokens_spent_today)
                return Response(
                    {
                        'error': f'Daily limit reached for {shift_name} Shift ({shift_daily_limit} tokens). '
                                 f'You have already spent {tokens_spent_today} tokens this shift. '
                                 f'Remaining allowance: {remaining_limit} tokens.'
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )

        requested_by_category = {}
        for menu_item, quantity, _unit_tokens, _unit_inr in validated_items:
            requested_by_category[menu_item.category] = requested_by_category.get(menu_item.category, 0) + menu_item.price * quantity
        for category, requested_tokens in requested_by_category.items():
            category_limit = setting.get_category_daily_limit(category)
            if not category_limit:
                continue
            spent_in_category = sum(
                item.tokens_per_item * item.quantity
                for item in OrderItem.objects.filter(
                    order__diner=diner,
                    order__created_at__gte=shift_start_dt,
                    menu_item__category=category,
                ).exclude(order__status__in=['cancelled', 'declined']).only('tokens_per_item', 'quantity')
            )
            if spent_in_category + requested_tokens > category_limit:
                return Response({
                    'error': f'{category.capitalize()} daily limit reached ({category_limit} tokens). '
                             f'You have already spent {spent_in_category} tokens on {category} items this shift. '
                             f'Remaining allowance: {max(0, category_limit - spent_in_category)} tokens.'
                }, status=status.HTTP_400_BAD_REQUEST)

        available_tokens = diner.monthly_tokens
        if available_tokens < total_tokens_needed:
            return Response(
                {'error': f'Insufficient tokens. Required: {total_tokens_needed}, Available: {available_tokens}'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Deduct tokens atomically
        diner.monthly_tokens -= total_tokens_needed
        diner.save(update_fields=['monthly_tokens'])

        # Per-employee order number, resetting each calendar month (Asia/Kolkata).
        month_start = now_kolkata.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        if month_start.month == 12:
            next_month_start = month_start.replace(year=month_start.year + 1, month=1)
        else:
            next_month_start = month_start.replace(month=month_start.month + 1)
        month_sequence = Order.objects.filter(
            diner=diner,
            created_at__gte=month_start,
            created_at__lt=next_month_start,
        ).count() + 1
        employee_code = str(diner.badge_id or user.username or f"USR{user.id}").strip() or f"USR{user.id}"
        order_number = f"{employee_code}-{month_sequence:03d}"

        # Create Order
        order = Order.objects.create(
            user=user,
            diner=diner,
            office=order_office,
            order_number=order_number,
            status='pending',
            total_tokens=total_tokens_needed,
            total_amount_inr=total_amount_inr,
            tokens_refunded=False
        )

        # Create OrderItems
        for menu_item, quantity, unit_tokens, unit_inr in validated_items:
            OrderItem.objects.create(
                order=order,
                menu_item=menu_item,
                quantity=quantity,
                tokens_per_item=unit_tokens,
                price_inr_per_item=unit_inr,
                status='fulfilled'
            )

        # Create FinancialTransaction for the order debit
        FinancialTransaction.objects.get_or_create(
            order=order,
            transaction_type='order_debit',
            defaults={
                'user': user,
                'diner': diner,
                'amount_tokens': total_tokens_needed,
                'amount_inr': Decimal(str(total_amount_inr)),
                'payment_method': 'token_transfer',
                'payment_reference': f"DEBIT-{order.formatted_order_number}",
                'notes': f"Order debit for Order #{order.formatted_order_number}",
                'created_by': user,
            },
        )

        transaction.on_commit(lambda: broadcast_order_event(
            'order_created',
            order,
            {'office_id': order.office_id},
        ))
        transaction.on_commit(lambda: broadcast_diner_wallet_update(
            diner,
            credited_tokens=0,
            reason=f"Order #{order.formatted_order_number} placed (-{total_tokens_needed} tk)",
        ))

        serializer = OrderSerializer(order)
        return Response(serializer.data, status=status.HTTP_201_CREATED)


# ✅ Employee: Place order
@api_view(['POST'])
@permission_classes([IsEmployeeOrIntern])
def employee_place_order(request):
    return _process_order_placement(request)


# Employee: View orders
@api_view(['GET'])
@permission_classes([IsEmployeeOrIntern])
def employee_orders(request):
    ensure_user_monthly_tokens(request.user)
    diner = request.user.diner_profile
    orders = Order.objects.filter(diner=diner).select_related('user', 'diner').prefetch_related('order_items__menu_item')
    today = timezone.now().date()

    today_orders = orders.filter(created_at__date=today)
    past_orders = orders.exclude(created_at__date=today)

    today_serializer = OrderSerializer(today_orders, many=True)
    past_serializer = OrderSerializer(past_orders, many=True)

    return Response({
        'today_orders': today_serializer.data,
        'past_orders': past_serializer.data,
        'server_time': timezone.now().isoformat(),
        'tokens_balance': diner.monthly_tokens,
    })


# ✅ Guest: View menu
@api_view(['GET'])
@permission_classes([IsGuest])
def guest_menu(request):
    user_office = _diner_office(request.user)
    if not user_office:
        return Response(
            {'error': 'Your profile is not assigned to an active Office.'},
            status=status.HTTP_400_BAD_REQUEST,
        )
    ensure_user_monthly_tokens(request.user)
    menu_items = MenuItem.objects.filter(
        office=user_office,
        is_deleted=False,
        is_available=True,
    )
    food_type = request.query_params.get('food_type')
    if food_type in ['veg', 'non_veg']:
        menu_items = menu_items.filter(food_type=food_type)
    is_veg = request.query_params.get('is_veg')
    if is_veg is not None:
        if str(is_veg).lower() in ['true', '1']:
            menu_items = menu_items.filter(is_veg=True)
        elif str(is_veg).lower() in ['false', '0']:
            menu_items = menu_items.filter(is_veg=False)
    serializer = MenuItemSerializer(menu_items, many=True)
    return Response(serializer.data)


# ✅ Guest: View orders
@api_view(['GET'])
@permission_classes([IsGuest])
def guest_orders(request):
    ensure_user_monthly_tokens(request.user)
    diner = request.user.diner_profile
    orders = Order.objects.filter(diner=diner).select_related('user', 'diner').prefetch_related('order_items__menu_item')
    today = timezone.now().date()

    today_orders = orders.filter(created_at__date=today)
    past_orders = orders.exclude(created_at__date=today)

    today_serializer = OrderSerializer(today_orders, many=True)
    past_serializer = OrderSerializer(past_orders, many=True)

    return Response({
        'today_orders': today_serializer.data,
        'past_orders': past_serializer.data,
        'server_time': timezone.now().isoformat(),
        'tokens_balance': diner.monthly_tokens,
    })


# ✅ Guest: Place order
@api_view(['POST'])
@permission_classes([IsGuest])
def guest_place_order(request):
    return _process_order_placement(request)


# 🧾 Digital Receipt Generator
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_order_receipt(request, order_id):
    """
    Retrieve structured, corporate-audit-ready digital token receipt for an order.
    Allowed only for order owner or staff/admin.
    """
    try:
        order = Order.objects.select_related('user').prefetch_related('order_items__menu_item').get(id=order_id)
    except Order.DoesNotExist:
        return Response({'error': f'Order #{order_id} not found.'}, status=status.HTTP_404_NOT_FOUND)

    # Security check: must be owner or staff/admin
    is_owner = order.user_id == request.user.id
    is_manager = request.user.is_superuser or request.user.role in ['admin', 'staff', 'staff_admin']
    if not is_owner and not is_manager:
        return Response({'error': 'You do not have permission to view this receipt.'}, status=status.HTTP_403_FORBIDDEN)
    if is_manager:
        try:
            assert_order_office_access(request, order)
        except PermissionDenied:
            return Response({'error': 'You can only access receipts for your assigned Office.'}, status=status.HTTP_403_FORBIDDEN)

    user = order.user
    items_breakdown = []
    for item in order.order_items.all():
        items_breakdown.append({
            'id': item.id,
            'name': item.menu_item.name,
            'category': getattr(item.menu_item, 'category', 'meal'),
            'quantity': item.quantity,
            'tokens_per_item': item.tokens_per_item,
            'total_tokens': item.total_tokens,
        })

    receipt_number = f"VDART-RCPT-{order.id:05d}"
    user_id_tag = (user.user_id or user.username)[:6].upper()
    verification_code = f"VDC-{order.id}-{order.total_tokens}TK-{user_id_tag}"

    receipt_data = {
        'receipt_number': receipt_number,
        'order_id': order.id,
        'order_number': order.formatted_order_number,
        'created_at': order.created_at.isoformat(),
        'updated_at': order.updated_at.isoformat(),
        'status': order.status,
        'total_tokens': order.total_tokens,
        'tokens_refunded': order.tokens_refunded,
        'user': {
            'id': user.id,
            'username': user.username,
            'name': user.username,
            'user_id': user.user_id,
            'work_shift': user.work_shift,
            'role': user.role,
        },
        'items': items_breakdown,
        'items_count': sum(i['quantity'] for i in items_breakdown),
        'payment_method': 'Corporate Shift Token Allowance',
        'cafe_info': {
            'name': 'VDart Cafe',
            'tagline': 'Corporate Canteen & Refreshment Lounge',
            'location': order.office.location if order.office else '',
            'canteen_code': order.office.code if order.office else '',
            'support_contact': 'canteen-helpdesk@vdart.com',
        },
        'verification_code': verification_code,
    }
    return Response(receipt_data)


# Token Management
def _parse_token_amount(raw_value):
    """Return a valid non-negative integer token amount, or None if invalid."""
    if raw_value is None or str(raw_value).strip() == '':
        return None
    try:
        amount = int(float(str(raw_value).strip()))
    except (ValueError, TypeError):
        return None
    if amount < 0:
        return None
    return amount


def _allocate_shift_tokens(shift, token_amount, cycle_start, admin_user=None):
    """Create/update the token distribution and sync every diner wallet in the shift."""
    diners = CafeteriaDiner.objects.select_for_update().filter(
        work_shift=shift,
        diner_type__in=CustomUser.DINER_ROLES,
        is_active=True,
        auth_user__is_active=True,
        auth_user__is_deleted=False,
    ).select_related('auth_user')
    updated = 0
    month_name = cycle_start.strftime('%B %Y')
    today = timezone.now().date()
    for diner in diners:
        user = diner.auth_user
        TokenDistribution.objects.update_or_create(
            diner=diner,
            allocation_month=cycle_start,
            defaults={'user': user, 'tokens_allocated': token_amount},
        )
        FinancialTransaction.objects.create(
            user=user,
            diner=diner,
            transaction_type='manual_payment',
            amount_tokens=token_amount,
            amount_inr=token_amount,
            payment_method='token_transfer',
            payment_reference=f"MANUAL-{cycle_start.strftime('%Y%m%d')}-{user.id}",
            notes=f"Manual token allocation for {month_name} on {today.strftime('%Y-%m-%d')} by {admin_user.username if admin_user else 'Admin'}",
            created_by=admin_user
        )
        diner.monthly_tokens = token_amount
        diner.last_token_reset = cycle_start
        diner.save(update_fields=['monthly_tokens', 'last_token_reset'])
        try:
            from .token_service import broadcast_diner_wallet_update
            broadcast_diner_wallet_update(diner, credited_tokens=token_amount, reason=f"Manual Allocation ({shift} shift)")
        except Exception:
            pass
        updated += 1
    return updated


@api_view(['POST'])
@permission_classes([IsAdmin])
def assign_tokens(request):
    shift = (request.data.get('shift') or '').strip().lower()
    # Normalize shift if it comes with '_shift' suffix
    shift = shift.replace('_shift', '')
    raw_tokens = request.data.get('tokens')
    month_start = get_current_cycle_start()
    cycle_dates = get_billing_cycle_dates(month_start)

    # Support allocating all shifts in a single atomic transaction
    if shift == 'all':
        amounts = {}
        if isinstance(raw_tokens, dict):
            for s in ['day', 'mid', 'night']:
                value = raw_tokens.get(s, raw_tokens.get(f'{s}_shift'))
                amount = _parse_token_amount(value)
                if amount is None:
                    return Response(
                        {'error': f'A valid token amount is required for the {s} shift.'},
                        status=status.HTTP_400_BAD_REQUEST
                    )
                amounts[s] = amount
        else:
            shared_amount = _parse_token_amount(raw_tokens)
            if shared_amount is None:
                return Response(
                    {'error': 'Provide token amounts for all shifts, e.g. {"tokens": {"day": 50, "mid": 75, "night": 100}}.'},
                    status=status.HTTP_400_BAD_REQUEST
                )
            amounts = {s: shared_amount for s in ['day', 'mid', 'night']}

        with transaction.atomic():
            total_updated = 0
            total_distributed = 0
            details = {}
            for s in ['day', 'mid', 'night']:
                cnt = _allocate_shift_tokens(s, amounts[s], month_start, admin_user=request.user)
                total_updated += cnt
                total_distributed += amounts[s] * cnt
                details[s] = {'tokens': amounts[s], 'users': cnt}

            log_system_activity(
                request.user,
                'token_allocated',
                f"Manual allocation executed across all shifts by {request.user.username}",
                metadata={'shift': 'all', 'tokens': amounts, 'updated_users': total_updated, 'distributed_tokens': total_distributed, 'billing_cycle_start': str(month_start)}
            )

            return Response({
                'status': 'success',
                'message': f'Successfully allocated monthly tokens across all shifts ({total_updated} users updated).',
                'updated': total_updated,
                'details': details,
                'allocation_month': month_start.strftime('%Y-%m-%d')
            })

    if not shift or shift not in ['day', 'mid', 'night']:
        return Response(
            {'error': f'Invalid shift "{shift}". Must be day, mid, night, or all.'}, 
            status=status.HTTP_400_BAD_REQUEST
        )

    token_amount = _parse_token_amount(raw_tokens)
    if token_amount is None:
        return Response(
            {'error': 'A valid token amount is required. Enter the number of tokens to allocate.'},
            status=status.HTTP_400_BAD_REQUEST
        )

    with transaction.atomic():
        updated_count = _allocate_shift_tokens(shift, token_amount, month_start, admin_user=request.user)
        total_credited = token_amount * updated_count

        log_system_activity(
            request.user,
            'token_allocated',
            f"Manual allocation executed for {shift} shift ({token_amount} tk) by {request.user.username}",
            metadata={'shift': shift, 'tokens': token_amount, 'updated_users': updated_count, 'distributed_tokens': total_credited, 'billing_cycle_start': str(month_start)}
        )

        return Response({
            'status': 'success',
            'message': f'Successfully allocated {token_amount} tokens to {updated_count} users in {shift} shift.',
            'updated': updated_count,
            'tokens_assigned': token_amount,
            'shift': shift,
            'allocation_month': month_start.strftime('%Y-%m-%d')
        })


def _allocate_entity_shift_tokens(entity, shift, amount, cycle_start, admin_user=None, notes=''):
    """
    Allocate tokens to diners in a specific entity and shift.
    Upserts TokenDistribution, writes FinancialTransaction,
    and updates CustomUser monthly_tokens and last_token_reset.
    """
    diners = CafeteriaDiner.objects.select_for_update().filter(
        entity=entity,
        work_shift=shift,
        is_active=True,
        auth_user__is_active=True,
        auth_user__is_deleted=False,
    ).select_related('auth_user')
    updated = 0
    month_name = cycle_start.strftime('%B %Y')
    today = timezone.now().date()
    for diner in diners:
        user = diner.auth_user
        TokenDistribution.objects.update_or_create(
            diner=diner,
            allocation_month=cycle_start,
            defaults={'user': user, 'tokens_allocated': amount, 'status': 'completed'}
        )
        FinancialTransaction.objects.create(
            user=user,
            diner=diner,
            transaction_type='manual_payment',
            amount_tokens=amount,
            amount_inr=amount,
            payment_method='token_transfer',
            payment_reference=f"ENTITY-{cycle_start.strftime('%Y%m%d')}-{entity.id}-{user.id}",
            notes=notes or f"Entity token allocation for {month_name} on {today.strftime('%Y-%m-%d')} by {admin_user.username if admin_user else 'Admin'}",
            created_by=admin_user
        )
        diner.monthly_tokens = amount
        diner.last_token_reset = cycle_start
        diner.save(update_fields=['monthly_tokens', 'last_token_reset'])
        updated += 1
    return updated


def _allocate_unassigned_shift_tokens(shift, amount, cycle_start, admin_user=None, notes=''):
    diners = CafeteriaDiner.objects.select_for_update().filter(
        entity__isnull=True,
        work_shift=shift,
        is_active=True,
        auth_user__is_active=True,
        auth_user__is_deleted=False,
    ).select_related('auth_user')
    updated = 0
    month_name = cycle_start.strftime('%B %Y')
    today = timezone.now().date()
    for diner in diners:
        user = diner.auth_user
        TokenDistribution.objects.update_or_create(
            diner=diner,
            allocation_month=cycle_start,
            defaults={'user': user, 'tokens_allocated': amount, 'status': 'completed'}
        )
        FinancialTransaction.objects.create(
            user=user,
            diner=diner,
            transaction_type='manual_payment',
            amount_tokens=amount,
            amount_inr=amount,
            payment_method='token_transfer',
            payment_reference=f"UNASSIGNED-{cycle_start.strftime('%Y%m%d')}-{shift}-{user.id}",
            notes=notes or f"Unassigned user token allocation for {month_name} on {today.strftime('%Y-%m-%d')} by {admin_user.username if admin_user else 'Admin'}",
            created_by=admin_user
        )
        diner.monthly_tokens = amount
        diner.last_token_reset = cycle_start
        diner.save(update_fields=['monthly_tokens', 'last_token_reset'])
        updated += 1
    return updated


@api_view(['POST'])
@permission_classes([IsAdmin])
def assign_entity_tokens(request):
    """
    Allocate tokens by entity + shift.
    Payloads:
      {"entity": 12, "shift": "day", "tokens": 100, "notes": ""}
      {"entity": "all" | "unassigned", "shift": "all", "tokens": {"day": 100, "mid": 80, "night": 60}}
    """
    entity_val = request.data.get('entity')
    shift = (request.data.get('shift') or 'all').strip().lower().replace('_shift', '')
    raw_tokens = request.data.get('tokens')
    notes = (request.data.get('notes') or '').strip()
    cycle_start = get_current_cycle_start()

    if entity_val is None or str(entity_val).strip() == '':
        return Response({'error': 'Entity is required (id, "all", or "unassigned").'}, status=status.HTTP_400_BAD_REQUEST)

    shifts = ['day', 'mid', 'night'] if shift == 'all' else [shift]
    for s in shifts:
        if s not in ['day', 'mid', 'night']:
            return Response({'error': f'Invalid shift "{s}".'}, status=status.HTTP_400_BAD_REQUEST)

    amounts = {}
    if shift == 'all':
        if isinstance(raw_tokens, dict):
            for s in ['day', 'mid', 'night']:
                v = raw_tokens.get(s, raw_tokens.get(f'{s}_shift'))
                amt = _parse_token_amount(v)
                if amt is None or not (0 <= amt <= 10000):
                    return Response({'error': f'Token amount for {s} must be between 0 and 10000.'}, status=status.HTTP_400_BAD_REQUEST)
                amounts[s] = amt
        else:
            shared = _parse_token_amount(raw_tokens)
            if shared is None or not (0 <= shared <= 10000):
                return Response({'error': 'A valid token amount between 0 and 10000 is required.'}, status=status.HTTP_400_BAD_REQUEST)
            amounts = {s: shared for s in ['day', 'mid', 'night']}
    else:
        amt = _parse_token_amount(raw_tokens)
        if amt is None or not (0 <= amt <= 10000):
            return Response({'error': 'Token amount must be between 0 and 10000.'}, status=status.HTTP_400_BAD_REQUEST)
        amounts[shift] = amt

    is_unassigned = str(entity_val).lower() == 'unassigned'
    is_all_entities = str(entity_val).lower() == 'all'

    entities_to_process = []
    if not is_unassigned:
        if is_all_entities:
            entities_to_process = list(Entity.objects.filter(is_active=True))
        else:
            try:
                ent = Entity.objects.get(pk=int(entity_val))
                entities_to_process = [ent]
            except (Entity.DoesNotExist, ValueError, TypeError):
                return Response({'error': 'Entity not found.'}, status=status.HTTP_400_BAD_REQUEST)

    with transaction.atomic():
        total_updated = 0
        total_distributed = 0
        results = {}

        if is_unassigned:
            for s in shifts:
                cnt = _allocate_unassigned_shift_tokens(s, amounts[s], cycle_start, admin_user=request.user, notes=notes)
                total_updated += cnt
                total_distributed += amounts[s] * cnt
                results[f'unassigned_{s}'] = cnt
        else:
            for ent in entities_to_process:
                for s in shifts:
                    cnt = _allocate_entity_shift_tokens(ent, s, amounts[s], cycle_start, admin_user=request.user, notes=notes)
                    total_updated += cnt
                    total_distributed += amounts[s] * cnt
                    results[f'entity_{ent.id}_{s}'] = cnt

        log_system_activity(
            request.user,
            'token_allocated',
            notes or f"Entity token allocation ({entity_val}) by {request.user.username}",
            metadata={
                'allocation_type': 'entity',
                'entity': entity_val,
                'entity_names': [e.name for e in entities_to_process] if entities_to_process else ['Unassigned'],
                'shifts': shifts,
                'tokens': amounts,
                'updated_users': total_updated,
                'distributed_tokens': total_distributed,
                'results': results,
                'billing_cycle_start': str(cycle_start),
            }
        )

    return Response({
        'status': 'success',
        'message': f'Allocated tokens to {total_updated} diners.',
        'updated': total_updated,
        'results': results,
        'cycle_start': cycle_start.strftime('%Y-%m-%d')
    })


@api_view(['GET'])
@permission_classes([IsAdmin])
def get_token_summary(request):
    diners = CafeteriaDiner.objects.filter(
        diner_type__in=CustomUser.DINER_ROLES,
        is_active=True,
        auth_user__is_active=True,
        auth_user__is_deleted=False,
    ).select_related('auth_user', 'entity__office', 'office').order_by('work_shift', 'auth_user__username')

    # Query filters
    entity_param = request.query_params.get('entity')
    if entity_param == 'unassigned':
        diners = diners.filter(entity__isnull=True)
    elif entity_param and entity_param != 'all':
        try:
            diners = diners.filter(entity_id=int(entity_param))
        except (ValueError, TypeError):
            pass

    office_param = request.query_params.get('office')
    if office_param and office_param != 'all':
        try:
            diners = diners.filter(office_id=int(office_param))
        except (ValueError, TypeError):
            pass

    month_start = get_current_cycle_start()
    month_name = month_start.strftime('%B %Y')

    summary = {
        'day_shift': {
            'users': [], 
            'total_tokens': 0, 
            'total_distributed': 0, 
            'total_spent': 0, 
            'total_unused': 0,
            'quota_per_user': get_shift_monthly_quota('day', month_start)
        },
        'mid_shift': {
            'users': [], 
            'total_tokens': 0, 
            'total_distributed': 0, 
            'total_spent': 0, 
            'total_unused': 0,
            'quota_per_user': get_shift_monthly_quota('mid', month_start)
        },
        'night_shift': {
            'users': [], 
            'total_tokens': 0, 
            'total_distributed': 0, 
            'total_spent': 0, 
            'total_unused': 0,
            'quota_per_user': get_shift_monthly_quota('night', month_start)
        }
    }
    
    total_distributed_all = 0
    total_spent_all = 0
    total_unused_all = 0

    def _compute_user_summary(diner):
        try:
            user = diner.auth_user
            full_name = user.username
            metrics = get_user_token_metrics(user, month_start)
            raw_shift = (diner.work_shift or 'day').replace('_shift', '')
            shift_key = f"{raw_shift}_shift"
            if shift_key not in ['day_shift', 'mid_shift', 'night_shift']:
                shift_key = 'day_shift'
            user_data = {
                'id': user.id,
                'diner_id': diner.id,
                'username': user.username,
                'name': full_name if full_name else user.username,
                'user_id': diner.badge_id,
                'email': user.email,
                'tokens': metrics['tokens_unused'],
                'role': diner.diner_type,
                'work_shift': diner.work_shift,
                'tokens_distributed': metrics['tokens_distributed'],
                'tokens_spent': metrics['tokens_spent'],
                'tokens_unused': metrics['tokens_unused'],
                'all_time_spent': metrics['all_time_spent'],
                'month_orders_count': metrics['month_orders_count'],
                'last_token_reset': diner.last_token_reset.strftime('%Y-%m-%d') if diner.last_token_reset else None,
                'entity_id': diner.entity_id,
                'entity_name': diner.entity.name if diner.entity else None,
                'entity_code': diner.entity.code if diner.entity else None,
                'office_name': diner.office.name,
            }
            return shift_key, user_data, metrics
        finally:
            if not connection.in_atomic_block:
                connection.close()

    user_list = list(diners)
    if connection.in_atomic_block or len(user_list) <= 1:
        processed_users = [_compute_user_summary(u) for u in user_list]
    else:
        max_workers = min(12, max(2, (os.cpu_count() or 4) * 2))
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            processed_users = list(executor.map(_compute_user_summary, user_list))

    for shift_key, user_data, metrics in processed_users:
        summary[shift_key]['users'].append(user_data)
        summary[shift_key]['total_tokens'] += metrics['tokens_unused']
        summary[shift_key]['total_distributed'] += metrics['tokens_distributed']
        summary[shift_key]['total_spent'] += metrics['tokens_spent']
        summary[shift_key]['total_unused'] += metrics['tokens_unused']

        total_distributed_all += metrics['tokens_distributed']
        total_spent_all += metrics['tokens_spent']
        total_unused_all += metrics['tokens_unused']
    
    summary['overall'] = {
        'month': month_name,
        'month_start': month_start.strftime('%Y-%m-%d'),
        'total_users': diners.count(),
        'total_distributed': total_distributed_all,
        'total_spent': total_spent_all,
        'total_unused': total_unused_all
    }

    # Entity metadata, headcounts and cycle quotas
    all_active_entities = Entity.objects.filter(is_active=True).select_related('office')
    entities_data = []
    entity_quotas = {}
    all_eligible = CafeteriaDiner.objects.filter(
        is_active=True, auth_user__is_active=True, auth_user__is_deleted=False
    )
    unassigned_count = all_eligible.filter(entity__isnull=True).count()

    for ent in all_active_entities:
        ent_users = all_eligible.filter(entity=ent)
        d_cnt = ent_users.filter(work_shift='day').count()
        m_cnt = ent_users.filter(work_shift='mid').count()
        n_cnt = ent_users.filter(work_shift='night').count()
        entities_data.append({
            'id': ent.id,
            'name': ent.name,
            'code': ent.code,
            'office_id': ent.office_id,
            'office_name': ent.office.name if ent.office else '',
            'user_count': ent_users.count(),
            'day_count': d_cnt,
            'mid_count': m_cnt,
            'night_count': n_cnt,
        })

        ent_q = {s: get_shift_monthly_quota(s, month_start) for s in ['day', 'mid', 'night']}
        entity_quotas[str(ent.id)] = ent_q

    summary['entities'] = entities_data
    summary['unassigned_count'] = unassigned_count
    summary['entity_quotas'] = entity_quotas

    # Include token reset approval status, advance reminder, and past month metrics
    summary['reset_approval_info'] = get_token_reset_status_and_reminder()
    
    return Response(summary)


@api_view(['GET'])
@permission_classes([IsAdmin])
def get_user_token_transactions(request, user_id):
    """
    Detailed audit endpoint to track all token transactions for an individual user:
    - Monthly tokens distributed, spent, and unused
    - Full list of orders with items and token deductions
    - Token allocation history
    - Financial transaction ledger
    """
    user = get_object_or_404(CustomUser, pk=user_id)
    if request.user.role == 'staff_admin':
        if user.role in ['admin', 'staff_admin']:
            return Response({'error': 'Permission denied.'}, status=status.HTTP_403_FORBIDDEN)
        if request.user.office_id and user.office_id != request.user.office_id:
            return Response({'error': 'Permission denied.'}, status=status.HTTP_403_FORBIDDEN)
    month_start = get_current_cycle_start()
    metrics = get_user_token_metrics(user, month_start)

    # 1. Orders
    orders = Order.objects.filter(user=user).order_by('-created_at')[:50]
    orders_data = []
    for o in orders:
        items = [{
            'name': item.menu_item.name if item.menu_item else 'Item',
            'quantity': item.quantity,
            'tokens_per_item': item.tokens_per_item,
            'total_tokens': item.tokens_per_item * item.quantity
        } for item in o.order_items.all()]
        orders_data.append({
            'id': o.id,
            'created_at': o.created_at.strftime('%Y-%m-%d %H:%M'),
            'status': o.status,
            'total_tokens': o.total_tokens,
            'items': items
        })

    # 2. Token distributions
    distributions = TokenDistribution.objects.filter(user=user).order_by('-allocation_month')[:24]
    dist_data = [{
        'id': d.id,
        'month': d.allocation_month.strftime('%B %Y'),
        'tokens_allocated': d.tokens_allocated,
        'created_at': d.allocation_month.strftime('%Y-%m-%d 00:00')
    } for d in distributions]

    # 3. Financial ledger
    ledger = FinancialTransaction.objects.filter(user=user).order_by('-created_at')[:50]
    ledger_data = [{
        'id': l.id,
        'transaction_type': l.transaction_type,
        'amount_tokens': l.amount_tokens,
        'payment_reference': l.payment_reference,
        'notes': l.notes,
        'created_at': l.created_at.strftime('%Y-%m-%d %H:%M')
    } for l in ledger]

    full_name = user.username
    return Response({
        'user': {
            'id': user.id,
            'username': user.username,
            'name': full_name if full_name else user.username,
            'user_id': user.user_id,
            'email': user.email,
            'role': user.role,
            'work_shift': user.work_shift,
            'monthly_tokens': user.monthly_tokens,
            'last_token_reset': user.last_token_reset.strftime('%Y-%m-%d') if user.last_token_reset else None
        },
        'metrics': metrics,
        'orders': orders_data,
        'distributions': dist_data,
        'ledger': ledger_data
    })

# Token Reset Approval & Reminder endpoints
@api_view(['GET'])
@permission_classes([IsAdmin])
def get_token_reset_approval_status(request):
    """
    Returns the token reset approval status for the current/upcoming cycle,
    advance reminder notification data, past month consumption metrics,
    and shift quotas.
    """
    data = get_token_reset_status_and_reminder()
    return Response(data)


@api_view(['POST'])
@permission_classes([IsSuperAdmin])
def approve_token_reset(request):
    """
    Super Admin endpoint to review and approve monthly token reset & distribution.
    Tokens are distributed based on past month counts and shift quotas,
    tracking the exact reset date.
    """
    custom_quotas = request.data.get('quotas') or request.data.get('tokens')
    notes = request.data.get('notes', '')
    scheduled_date = request.data.get('scheduled_date') or request.data.get('token_allocation_date')
    scheduled_time = request.data.get('scheduled_time') or request.data.get('token_allocation_time')
    result = distribute_approved_monthly_tokens(
        admin_user=request.user,
        custom_quotas=custom_quotas,
        notes=notes,
        scheduled_date=scheduled_date,
        scheduled_time=scheduled_time,
    )
    return Response(result)


@api_view(['POST'])
@permission_classes([IsSuperAdmin])
def schedule_next_token_allocation(request):
    """
    Super Admin endpoint to schedule next token allocation using day picker / date picker
    and time picker, configuring quotas for each shift.
    """
    if _allocation_mutations_frozen():
        return Response(
            {'error': 'Allocation schedules are frozen while the execution window is locked or completed.'},
            status=status.HTTP_400_BAD_REQUEST,
        )
    allocation_day = request.data.get('allocation_day') or request.data.get('day') or request.data.get('token_allocation_day')
    allocation_date = request.data.get('allocation_date') or request.data.get('date') or request.data.get('token_allocation_date')
    allocation_time = request.data.get('allocation_time') or request.data.get('time') or request.data.get('token_allocation_time')
    quotas = request.data.get('quotas') or request.data.get('tokens')
    notes = request.data.get('notes', '')

    result = schedule_next_cycle_allocation(
        admin_user=request.user,
        allocation_day=allocation_day,
        allocation_date=allocation_date,
        allocation_time=allocation_time,
        quotas=quotas,
        notes=notes
    )
    return Response(result)


@api_view(['POST'])
@permission_classes([IsSuperAdmin])
def reject_token_reset_view(request):
    """
    Super Admin endpoint to reject monthly token allocation proposal.
    """
    notes = request.data.get('notes', '')
    result = reject_token_reset(
        admin_user=request.user,
        notes=notes
    )
    return Response(result)


@api_view(['POST'])
@permission_classes([IsSuperAdmin])
def set_token_allocation_mode_view(request):
    """
    Super Admin endpoint to switch Monthly Token Allocation Mode between Automatic and Manual.
    Persisted directly in backend CanteenSetting and recorded in audit log.
    """
    new_mode = (request.data.get('mode') or '').strip().lower()
    if new_mode not in ['automatic', 'manual']:
        return Response(
            {'error': 'Invalid allocation mode. Must be "automatic" or "manual".'},
            status=status.HTTP_400_BAD_REQUEST
        )

    setting = CanteenSetting.get_settings()
    prev_mode = setting.monthly_token_allocation_mode
    setting.monthly_token_allocation_mode = new_mode
    setting.updated_by = request.user
    setting.save(update_fields=['monthly_token_allocation_mode', 'updated_by', 'updated_at'])

    cycle_info = get_billing_cycle_dates()

    log_system_activity(
        request.user,
        'mode_change',
        f"Monthly token allocation mode changed from {prev_mode} to {new_mode} by {request.user.username}",
        metadata={'previous_mode': prev_mode, 'new_mode': new_mode, 'billing_cycle_start': str(cycle_info['cycle_start'])}
    )

    mode_explanation = (
        "Automatic Mode: Token allocations are calculated automatically from saved shift policy quotas and active diner headcounts. Wallets are credited strictly upon Super Admin review and approval."
        if new_mode == 'automatic' else
        "Manual Mode: Scheduled automated token runs are disabled. Authorized Super Admins must enter token amounts manually and submit the allocation for each billing cycle."
    )

    return Response({
        'status': 'success',
        'message': f'Monthly token allocation mode set to {new_mode.capitalize()}.',
        'mode': new_mode,
        'mode_display': new_mode.capitalize(),
        'mode_explanation': mode_explanation,
        'previous_mode': prev_mode,
        'cycle_info': {
            'cycle_start': cycle_info['cycle_start'].isoformat(),
            'cycle_end': cycle_info['cycle_end'].isoformat(),
            'cycle_label': cycle_info['cycle_label'],
            'next_allocation_date': cycle_info['next_allocation_date'].isoformat() if cycle_info['next_allocation_date'] else None,
            'upcoming_cycle_start': cycle_info['upcoming_cycle_start'].isoformat(),
            'upcoming_cycle_end': cycle_info['upcoming_cycle_end'].isoformat(),
        }
    })


@api_view(['GET'])
@permission_classes([IsAdmin])
def get_token_allocation_history_view(request):
    """
    Returns dedicated monthly allocation history across past, current, and upcoming cycles.
    Supports filtering by shift, mode, status, and billing cycle.
    """
    filters = {
        'shift': request.query_params.get('shift'),
        'mode': request.query_params.get('mode'),
        'status': request.query_params.get('status'),
        'cycle': request.query_params.get('cycle'),
    }
    history = get_monthly_allocation_history(filters)
    audit_logs = SystemActivityLog.objects.filter(action_category__in=['token_allocated', 'token_topup', 'token_allocation', 'mode_change']).order_by('-created_at')[:50]
    audit_serializer = SystemActivityLogSerializer(audit_logs, many=True)
    available_cycles = [c['cycle_start'] for c in history if isinstance(c, dict) and 'cycle_start' in c]
    return Response({
        'cycles': history,
        'audit_logs': audit_serializer.data,
        'available_cycle_starts': available_cycles,
    })


# ---------------------------------------------------------------------------
# Token Allocation Timeline Views (Database-Driven, Chronological Schedule)
# ---------------------------------------------------------------------------

def _format_time_12h(val):
    if not val:
        return '09:00 AM'
    if isinstance(val, time):
        return val.strftime('%I:%M %p')
    try:
        parts = str(val).split(':')
        h = int(parts[0])
        m = int(parts[1]) if len(parts) > 1 else 0
        p = 'PM' if h >= 12 else 'AM'
        h12 = h % 12 or 12
        return f"{h12}:{m:02d} {p}"
    except Exception:
        return str(val)


def _build_timeline_entry_from_shift(alloc, now_date, now_time):
    affected_count = CafeteriaDiner.objects.filter(
        work_shift=alloc.shift,
        is_active=True,
        auth_user__is_active=True,
        auth_user__is_deleted=False,
    ).count()

    alloc_date = alloc.allocation_date or alloc.allocation_month
    alloc_time = alloc.allocation_time or time(9, 0)

    status_val = alloc.status
    if status_val != 'cancelled':
        if alloc_date > now_date:
            status_val = 'upcoming'
        elif alloc_date == now_date and alloc_time > now_time:
            status_val = 'upcoming'
        elif alloc_date == now_date:
            status_val = 'active'
        elif status_val == 'modified':
            status_val = 'modified'
        else:
            status_val = 'completed'

    time_str = alloc_time.strftime('%H:%M:%S') if isinstance(alloc_time, time) else str(alloc_time)
    shift_name = f"{alloc.get_shift_display()} Shift"

    return {
        'id': f"shift-{alloc.id}",
        'raw_id': alloc.id,
        'type': 'shift',
        'target_type': 'department',
        'target_key': alloc.shift,
        'target_name': shift_name,
        'department': f"Corporate Canteen · {shift_name}",
        'allocation_date': alloc_date.isoformat() if alloc_date else None,
        'allocation_time': time_str[:5],
        'allocation_time_display': _format_time_12h(alloc_time),
        'datetime': f"{alloc_date.isoformat()}T{time_str[:8]}" if alloc_date else None,
        'allocated_quantity': alloc.tokens_per_user,
        'total_quantity': alloc.tokens_per_user * (affected_count if affected_count > 0 else 1),
        'affected_count': affected_count,
        'status': status_val,
        'status_display': status_val.capitalize(),
        'notes': alloc.notes or '',
        'created_by': alloc.created_by.username if alloc.created_by else 'Super Admin',
        'updated_by': alloc.updated_by.username if alloc.updated_by else None,
        'cancelled_by': alloc.cancelled_by.username if alloc.cancelled_by else None,
        'cancelled_at': alloc.cancelled_at.isoformat() if alloc.cancelled_at else None,
        'cancellation_reason': alloc.cancellation_reason or '',
        'created_at': alloc.created_at.isoformat() if alloc.created_at else None,
        'updated_at': alloc.updated_at.isoformat() if alloc.updated_at else None,
        'can_edit': alloc.status != 'cancelled',
        'can_cancel': alloc.status != 'cancelled',
    }


def _build_timeline_entry_from_user(dist, now_date, now_time):
    alloc_date = dist.allocation_date or dist.allocation_month
    alloc_time = dist.allocation_time or time(9, 0)

    status_val = dist.status
    if status_val != 'cancelled':
        if alloc_date > now_date:
            status_val = 'upcoming'
        elif alloc_date == now_date and alloc_time > now_time:
            status_val = 'upcoming'
        elif alloc_date == now_date:
            status_val = 'active'
        elif status_val == 'modified':
            status_val = 'modified'
        else:
            status_val = 'completed'

    time_str = alloc_time.strftime('%H:%M:%S') if isinstance(alloc_time, time) else str(alloc_time)
    diner = dist.diner
    u = diner.auth_user if diner else dist.user
    u_name = (u.get_full_name() or u.username) if u else 'Unknown User'
    dept_str = f"{(diner.office.name if diner else 'Unassigned')} · {(diner.get_work_shift_display() if diner else 'Day')} Shift" if u else 'Cafeteria'

    return {
        'id': f"user-{dist.id}",
        'raw_id': dist.id,
        'type': 'user',
        'target_type': 'user',
        'target_key': u.id if u else None,
        'target_name': u_name,
        'department': dept_str,
        'user_details': {
            'id': u.id if u else None,
            'username': u.username if u else '',
            'name': u_name,
            'user_id': diner.badge_id if diner else (u.user_id if u else ''),
            'work_shift': diner.work_shift if diner else 'day',
            'role': diner.diner_type if diner else (u.role if u else 'employee'),
            'current_tokens': diner.monthly_tokens if diner else 0,
        } if u else None,
        'entity_details': {
            'id': diner.entity_id if diner and diner.entity_id else None,
            'name': diner.entity.name if diner and diner.entity else '',
            'code': diner.entity.code if diner and diner.entity else '',
            'office_id': diner.entity.office_id if diner and diner.entity else None,
            'office_name': diner.entity.office.name if diner and diner.entity and diner.entity.office else '',
        } if diner and diner.entity else None,
        'allocation_date': alloc_date.isoformat() if alloc_date else None,
        'allocation_time': time_str[:5],
        'allocation_time_display': _format_time_12h(alloc_time),
        'datetime': f"{alloc_date.isoformat()}T{time_str[:8]}" if alloc_date else None,
        'allocated_quantity': dist.tokens_allocated,
        'total_quantity': dist.tokens_allocated,
        'affected_count': 1,
        'status': status_val,
        'status_display': status_val.capitalize(),
        'notes': dist.notes or '',
        'created_by': dist.created_by.username if dist.created_by else 'Super Admin',
        'updated_by': dist.updated_by.username if dist.updated_by else None,
        'cancelled_by': dist.cancelled_by.username if dist.cancelled_by else None,
        'cancelled_at': dist.cancelled_at.isoformat() if dist.cancelled_at else None,
        'cancellation_reason': dist.cancellation_reason or '',
        'created_at': dist.created_at.isoformat() if dist.created_at else None,
        'updated_at': dist.updated_at.isoformat() if dist.updated_at else None,
        'can_edit': dist.status != 'cancelled',
        'can_cancel': dist.status != 'cancelled',
    }


def _build_timeline_entry_from_entity(alloc, now_date, now_time):
    alloc_date = alloc.allocation_date or alloc.allocation_month
    alloc_time = alloc.allocation_time or time(9, 0)

    status_val = alloc.status
    if status_val != 'cancelled':
        if alloc_date > now_date:
            status_val = 'upcoming'
        elif alloc_date == now_date and alloc_time > now_time:
            status_val = 'upcoming'
        elif alloc_date == now_date:
            status_val = 'active'
        elif status_val == 'modified':
            status_val = 'modified'
        else:
            status_val = 'completed'

    time_str = alloc_time.strftime('%H:%M:%S') if isinstance(alloc_time, time) else str(alloc_time)
    ent = alloc.entity
    ent_name = ent.name if ent else 'Unknown Entity'
    office_name = ent.office.name if (ent and ent.office) else 'Unassigned'
    shift_display = alloc.get_shift_display() if hasattr(alloc, 'get_shift_display') else str(alloc.shift).capitalize()
    dept_str = f"{office_name} · {ent_name} · {shift_display} Shift"

    affected_count = CafeteriaDiner.objects.filter(
        entity=ent,
        work_shift=alloc.shift,
        is_active=True,
        auth_user__is_active=True,
        auth_user__is_deleted=False,
    ).count() if ent else 0

    return {
        'id': f"entity-{alloc.id}",
        'raw_id': alloc.id,
        'type': 'entity',
        'target_type': 'entity',
        'target_key': alloc.entity_id,
        'target_name': ent_name,
        'department': dept_str,
        'shift': alloc.shift,
        'shift_display': shift_display,
        'entity_details': {
            'id': ent.id if ent else None,
            'name': ent_name,
            'code': ent.code if ent else '',
            'office_id': ent.office_id if ent else None,
            'office_name': office_name,
        } if ent else None,
        'allocation_date': alloc_date.isoformat() if alloc_date else None,
        'allocation_time': time_str[:5],
        'allocation_time_display': _format_time_12h(alloc_time),
        'datetime': f"{alloc_date.isoformat()}T{time_str[:8]}" if alloc_date else None,
        'allocated_quantity': alloc.tokens_per_user,
        'total_quantity': alloc.tokens_per_user * (affected_count if affected_count > 0 else 1),
        'affected_count': affected_count,
        'status': status_val,
        'status_display': status_val.capitalize(),
        'notes': alloc.notes or '',
        'created_by': alloc.created_by.username if alloc.created_by else 'Super Admin',
        'updated_by': alloc.updated_by.username if alloc.updated_by else None,
        'cancelled_by': alloc.cancelled_by.username if alloc.cancelled_by else None,
        'cancelled_at': alloc.cancelled_at.isoformat() if alloc.cancelled_at else None,
        'cancellation_reason': alloc.cancellation_reason or '',
        'created_at': alloc.created_at.isoformat() if alloc.created_at else None,
        'updated_at': alloc.updated_at.isoformat() if alloc.updated_at else None,
        'can_edit': alloc.status != 'cancelled',
        'can_cancel': alloc.status != 'cancelled',
    }


@api_view(['GET', 'POST'])
@permission_classes([IsSuperAdmin])
def token_allocation_timeline_view(request):
    """
    Timeline-based Token Allocation API:
    GET: Returns chronological list of token allocations (past, current, future)
         filtered by status, type, date range, search query, with summary stats.
    POST: Creates a new token allocation for current or future date/time.
    """
    kolkata_tz = ZoneInfo("Asia/Kolkata")
    now_kolkata = timezone.now().astimezone(kolkata_tz)
    now_date = now_kolkata.date()
    now_time = now_kolkata.time()

    if request.method == 'GET':
        search = (request.query_params.get('search') or '').strip().lower()
        status_filter = (request.query_params.get('status') or 'all').strip().lower()
        type_filter = (request.query_params.get('type') or 'all').strip().lower()
        nav_filter = (request.query_params.get('nav') or 'all').strip().lower()
        start_date_str = request.query_params.get('start_date')
        end_date_str = request.query_params.get('end_date')

        # Fetch all database allocation records
        shift_qs = []
        user_qs = TokenDistribution.objects.select_related(
            'user', 'diner__office', 'diner__entity', 'created_by'
        ).all().order_by('-allocation_date', '-allocation_time', '-id')
        entity_qs = []

        entries = []

        if type_filter in ['all', 'shift']:
            for s in shift_qs:
                entries.append(_build_timeline_entry_from_shift(s, now_date, now_time))

        if type_filter in ['all', 'user']:
            for u in user_qs:
                entries.append(_build_timeline_entry_from_user(u, now_date, now_time))

        if type_filter in ['all', 'entity']:
            for e in entity_qs:
                entries.append(_build_timeline_entry_from_entity(e, now_date, now_time))

        # Apply Nav filter (Upcoming / Current / Past)
        if nav_filter == 'upcoming':
            entries = [e for e in entries if e['status'] == 'upcoming']
        elif nav_filter == 'current':
            entries = [e for e in entries if e['status'] == 'active']
        elif nav_filter == 'past':
            entries = [e for e in entries if e['status'] in ['completed', 'cancelled']]

        # Apply Status filter
        if status_filter != 'all':
            entries = [e for e in entries if e['status'] == status_filter]

        # Apply Search filter
        if search:
            filtered = []
            for e in entries:
                t_name = (e.get('target_name') or '').lower()
                dept = (e.get('department') or '').lower()
                notes = (e.get('notes') or '').lower()
                u_det = e.get('user_details') or {}
                uname = (u_det.get('username') or '').lower()
                uid = (u_det.get('user_id') or '').lower()
                e_det = e.get('entity_details') or {}
                ename = (e_det.get('name') or '').lower()
                ecode = (e_det.get('code') or '').lower()
                if (search in t_name or search in dept or search in notes or
                    search in uname or search in uid or search in ename or search in ecode):
                    filtered.append(e)
            entries = filtered

        # Apply Date Range filters
        if start_date_str:
            try:
                s_dt = datetime.strptime(start_date_str.strip(), '%Y-%m-%d').date()
                entries = [e for e in entries if e.get('allocation_date') and datetime.strptime(e['allocation_date'], '%Y-%m-%d').date() >= s_dt]
            except Exception:
                pass

        if end_date_str:
            try:
                e_dt = datetime.strptime(end_date_str.strip(), '%Y-%m-%d').date()
                entries = [e for e in entries if e.get('allocation_date') and datetime.strptime(e['allocation_date'], '%Y-%m-%d').date() <= e_dt]
            except Exception:
                pass

        # Sort entries chronologically: descending by allocation_date and allocation_time
        def _sort_key(item):
            d_val = item.get('allocation_date') or '1970-01-01'
            t_val = item.get('allocation_time') or '00:00'
            return f"{d_val}T{t_val}"

        entries.sort(key=_sort_key, reverse=True)

        # Compute summary metrics across all unfiltered DB records
        all_shift_entries = [_build_timeline_entry_from_shift(s, now_date, now_time) for s in shift_qs]
        all_user_entries = [_build_timeline_entry_from_user(u, now_date, now_time) for u in user_qs]
        all_entity_entries = [_build_timeline_entry_from_entity(e, now_date, now_time) for e in entity_qs]
        all_entries = all_shift_entries + all_user_entries + all_entity_entries

        summary = {
            'total_allocations': len(all_entries),
            'upcoming_count': sum(1 for e in all_entries if e['status'] == 'upcoming'),
            'active_count': sum(1 for e in all_entries if e['status'] == 'active'),
            'completed_count': sum(1 for e in all_entries if e['status'] == 'completed'),
            'modified_count': sum(1 for e in all_entries if e['status'] == 'modified'),
            'cancelled_count': sum(1 for e in all_entries if e['status'] == 'cancelled'),
            'total_tokens_allocated': sum(e['total_quantity'] for e in all_entries if e['status'] != 'cancelled'),
        }

        # Available shifts with live eligible user counts & quota information
        setting = CanteenSetting.get_settings()
        available_shifts = []
        eligible_users = CafeteriaDiner.objects.filter(
            is_active=True,
            auth_user__is_active=True,
            auth_user__is_deleted=False,
        )
        shift_labels = dict(CustomUser.WORK_SHIFT_CHOICES)
        existing_shifts = eligible_users.values_list('work_shift', flat=True).distinct()
        for s_code in existing_shifts:
            if not s_code:
                continue
            s_label = f"{shift_labels.get(s_code, s_code.replace('_', ' ').title())} Shift"
            cnt = eligible_users.filter(work_shift=s_code).count()
            quota = getattr(setting, f'{s_code}_shift_policy_quota', 100)
            upcoming = None
            available_shifts.append({
                'id': s_code,
                'name': s_label,
                'user_count': cnt,
                'current_quota': quota,
                'upcoming_tokens': upcoming.tokens_per_user if upcoming else None,
                'upcoming_date': upcoming.allocation_date.isoformat() if (upcoming and upcoming.allocation_date) else None,
                'upcoming_time': _format_time_12h(upcoming.allocation_time) if (upcoming and upcoming.allocation_time) else None,
            })

        # Available entities with live headcounts
        available_entities = []
        for ent in Entity.objects.filter(is_active=True).select_related('office'):
            e_users = CafeteriaDiner.objects.filter(
                entity=ent,
                is_active=True,
                auth_user__is_active=True,
                auth_user__is_deleted=False,
            )
            available_entities.append({
                'id': ent.id,
                'name': ent.name,
                'code': ent.code,
                'office_id': ent.office_id,
                'office_name': ent.office.name if ent.office else '',
                'user_count': e_users.count(),
                'day_count': e_users.filter(work_shift='day').count(),
                'mid_count': e_users.filter(work_shift='mid').count(),
                'night_count': e_users.filter(work_shift='night').count(),
            })

        # Eligible individual users list
        eligible_users = list(
            CafeteriaDiner.objects.filter(
                is_active=True,
                auth_user__is_active=True,
                auth_user__is_deleted=False,
            )
            .select_related('auth_user')
            .order_by('work_shift', 'auth_user__username')
            .values(
                'id', 'auth_user_id', 'auth_user__username', 'badge_id',
                'work_shift', 'diner_type', 'monthly_tokens',
            )
        )
        for u in eligible_users:
            u['diner_id'] = u['id']
            u['id'] = u['auth_user_id']
            u['username'] = u['auth_user__username']
            u['user_id'] = u['badge_id']
            u['role'] = u['diner_type']
            u['name'] = u['username']

        return Response({
            'status': 'success',
            'timeline': entries,
            'summary': summary,
            'available_shifts': available_shifts,
            'available_entities': available_entities,
            'eligible_users': eligible_users,
        })

    # POST: Create a new token allocation
    alloc_type = (request.data.get('type') or 'shift').strip().lower()
    target = request.data.get('target')
    raw_date = request.data.get('allocation_date')
    raw_time = request.data.get('allocation_time') or '09:00'
    raw_tokens = request.data.get('tokens')
    notes = (request.data.get('notes') or '').strip()
    scope = (request.data.get('scope') or 'shifts').strip().lower()

    if alloc_type not in ['shift', 'user', 'entity', 'all_categories', 'all']:
        return Response({'error': 'Allocation type must be "all_categories", "shift", "user", or "entity".'}, status=status.HTTP_400_BAD_REQUEST)

    if not raw_date:
        return Response({'error': 'Allocation date is required.'}, status=status.HTTP_400_BAD_REQUEST)

    try:
        alloc_date = datetime.strptime(str(raw_date).strip(), '%Y-%m-%d').date()
    except (ValueError, TypeError):
        return Response({'error': 'Please provide a valid allocation date in YYYY-MM-DD format.'}, status=status.HTTP_400_BAD_REQUEST)

    # Date limits (must not be more than 1 year in past or 2 years in future)
    min_date = now_date - timedelta(days=365)
    max_date = now_date + timedelta(days=730)
    if alloc_date < min_date or alloc_date > max_date:
        return Response({
            'error': f'Allocation date must be between {min_date.isoformat()} and {max_date.isoformat()}.'
        }, status=status.HTTP_400_BAD_REQUEST)

    # Parse time
    alloc_time = _parse_time(raw_time) or time(9, 0)

    is_multi_category = (alloc_type in ['all_categories', 'all']) or (alloc_type == 'shift' and str(target or '').strip().lower() == 'all')

    tokens_by_shift = {}
    token_amount = 0

    if is_multi_category:
        if isinstance(raw_tokens, dict):
            for s in ['day', 'mid', 'night']:
                val = raw_tokens.get(s, raw_tokens.get(f'{s}_shift'))
                try:
                    s_amt = int(val)
                    if s_amt <= 0 or s_amt > 10000:
                        return Response({'error': f'Token quantity for {s.capitalize()} Shift must be between 1 and 10,000.'}, status=status.HTTP_400_BAD_REQUEST)
                    tokens_by_shift[s] = s_amt
                except (ValueError, TypeError):
                    return Response({'error': f'Please enter a valid numeric token quantity for {s.capitalize()} Shift.'}, status=status.HTTP_400_BAD_REQUEST)
        else:
            try:
                shared_amt = int(raw_tokens)
                if shared_amt <= 0 or shared_amt > 10000:
                    return Response({'error': 'Token quantity must be between 1 and 10,000.'}, status=status.HTTP_400_BAD_REQUEST)
                tokens_by_shift = {s: shared_amt for s in ['day', 'mid', 'night']}
            except (ValueError, TypeError):
                return Response({'error': 'Please enter a valid numeric token quantity.'}, status=status.HTTP_400_BAD_REQUEST)
    else:
        try:
            token_amount = int(raw_tokens)
            if token_amount <= 0:
                return Response({'error': 'Token quantity must be greater than zero.'}, status=status.HTTP_400_BAD_REQUEST)
            if token_amount > 10000:
                return Response({'error': 'Token quantity cannot exceed 10,000 tokens per allocation.'}, status=status.HTTP_400_BAD_REQUEST)
        except (ValueError, TypeError):
            return Response({'error': 'Please enter a valid numeric token quantity.'}, status=status.HTTP_400_BAD_REQUEST)

    is_future = (alloc_date > now_date) or (alloc_date == now_date and alloc_time > now_time)
    initial_status = 'upcoming' if is_future else ('active' if alloc_date == now_date else 'completed')
    cycle_start = get_current_cycle_start(alloc_date)

    with transaction.atomic():
        if is_multi_category:
            created_entries = []
            target_scope = scope if alloc_type in ['all_categories', 'all'] else 'shifts'

            # 1. Shift Categories
            if target_scope in ['shifts', 'all']:
                for s in ['day', 'mid', 'night']:
                    s_tokens = tokens_by_shift[s]
                    diners = CafeteriaDiner.objects.filter(
                        work_shift=s,
                        is_active=True,
                        auth_user__is_active=True,
                        auth_user__is_deleted=False,
                    ).select_related('auth_user')
                    conflict = TokenDistribution.objects.filter(
                        diner__in=diners,
                        allocation_date=alloc_date,
                        allocation_time=alloc_time,
                        status__in=['upcoming', 'active', 'completed', 'modified'],
                    ).exists()
                    if conflict:
                        return Response({
                            'error': f"An allocation for {s.capitalize()} Shift is already scheduled on {alloc_date} at {_format_time_12h(alloc_time)}. Please choose a different time or edit the existing allocation."
                        }, status=status.HTTP_400_BAD_REQUEST)

                    if not is_future:
                        diners = diners.select_for_update()
                    for diner in diners:
                        user = diner.auth_user
                        distribution, _ = TokenDistribution.objects.update_or_create(
                            diner=diner,
                            allocation_month=cycle_start,
                            defaults={
                                'user': user,
                                'tokens_allocated': s_tokens,
                                'allocation_date': alloc_date,
                                'allocation_time': alloc_time,
                                'status': initial_status,
                                'created_by': request.user,
                                'notes': f"Direct credit from {s.capitalize()} shift allocation"
                            }
                        )
                        created_entries.append(_build_timeline_entry_from_user(distribution, now_date, now_time))
                        if not is_future:
                            FinancialTransaction.objects.create(
                                user=user,
                                diner=diner,
                                transaction_type='manual_payment',
                                amount_tokens=s_tokens,
                                amount_inr=s_tokens,
                                payment_method='token_transfer',
                                payment_reference=f"TIMELINE-{distribution.id}-{user.id}",
                                notes=f"Timeline token allocation ({s.capitalize()} Shift) on {alloc_date} by {request.user.username}",
                                created_by=request.user
                            )
                            diner.monthly_tokens = s_tokens
                            diner.last_token_reset = cycle_start
                            diner.save(update_fields=['monthly_tokens', 'last_token_reset'])

                    log_system_activity(request.user, 'token_allocation', 'Timeline allocation', metadata={})

            # 2. Entity Categories (if scope is 'entities' or 'all')
            if target_scope in ['entities', 'all']:
                active_entities = Entity.objects.filter(is_active=True).select_related('office')
                for ent in active_entities:
                    for s in ['day', 'mid', 'night']:
                        s_tokens = tokens_by_shift[s]
                        ent_diners = CafeteriaDiner.objects.filter(
                            entity=ent,
                            work_shift=s,
                            is_active=True,
                            auth_user__is_active=True,
                            auth_user__is_deleted=False,
                        ).select_related('auth_user')
                        conflict = TokenDistribution.objects.filter(
                            diner__in=ent_diners,
                            allocation_date=alloc_date,
                            allocation_time=alloc_time,
                            status__in=['upcoming', 'active', 'completed', 'modified'],
                        ).exists()
                        if conflict:
                            return Response({
                                'error': f"An allocation for {ent.name} ({s.capitalize()} Shift) is already scheduled on {alloc_date} at {_format_time_12h(alloc_time)}."
                            }, status=status.HTTP_400_BAD_REQUEST)

                        if not is_future:
                            ent_diners = ent_diners.select_for_update()
                        for diner in ent_diners:
                            user = diner.auth_user
                            distribution, _ = TokenDistribution.objects.update_or_create(
                                diner=diner,
                                allocation_month=cycle_start,
                                defaults={
                                    'user': user,
                                    'tokens_allocated': s_tokens,
                                    'allocation_date': alloc_date,
                                    'allocation_time': alloc_time,
                                    'status': initial_status,
                                    'created_by': request.user,
                                    'notes': f"Direct credit from entity {ent.name} ({s.capitalize()} Shift) allocation"
                                }
                            )
                            created_entries.append(_build_timeline_entry_from_user(distribution, now_date, now_time))
                            if not is_future:
                                FinancialTransaction.objects.create(
                                    user=user,
                                    diner=diner,
                                    transaction_type='manual_payment',
                                    amount_tokens=s_tokens,
                                    amount_inr=s_tokens,
                                    payment_method='token_transfer',
                                    payment_reference=f"TIMELINE-ENT-{distribution.id}-{user.id}",
                                    notes=f"Timeline entity token allocation ({ent.name} · {s.capitalize()} Shift) on {alloc_date} by {request.user.username}",
                                    created_by=request.user
                                )
                                diner.monthly_tokens = s_tokens
                                diner.last_token_reset = cycle_start
                                diner.save(update_fields=['monthly_tokens', 'last_token_reset'])

            return Response({
                'status': 'success',
                'message': f"Token allocation successfully scheduled for all categories on {alloc_date}.",
                'created': created_entries[0] if len(created_entries) == 1 else created_entries
            }, status=status.HTTP_201_CREATED)

        elif alloc_type == 'shift':
            target_str = str(target or '').strip().lower()
            if target_str not in ['day', 'mid', 'night']:
                return Response({'error': 'Shift must be "day", "mid", or "night".'}, status=status.HTTP_400_BAD_REQUEST)

            # Duplicate conflict check on exact date, time and active/upcoming status
            diners = CafeteriaDiner.objects.filter(
                work_shift=target_str,
                is_active=True,
                auth_user__is_active=True,
                auth_user__is_deleted=False,
            ).select_related('auth_user')
            conflict = TokenDistribution.objects.filter(
                diner__in=diners,
                allocation_date=alloc_date,
                allocation_time=alloc_time,
                status__in=['upcoming', 'active', 'completed', 'modified'],
            ).exists()
            if conflict:
                return Response({
                    'error': f"An allocation for {target_str.capitalize()} Shift is already scheduled on {alloc_date} at {_format_time_12h(alloc_time)}. Please choose a different time or edit the existing allocation."
                }, status=status.HTTP_400_BAD_REQUEST)

            if not is_future:
                diners = diners.select_for_update()
            created_entries = []
            for diner in diners:
                user = diner.auth_user
                distribution, _ = TokenDistribution.objects.update_or_create(
                    diner=diner,
                    allocation_month=cycle_start,
                    defaults={
                        'user': user,
                        'tokens_allocated': token_amount,
                        'allocation_date': alloc_date,
                        'allocation_time': alloc_time,
                        'status': initial_status,
                        'created_by': request.user,
                        'notes': f"Direct credit from {target_str.capitalize()} shift allocation"
                    }
                )
                created_entries.append(_build_timeline_entry_from_user(distribution, now_date, now_time))
                if not is_future:
                    FinancialTransaction.objects.create(
                        user=user,
                        diner=diner,
                        transaction_type='manual_payment',
                        amount_tokens=token_amount,
                        amount_inr=token_amount,
                        payment_method='token_transfer',
                        payment_reference=f"TIMELINE-{distribution.id}-{user.id}",
                        notes=f"Timeline token allocation ({target_str.capitalize()} Shift) on {alloc_date} by {request.user.username}",
                        created_by=request.user
                    )
                    diner.monthly_tokens = token_amount
                    diner.last_token_reset = cycle_start
                    diner.save(update_fields=['monthly_tokens', 'last_token_reset'])

            log_system_activity(request.user, 'token_allocation', 'Timeline allocation', metadata={})

            created_entry = created_entries[0] if len(created_entries) == 1 else created_entries

            return Response({
                'status': 'success',
                'message': f"Token allocation successfully scheduled for {target_str.capitalize()} shift on {alloc_date}.",
                'created': created_entry
            }, status=status.HTTP_201_CREATED)

        elif alloc_type == 'entity':
            if not target:
                return Response({'error': 'Please select an entity.'}, status=status.HTTP_400_BAD_REQUEST)
            try:
                target_entity = Entity.objects.filter(id=int(target), is_active=True).first()
            except (ValueError, TypeError):
                target_entity = None
            if not target_entity:
                return Response({'error': 'Target entity not found or is inactive.'}, status=status.HTTP_400_BAD_REQUEST)

            target_shift = (request.data.get('shift') or '').strip().lower().replace('_shift', '')
            if target_shift not in ['day', 'mid', 'night']:
                return Response({'error': 'Shift is required and must be "day", "mid", or "night".'}, status=status.HTTP_400_BAD_REQUEST)

            # Duplicate conflict check
            diners = CafeteriaDiner.objects.filter(
                entity=target_entity,
                work_shift=target_shift,
                is_active=True,
                auth_user__is_active=True,
                auth_user__is_deleted=False,
            ).select_related('auth_user')
            conflict = TokenDistribution.objects.filter(
                diner__in=diners,
                allocation_date=alloc_date,
                allocation_time=alloc_time,
                status__in=['upcoming', 'active', 'completed', 'modified'],
            ).exists()
            if conflict:
                return Response({
                    'error': f"An allocation for {target_entity.name} ({target_shift.capitalize()} Shift) is already scheduled on {alloc_date} at {_format_time_12h(alloc_time)}."
                }, status=status.HTTP_400_BAD_REQUEST)

            if not is_future:
                diners = diners.select_for_update()
            created_entries = []
            for diner in diners:
                user = diner.auth_user
                distribution, _ = TokenDistribution.objects.update_or_create(
                    diner=diner,
                    allocation_month=cycle_start,
                    defaults={
                        'user': user,
                        'tokens_allocated': token_amount,
                        'allocation_date': alloc_date,
                        'allocation_time': alloc_time,
                        'status': initial_status,
                        'created_by': request.user,
                        'notes': f"Direct credit from entity {target_entity.name} ({target_shift.capitalize()} Shift) allocation"
                    }
                )
                created_entries.append(_build_timeline_entry_from_user(distribution, now_date, now_time))
                if not is_future:
                    FinancialTransaction.objects.create(
                        user=user,
                        diner=diner,
                        transaction_type='manual_payment',
                        amount_tokens=token_amount,
                        amount_inr=token_amount,
                        payment_method='token_transfer',
                        payment_reference=f"TIMELINE-ENTITY-{distribution.id}-{user.id}",
                        notes=f"Timeline entity token allocation ({target_entity.name} · {target_shift.capitalize()} Shift) on {alloc_date} by {request.user.username}",
                        created_by=request.user
                    )
                    diner.monthly_tokens = token_amount
                    diner.last_token_reset = cycle_start
                    diner.save(update_fields=['monthly_tokens', 'last_token_reset'])

            log_system_activity(request.user, 'token_allocation', 'Timeline allocation', metadata={})

            return Response({
                'status': 'success',
                'message': f"Token allocation successfully scheduled for {target_entity.name} ({target_shift.capitalize()} Shift) on {alloc_date}.",
                'created': created_entries[0] if len(created_entries) == 1 else created_entries
            }, status=status.HTTP_201_CREATED)

        else:
            # User allocation
            if not target:
                return Response({'error': 'Please select a diner to allocate tokens to.'}, status=status.HTTP_400_BAD_REQUEST)

            target_diner = CafeteriaDiner.objects.select_for_update().select_related('auth_user').filter(
                auth_user_id=target,
                is_active=True,
                auth_user__is_deleted=False,
            ).first()
            if not target_diner:
                return Response({'error': 'Target diner account not found or is inactive.'}, status=status.HTTP_400_BAD_REQUEST)
            target_user = target_diner.auth_user

            # Duplicate conflict check
            conflict = TokenDistribution.objects.filter(
                diner=target_diner,
                allocation_date=alloc_date,
                allocation_time=alloc_time,
                status__in=['upcoming', 'active', 'completed', 'modified']
            ).first()
            if conflict:
                return Response({
                    'error': f"An allocation for diner {target_user.get_full_name() or target_user.username} is already scheduled on {alloc_date} at {_format_time_12h(alloc_time)}."
                }, status=status.HTTP_400_BAD_REQUEST)

            dist_obj = TokenDistribution.objects.create(
                user=target_user,
                diner=target_diner,
                tokens_allocated=token_amount,
                allocation_month=cycle_start,
                allocation_date=alloc_date,
                allocation_time=alloc_time,
                status=initial_status,
                notes=notes,
                created_by=request.user
            )

            if not is_future:
                FinancialTransaction.objects.create(
                    user=target_user,
                    diner=target_diner,
                    transaction_type='manual_payment',
                    amount_tokens=token_amount,
                    amount_inr=token_amount,
                    payment_method='token_transfer',
                    payment_reference=f"TIMELINE-USER-{dist_obj.id}",
                    notes=f"Timeline individual token allocation on {alloc_date} by {request.user.username}",
                    created_by=request.user
                )
                target_diner.monthly_tokens = token_amount
                target_diner.last_token_reset = cycle_start
                target_diner.save(update_fields=['monthly_tokens', 'last_token_reset'])

            log_system_activity(request.user, 'token_allocation', 'Timeline allocation', metadata={})

            return Response({
                'status': 'success',
                'message': f"Token allocation successfully scheduled for {target_user.get_full_name() or target_user.username} on {alloc_date}.",
                'created': _build_timeline_entry_from_user(dist_obj, now_date, now_time)
            }, status=status.HTTP_201_CREATED)


@api_view(['GET', 'PUT', 'PATCH'])
@permission_classes([IsSuperAdmin])
def token_allocation_timeline_detail_view(request, allocation_id):
    """
    GET: Return prefilled database values of an allocation for the edit modal.
    PUT/PATCH: Update allocation date, time, quantity, or notes.
    """
    kolkata_tz = ZoneInfo("Asia/Kolkata")
    now_kolkata = timezone.now().astimezone(kolkata_tz)
    now_date = now_kolkata.date()
    now_time = now_kolkata.time()

    is_shift = allocation_id.startswith('shift-')
    is_user = allocation_id.startswith('user-')
    is_entity = allocation_id.startswith('entity-')

    if not is_shift and not is_user and not is_entity:
        return Response({'error': 'Invalid allocation ID format.'}, status=status.HTTP_400_BAD_REQUEST)

    try:
        pk = int(allocation_id.split('-')[1])
    except (IndexError, ValueError):
        return Response({'error': 'Invalid allocation ID.'}, status=status.HTTP_400_BAD_REQUEST)

    alloc = TokenDistribution.objects.select_related('user', 'diner__office', 'diner__entity').filter(pk=pk).first()
    if not alloc:
        return Response({'error': 'Token allocation not found.'}, status=status.HTTP_404_NOT_FOUND)

    if request.method == 'GET':
        entry = _build_timeline_entry_from_user(alloc, now_date, now_time)
        return Response({'status': 'success', 'allocation': entry})

    # PUT/PATCH: Update allocation
    if alloc.status == 'cancelled':
        return Response({'error': 'Cannot edit a cancelled token allocation.'}, status=status.HTTP_400_BAD_REQUEST)

    raw_date = request.data.get('allocation_date')
    raw_time = request.data.get('allocation_time')
    raw_tokens = request.data.get('tokens')
    notes = request.data.get('notes')

    if raw_date:
        try:
            alloc_date = datetime.strptime(str(raw_date).strip(), '%Y-%m-%d').date()
            alloc.allocation_date = alloc_date
        except (ValueError, TypeError):
            return Response({'error': 'Invalid allocation date format (YYYY-MM-DD required).'}, status=status.HTTP_400_BAD_REQUEST)

    if raw_time:
        parsed_time = _parse_time(raw_time)
        if parsed_time:
            alloc.allocation_time = parsed_time

    if raw_tokens is not None:
        try:
            tok = int(raw_tokens)
            if tok <= 0 or tok > 10000:
                return Response({'error': 'Tokens must be between 1 and 10,000.'}, status=status.HTTP_400_BAD_REQUEST)
            alloc.tokens_allocated = tok
        except (ValueError, TypeError):
            return Response({'error': 'Invalid numeric token quantity.'}, status=status.HTTP_400_BAD_REQUEST)

    if notes is not None:
        alloc.notes = str(notes).strip()

    alloc.updated_by = request.user
    alloc.status = 'modified'

    with transaction.atomic():
        alloc.save()

        # If allocation is already active/completed, update diner wallet
        if alloc.diner_id:
            diner = CafeteriaDiner.objects.select_for_update().get(pk=alloc.diner_id)
            diner.monthly_tokens = alloc.tokens_allocated
            diner.save(update_fields=['monthly_tokens'])

    updated_entry = _build_timeline_entry_from_user(alloc, now_date, now_time)

    return Response({
        'status': 'success',
        'message': 'Allocation successfully updated.',
        'allocation': updated_entry
    })


@api_view(['POST'])
@permission_classes([IsSuperAdmin])
def token_allocation_timeline_cancel_view(request, allocation_id):
    """
    Cancel an allocation:
    Marks status as cancelled with reason and audit trail.
    If tokens were already distributed to wallets, safely refunds/reverses tokens.
    """
    kolkata_tz = ZoneInfo("Asia/Kolkata")
    now_kolkata = timezone.now().astimezone(kolkata_tz)
    now_date = now_kolkata.date()
    now_time = now_kolkata.time()

    is_shift = allocation_id.startswith('shift-')
    is_user = allocation_id.startswith('user-')
    is_entity = allocation_id.startswith('entity-')

    if not is_shift and not is_user and not is_entity:
        return Response({'error': 'Invalid allocation ID format.'}, status=status.HTTP_400_BAD_REQUEST)

    try:
        pk = int(allocation_id.split('-')[1])
    except (IndexError, ValueError):
        return Response({'error': 'Invalid allocation ID.'}, status=status.HTTP_400_BAD_REQUEST)

    reason = (request.data.get('reason') or 'Cancelled by Administrator').strip()

    alloc = TokenDistribution.objects.select_related('user', 'diner').filter(pk=pk).first()
    if not alloc:
        return Response({'error': 'Token allocation not found.'}, status=status.HTTP_404_NOT_FOUND)

    if alloc.status == 'cancelled':
        return Response({'error': 'This allocation is already cancelled.'}, status=status.HTTP_400_BAD_REQUEST)

    with transaction.atomic():
        alloc.status = 'cancelled'
        alloc.cancelled_by = request.user
        alloc.cancelled_at = timezone.now()
        alloc.cancellation_reason = reason
        alloc.save(update_fields=['status', 'cancelled_by', 'cancelled_at', 'cancellation_reason'])

        # If allocation was active/completed, reverse tokens safely
        if alloc.diner_id:
            diner = CafeteriaDiner.objects.select_for_update().get(pk=alloc.diner_id)
            rev_amount = min(diner.monthly_tokens, alloc.tokens_allocated)
            diner.monthly_tokens = max(0, diner.monthly_tokens - rev_amount)
            diner.save(update_fields=['monthly_tokens'])

            FinancialTransaction.objects.create(
                user=diner.auth_user,
                diner=diner,
                transaction_type='adjustment',
                amount_tokens=rev_amount,
                amount_inr=rev_amount,
                payment_method='token_transfer',
                payment_reference=f"CANCEL-{allocation_id}",
                notes=f"Reversal due to cancelled allocation {allocation_id} ({reason}) by {request.user.username}",
                created_by=request.user
            )

    log_system_activity(request.user, 'token_allocation', 'Timeline allocation', metadata={})

    cancelled_entry = _build_timeline_entry_from_user(alloc, now_date, now_time)

    return Response({
        'status': 'success',
        'message': 'Allocation successfully cancelled.',
        'allocation': cancelled_entry
    })



@api_view(['GET'])
@permission_classes([IsFinanceOrSuperAdmin])
def finance_overview_view(request):
    month = request.query_params.get('month')
    office_id = resolve_scoped_office_id(request)
    qs_orders = Order.objects.filter(status__in=['approved', 'completed'])
    if office_id is not None:
        qs_orders = qs_orders.filter(office_id=office_id)
    if month:
        try:
            year, month_num = month.split('-')
            qs_orders = qs_orders.filter(created_at__year=year, created_at__month=month_num)
        except ValueError:
            return Response({'detail': 'Invalid month format. Use YYYY-MM.'}, status=status.HTTP_400_BAD_REQUEST)

    total_revenue_tokens = int(qs_orders.aggregate(total=Coalesce(Sum('total_tokens'), 0))['total'])
    total_revenue_inr = qs_orders.aggregate(total=Coalesce(Sum('total_amount_inr'), Decimal('0.00')))['total'] or Decimal('0.00')
    total_fulfilled_orders = qs_orders.count()

    revenue_by_office = []
    offices = Office.objects.filter(is_active=True)
    if office_id is not None:
        offices = offices.filter(id=office_id)
    for off in offices:
        office_orders = qs_orders.filter(office=off)
        order_count = office_orders.count()
        if order_count == 0:
            continue
        revenue_by_office.append({
            'office_name': off.name,
            'orders_count': order_count,
            'tokens_earned': int(office_orders.aggregate(total=Coalesce(Sum('total_tokens'), 0))['total']),
            'inr_earned': str(office_orders.aggregate(total=Coalesce(Sum('total_amount_inr'), Decimal('0.00')))['total'] or Decimal('0.00')),
        })

    token_breakdown = []
    total_users_allocated = 0
    total_base_tokens = 0
    total_top_up_tokens = 0
    distributions = TokenDistribution.objects.filter(status='completed').select_related(
        'user', 'diner__office', 'diner__entity'
    )
    if office_id is not None:
        distributions = distributions.filter(diner__office_id=office_id)
    for obj in distributions:
        if month:
            try:
                year, month_num = month.split('-')
                if obj.allocation_month.year != int(year) or obj.allocation_month.month != int(month_num):
                    continue
            except ValueError:
                pass
        diner = obj.diner
        if not diner:
            continue
        total_users_allocated += 1
        total_base_tokens += obj.base_allocated_tokens or 0
        total_top_up_tokens += obj.top_up_tokens or 0
        token_breakdown.append({
            'office': diner.office.name if diner.office else '',
            'entity': diner.entity.name if diner.entity else '',
            'shift': str(diner.work_shift or 'day').capitalize(),
            'users_count': 1,
            'base_tokens': obj.base_allocated_tokens or 0,
            'top_up_tokens': obj.top_up_tokens or 0,
            'total_tokens': obj.total_tokens or 0,
        })

    pending_approval_claims = GroceryClaimRequest.objects.filter(status__in=['pending', 'pending_admin'])
    approved_claims = GroceryClaimRequest.objects.filter(status='approved')
    settled_claims = GroceryClaimRequest.objects.filter(status='paid')
    if office_id is not None:
        pending_approval_claims = pending_approval_claims.filter(office_id=office_id)
        approved_claims = approved_claims.filter(office_id=office_id)
        settled_claims = settled_claims.filter(office_id=office_id)

    pending_claims_count = pending_approval_claims.count()
    pending_claims_amount = pending_approval_claims.aggregate(total=Coalesce(Sum('total_amount_inr'), Decimal('0.00')))['total'] or Decimal('0.00')

    approved_claims_count = approved_claims.count()
    approved_claims_amount = approved_claims.aggregate(total=Coalesce(Sum('total_amount_inr'), Decimal('0.00')))['total'] or Decimal('0.00')

    settled_claims_count = settled_claims.count()
    settled_claims_amount = settled_claims.aggregate(total=Coalesce(Sum('total_amount_inr'), Decimal('0.00')))['total'] or Decimal('0.00')

    return Response({
        'total_revenue_tokens': total_revenue_tokens,
        'total_revenue_inr': str(total_revenue_inr),
        'total_token_spend': total_revenue_tokens,
        'total_fulfilled_orders': total_fulfilled_orders,
        'revenue_by_office': revenue_by_office,
        'token_distribution_breakdown': token_breakdown,
        'total_users_allocated': total_users_allocated,
        'total_base_tokens': total_base_tokens,
        'total_top_up_tokens': total_top_up_tokens,
        'grand_total_tokens': total_base_tokens + total_top_up_tokens,
        'pending_claims_count': pending_claims_count,
        'pending_claims_amount': str(pending_claims_amount),
        'approved_claims_count': approved_claims_count,
        'approved_claims_amount': str(approved_claims_amount),
        'paid_claims_count': settled_claims_count,
        'paid_claims_amount': str(settled_claims_amount),
        # Backwards-compatible aliases
        'pending_payout_count': approved_claims_count,
        'pending_payout_inr': str(approved_claims_amount),
        'settled_claims_count': settled_claims_count,
        'settled_claims_inr': str(settled_claims_amount),
    })


@api_view(['GET'])
@permission_classes([IsFinanceOrSuperAdmin])
def finance_activities_view(request):
    queryset = SystemActivityLog.objects.select_related('actor').filter(actor_role__in=['admin', 'super_admin', 'staff_admin'])
    office_id = resolve_scoped_office_id(request)
    if office_id is not None:
        queryset = queryset.filter(actor__office_id=office_id)
    role = request.query_params.get('role')
    category = request.query_params.get('category')
    search = request.query_params.get('search')
    if role:
        queryset = queryset.filter(actor_role=role)
    if category:
        queryset = queryset.filter(action_category=category)
    if search:
        queryset = queryset.filter(Q(description__icontains=search) | Q(metadata__icontains=search))
    queryset = queryset.order_by('-created_at')
    page = self if False else None
    serializer = SystemActivityLogSerializer(queryset, many=True, context={'request': request})
    return Response(serializer.data)


# Dashboard views
@api_view(['GET'])
@permission_classes([IsAdminOrSuperAdmin])
def get_dashboard_stats(request):
    """Get statistics for the admin dashboard with token allocation cycle revenue"""
    try:
        office_id = resolve_scoped_office_id(request)

        def scoped_users(queryset):
            return queryset if office_id is None else queryset.filter(office_id=office_id)

        def scoped_orders(queryset):
            return queryset if office_id is None else queryset.filter(office_id=office_id)

        def scoped_menu(queryset):
            return queryset if office_id is None else queryset.filter(office_id=office_id)

        def scoped_distributions(queryset):
            return queryset if office_id is None else queryset.filter(diner__office_id=office_id)

        def scoped_diners(queryset):
            return queryset if office_id is None else queryset.filter(office_id=office_id)

        kolkata_tz = ZoneInfo("Asia/Kolkata")
        now_kolkata = timezone.now().astimezone(kolkata_tz)
        today = now_kolkata.date()
        now_dt = now_kolkata
        yesterday = today - timedelta(days=1)
        last_month = now_dt - timedelta(days=30)
        cycle_info = get_billing_cycle_dates(today)

        # Multi-threaded query tasks for dashboard analytics
        def _fetch_user_stats():
            try:
                operations_users = CustomUser.objects.exclude(
                    role__in=['employee', 'intern', 'guest']
                )
                all_diners = scoped_diners(CafeteriaDiner.objects.filter(auth_user__is_deleted=False))
                tot_users = scoped_users(operations_users.filter(is_deleted=False)).count() + all_diners.count()
                all_users = scoped_users(operations_users).count() + all_diners.count()
                active_offices = Office.objects.filter(is_active=True)
                if office_id is not None:
                    active_offices = active_offices.filter(pk=office_id)
                active_offices_cnt = active_offices.count()
                prev_operations = scoped_users(
                    operations_users.filter(date_joined__lt=last_month)
                ).count()
                prev_diners = scoped_diners(
                    CafeteriaDiner.objects.filter(
                        auth_user__is_deleted=False,
                        auth_user__date_joined__lt=last_month,
                    )
                ).count()
                prev_users = prev_operations + prev_diners
                u_growth = ((all_users - prev_users) / prev_users * 100) if prev_users > 0 else 0

                s_employees = list(all_diners.filter(diner_type__in=['employee', 'intern']).values('work_shift').annotate(count=Count('id')))
                s_guests = list(all_diners.filter(diner_type='guest').values('work_shift').annotate(count=Count('id')))
                t_staff = scoped_users(CustomUser.objects.filter(role='staff', is_deleted=False)).count()
                t_guests = all_diners.filter(diner_type='guest').count()
                t_employees = all_diners.filter(diner_type__in=['employee', 'intern']).count()

                s_data = {
                    'employees': {item['work_shift']: item['count'] for item in s_employees if item.get('work_shift')},
                    'guests': {item['work_shift']: item['count'] for item in s_guests if item.get('work_shift')}
                }
                for sh in ['day', 'mid', 'night']:
                    s_data['employees'].setdefault(sh, 0)
                    s_data['guests'].setdefault(sh, 0)

                return {
                    'total_users': tot_users,
                    'totalUsers': tot_users,
                    'active_offices': active_offices_cnt,
                    'activeOffices': active_offices_cnt,
                    'totalEmployees': t_employees,
                    'totalStaff': t_staff,
                    'totalGuests': t_guests,
                    'userGrowth': round(u_growth, 1),
                    'shiftData': s_data
                }
            finally:
                if not connection.in_atomic_block:
                    connection.close()

        def _fetch_menu_stats():
            try:
                tot_items = scoped_menu(MenuItem.objects.all()).count()
                avail_items = scoped_menu(MenuItem.objects.filter(is_available=True)).count()
                new_week = scoped_menu(MenuItem.objects.filter(created_at__gte=now_dt - timedelta(days=7))).count()
                return {
                    'totalMenuItems': tot_items,
                    'availableMenuItems': avail_items,
                    'newItemsThisWeek': new_week
                }
            finally:
                if not connection.in_atomic_block:
                    connection.close()

        def _fetch_revenue_stats():
            try:
                tot_orders_cnt = scoped_orders(Order.objects.all()).count()
                pending_cnt = scoped_orders(Order.objects.filter(status='pending')).count()
                completed_cnt = scoped_orders(Order.objects.filter(status__in=['approved', 'completed'])).count()

                rev_orders = scoped_orders(Order.objects.filter(status__in=['approved', 'completed']))
                tot_rev_tokens = rev_orders.aggregate(total=Coalesce(Sum('total_tokens'), 0))['total']
                tot_rev_inr = rev_orders.aggregate(total=Coalesce(Sum('total_amount_inr'), Decimal('0.00')))['total']

                todays_orders_all = scoped_orders(Order.objects.filter(created_at__date=today))
                todays_orders_count = todays_orders_all.count()
                todays_orders = todays_orders_all.filter(status__in=['approved', 'completed'])
                todays_rev = todays_orders.aggregate(total=Sum('total_tokens'))['total'] or 0

                yesterdays_orders = scoped_orders(Order.objects.filter(created_at__date=yesterday, status__in=['approved', 'completed']))
                yesterdays_rev = yesterdays_orders.aggregate(total=Sum('total_tokens'))['total'] or 0
                rev_change = ((todays_rev - yesterdays_rev) / yesterdays_rev * 100) if yesterdays_rev > 0 else 0

                yest_pending = scoped_orders(Order.objects.filter(created_at__date=yesterday, status='pending')).count()
                pending_chg = pending_cnt - yest_pending

                return {
                    'total_orders': tot_orders_cnt,
                    'totalOrders': tot_orders_cnt,
                    'pending_orders': pending_cnt,
                    'pendingOrders': pending_cnt,
                    'completed_orders': completed_cnt,
                    'completedOrders': completed_cnt,
                    'total_revenue_tokens': int(tot_rev_tokens),
                    'totalRevenueTokens': int(tot_rev_tokens),
                    'total_revenue_inr': float(tot_rev_inr),
                    'totalRevenueInr': float(tot_rev_inr),
                    'todaysRevenue': float(todays_rev),
                    'todaysOrders': todays_orders_count,
                    'revenueChange': round(float(rev_change), 1),
                    'pendingChange': pending_chg
                }
            except Exception:
                return {
                    'total_orders': scoped_orders(Order.objects.all()).count(),
                    'totalOrders': scoped_orders(Order.objects.all()).count(),
                    'pending_orders': scoped_orders(Order.objects.filter(status='pending')).count(),
                    'pendingOrders': scoped_orders(Order.objects.filter(status='pending')).count(),
                    'completed_orders': scoped_orders(Order.objects.filter(status__in=['approved', 'completed'])).count(),
                    'completedOrders': scoped_orders(Order.objects.filter(status__in=['approved', 'completed'])).count(),
                    'total_revenue_tokens': 0,
                    'totalRevenueTokens': 0,
                    'total_revenue_inr': 0.0,
                    'totalRevenueInr': 0.0,
                    'todaysRevenue': 0.0,
                    'todaysOrders': 0,
                    'revenueChange': 0.0,
                    'pendingChange': 0
                }
            finally:
                if not connection.in_atomic_block:
                    connection.close()

        def _fetch_cycle_stats():
            try:
                c_start = cycle_info['cycle_start']
                c_end = cycle_info['cycle_end']
                next_alloc = cycle_info['next_allocation_date']
                last_alloc_date = cycle_info.get('last_token_allocated_date')
                has_past = cycle_info.get('has_past_reset', False)

                c_orders = scoped_orders(Order.objects.filter(
                    created_at__date__gte=c_start,
                    created_at__date__lte=today,
                    status__in=['approved', 'completed']
                ))
                c_rev_tokens = c_orders.aggregate(total=Sum('total_tokens'))['total'] or 0
                c_orders_count = c_orders.count()

                p_cycle_start = cycle_info['prev_cycle_start']
                if p_cycle_start:
                    p_comp_end = p_cycle_start + timedelta(days=cycle_info['days_elapsed'] - 1)
                    p_cycle_orders = scoped_orders(Order.objects.filter(
                        created_at__date__gte=p_cycle_start,
                        created_at__date__lte=p_comp_end,
                        status__in=['approved', 'completed']
                    ))
                    p_cycle_rev = p_cycle_orders.aggregate(total=Sum('total_tokens'))['total'] or 0
                else:
                    p_cycle_rev = 0
                c_rev_change = ((c_rev_tokens - p_cycle_rev) / p_cycle_rev * 100) if p_cycle_rev > 0 else 0

                # Actual credited tokens for this cycle
                c_tokens_alloc = scoped_distributions(TokenDistribution.objects.filter(
                    allocation_month=c_start
                )).aggregate(total=Sum('tokens_allocated'))['total'] or 0
                completed_batches = MonthlyAllocationSchedule.objects.filter(cycle_month=c_start, status='completed')
                if office_id is not None:
                    completed_batches = completed_batches.filter(office_id=office_id)
                batch_alloc = completed_batches.aggregate(total=Sum('total_tokens_allocated'))['total'] or 0
                if c_tokens_alloc == 0 and batch_alloc > 0:
                    c_tokens_alloc = batch_alloc

                # Proposed tokens based on policy quotas
                proposed_tokens_alloc = 0
                active_diners = scoped_diners(CafeteriaDiner.objects.filter(
                    is_active=True,
                    auth_user__is_active=True,
                    auth_user__is_deleted=False,
                ))
                for diner in active_diners:
                    sh = (diner.work_shift or 'day').replace('_shift', '')
                    proposed_tokens_alloc += get_shift_monthly_quota(sh, c_start)

                # Current spendable balance
                c_tokens_rem = active_diners.aggregate(total=Sum('monthly_tokens'))['total'] or 0

                # Previous cycle metrics
                past_metrics = get_past_cycle_token_metrics(today, office_id=office_id)
                past_spent = past_metrics.get('past_total_spent', 0)
                past_allocated = past_metrics.get('past_total_allocated', 0)
                past_unused = past_metrics.get('current_unused_total', 0)

                daily_burn = round(c_rev_tokens / max(1, cycle_info['days_elapsed']), 1)
                proj_rev = round(daily_burn * cycle_info['total_days'])
                # If tokens allocated > 0, utilization against actual; otherwise against proposed
                util_base = c_tokens_alloc if c_tokens_alloc > 0 else proposed_tokens_alloc
                c_util = round((c_rev_tokens / max(1, util_base)) * 100, 1) if util_base > 0 else 0

                return {
                    'cycleStart': c_start.isoformat(),
                    'cycleEnd': c_end.isoformat() if c_end else None,
                    'cycleLabel': cycle_info.get('cycle_label', f"{c_start.strftime('%d %b %Y')} – {c_end.strftime('%d %b %Y')}"),
                    'nextAllocationDate': next_alloc.isoformat() if next_alloc else None,
                    'lastTokenAllocatedDate': last_alloc_date.isoformat() if last_alloc_date else None,
                    'hasPastReset': has_past or (last_alloc_date is not None),
                    'currentDate': today.isoformat(),
                    'daysElapsed': cycle_info['days_elapsed'],
                    'totalDays': cycle_info['total_days'],
                    'daysRemaining': cycle_info['days_remaining'],
                    'allocationDay': cycle_info['allocation_day'],
                    'cycleRevenueTokens': int(c_rev_tokens),
                    'cycleOrdersCount': c_orders_count,
                    'cycleTokensAllocated': int(c_tokens_alloc),
                    'proposedTokensAllocated': int(proposed_tokens_alloc) if cycle_info.get('next_cycle_tokens_configured') else 0,
                    'nextCycleTokensConfigured': bool(cycle_info.get('next_cycle_tokens_configured', False)),
                    'tokenAllocationDate': cycle_info.get('token_allocation_date'),
                    'tokenAllocationTime': cycle_info.get('token_allocation_time', '00:00'),
                    'tokenAllocationTimeDisplay': cycle_info.get('token_allocation_time_display', '12:00 AM'),
                    'nextAllocationDatetimeLabel': cycle_info.get('next_allocation_datetime_label'),
                    'requiresAdminPopup': not cycle_info.get('next_cycle_tokens_configured', False) and (c_tokens_alloc == 0),
                    'cycleTokensRemaining': int(c_tokens_rem),
                    'pastCycleSpentTokens': int(past_spent),
                    'pastCycleAllocatedTokens': int(past_allocated),
                    'pastCycleUnusedTokens': int(past_unused),
                    'dailyBurnRate': daily_burn,
                    'projectedCycleRevenue': proj_rev,
                    'utilizationPct': c_util,
                    'prevCycleRevenueTokens': int(p_cycle_rev),
                    'cycleRevenueChange': round(c_rev_change, 1),
                }
            finally:
                if not connection.in_atomic_block:
                    connection.close()

        # Execute metric tasks concurrently via ThreadPoolExecutor when not in test atomic block
        if connection.in_atomic_block:
            user_res = _fetch_user_stats()
            menu_res = _fetch_menu_stats()
            rev_res = _fetch_revenue_stats()
            cycle_data = _fetch_cycle_stats()
        else:
            with ThreadPoolExecutor(max_workers=4) as executor:
                fut_user = executor.submit(_fetch_user_stats)
                fut_menu = executor.submit(_fetch_menu_stats)
                fut_rev = executor.submit(_fetch_revenue_stats)
                fut_cycle = executor.submit(_fetch_cycle_stats)

                user_res = fut_user.result()
                menu_res = fut_menu.result()
                rev_res = fut_rev.result()
                cycle_data = fut_cycle.result()

        curr_month_alloc = scoped_distributions(TokenDistribution.objects.filter(
            allocation_month__year=today.year,
            allocation_month__month=today.month
        )).aggregate(total=Coalesce(Sum('tokens_allocated'), 0))['total']
        if curr_month_alloc == 0 and cycle_data.get('cycleTokensAllocated'):
            curr_month_alloc = cycle_data.get('cycleTokensAllocated')

        response_data = {
            **user_res,
            **menu_res,
            **rev_res,
            'monthly_tokens_distributed': int(curr_month_alloc),
            'monthlyTokensDistributed': int(curr_month_alloc),
            'cycleData': cycle_data,
            'active_cycle_label': cycle_info.get('cycle_label'),
            'cycle_status': cycle_info.get('cycle_status', 'unscheduled'),
            'active_cycle_scheduled_datetime': (
                cycle_info['scheduled_datetime'].isoformat()
                if cycle_info.get('scheduled_datetime') else None
            ),
            'tokenResetReminder': get_token_reset_status_and_reminder(today),
            'status': 'success'
        }
        
        return Response(response_data)
        
    except Exception as e:
        return Response(
            {'error': 'Failed to load dashboard statistics', 'details': str(e)},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )


@api_view(['GET'])
@permission_classes([IsAdmin])
def get_recent_orders(request):
    """Get recent orders for the admin dashboard"""
    limit = int(request.query_params.get('limit', 10))
    orders = filter_queryset_by_office(
        Order.objects.select_related('user')\
                         .prefetch_related('order_items__menu_item')\
                         .order_by('-created_at'),
        request,
        'office_id',
    )[:limit]
    
    data = []
    for order in orders:
        user_name = order.user.username if order.user else 'Unknown'
        items = [f"{item.quantity}x {item.menu_item.name}" for item in order.order_items.all()]
        
        data.append({
            'id': order.id,
            'orderNumber': order.order_number,
            'userName': user_name,
            'userRole': getattr(order.user, 'role', 'employee') if order.user else 'employee',
            'items': items,
            'totalAmount': float(order.total_amount),
            'totalTokens': int(order.total_tokens),
            'status': order.status,
            'createdAt': order.created_at
        })
    
    return Response(data)


@api_view(['GET'])
@permission_classes([IsAdminOrSuperAdmin])
def get_revenue_data(request):
    """Get revenue data for charts"""
    period = request.query_params.get('period', 'week')
    end_date = timezone.now().date()
    
    if period == 'week':
        start_date = end_date - timedelta(days=6)
        date_range = [start_date + timedelta(days=x) for x in range(7)]
    elif period == 'month':
        start_date = end_date - timedelta(days=29)
        date_range = [start_date + timedelta(days=x) for x in range(30)]
    elif period == 'cycle':
        cycle_info = get_billing_cycle_dates(end_date)
        start_date = cycle_info['cycle_start']
        days_span = (end_date - start_date).days + 1
        date_range = [start_date + timedelta(days=x) for x in range(days_span)]
    else:  # year
        start_date = end_date - timedelta(days=364)
        date_range = [start_date + timedelta(days=x*30) for x in range(12)]
    
    orders = (
        Order.objects.filter(
            created_at__date__range=[start_date, end_date], status__in=['approved', 'completed']
        )
    )
    orders = filter_queryset_by_office(orders, request, 'office_id')
    orders = orders.values('created_at__date')\
        .annotate(amount=Sum('total_tokens'))

    revenue_by_date = {row['created_at__date']: float(row['amount'] or 0) for row in orders}
    
    data = []
    for date_item in date_range:
        data.append({
            'date': date_item,
            'amount': revenue_by_date.get(date_item, 0)
        })
    
    return Response(data)


# Cycle Revenue & Advanced Analytics View
@api_view(['GET'])
@permission_classes([IsAdminOrSuperAdmin])
def get_cycle_revenue_data(request):
    """
    Detailed cycle-based revenue analytics calculated from token allocated date to current date.
    Provides daily velocity, shift-wise distribution, food category and dietary breakdown,
    token utilization tiers, and top dishes consumed.
    """
    kolkata_tz = ZoneInfo("Asia/Kolkata")
    now_kolkata = timezone.now().astimezone(kolkata_tz)
    today = now_kolkata.date()
    office_id = resolve_scoped_office_id(request)

    target_date_str = request.query_params.get('date')
    target_date = date.fromisoformat(target_date_str) if target_date_str else today

    cycle_info = get_billing_cycle_dates(target_date)
    cycle_start = cycle_info['cycle_start']
    cycle_end = cycle_info['cycle_end']
    next_allocation_date = cycle_info['next_allocation_date']
    approval = MonthlyAllocationSchedule.objects.filter(cycle_month=cycle_start).order_by('-created_at').first()
    draft_quotas = getattr(approval, 'draft_quotas', None) or {}
    last_alloc_date = cycle_info.get('last_token_allocated_date')
    has_past = cycle_info.get('has_past_reset', False)

    # Completed orders in cycle up to target_date
    completed_orders = Order.objects.filter(
        created_at__date__gte=cycle_start,
        created_at__date__lte=target_date,
        status__in=['approved', 'completed']
    ).select_related('user')
    if office_id is not None:
        completed_orders = completed_orders.filter(office_id=office_id)

    total_revenue_tokens = completed_orders.aggregate(total=Sum('total_tokens'))['total'] or 0
    total_orders_count = completed_orders.count()

    # Previous cycle comparison (up to same relative day)
    prev_cycle_start = cycle_info['prev_cycle_start']
    if prev_cycle_start:
        prev_comp_end = prev_cycle_start + timedelta(days=cycle_info['days_elapsed'] - 1)
        prev_orders = Order.objects.filter(
            created_at__date__gte=prev_cycle_start,
            created_at__date__lte=prev_comp_end,
            status__in=['approved', 'completed']
        )
        if office_id is not None:
            prev_orders = prev_orders.filter(office_id=office_id)
        prev_revenue = prev_orders.aggregate(total=Sum('total_tokens'))['total'] or 0
    else:
        prev_revenue = 0
    revenue_growth = 0
    if prev_revenue > 0:
        revenue_growth = round(((total_revenue_tokens - prev_revenue) / prev_revenue) * 100, 1)

    # Tokens allocated for cycle: actual credited records from TokenDistribution or MonthlyAllocationSchedule
    cycle_distributions = TokenDistribution.objects.filter(
        allocation_month=cycle_start
    )
    if office_id is not None:
        cycle_distributions = cycle_distributions.filter(diner__office_id=office_id)
    cycle_tokens_allocated = cycle_distributions.aggregate(total=Sum('tokens_allocated'))['total'] or 0

    completed_batches = MonthlyAllocationSchedule.objects.filter(cycle_month=cycle_start, status='completed')
    if office_id is not None:
        completed_batches = completed_batches.filter(office_id=office_id)
    batch_alloc = completed_batches.aggregate(total=Sum('total_tokens_allocated'))['total'] or 0
    if cycle_tokens_allocated == 0 and batch_alloc > 0:
        cycle_tokens_allocated = batch_alloc

    # Calculate proposed quota for reference
    active_users = CafeteriaDiner.objects.filter(
        diner_type__in=['employee', 'guest'],
        is_active=True,
        auth_user__is_deleted=False,
    )
    if office_id is not None:
        active_users = active_users.filter(office_id=office_id)
    proposed_tokens_allocated = 0
    for u in active_users:
        s = (u.work_shift or 'day').replace('_shift', '')
        proposed_tokens_allocated += get_shift_monthly_quota(s, cycle_start)

    cycle_tokens_remaining = active_users.aggregate(total=Sum('monthly_tokens'))['total'] or 0

    burn_rate = round(total_revenue_tokens / max(1, cycle_info['days_elapsed']), 1)
    projected_revenue = round(burn_rate * cycle_info['total_days'])
    
    util_base = cycle_tokens_allocated if cycle_tokens_allocated > 0 else proposed_tokens_allocated
    utilization_pct = round((total_revenue_tokens / max(1, util_base)) * 100, 1) if util_base > 0 else 0

    # Daily revenue series from cycle_start to target_date
    daily_aggregates = {
        row['created_at__date']: {
            'tokens': row['tokens'] or 0,
            'count': row['count']
        }
        for row in completed_orders.values('created_at__date').annotate(
            tokens=Sum('total_tokens'),
            count=Count('id')
        )
    }

    daily_series = []
    curr = cycle_start
    cum_tokens = 0
    while curr <= target_date:
        entry = daily_aggregates.get(curr, {'tokens': 0, 'count': 0})
        tokens_val = int(entry['tokens'])
        cum_tokens += tokens_val
        daily_series.append({
            'date': curr.isoformat(),
            'label': curr.strftime('%b %d'),
            'tokens': tokens_val,
            'orders': entry['count'],
            'cumulative_tokens': cum_tokens
        })
        curr += timedelta(days=1)

    # Shift-wise breakdown (diners, allocated, spent, balance, utilization)
    shift_analytics = {}
    for shift_key in ['day', 'mid', 'night']:
        shift_users = active_users.filter(work_shift=shift_key).count()
        s_orders = completed_orders.filter(diner__work_shift=shift_key)
        s_spent = s_orders.aggregate(total=Sum('total_tokens'))['total'] or 0
        s_count = s_orders.count()
        
        # Shift allocation from actual distribution if available, otherwise approval/quota
        s_dist_qs = TokenDistribution.objects.filter(
            allocation_month=cycle_start,
            diner__work_shift=shift_key
        )
        if office_id is not None:
            s_dist_qs = s_dist_qs.filter(diner__office_id=office_id)
        s_dist = s_dist_qs.aggregate(total=Sum('tokens_allocated'))['total'] or 0
        if s_dist > 0:
            s_allocated = s_dist
        elif shift_key in draft_quotas:
            s_allocated = draft_quotas[shift_key] * shift_users
        else:
            s_quota = get_shift_monthly_quota(shift_key, cycle_start)
            s_allocated = s_quota * shift_users

        s_balance_users = CafeteriaDiner.objects.filter(
            diner_type__in=['employee', 'guest'],
            work_shift=shift_key,
            is_active=True,
            auth_user__is_deleted=False,
        )
        if office_id is not None:
            s_balance_users = s_balance_users.filter(office_id=office_id)
        s_balance = s_balance_users.aggregate(total=Sum('monthly_tokens'))['total'] or 0

        shift_analytics[shift_key] = {
            'users': shift_users,
            'allocated': int(s_allocated),
            'spent': int(s_spent),
            'balance': int(s_balance),
            'orders': s_count,
            'utilization': round((s_spent / max(1, s_allocated)) * 100, 1) if s_allocated > 0 else 0
        }

    # Food Category & Dietary Breakdown
    order_items = OrderItem.objects.filter(order__in=completed_orders).select_related('menu_item')
    categories = {
        'meal': {'tokens': 0, 'count': 0, 'label': 'Meals'},
        'snack': {'tokens': 0, 'count': 0, 'label': 'Snacks'},
        'beverage': {'tokens': 0, 'count': 0, 'label': 'Beverages'}
    }
    dietary = {
        'veg': {'tokens': 0, 'count': 0, 'label': 'Vegetarian'},
        'non_veg': {'tokens': 0, 'count': 0, 'label': 'Non-Vegetarian'}
    }
    
    item_stats = {}
    for item in order_items:
        cat = getattr(item.menu_item, 'category', 'meal') or 'meal'
        if cat not in categories:
            categories[cat] = {'tokens': 0, 'count': 0, 'label': cat.capitalize()}
        categories[cat]['tokens'] += item.total_tokens
        categories[cat]['count'] += item.quantity

        is_veg = getattr(item.menu_item, 'is_veg', True)
        diet_key = 'veg' if is_veg else 'non_veg'
        dietary[diet_key]['tokens'] += item.total_tokens
        dietary[diet_key]['count'] += item.quantity

        m_name = item.menu_item.name
        if m_name not in item_stats:
            item_stats[m_name] = {
                'name': m_name,
                'category': cat,
                'is_veg': is_veg,
                'count': 0,
                'tokens': 0
            }
        item_stats[m_name]['count'] += item.quantity
        item_stats[m_name]['tokens'] += item.total_tokens

    top_items = sorted(item_stats.values(), key=lambda x: x['tokens'], reverse=True)[:10]

    # Token Utilization non-overlapping tiers for active employees
    user_spends = {
        row['user_id']: row['spent'] or 0
        for row in completed_orders.values('user_id').annotate(spent=Sum('total_tokens'))
    }
    dist_queryset = TokenDistribution.objects.filter(allocation_month=cycle_start)
    if office_id is not None:
        dist_queryset = dist_queryset.filter(diner__office_id=office_id)
    dist_map = {
        dist.diner.auth_user_id: dist.tokens_allocated
        for dist in dist_queryset.select_related('diner')
        if dist.diner_id
    }
    tiers = {
        'low_0_25': 0,
        'mid_26_50': 0,
        'high_51_75': 0,
        'max_76_100': 0,
        # Backward compatibility aliases
        'mid_25_50': 0,
        'high_50_75': 0,
        'max_75_100': 0,
    }
    for u in active_users:
        u_spent = user_spends.get(u.auth_user_id, 0)
        u_alloc = dist_map.get(u.auth_user_id)
        if not u_alloc or u_alloc == 0:
            u_alloc = get_shift_monthly_quota(u.work_shift or 'day', cycle_start)
        pct = (u_spent / max(1, u_alloc)) * 100
        if pct <= 25:
            tiers['low_0_25'] += 1
        elif pct <= 50:
            tiers['mid_26_50'] += 1
            tiers['mid_25_50'] += 1
        elif pct <= 75:
            tiers['high_51_75'] += 1
            tiers['high_50_75'] += 1
        else:
            tiers['max_76_100'] += 1
            tiers['max_75_100'] += 1

    past_metrics = get_past_cycle_token_metrics(target_date, office_id=office_id)

    return Response({
        'cycle_info': {
            'cycle_start': cycle_start.isoformat(),
            'cycle_end': cycle_end.isoformat() if cycle_end else None,
            'cycle_label': cycle_info.get('cycle_label', f"{cycle_start.strftime('%d %b %Y')} – {cycle_end.strftime('%d %b %Y')}"),
            'next_allocation_date': next_allocation_date.isoformat() if next_allocation_date else None,
            'last_token_allocated_date': last_alloc_date.isoformat() if last_alloc_date else None,
            'has_past_reset': has_past or (last_alloc_date is not None),
            'current_date': target_date.isoformat(),
            'days_elapsed': cycle_info['days_elapsed'],
            'total_days': cycle_info['total_days'],
            'days_remaining': cycle_info['days_remaining'],
            'allocation_day': cycle_info['allocation_day'],
            'total_revenue_tokens': int(total_revenue_tokens),
            'total_orders_count': total_orders_count,
            'tokens_allocated': int(cycle_tokens_allocated),
            'proposed_tokens_allocated': int(proposed_tokens_allocated) if cycle_info.get('next_cycle_tokens_configured') else 0,
            'next_cycle_tokens_configured': bool(cycle_info.get('next_cycle_tokens_configured', False)),
            'token_allocation_date': cycle_info.get('token_allocation_date'),
            'token_allocation_time': cycle_info.get('token_allocation_time', '00:00'),
            'token_allocation_time_display': cycle_info.get('token_allocation_time_display', '12:00 AM'),
            'next_allocation_datetime_label': cycle_info.get('next_allocation_datetime_label'),
            'requires_admin_popup': not cycle_info.get('next_cycle_tokens_configured', False) and (cycle_tokens_allocated == 0),
            'tokens_remaining': int(cycle_tokens_remaining),
            'past_cycle_spent': int(past_metrics.get('past_total_spent', 0)),
            'past_cycle_allocated': int(past_metrics.get('past_total_allocated', 0)),
            'past_cycle_unused': int(past_metrics.get('current_unused_total', 0)),
            'burn_rate': burn_rate,
            'projected_revenue': projected_revenue,
            'utilization_pct': utilization_pct,
            'prev_revenue': int(prev_revenue),
            'revenue_growth': revenue_growth,
        },
        'daily_series': daily_series,
        'shift_analytics': shift_analytics,
        'category_analytics': categories,
        'dietary_analytics': dietary,
        'top_items': top_items,
        'utilization_tiers': tiers
    })


# Dedicated Staff Admin Dashboard View: STRICTLY CAFETERIA TRANSACTIONS ONLY
@api_view(['GET'])
@permission_classes([IsStaffAdmin])
def staff_admin_dashboard_view(request):
    """
    Dedicated dashboard for Staff Admin showing STRICTLY Cafeteria Transactions
    and cafeteria operational analytics (food orders, revenue, dish volume, rush curves).
    No access to token distribution or company payroll balances.
    """
    kolkata_tz = ZoneInfo("Asia/Kolkata")
    now_kolkata = timezone.now().astimezone(kolkata_tz)
    today = now_kolkata.date()

    staff_office = getattr(request.user, 'office', None) if request.user.role == 'staff_admin' else None

    # Global aggregate stats (without restrictive today-only filters)
    base_orders = Order.objects.all()
    if staff_office:
        base_orders = base_orders.filter(office=staff_office)

    total_orders = base_orders.count()
    pending_orders = base_orders.filter(status='pending').count()
    completed_orders = base_orders.filter(status__in=['approved', 'completed']).count()
    rev_orders = base_orders.filter(status__in=['approved', 'completed'])
    total_rev_tokens = rev_orders.aggregate(total=Coalesce(Sum('total_tokens'), 0))['total']
    total_rev_inr = rev_orders.aggregate(total=Coalesce(Sum('total_amount_inr'), Decimal('0.00')))['total']

    today_orders = Order.objects.filter(created_at__date=today).select_related('user').prefetch_related('order_items__menu_item')
    if staff_office:
        today_orders = today_orders.filter(office=staff_office)
    
    # Today's transaction status counts
    queue_counts = {
        'pending': today_orders.filter(status='pending').count(),
        'approved': today_orders.filter(status='approved').count(),
        'completed': today_orders.filter(status__in=['approved', 'completed']).count(),
        'declined': today_orders.filter(status='declined').count(),
        'cancelled': today_orders.filter(status='cancelled').count(),
        'total': today_orders.count()
    }

    # Revenue from completed cafeteria orders today
    completed_today = today_orders.filter(status__in=['approved', 'completed'])
    today_tokens_revenue = completed_today.aggregate(total=Sum('total_tokens'))['total'] or 0

    # Total dishes served today
    today_items = OrderItem.objects.filter(order__in=completed_today).select_related('menu_item')
    today_dishes_served = today_items.aggregate(total=Sum('quantity'))['total'] or 0

    # Past 7 days completed cafeteria transactions tokens
    week_start = today - timedelta(days=6)
    week_orders = Order.objects.filter(created_at__date__gte=week_start, created_at__date__lte=today, status__in=['approved', 'completed'])
    if staff_office:
        week_orders = week_orders.filter(office=staff_office)
    week_tokens_revenue = week_orders.aggregate(total=Sum('total_tokens'))['total'] or 0

    # Shift-wise order counts today
    shift_breakdown = {
        'day': completed_today.filter(diner__work_shift='day').count(),
        'mid': completed_today.filter(diner__work_shift='mid').count(),
        'night': completed_today.filter(diner__work_shift='night').count(),
    }

    # Food category breakdown today
    categories = {'meal': 0, 'snack': 0, 'beverage': 0}
    for item in today_items:
        cat = getattr(item.menu_item, 'category', 'meal') or 'meal'
        categories[cat] = categories.get(cat, 0) + item.quantity

    # Top 5 cafeteria dishes today
    dish_map = {}
    for item in today_items:
        name = item.menu_item.name
        if name not in dish_map:
            dish_map[name] = {
                'name': name,
                'category': getattr(item.menu_item, 'category', 'meal'),
                'is_veg': getattr(item.menu_item, 'is_veg', True),
                'quantity': 0,
                'tokens': 0
            }
        dish_map[name]['quantity'] += item.quantity
        dish_map[name]['tokens'] += item.total_tokens
    top_dishes = sorted(dish_map.values(), key=lambda x: x['quantity'], reverse=True)[:5]

    # Multi-threaded hourly cafeteria rush distribution today (hours 8 to 22)
    def _fetch_hour_rush(h):
        try:
            h_orders = completed_today.filter(created_at__hour=h)
            h_tokens = h_orders.aggregate(total=Sum('total_tokens'))['total'] or 0
            return {
                'h': h,
                'hour': f"{h:02d}:00",
                'orders': h_orders.count(),
                'tokens': int(h_tokens)
            }
        finally:
            if not connection.in_atomic_block:
                connection.close()

    if connection.in_atomic_block:
        rush_data = [_fetch_hour_rush(h) for h in range(8, 23)]
    else:
        with ThreadPoolExecutor(max_workers=min(8, os.cpu_count() or 4)) as executor:
            rush_data = list(executor.map(_fetch_hour_rush, range(8, 23)))
    rush_data.sort(key=lambda x: x['h'])
    hourly_rush = [{'hour': item['hour'], 'orders': item['orders'], 'tokens': item['tokens']} for item in rush_data]

    # Recent 50 live cafeteria transactions
    recent_transactions = []
    recent_orders_qs = Order.objects.select_related('user').prefetch_related('order_items__menu_item')
    if staff_office:
        recent_orders_qs = recent_orders_qs.filter(office=staff_office)
    recent_orders = recent_orders_qs.order_by('-created_at')[:50]
    for o in recent_orders:
        items_desc = [
            f"{it.quantity}x {it.menu_item.name} ({'Veg' if getattr(it.menu_item, 'is_veg', True) else 'Non-Veg'})"
            for it in o.order_items.all()
        ]
        recent_transactions.append({
            'id': o.id,
            'created_at': o.created_at.astimezone(kolkata_tz).strftime('%Y-%m-%d %H:%M:%S'),
            'user_id': o.diner.badge_id if o.diner_id else ((o.user.user_id or '') if o.user else ''),
            'username': o.user.username if o.user else (o.diner.badge_id if o.diner else 'Deleted User'),
            'customer_name': (o.user.get_full_name() or o.user.username) if o.user else (o.diner.name if o.diner else 'Deleted User'),
            'role': o.diner.diner_type if o.diner_id else (o.user.role if o.user else 'diner'),
            'work_shift': o.diner.work_shift if o.diner_id else ((o.user.work_shift or '') if o.user else ''),
            'total_tokens': o.total_tokens,
            'status': o.status,
            'items': items_desc,
            'items_count': sum(it.quantity for it in o.order_items.all())
        })

    return Response({
        'total_orders': total_orders,
        'totalOrders': total_orders,
        'pending_orders': pending_orders,
        'pendingOrders': pending_orders,
        'completed_orders': completed_orders,
        'completedOrders': completed_orders,
        'total_revenue_tokens': int(total_rev_tokens),
        'totalRevenueTokens': int(total_rev_tokens),
        'total_revenue_inr': float(total_rev_inr),
        'totalRevenueInr': float(total_rev_inr),
        'today_date': today.isoformat(),
        'today_tokens_revenue': int(today_tokens_revenue),
        'today_orders_count': completed_today.count(),
        'today_dishes_served': int(today_dishes_served),
        'week_tokens_revenue': int(week_tokens_revenue),
        'queue_counts': queue_counts,
        'shift_breakdown': shift_breakdown,
        'category_breakdown': categories,
        'top_dishes': top_dishes,
        'hourly_rush': hourly_rush,
        'live_transactions': recent_transactions
    })


# Update password view (for authenticated users)
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def update_password_view(request):
    """Update user password for logged-in employee, staff, guest, or admin"""
    user = request.user
    old_password = request.data.get('old_password')
    new_password = request.data.get('new_password')
    confirm_password = request.data.get('confirm_password')
    
    if not old_password or not new_password:
        return Response(
            {'error': 'Both current password and new password are required'}, 
            status=status.HTTP_400_BAD_REQUEST
        )
    
    # Check if old password is correct
    if not user.check_password(old_password):
        return Response(
            {'error': 'Current password is incorrect'}, 
            status=status.HTTP_400_BAD_REQUEST
        )
    
    # Validate new password length
    if len(new_password) < 6:
        return Response(
            {'error': 'New password must be at least 6 characters long'}, 
            status=status.HTTP_400_BAD_REQUEST
        )

    if confirm_password and new_password != confirm_password:
        return Response(
            {'error': 'New password and confirmation do not match'},
            status=status.HTTP_400_BAD_REQUEST
        )

    if old_password == new_password:
        return Response(
            {'error': 'New password must be different from current password'},
            status=status.HTTP_400_BAD_REQUEST
        )
    
    # Update password
    user.set_password(new_password)
    user.is_password_changed = True
    user.use_default_password = False
    user.save(update_fields=['password', 'is_password_changed', 'use_default_password'])
    
    return Response({
        'status': 'success',
        'message': 'Password updated successfully!',
        'must_change_password': False,
        'is_password_changed': True,
        'use_default_password': False,
    })


# Self-service Password Reset view (for employees and staff)
@api_view(['POST', 'OPTIONS'])
@permission_classes([AllowAny])
@throttle_classes([AuthAttemptThrottle])
@ensure_csrf_cookie
def reset_password_view(request):
    """
    Public self-service password reset.

    The new password is only applied when a Super Admin has approved the
    account's reset request (CustomUser.password_reset_allowed). Every other
    outcome - unknown identifier, wrong email, admin account, no approval -
    returns the identical generic response, so the endpoint cannot be used to
    probe which accounts exist.
    """
    if request.method == 'OPTIONS':
        return Response(status=status.HTTP_200_OK)

    identifier = (request.data.get('identifier') or request.data.get('username') or request.data.get('user_id') or '').strip()
    email = (request.data.get('email') or '').strip()
    new_password = request.data.get('new_password') or ''
    confirm_password = request.data.get('confirm_password') or ''

    if not identifier:
        return Response({'error': 'Please enter your Username or Employee/Staff ID'}, status=status.HTTP_400_BAD_REQUEST)
    if not email:
        return Response({'error': 'Please enter your registered Email address'}, status=status.HTTP_400_BAD_REQUEST)
    if not new_password:
        return Response({'error': 'Please enter a new password'}, status=status.HTTP_400_BAD_REQUEST)
    if confirm_password and new_password != confirm_password:
        return Response({'error': 'New password and confirm password do not match'}, status=status.HTTP_400_BAD_REQUEST)

    # Password strength is validated before any account lookup, so a weak
    # password never reveals whether the account exists.
    try:
        validate_password(new_password, None)
    except DjangoValidationError as exc:
        return Response({'error': ' '.join(exc.messages)}, status=status.HTTP_400_BAD_REQUEST)

    generic = {
        'status': 'received',
        'message': 'If this account is eligible for a password reset, the new password has been applied. Please sign in with it.',
    }

    user = CustomUser.objects.filter(
        Q(username__iexact=identifier) | Q(user_id__iexact=identifier),
        is_deleted=False,
    ).first()

    if not user or user.role in PRIVILEGED_ROLES or user.is_superuser:
        return Response(generic, status=status.HTTP_202_ACCEPTED)
    if not user.email or user.email.lower() != email.lower():
        return Response(generic, status=status.HTTP_202_ACCEPTED)
    if not user.password_reset_allowed:
        return Response(generic, status=status.HTTP_202_ACCEPTED)

    with transaction.atomic():
        if not user.consume_password_reset_permission(new_password):
            return Response(generic, status=status.HTTP_202_ACCEPTED)
        latest = PasswordResetRequest.objects.filter(user=user, status='approved').first()
        if latest:
            latest.mark_consumed(ip_address=request.META.get('REMOTE_ADDR'))

    return Response(generic, status=status.HTTP_202_ACCEPTED)


# Submit Password Reset Request (Requires Admin Approval)
@api_view(['POST', 'OPTIONS'])
@permission_classes([AllowAny])
@throttle_classes([AuthAttemptThrottle])
@ensure_csrf_cookie
def submit_password_reset_request(request):
    """
    Public endpoint to request a password reset. The request goes to a Super
    Admin for approval. The response is identical for every outcome so it
    cannot be used to enumerate accounts, and it never reveals a password.
    """
    if request.method == 'OPTIONS':
        return Response(status=status.HTTP_200_OK)

    identifier = (request.data.get('identifier') or request.data.get('username') or request.data.get('user_id') or '').strip()
    email = (request.data.get('email') or '').strip()
    reason = (request.data.get('reason') or '').strip()

    if not identifier:
        return Response({'error': 'Please enter your Username or Employee/Staff ID'}, status=status.HTTP_400_BAD_REQUEST)
    if not email:
        return Response({'error': 'Please enter your registered Email address'}, status=status.HTTP_400_BAD_REQUEST)

    generic = {
        'status': 'received',
        'message': 'If this account exists and is eligible, the request has been submitted for review.',
    }

    user = CustomUser.objects.filter(
        Q(username__iexact=identifier) | Q(user_id__iexact=identifier),
        is_deleted=False,
    ).first()

    if not user or user.role in PRIVILEGED_ROLES or user.is_superuser:
        return Response(generic, status=status.HTTP_202_ACCEPTED)
    if not user.email or user.email.lower() != email.lower():
        return Response(generic, status=status.HTTP_202_ACCEPTED)

    PasswordResetRequest.objects.filter(user=user, status='pending').delete()
    PasswordResetRequest.objects.create(user=user, reason=reason, status='pending')
    run_in_thread(send_password_reset_request_email, user, reason)

    return Response(generic, status=status.HTTP_202_ACCEPTED)


@api_view(['POST', 'OPTIONS'])
@permission_classes([AllowAny])
@throttle_classes([AuthAttemptThrottle])
@ensure_csrf_cookie
def send_password_reset_link_view(request):
    """
    Public endpoint: Validates user registered email and checks whether they have
    an approved password reset permission (password_reset_allowed).
    - If not approved: Returns a clear message that Super Admin approval is required.
    - If approved: Dispatches a secure, time-limited reset link to their registered email.
    """
    if request.method == 'OPTIONS':
        return Response(status=status.HTTP_200_OK)

    email = (request.data.get('email') or '').strip().lower()
    identifier = (request.data.get('identifier') or request.data.get('username') or request.data.get('user_id') or '').strip()

    if not email:
        return Response({'error': 'Please enter your registered Email address.'}, status=status.HTTP_400_BAD_REQUEST)

    # Lookup user
    query = Q(email__iexact=email)
    if identifier:
        query &= (Q(username__iexact=identifier) | Q(user_id__iexact=identifier))

    user = CustomUser.objects.filter(query, is_deleted=False).first()

    if not user:
        if identifier:
            user_by_id = CustomUser.objects.filter(Q(username__iexact=identifier) | Q(user_id__iexact=identifier), is_deleted=False).first()
            if user_by_id:
                return Response({'error': 'The provided email does not match our records for this account.'}, status=status.HTTP_400_BAD_REQUEST)
        return Response({'error': 'No active account found with this registered email address.'}, status=status.HTTP_400_BAD_REQUEST)

    if user.role in PRIVILEGED_ROLES or user.is_superuser:
        return Response({'error': 'Privileged administrative accounts must be reset directly by a Super Admin.'}, status=status.HTTP_403_FORBIDDEN)

    # Check whether user has approved reset permission
    if not user.password_reset_allowed:
        return Response({
            'status': 'approval_required',
            'requires_approval': True,
            'user_id': user.user_id,
            'username': user.username,
            'email': user.email,
            'message': 'Super Admin approval is required before resetting your password. You do not currently have an active reset permission. Please submit a reset request below for administrator approval.'
        }, status=status.HTTP_403_FORBIDDEN)

    # Permission is granted -> Generate secure time-limited token
    token = default_token_generator.make_token(user)
    uidb64 = urlsafe_base64_encode(force_bytes(user.pk))
    frontend_url = getattr(settings, 'FRONTEND_URL', 'https://vcafe.netlify.app').rstrip('/')
    reset_url = f"{frontend_url}/reset-password?uid={uidb64}&token={token}"

    run_in_thread(send_password_reset_link_email, user, reset_url)

    return Response({
        'status': 'success',
        'message': f"A secure, time-limited password reset link has been dispatched to your email ({user.email}). Please check your inbox and click the link to choose your new password."
    }, status=status.HTTP_200_OK)


@api_view(['POST', 'OPTIONS'])
@permission_classes([AllowAny])
@throttle_classes([AuthAttemptThrottle])
@ensure_csrf_cookie
def confirm_password_reset_view(request):
    """
    Public endpoint: Validates reset token & uid, checks password strength,
    consumes the one-time reset permission atomically, and securely sets the new password.
    """
    if request.method == 'OPTIONS':
        return Response(status=status.HTTP_200_OK)

    uidb64 = (request.data.get('uid') or '').strip()
    token = (request.data.get('token') or '').strip()
    new_password = request.data.get('new_password') or ''
    confirm_password = request.data.get('confirm_password') or ''

    if not uidb64 or not token:
        return Response({'error': 'Invalid reset link. Missing security token or user identifier.'}, status=status.HTTP_400_BAD_REQUEST)

    if not new_password:
        return Response({'error': 'Please enter a new password.'}, status=status.HTTP_400_BAD_REQUEST)

    if len(new_password) < 8:
        return Response({'error': 'New password must be at least 8 characters long.'}, status=status.HTTP_400_BAD_REQUEST)

    if confirm_password and new_password != confirm_password:
        return Response({'error': 'New password and confirmation password do not match.'}, status=status.HTTP_400_BAD_REQUEST)

    # Decode UID
    try:
        user_pk = force_str(urlsafe_base64_decode(uidb64))
        user = CustomUser.objects.filter(pk=user_pk, is_deleted=False).first()
    except (TypeError, ValueError, OverflowError):
        user = None

    if not user:
        return Response({'error': 'Invalid or unrecognized user account.'}, status=status.HTTP_400_BAD_REQUEST)

    # Validate token
    if not default_token_generator.check_token(user, token):
        return Response({'error': 'This password reset link is invalid or has expired. Please request a new link.'}, status=status.HTTP_400_BAD_REQUEST)

    # Verify password_reset_allowed is still active
    if not user.password_reset_allowed:
        return Response({'error': 'This one-time password reset permission has already been consumed or has expired.'}, status=status.HTTP_400_BAD_REQUEST)

    # Validate password strength
    try:
        validate_password(new_password, user)
    except DjangoValidationError as exc:
        return Response({'error': ' '.join(exc.messages)}, status=status.HTTP_400_BAD_REQUEST)

    # Atomically apply password change and consume permission
    with transaction.atomic():
        user.set_password(new_password)
        user.password_reset_allowed = False
        user.use_default_password = False
        user.is_password_changed = True
        user.save(update_fields=['password', 'password_reset_allowed', 'use_default_password', 'is_password_changed'])

        latest = PasswordResetRequest.objects.filter(user=user, status='approved').first()
        if latest:
            latest.mark_consumed(ip_address=request.META.get('REMOTE_ADDR'))

        run_in_thread(send_password_reset_completed_email, user, request.META.get('REMOTE_ADDR'))

    return Response({
        'status': 'success',
        'message': 'Your password has been successfully updated! You may now sign in with your new password.'
    }, status=status.HTTP_200_OK)


# Admin Password Reset Requests ViewSet
class AdminPasswordResetViewSet(viewsets.ModelViewSet):
    """ViewSet for Admin/Super Admin to view, approve, and reject password reset requests"""
    queryset = PasswordResetRequest.objects.select_related('user', 'reviewed_by').all()
    serializer_class = PasswordResetRequestSerializer
    permission_classes = [IsAdmin]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if self.action in {'create', 'update', 'partial_update', 'destroy', 'toggle_freeze'} and _allocation_mutations_frozen():
            raise DRFValidationError(
                'Allocation schedules are frozen while the execution window is locked or completed.'
            )

    def get_queryset(self):
        return PasswordResetRequest.objects.select_related('user', 'reviewed_by').all()

    @action(detail=True, methods=['post'])
    def approve(self, request, pk=None):
        """Approve the request. The password is never set or revealed here -
        the user receives a one-time permission to choose their own password."""
        reset_req = self.get_object()
        if _privileged_change_denied(request.user, target_role=reset_req.user.role):
            return Response(
                {'error': 'Only a Super Admin can approve reset requests for privileged accounts.'},
                status=status.HTTP_403_FORBIDDEN
            )
        if reset_req.status != 'pending':
            return Response(
                {'error': f'Cannot approve request that is already {reset_req.status}.'},
                status=status.HTTP_400_BAD_REQUEST
            )
        reset_req.approve(request.user)
        default_pwd = default_password_for(reset_req.user)
        return Response({
            'status': 'success',
            'message': f"Approved. Password for {reset_req.user.username} has been reset to default Employee ID ({default_pwd}).",
            'user_id': reset_req.user.user_id,
            'username': reset_req.user.username,
            'default_password': default_pwd
        })

    @action(detail=True, methods=['post'])
    def reject(self, request, pk=None):
        """Reject password reset request"""
        reset_req = self.get_object()
        if _privileged_change_denied(request.user, target_role=reset_req.user.role):
            return Response(
                {'error': 'Only a Super Admin can reject reset requests for privileged accounts.'},
                status=status.HTTP_403_FORBIDDEN
            )
        if reset_req.status != 'pending':
            return Response(
                {'error': f'Cannot reject request that is already {reset_req.status}.'},
                status=status.HTTP_400_BAD_REQUEST
            )
        notes = request.data.get('notes', '')
        reset_req.reject(request.user, notes)
        return Response({
            'status': 'success',
            'message': f'Password reset request for {reset_req.user.username} has been rejected.'
        })


# Early Order Cancellation
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def cancel_order_view(request, order_id):
    """
    Allows user (or staff/admin) to cancel an order early if status is 'pending'.
    Restores tokens immediately and records cancellation details.
    """
    with transaction.atomic():
        try:
            order = Order.objects.select_for_update(of=('self',)).select_related('user', 'office').get(id=order_id)
        except Order.DoesNotExist:
            return Response({'error': f'Order #{order_id} not found.'}, status=status.HTTP_404_NOT_FOUND)

        # Permission check: must be owner (employee or guest) or staff/admin
        is_owner = order.user_id == request.user.id
        is_manager = request.user.is_superuser or request.user.role in ['super_admin', 'admin', 'staff', 'staff_admin']
        if not is_owner and not is_manager:
            return Response({'error': 'You do not have permission to cancel this order.'}, status=status.HTTP_403_FORBIDDEN)
        if is_manager:
            try:
                assert_order_office_access(request, order)
            except PermissionDenied:
                return Response({'error': 'You can only cancel orders for your assigned Office.'}, status=status.HTTP_403_FORBIDDEN)

        if order.status != 'pending':
            return Response(
                {'error': f'Order #{order.id} cannot be cancelled because its status is "{order.status}". Only pending orders can be cancelled.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        reason = (request.data.get('reason') or 'Cancelled by user').strip()

        order.status = 'cancelled'
        order.cancelled_at = timezone.now()
        order.cancelled_by = request.user
        order.cancellation_reason = reason
        refunded = order.refund_tokens()
        order.save(update_fields=['status', 'cancelled_at', 'cancelled_by', 'cancellation_reason', 'updated_at'])
        diner = order.diner
        if not diner and order.user_id:
            diner = getattr(order.user, 'diner_profile', None)

    if refunded and diner:
        broadcast_diner_wallet_update(
            diner,
            credited_tokens=order.total_tokens,
            reason=f"Refund for cancelled Order #{order.formatted_order_number}",
        )
    broadcast_order_event(
        'order_cancelled',
        order,
        {'office_id': order.office_id, 'refunded': refunded, 'reason': reason},
    )

    return Response({
        'status': 'cancelled',
        'message': f'Order #{order.id} has been cancelled successfully. {order.total_tokens} tokens have been refunded.',
        'order_id': order.id,
        'tokens_refunded': refunded,
        'current_balance': order.user.current_tokens()
    })


# Canteen Settings
@api_view(['GET', 'POST', 'PATCH'])
@permission_classes([IsAdmin])
def canteen_settings_view(request):
    setting = CanteenSetting.get_settings()
    if request.method == 'GET':
        serializer = CanteenSettingSerializer(setting)
        return Response(serializer.data)

    if not _is_super_admin(request.user):
        return Response(
            {'error': 'Only Super Admin can modify canteen limit and shift settings.'},
            status=status.HTTP_403_FORBIDDEN
        )

    prev_mode = setting.monthly_token_allocation_mode
    serializer = CanteenSettingSerializer(setting, data=request.data, partial=True)
    serializer.is_valid(raise_exception=True)
    updated_setting = serializer.save(updated_by=request.user)

    if 'monthly_token_allocation_mode' in request.data and updated_setting.monthly_token_allocation_mode != prev_mode:
        cycle_info = get_billing_cycle_dates()
        log_system_activity(
            request.user,
            'mode_change',
            f"Monthly token allocation mode changed from {prev_mode} to {updated_setting.monthly_token_allocation_mode} by {request.user.username}",
            metadata={'previous_mode': prev_mode, 'new_mode': updated_setting.monthly_token_allocation_mode, 'billing_cycle_start': str(cycle_info['cycle_start'])}
        )

    return Response(serializer.data)


def _top_up_diner(request, diner_id, response_status=status.HTTP_200_OK):
    raw_amount = request.data.get('amount') if 'amount' in request.data else request.data.get('tokens')
    try:
        amount = int(raw_amount)
    except (TypeError, ValueError):
        return Response({'error': 'A valid integer amount is required.'}, status=status.HTTP_400_BAD_REQUEST)

    if amount <= 0:
        return Response({'error': 'Top-up amount must be greater than zero.'}, status=status.HTTP_400_BAD_REQUEST)

    notes = str(request.data.get('notes') or request.data.get('reason') or '').strip()
    payment_method = str(request.data.get('payment_method') or 'token_transfer').strip()[:50]
    payment_reference = str(request.data.get('payment_reference') or '').strip()[:100]

    cycle_start = get_current_cycle_start()

    with transaction.atomic():
        diners = CafeteriaDiner.objects.select_for_update().select_related(
            'auth_user', 'office'
        ).filter(pk=diner_id, is_active=True, auth_user__is_deleted=False)
        scoped_office_id = resolve_scoped_office_id(request)
        if scoped_office_id is not None:
            diners = diners.filter(office_id=scoped_office_id)
        try:
            diner = diners.get()
        except CafeteriaDiner.DoesNotExist:
            return Response({'error': 'Active cafeteria diner not found.'}, status=status.HTTP_404_NOT_FOUND)

        user = diner.auth_user
        if user.role in CustomUser.OPERATIONS_ROLES or user.role not in CustomUser.DINER_ROLES:
            return Response(
                {'error': 'Management and operations accounts cannot receive token top-ups.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        balance_before = diner.monthly_tokens
        diner.monthly_tokens += amount
        diner.save(update_fields=['monthly_tokens'])
        balance_after = diner.monthly_tokens

        tx = FinancialTransaction.objects.create(
            user=user,
            diner=diner,
            transaction_type='top_up',
            amount_tokens=amount,
            amount_inr=amount,
            payment_method=payment_method,
            payment_reference=payment_reference,
            notes=notes or f'Ad-hoc top-up of {amount} tokens by {request.user.username}',
            created_by=request.user,
        )

        dist = TokenDistribution.objects.select_for_update().filter(
            diner=diner,
            allocation_month=cycle_start
        ).first()

        if dist:
            dist.top_up_tokens = (dist.top_up_tokens or 0) + amount
            dist.top_up_count = (dist.top_up_count or 0) + 1
            if notes:
                dist.notes = f"{dist.notes}\n{notes}".strip() if dist.notes else notes
            dist.save()
        else:
            dist = TokenDistribution.objects.create(
                user=user,
                diner=diner,
                distribution_type='top_up',
                base_allocated_tokens=0,
                top_up_tokens=amount,
                top_up_count=1,
                allocation_month=cycle_start,
                allocation_date=cycle_start,
                status='completed',
                notes=notes,
                created_by=request.user,
            )

        log_system_activity(
            request.user,
            'token_topup',
            notes or f'{amount} tokens topped up for {user.username} by {request.user.username}',
            metadata={
                'user_id': user.id,
                'diner_id': diner.id,
                'user_code': diner.badge_id,
                'username': user.username,
                'tokens': amount,
                'balance_before': balance_before,
                'balance_after': balance_after,
                'financial_transaction_id': tx.id,
                'notes': notes,
                'billing_cycle_start': str(cycle_start),
            }
        )

    from .token_service import broadcast_diner_wallet_update
    broadcast_diner_wallet_update(diner, credited_tokens=amount, reason=f"Ad-hoc Top-Up of {amount} tk")

    return Response({
        'status': 'success',
        'message': f'Successfully topped up {amount} tokens for {user.username}.',
        'amount': amount,
        'balance_before': balance_before,
        'balance_after': balance_after,
        'diner': CafeteriaDinerSerializer(diner).data,
        'user': {
            'id': user.id,
            'username': user.username,
            'diner_profile': {
                'id': diner.id,
                'monthly_tokens': diner.monthly_tokens,
                'office_id': diner.office_id,
                'office_name': diner.office.name,
            },
        },
        'distribution': {
            'id': dist.id,
            'base_allocated_tokens': dist.base_allocated_tokens,
            'top_up_tokens': dist.top_up_tokens,
            'top_up_count': dist.top_up_count,
            'total_tokens': dist.total_tokens,
            'allocation_month': str(dist.allocation_month),
        },
        'transaction_id': tx.id,
    }, status=response_status)


@api_view(['POST'])
@permission_classes([IsAdmin])
def top_up_tokens_view(request):
    try:
        user_id = int(request.data.get('user_id'))
    except (TypeError, ValueError):
        return Response({'error': 'A valid user_id is required.'}, status=status.HTTP_400_BAD_REQUEST)
    try:
        diner = CafeteriaDiner.objects.get(
            auth_user_id=user_id,
            is_active=True,
            auth_user__is_deleted=False,
        )
    except CafeteriaDiner.DoesNotExist:
        return Response({'error': 'Active cafeteria diner not found.'}, status=status.HTTP_404_NOT_FOUND)
    return _top_up_diner(request, diner.id, response_status=status.HTTP_201_CREATED)


@api_view(['POST'])
@permission_classes([IsAdminOrSuperAdmin])
def admin_diner_top_up_view(request, diner_id):
    return _top_up_diner(request, diner_id)


@api_view(['POST'])
@permission_classes([IsAdminOrSuperAdmin])
def admin_user_top_up_view(request, user_id):
    try:
        diner = CafeteriaDiner.objects.get(
            auth_user_id=user_id,
            is_active=True,
            auth_user__is_deleted=False,
        )
    except CafeteriaDiner.DoesNotExist:
        return Response({'error': 'Active cafeteria diner not found.'}, status=status.HTTP_404_NOT_FOUND)
    return _top_up_diner(request, diner.id)


@api_view(['GET'])
@permission_classes([IsAdminOrSuperAdmin])
@renderer_classes([CSVExportRenderer, JSONRenderer])
def token_allocation_report_view(request):
    """
    Audit Report Endpoint:
    GET /api/admin/tokens/report/
    Filters:
      - ?month=YYYY-MM
      - ?office_id=<id>
      - ?format=json|csv
    Columns:
      employee_id, name, role, office, entity, shift, base_allocated_tokens,
      top_up_count, top_up_tokens, net_total_tokens, allocation_month
    CSV streams as Token_Report_<month>.csv
    """
    month_param = request.query_params.get('month', '').strip()
    office_id = request.query_params.get('office_id')
    export_format = request.query_params.get('format', '').lower().strip() or getattr(request.accepted_renderer, 'format', 'json')

    if month_param:
        try:
            parts = month_param.split('-')
            year = int(parts[0])
            month_num = int(parts[1])
        except (ValueError, IndexError):
            today = timezone.now().date()
            year = today.year
            month_num = today.month
    else:
        today = timezone.now().date()
        year = today.year
        month_num = today.month

    month_str = f"{year:04d}-{month_num:02d}"

    dist_qs = TokenDistribution.objects.select_related('user', 'diner__office', 'diner__entity').filter(
        allocation_month__year=year,
        allocation_month__month=month_num
    )

    if office_id:
        dist_qs = dist_qs.filter(diner__office_id=office_id)

    user_rows = {}
    for dist in dist_qs:
        diner = dist.diner
        if not diner:
            continue
        user = diner.auth_user
        uid = user.id
        if uid not in user_rows:
            full_name = user.username
            user_rows[uid] = {
                'employee_id': diner.badge_id or user.username,
                'name': full_name,
                'role': diner.diner_type,
                'office': diner.office.name if diner.office else '',
                'entity': diner.entity.name if diner.entity else '',
                'shift': diner.work_shift,
                'base_allocated_tokens': 0,
                'top_up_count': 0,
                'top_up_tokens': 0,
                'net_total_tokens': 0,
                'allocation_month': str(dist.allocation_month),
            }
        user_rows[uid]['base_allocated_tokens'] += (dist.base_allocated_tokens or 0)
        user_rows[uid]['top_up_count'] += (dist.top_up_count or 0)
        user_rows[uid]['top_up_tokens'] += (dist.top_up_tokens or 0)
        user_rows[uid]['net_total_tokens'] += (dist.total_tokens or dist.tokens_allocated or 0)

    rows = list(user_rows.values())
    rows.sort(key=lambda r: (r['name'] or '').lower())

    if export_format == 'csv':
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow([
            'employee_id', 'name', 'role', 'office', 'entity', 'shift',
            'base_allocated_tokens', 'top_up_count', 'top_up_tokens', 'net_total_tokens', 'allocation_month'
        ])
        for r in rows:
            writer.writerow([
                r['employee_id'],
                r['name'],
                r['role'],
                r['office'],
                r['entity'],
                r['shift'],
                r['base_allocated_tokens'],
                r['top_up_count'],
                r['top_up_tokens'],
                r['net_total_tokens'],
                r['allocation_month'],
            ])
        response = HttpResponse(output.getvalue(), content_type='text/csv')
        response['Content-Disposition'] = f'attachment; filename="Token_Report_{month_str}.csv"'
        return response

    return Response(rows)


EXPORT_ALIASES = {
    'token_audit_trail': 'allocation_audit_logs',
    'cafeteria_orders': 'office_orders',
    'kitchen_orders': 'office_orders',
    'system_activities': 'system_activity_logs',
    'expense_claims': 'grocery_claims',
}
EXPORT_ACCESS = {
    'token_allocations': {'super_admin', 'admin', 'finance'},
    'allocation_audit_logs': {'super_admin', 'admin'},
    'system_activity_logs': {'super_admin', 'admin', 'finance'},
    'user_directory': {'super_admin', 'admin'},
    'grocery_claims': {'super_admin', 'admin', 'finance', 'staff_admin'},
    'cafeteria_revenue': {'super_admin', 'admin', 'finance'},
    'financial_ledger': {'super_admin', 'finance'},
    'office_orders': {'super_admin', 'admin', 'staff_admin', 'staff'},
    'menu_catalog': {'super_admin', 'admin', 'staff_admin', 'staff'},
}


def _export_dates(queryset, request, field_name):
    month = (request.query_params.get('month') or '').strip()
    start_date = (request.query_params.get('start_date') or '').strip()
    end_date = (request.query_params.get('end_date') or '').strip()
    date_lookup = field_name
    if queryset.model._meta.get_field(field_name).get_internal_type() != 'DateField':
        date_lookup = f'{field_name}__date'
    try:
        if month:
            if not re.fullmatch(r'\d{4}-\d{2}', month):
                raise ValueError
            parsed_month = datetime.strptime(month, '%Y-%m').date()
            year, month_no = parsed_month.year, parsed_month.month
            queryset = queryset.filter(**{f'{field_name}__year': year, f'{field_name}__month': month_no})
        if start_date:
            if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', start_date):
                raise ValueError
            parsed_start_date = datetime.strptime(start_date, '%Y-%m-%d').date()
            queryset = queryset.filter(**{f'{date_lookup}__gte': parsed_start_date})
        if end_date:
            if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', end_date):
                raise ValueError
            parsed_end_date = datetime.strptime(end_date, '%Y-%m-%d').date()
            queryset = queryset.filter(**{f'{date_lookup}__lte': parsed_end_date})
    except ValueError:
        raise DRFValidationError('month must use YYYY-MM and dates must use YYYY-MM-DD.')
    if start_date and end_date and start_date > end_date:
        raise DRFValidationError('start_date must be on or before end_date.')
    return queryset


def _export_response(filename_stem, columns, rows, output_format):
    safe_rows = [['' if value is None else value for value in row] for row in rows]
    if output_format == 'xlsx':
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment

        workbook = Workbook()
        worksheet = workbook.active
        worksheet.title = filename_stem[:31]
        worksheet.append(columns)
        for row in safe_rows:
            worksheet.append(row)
        header_fill = PatternFill('solid', fgColor='1E293B')
        for cell in worksheet[1]:
            cell.font = Font(bold=True, color='FFFFFF')
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal='center')
        worksheet.freeze_panes = 'A2'
        for column_cells in worksheet.columns:
            width = min(48, max(12, max(len(str(cell.value or '')) for cell in column_cells) + 2))
            worksheet.column_dimensions[column_cells[0].column_letter].width = width
        stream = io.BytesIO()
        workbook.save(stream)
        response = HttpResponse(
            stream.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        response['Content-Disposition'] = f'attachment; filename="{filename_stem}.xlsx"'
        return response

    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow(columns)
    writer.writerows(safe_rows)
    response = HttpResponse(stream.getvalue(), content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="{filename_stem}.csv"'
    return response


def _export_office_scope(user):
    return getattr(user, 'office', None)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
@renderer_classes([CSVExportRenderer, XLSXExportRenderer, JSONRenderer])
def role_scoped_export_view(request, export_type):
    """Export operational records within a role's assigned responsibility boundary."""
    export_type = EXPORT_ALIASES.get(export_type, export_type)
    allowed_roles = EXPORT_ACCESS.get(export_type)
    actor_role = 'super_admin' if request.user.is_superuser else request.user.role
    if not allowed_roles:
        return Response({'error': 'Unknown export type.'}, status=status.HTTP_404_NOT_FOUND)
    if actor_role not in allowed_roles:
        return Response({'error': 'You are not permitted to export this dataset.'}, status=status.HTTP_403_FORBIDDEN)
    output_format = (request.query_params.get('format') or 'xlsx').lower()
    if output_format not in {'csv', 'xlsx'}:
        return Response({'error': 'format must be csv or xlsx.'}, status=status.HTTP_400_BAD_REQUEST)
    office_id = resolve_scoped_office_id(request)

    batch_id = request.query_params.get('batch_id')
    if export_type == 'token_allocations' and batch_id:
        batch_qs = MonthlyAllocationSchedule.objects.filter(pk=batch_id, status='completed')
        if office_id is not None:
            batch_qs = batch_qs.filter(office_id=office_id)
        batch = batch_qs.first()
        if not batch:
            return Response({'error': 'Completed batch not found for the selected office.'}, status=404)
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = 'Token Allocation'
        headers = ['Badge ID', 'Diner', 'Entity', 'Shift', 'Role', 'Token Adjustment', 'Tokens']
        sheet.append(headers)
        for cell in sheet[1]:
            cell.font = Font(bold=True, color='FFFFFF')
            cell.fill = PatternFill('solid', fgColor='2563EB')
            cell.alignment = Alignment(horizontal='center')
        adjustments = dict(batch.leave_adjustments.values_list('diner_id', 'leave_days'))
        diners = CafeteriaDiner.objects.filter(is_active=True, auth_user__is_active=True, auth_user__is_deleted=False)
        if batch.office_id:
            diners = diners.filter(office_id=batch.office_id)
        for diner in diners.select_related('entity', 'auth_user'):
            tokens = 0
            for rule in batch.group_rules.prefetch_related('offices', 'entities').all():
                office_ids = list(rule.offices.values_list('id', flat=True))
                entity_ids = list(rule.entities.values_list('id', flat=True))
                if office_ids and diner.office_id not in office_ids: continue
                if entity_ids and diner.entity_id not in entity_ids: continue
                if rule.shifts and diner.work_shift not in rule.shifts: continue
                if rule.roles and diner.diner_type not in rule.roles: continue
                tokens += max(0, int(rule.tokens_to_allocate) - adjustments.get(diner.id, 0))
            if tokens:
                sheet.append([diner.badge_id, diner.auth_user.get_full_name() or diner.auth_user.username, diner.entity.name if diner.entity else '', diner.get_work_shift_display(), diner.get_diner_type_display(), adjustments.get(diner.id, 0), tokens])
        for column, width in zip('ABCDEFG', [18, 28, 26, 14, 14, 18, 14]):
            sheet.column_dimensions[column].width = width
        output = io.BytesIO()
        workbook.save(output)
        response = HttpResponse(output.getvalue(), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        response['Content-Disposition'] = f'attachment; filename="token-allocation-batch-{batch.id}.xlsx"'
        return response

    if export_type == 'token_allocations':
        qs = _export_dates(
            TokenDistribution.objects.select_related('user', 'diner__office', 'diner__entity').all(),
            request,
            'allocation_month',
        )
        if office_id is not None:
            qs = qs.filter(diner__office_id=office_id)
        columns = ['Cycle Month', 'Employee ID', 'Name', 'Role', 'Office', 'Entity', 'Shift', 'Base Allocated Tokens', 'Top-Up Count', 'Top-Up Tokens', 'Net Total Tokens', 'Status']
        rows = []
        for item in qs.order_by('-allocation_month', 'user__username'):
            if not item.diner_id or not item.user_id:
                continue
            diner = item.diner
            user = item.user
            rows.append([
                item.allocation_month, diner.badge_id, user.username, diner.diner_type,
                diner.office.name if diner.office else '', diner.entity.name if diner.entity else '',
                diner.work_shift, item.base_allocated_tokens, item.top_up_count, item.top_up_tokens,
                item.total_tokens, item.status,
            ])
    elif export_type == 'allocation_audit_logs':
        qs = _export_dates(SystemActivityLog.objects.filter(action_category__in=['token_allocated', 'token_topup', 'token_allocation', 'mode_change']).select_related('actor'), request, 'created_at')
        if office_id is not None:
            qs = qs.filter(
                Q(actor__office_id=office_id) | Q(metadata__office_id=office_id)
            )
        columns = ['Timestamp', 'Action Category', 'Actor Role', 'Actor', 'Description', 'Details']
        rows = [[
            item.created_at.isoformat(), item.action_category, item.actor_role,
            item.actor.username if item.actor else 'System',
            item.description, json.dumps(item.metadata, default=str),
        ] for item in qs]
    elif export_type == 'system_activity_logs':
        qs = _export_dates(SystemActivityLog.objects.select_related('actor'), request, 'created_at')
        if office_id is not None:
            qs = qs.filter(actor__office_id=office_id)
        columns = ['Timestamp', 'Actor Name', 'Actor Role', 'Action Category', 'Description', 'Metadata']
        rows = [[
            item.created_at.isoformat(), item.actor.username if item.actor else 'System', item.actor_role,
            item.action_category, item.description, json.dumps(item.metadata, default=str),
        ] for item in qs]
    elif export_type == 'user_directory':
        operations_users = CustomUser.objects.select_related('office').filter(
            is_deleted=False,
        ).exclude(role__in=CustomUser.DINER_ROLES)
        diners = CafeteriaDiner.objects.select_related(
            'auth_user', 'office', 'entity'
        ).filter(auth_user__is_deleted=False)
        if office_id is not None:
            operations_users = operations_users.filter(office_id=office_id)
            diners = diners.filter(office_id=office_id)
        columns = ['Employee ID', 'Username', 'Email', 'Role', 'Shift', 'Office', 'Entity', 'Active']
        rows = [[
            user.user_id or user.username, user.username, user.email, user.role, '',
            user.office.name if user.office else '', '', user.is_active,
        ] for user in operations_users.order_by('username')]
        rows.extend([[
            diner.badge_id or diner.auth_user.username, diner.auth_user.username,
            diner.auth_user.email, diner.diner_type, diner.work_shift,
            diner.office.name if diner.office else '',
            diner.entity.name if diner.entity else '', diner.is_active and diner.auth_user.is_active,
        ] for diner in diners.order_by('auth_user__username')])
    elif export_type == 'grocery_claims':
        qs = _export_dates(GroceryClaimRequest.objects.select_related('office', 'submitted_by', 'reviewed_by', 'paid_by'), request, 'created_at')
        if actor_role == 'staff_admin':
            office = _export_office_scope(request.user)
            qs = qs.filter(Q(submitted_by=request.user) | Q(office=office)) if office else qs.filter(submitted_by=request.user)
        if office_id:
            qs = qs.filter(office_id=office_id)
        status_filter = request.query_params.get('status')
        status_filter = {'pending': 'pending_admin'}.get(status_filter, status_filter)
        if status_filter and status_filter != 'all':
            qs = qs.filter(status=status_filter)
        columns = [
            'Claim #', 'Date', 'Bill Date', 'Office', 'Submitted By', 'Title', 'Category',
            'Requested Amount INR', 'Approved Amount INR', 'Paid Amount INR',
            'Status', 'Reviewed By', 'Paid By', 'Payment Mode', 'UTR Reference',
        ]
        rows = [[
            item.claim_number, item.created_at.isoformat(), item.bill_date.isoformat() if item.bill_date else '', item.office.name if item.office else '',
            item.submitted_by.username, item.title, item.category, item.requested_amount_inr,
            item.total_amount_inr if item.status in {'approved', 'paid'} else '',
            item.total_amount_inr if item.status == 'paid' else '', item.status,
            item.reviewed_by.username if item.reviewed_by else '', item.paid_by.username if item.paid_by else '',
            item.payment_mode, item.payment_reference,
        ] for item in qs]
    elif export_type == 'cafeteria_revenue':
        qs = _export_dates(Order.objects.select_related('office'), request, 'created_at').filter(status__in=['approved', 'completed'])
        if office_id:
            qs = qs.filter(office_id=office_id)
        grouped = qs.values('office__name').annotate(
            orders=Count('id'), token_revenue=Coalesce(Sum('total_tokens'), 0), inr_revenue=Coalesce(Sum('total_amount_inr'), Decimal('0.00')),
        ).order_by('office__name')
        columns = ['Office', 'Fulfilled Orders', 'Token Revenue', 'INR Revenue']
        rows = [[row['office__name'] or '', row['orders'], row['token_revenue'], row['inr_revenue']] for row in grouped]
    elif export_type == 'financial_ledger':
        qs = _export_dates(FinancialTransaction.objects.select_related('user', 'diner', 'order', 'created_by'), request, 'created_at')
        if office_id:
            qs = qs.filter(Q(diner__office_id=office_id) | Q(order__office_id=office_id))
        columns = ['Tx ID', 'Timestamp', 'User ID', 'Username', 'Transaction Type', 'Amount Tokens', 'Amount INR', 'Order Ref', 'Payment Reference', 'Recorded By']
        rows = [[
            item.id, item.created_at.isoformat(), item.diner.badge_id if item.diner else (item.user.user_id if item.user else ''), item.user.username if item.user else '',
            item.transaction_type, item.amount_tokens, item.amount_inr, item.order.formatted_order_number if item.order else '',
            item.payment_reference, item.created_by.username if item.created_by else '',
        ] for item in qs]
    elif export_type in {'office_orders', 'kitchen_orders'}:
        qs = _export_dates(Order.objects.select_related('office', 'user', 'diner', 'accepted_by').prefetch_related('order_items__menu_item'), request, 'created_at')
        if actor_role in {'staff', 'staff_admin'}:
            office = _export_office_scope(request.user)
            qs = qs.filter(office=office) if office else qs.none()
        if office_id:
            qs = qs.filter(office_id=office_id)
        columns = ['Order #', 'Date/Time', 'Office', 'Diner ID', 'Diner Name', 'Role', 'Items', 'Total Tokens', 'Total INR', 'Status', 'Accepted By', 'Cancellation Reason']
        rows = [[
            item.formatted_order_number, item.created_at.isoformat(), item.office.name if item.office else '',
            item.diner.badge_id if item.diner else (item.user.user_id or item.user.username),
            item.user.username, item.diner.diner_type if item.diner else item.user.role,
            '; '.join(f'{line.menu_item.name} x{line.quantity}' for line in item.order_items.all()),
            item.total_tokens, item.total_amount_inr, item.status,
            item.accepted_by.username if item.accepted_by else '', item.cancellation_reason,
        ] for item in qs]
    else:  # menu_catalog
        qs = MenuItem.objects.select_related('office').filter(is_deleted=False)
        if actor_role in {'staff', 'staff_admin'}:
            office = _export_office_scope(request.user)
            qs = qs.filter(office=office) if office else qs.none()
        if office_id:
            qs = qs.filter(office_id=office_id)
        columns = ['Item', 'Category', 'Food Type', 'Token Price', 'INR Price', 'Office', 'Available']
        rows = [[
            item.name, item.category, item.food_type, item.price, item.price_inr,
            item.office.name if item.office else '', item.is_available,
        ] for item in qs.order_by('name')]

    return _export_response(f'VDart_{export_type}', columns, rows, output_format)


# Financial Ledger Management (finance team is read-only)
class FinancialTransactionViewSet(viewsets.ModelViewSet):
    def destroy(self, request, *args, **kwargs):
        return Response(
            {'error': 'Financial ledger transactions cannot be deleted.'},
            status=status.HTTP_405_METHOD_NOT_ALLOWED
        )

    queryset = FinancialTransaction.objects.all().order_by('-created_at')
    serializer_class = FinancialTransactionSerializer
    permission_classes = [IsFinanceOrSuperAdmin]

    def get_permissions(self):
        if self.action in ('create', 'update', 'partial_update'):
            return [IsSuperAdmin()]
        return [IsFinanceOrSuperAdmin()]

    def get_queryset(self):
        qs = super().get_queryset()
        office_id = resolve_scoped_office_id(self.request)
        if office_id is not None:
            qs = qs.filter(Q(diner__office_id=office_id) | Q(order__office_id=office_id))
        tx_type = self.request.query_params.get('transaction_type')
        if tx_type:
            qs = qs.filter(transaction_type=tx_type)
        user_id = self.request.query_params.get('user')
        if user_id:
            qs = qs.filter(user_id=user_id)
        start_date = self.request.query_params.get('start_date')
        if start_date:
            qs = qs.filter(created_at__date__gte=start_date)
        end_date = self.request.query_params.get('end_date')
        if end_date:
            qs = qs.filter(created_at__date__lte=end_date)
        search = self.request.query_params.get('search')
        if search:
            qs = qs.filter(
                Q(notes__icontains=search) |
                Q(payment_reference__icontains=search) |
                Q(user__username__icontains=search) |
                Q(user__user_id__icontains=search) |
                Q(diner__badge_id__icontains=search)
            )
        return qs

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    @action(detail=False, methods=['get'])
    def summary(self, request):
        qs = self.get_queryset()
        total_tokens = qs.aggregate(total=Sum('amount_tokens'))['total'] or qs.aggregate(total=Sum('amount_inr'))['total'] or 0
        payments = qs.filter(transaction_type='manual_payment').aggregate(total=Sum('amount_tokens'))['total'] or qs.filter(transaction_type='manual_payment').aggregate(total=Sum('amount_inr'))['total'] or 0
        order_debits = qs.filter(transaction_type='order_debit').aggregate(total=Sum('amount_tokens'))['total'] or qs.filter(transaction_type='order_debit').aggregate(total=Sum('amount_inr'))['total'] or 0
        refunds = qs.filter(transaction_type='refund').aggregate(total=Sum('amount_tokens'))['total'] or qs.filter(transaction_type='refund').aggregate(total=Sum('amount_inr'))['total'] or 0
        count = qs.count()
        return Response({
            'total_transactions': count,
            'total_volume_tokens': int(total_tokens),
            'manual_payments_tokens': int(payments),
            'order_debits_tokens': int(order_debits),
            'refunds_tokens': int(refunds),
            # Backwards-compatible aliases
            'total_volume_inr': float(total_tokens),
            'manual_payments_inr': float(payments),
            'order_debits_inr': float(order_debits),
            'refunds_inr': float(refunds),
        })


# Role-based Corporate Audit & Hierarchy Reporting Engine
@api_view(['GET'])
@permission_classes([IsStaffOrStaffAdminOrFinance])
@renderer_classes([CSVExportRenderer, XLSXExportRenderer, PDFExportRenderer, JSONRenderer])
def audit_export_view(request):
    """
    Role-based Audit Log & Report Export Engine:
      - Admin (Super Admin): Full ownership to download every log generated across the project:
          1. Comprehensive Executive Audit (Executive KPI Summary, All Diner Token Allocations, All Transactions, Menu Catalog)
          2. Complete Token Allocations Log (all diner shifts, monthly quotas, spent, remaining, utilization)
          3. Total Cafeteria Transactions (all orders, itemized dishes, office locations, accepted by staff)
          4. Office Food Menu Catalogs & Pricing (all offices)
          5. Company Financial Transactions & Ledger (adjustments, billings, settlements)
          6. System Audit Logs (Token reset approvals, allocation audit logs, mode changes)
      - Staff Admin: Limited strictly to their assigned office hierarchy:
          1. Office Food Transactions & Orders Log (orders processed in their office, including staff who accepted each order)
          2. Office Food Menu & Dish Audit Log (all dishes in their office hierarchy, prices, veg/non-veg status, availability)
          3. Office Diners Token Consumption Summary (spending within their office)
      - Staff: Limited strictly to their own activity & office hierarchy:
          1. Staff Accepted & Fulfilled Transactions (orders accepted/completed by this specific staff member)
          2. Office Food Menu Log (dishes in their assigned office)
    Supports xlsx (multi-sheet), csv, pdf, and json formats. Sanitizes against formula injection.
    """
    kolkata_tz = ZoneInfo("Asia/Kolkata")
    now_kolkata = timezone.now().astimezone(kolkata_tz)

    user = request.user
    role = getattr(user, 'role', 'guest')
    is_admin = role in ['admin', 'super_admin', 'finance'] or user.is_superuser
    is_staff_admin = role == 'staff_admin'
    is_staff = role == 'staff'

    user_office = getattr(user, 'office', None)
    office_name = user_office.name if user_office else "All Offices" 

    query_params = getattr(request, 'query_params', request.GET)
    year = int(query_params.get('year', now_kolkata.year))
    month = int(query_params.get('month', now_kolkata.month))
    fmt = (query_params.get('export_format') or query_params.get('format') or 'csv').lower()
    report_type = (query_params.get('report_type') or 'all').lower()

    # Role-based permission enforcement for sensitive global reports
    if is_staff and report_type in ['allocations', 'financial_ledger', 'system_audit']:
        return Response(
            {'error': 'Permission denied: Staff members can only download food transactions and office menu audit logs.'},
            status=status.HTTP_403_FORBIDDEN
        )

    if is_staff_admin and report_type in ['financial_ledger', 'system_audit']:
        return Response(
            {'error': 'Permission denied: Only Administrators have ownership to download company-wide financial and system audit logs.'},
            status=status.HTTP_403_FORBIDDEN
        )

    start_date_param = query_params.get('start_date')
    end_date_param = query_params.get('end_date')
    cycle_param = query_params.get('cycle')

    has_custom_range = bool(start_date_param and end_date_param)
    has_custom_month = ('year' in query_params and 'month' in query_params)

    if cycle_param and cycle_param not in ('current', 'all'):
        try:
            target_dt = date.fromisoformat(cycle_param)
            c_info = get_billing_cycle_dates(target_dt)
            period_start = c_info['cycle_start']
            period_end = c_info['cycle_end']
        except ValueError:
            c_info = get_billing_cycle_dates(now_kolkata.date())
            period_start = c_info['cycle_start']
            period_end = c_info['cycle_end']
    elif cycle_param == 'current' or (not cycle_param and not has_custom_range and not has_custom_month):
        c_info = get_billing_cycle_dates(now_kolkata.date())
        period_start = c_info['cycle_start']
        period_end = c_info['cycle_end']
    elif start_date_param and end_date_param:
        try:
            period_start = date.fromisoformat(start_date_param)
            period_end = date.fromisoformat(end_date_param)
            c_info = get_billing_cycle_dates(period_start)
        except ValueError:
            c_info = get_billing_cycle_dates(now_kolkata.date())
            period_start = c_info['cycle_start']
            period_end = c_info['cycle_end']
    else:
        if year == now_kolkata.year and month == now_kolkata.month:
            c_info = get_billing_cycle_dates(now_kolkata.date())
            period_start = c_info['cycle_start']
            period_end = c_info['cycle_end']
        else:
            c_info = get_billing_cycle_dates(date(year, month, 1))
            period_start = c_info['cycle_start']
            period_end = c_info['cycle_end']

    # Financial ledger scoped to the reporting period (finance team & administrators)
    financial_transactions = FinancialTransaction.objects.none()
    if is_admin:
        financial_transactions = FinancialTransaction.objects.filter(
            created_at__date__gte=period_start,
            created_at__date__lte=period_end,
        ).select_related('user', 'diner', 'created_by').order_by('-created_at')

    def financial_row(tx):
        return {
            'id': tx.id,
            'date': tx.created_at.astimezone(kolkata_tz).strftime('%Y-%m-%d %H:%M:%S'),
            'account': (tx.user.get_full_name() or tx.user.username) if tx.user else 'Company / General',
            'username': tx.user.username if tx.user else '',
            'user_id': tx.diner.badge_id if tx.diner else (tx.user.user_id if tx.user else ''),
            'type': (tx.transaction_type or '').replace('_', ' ').title(),
            'tokens': tx.amount_tokens,
            'amount_inr': float(tx.amount_inr or 0),
            'method': (tx.payment_method or '').replace('_', ' ').title(),
            'reference': tx.payment_reference or '',
            'notes': tx.notes or '',
            'recorded_by': tx.created_by.username if tx.created_by else '',
        }

    financial_rows = [financial_row(tx) for tx in financial_transactions]

    completed_batch = MonthlyAllocationSchedule.objects.filter(cycle_month=period_start, status='completed').first()
    if not completed_batch:
        completed_batch = MonthlyAllocationSchedule.objects.filter(status='completed').order_by('-cycle_month').first()

    reset_day = c_info.get('allocation_day')
    actual_reset_date = completed_batch.executed_at.date() if (completed_batch and completed_batch.executed_at) else None
    configured_reset_date = c_info.get('next_allocation_date')
    reset_date_str = (
        actual_reset_date.strftime('%d %b %Y') if actual_reset_date
        else configured_reset_date.strftime('%d %b %Y') if configured_reset_date
        else 'Unscheduled'
    )
    approved_by_user = completed_batch.updated_by.username if (completed_batch and completed_batch.updated_by) else 'Administrator'

    # Formula injection defense helper
    def sanitize(val):
        s = str(val if val is not None else '')
        if s.startswith(('=', '+', '-', '@', '\t', '\r')):
            return f"'{s}"
        return s

    # 1. SCOPING ORDERS
    orders = Order.objects.filter(
        created_at__date__gte=period_start,
        created_at__date__lte=period_end
    ).select_related('user', 'diner', 'diner__office', 'diner__entity', 'office', 'accepted_by').prefetch_related('order_items__menu_item').order_by('-created_at')

    # Apply role scoping
    if is_admin:
        office_id_param = query_params.get('office_id')
        if office_id_param:
            orders = orders.filter(office_id=office_id_param)
    elif is_staff_admin:
        # Limited to food transactions processed in their office hierarchy
        if user_office:
            orders = orders.filter(office=user_office)
        else:
            orders = orders.none()
    elif is_staff:
        # Staff: orders accepted by this staff member, or in their office
        if report_type == 'staff_accepted' or query_params.get('my_orders_only') == 'true':
            orders = orders.filter(accepted_by=user)
        else:
            if user_office:
                orders = orders.filter(Q(accepted_by=user) | Q(office=user_office))
            else:
                orders = orders.filter(accepted_by=user)

    # Apply query filters for shift, status, and search
    shift_param = (query_params.get('shift') or '').strip().lower()
    status_param = (query_params.get('status') or '').strip().lower()
    search_param = (query_params.get('search') or query_params.get('q') or '').strip()

    if shift_param and shift_param != 'all':
        norm_shift = shift_param.replace('_shift', '')
        orders = orders.filter(diner__work_shift=norm_shift)

    if status_param and status_param != 'all':
        if status_param == 'completed':
            orders = orders.filter(status__in=['approved', 'completed'])
        else:
            orders = orders.filter(status=status_param)

    if search_param:
        orders = orders.filter(
            Q(user__username__icontains=search_param) |
            Q(user__user_id__icontains=search_param) |
            Q(diner__badge_id__icontains=search_param) |
            Q(id__icontains=search_param)
        )

    completed_orders = orders.filter(status__in=['approved', 'completed'])

    # 2. SCOPING MENU ITEMS (For Office Food Menu Audit)
    menu_items = MenuItem.objects.filter(is_deleted=False).select_related('office').order_by('category', 'name')
    if is_admin:
        office_id_param = query_params.get('office_id')
        if office_id_param:
            menu_items = menu_items.filter(office_id=office_id_param)
    else:
        if user_office:
            menu_items = menu_items.filter(office=user_office)
        else:
            menu_items = menu_items.none()

    # 3. SCOPING TOKEN ALLOCATIONS
    if is_admin:
        active_users = CafeteriaDiner.objects.filter(
            diner_type__in=['employee', 'guest'],
            is_active=True,
            auth_user__is_active=True,
            auth_user__is_deleted=False,
        ).select_related('auth_user').order_by('work_shift', 'auth_user__username')
    elif is_staff_admin:
        active_users = CafeteriaDiner.objects.filter(
            diner_type__in=['employee', 'guest'],
            is_active=True,
            auth_user__is_active=True,
            auth_user__is_deleted=False,
        ).select_related('auth_user')
        if user_office:
            active_users = active_users.filter(office=user_office)
        active_users = active_users.order_by('work_shift', 'auth_user__username')
    else:
        active_users = CafeteriaDiner.objects.none()

    if shift_param and shift_param != 'all':
        active_users = active_users.filter(work_shift=shift_param.replace('_shift', ''))

    if search_param and active_users.exists():
        active_users = active_users.filter(
            Q(auth_user__username__icontains=search_param) |
            Q(badge_id__icontains=search_param)
        )

    user_order_stats = {
        row['user_id']: {
            'spent': row['spent'] or 0,
            'orders_count': row['count']
        }
        for row in completed_orders.values('user_id').annotate(
            spent=Sum('total_tokens'),
            count=Count('id')
        )
    }

    dist_map = {
        dist.diner.auth_user_id: dist.tokens_allocated
        for dist in TokenDistribution.objects.filter(
            allocation_month=period_start
        ).select_related('diner')
        if dist.diner_id
    }

    token_allocations_data = []
    total_tokens_allocated = 0
    total_tokens_spent = 0
    total_tokens_remaining = 0

    for u in active_users:
        shift_key = (u.work_shift or 'day').replace('_shift', '')
        alloc = dist_map.get(u.auth_user_id)
        if alloc is None or alloc == 0:
            alloc = get_shift_monthly_quota(shift_key, period_start)
        
        u_stats = user_order_stats.get(u.auth_user_id, {'spent': 0, 'orders_count': 0})
        u_spent = int(u_stats['spent'])
        u_rem = max(0, u.monthly_tokens)
        u_orders_count = u_stats['orders_count']
        u_util = round((u_spent / max(1, alloc)) * 100, 1) if alloc > 0 else 0

        total_tokens_allocated += alloc
        total_tokens_spent += u_spent
        total_tokens_remaining += u_rem

        token_allocations_data.append({
            'user_id': u.badge_id or '',
            'username': u.auth_user.username,
            'name': u.auth_user.username,
            'role': u.diner_type,
            'shift': u.work_shift,
            'tokens_allocated': alloc,
            'tokens_spent': u_spent,
            'tokens_remaining': u_rem,
            'orders_count': u_orders_count,
            'utilization_pct': u_util
        })

    # Summary metrics
    overall_utilization = round((total_tokens_spent / max(1, total_tokens_allocated)) * 100, 1) if total_tokens_allocated > 0 else 0
    shift_summary = {}
    for sk in ['day', 'mid', 'night']:
        s_users = [row for row in token_allocations_data if row['shift'] == sk]
        s_alloc = sum(r['tokens_allocated'] for r in s_users)
        s_spent = sum(r['tokens_spent'] for r in s_users)
        s_orders = sum(r['orders_count'] for r in s_users)
        shift_summary[sk] = {
            'users_count': len(s_users),
            'allocated': s_alloc,
            'spent': s_spent,
            'orders_count': s_orders,
            'utilization': round((s_spent / max(1, s_alloc)) * 100, 1) if s_alloc > 0 else 0
        }

    # Food Category breakdown
    order_items_qs = OrderItem.objects.filter(order__in=completed_orders).select_related('menu_item')
    category_summary = {'meal': {'count': 0, 'tokens': 0}, 'snack': {'count': 0, 'tokens': 0}, 'beverage': {'count': 0, 'tokens': 0}}
    for it in order_items_qs:
        cat = getattr(it.menu_item, 'category', 'meal') or 'meal'
        if cat not in category_summary:
            category_summary[cat] = {'count': 0, 'tokens': 0}
        category_summary[cat]['count'] += it.quantity
        category_summary[cat]['tokens'] += it.total_tokens

    # Helper for Accepted By Display
    def get_accepted_by_str(order_obj):
        if order_obj.accepted_by:
            return order_obj.accepted_by.get_full_name() or order_obj.accepted_by.username
        return "Counter / Unassigned"

    # 4. JSON EXPORT
    if fmt == 'json':
        transactions_data = []
        for o in orders:
            transactions_data.append({
                'order_id': o.id,
                'date': o.created_at.astimezone(kolkata_tz).strftime('%Y-%m-%d %H:%M:%S'),
                'username': o.user.username if o.user else (o.diner.badge_id if o.diner else 'Deleted User'),
                'name': (o.user.get_full_name() or o.user.username) if o.user else (o.diner.name if o.diner else 'Deleted User'),
                'user_id': o.diner.badge_id if o.diner_id else ((o.user.user_id or '') if o.user else ''),
                'role': o.diner.diner_type if o.diner_id else (o.user.role if o.user else 'diner'),
                'shift': o.diner.work_shift if o.diner_id else ((o.user.work_shift or '') if o.user else ''),
                'status': o.status,
                'total_tokens': o.total_tokens,
                'office_name': o.office.name if o.office else 'Unassigned',
                'accepted_by': get_accepted_by_str(o),
                'items_count': sum(it.quantity for it in o.order_items.all()),
                'items': [
                    {
                        'item': item.menu_item.name,
                        'qty': item.quantity,
                        'is_veg': getattr(item.menu_item, 'is_veg', True),
                        'food_type': getattr(item.menu_item, 'food_type', 'veg'),
                        'tokens': item.tokens_per_item
                    } for item in o.order_items.all()
                ]
            })

        menu_items_data = [
            {
                'id': m.id,
                'name': m.name,
                'category': m.category,
                'is_veg': m.is_veg,
                'food_type': m.food_type,
                'price': m.price,
                'price_inr': float(m.price_inr or 0),
                'is_available': m.is_available,
                'office_name': m.office.name if m.office else 'Unassigned',
            } for m in menu_items
        ]

        avail_cycles = []
        cur_cycle = get_billing_cycle_dates(now_kolkata.date())
        temp_date = cur_cycle['cycle_start']
        for _ in range(12):
            c_info_item = get_billing_cycle_dates(temp_date)
            avail_cycles.append({
                'cycle_start': c_info_item['cycle_start'].isoformat(),
                'cycle_end': c_info_item['cycle_end'].isoformat(),
                'cycle_label': c_info_item['calendar_month_label'],
                'is_current': c_info_item['cycle_start'] == cur_cycle['cycle_start']
            })
            temp_date = c_info_item['prev_cycle_start']

        return Response({
            'role': role,
            'scope': 'all' if is_admin else ('office' if is_staff_admin else 'staff'),
            'office_name': office_name,
            'period_start': period_start.isoformat(),
            'period_end': period_end.isoformat(),
            'token_reset_day': reset_day,
            'actual_reset_date': actual_reset_date.isoformat() if actual_reset_date else None,
            'reset_status': completed_batch.status if completed_batch else 'pending',
            'approved_by': approved_by_user,
            'timezone': 'Asia/Kolkata',
            'summary': {
                'total_tokens_allocated': total_tokens_allocated,
                'total_tokens_spent': total_tokens_spent,
                'total_tokens_remaining': total_tokens_remaining,
                'overall_utilization_pct': overall_utilization,
                'orders_count': orders.count(),
                'completed_orders_count': completed_orders.count(),
                'active_diners_count': len(token_allocations_data),
                'shift_summary': shift_summary,
                'category_summary': category_summary,
            },
            'token_allocations': token_allocations_data if not is_staff else [],
            'orders_count': len(transactions_data),
            'orders': transactions_data,
            'transactions': transactions_data,
            'financial_transactions': financial_rows if is_admin else [],
            'menu_items': menu_items_data,
            'available_cycles': avail_cycles
        })

    # 5. EXCEL (XLSX) EXPORT
    elif fmt == 'xlsx':
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

        wb = Workbook()

        # Styles
        header_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
        header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
        sub_header_fill = PatternFill(start_color="3B82F6", end_color="3B82F6", fill_type="solid")
        title_font = Font(name="Calibri", size=15, bold=True, color="1E3A8A")
        subtitle_font = Font(name="Calibri", size=10, italic=True, color="475569")
        bold_font = Font(name="Calibri", size=11, bold=True, color="0F172A")
        regular_font = Font(name="Calibri", size=10, color="0F172A")
        center_align = Alignment(horizontal="center", vertical="center")
        left_align = Alignment(horizontal="left", vertical="center")
        right_align = Alignment(horizontal="right", vertical="center")
        thin_border = Border(
            left=Side(style='thin', color='CBD5E1'),
            right=Side(style='thin', color='CBD5E1'),
            top=Side(style='thin', color='CBD5E1'),
            bottom=Side(style='thin', color='CBD5E1')
        )
        zebra_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")

        # SHEET 1: Executive Summary / Context
        ws_sum = wb.active
        ws_sum.title = "Executive Summary"
        ws_sum.views.sheetView[0].showGridLines = True

        ws_sum["A1"] = f"VDart Cafe — {'Corporate Audit & Revenue' if is_admin else ('Office Operations & Audit' if is_staff_admin else 'Staff Transactions & Activity')}"
        ws_sum["A1"].font = title_font
        ws_sum["A2"] = f"Scope: {office_name} | Role: {role.upper()} | Period: {period_start.strftime('%d %b %Y')} to {period_end.strftime('%d %b %Y')} | Generated: {now_kolkata.strftime('%Y-%m-%d %H:%M:%S IST')}"
        ws_sum["A2"].font = subtitle_font

        ws_sum["A4"] = "OPERATIONAL & REVENUE AUDIT SUMMARY"
        ws_sum["A4"].font = bold_font

        kpi_headers = ["Metric", "Value", "Notes"]
        ws_sum.append([])
        row_idx = 5
        for col_idx, h in enumerate(kpi_headers, 1):
            cell = ws_sum.cell(row=row_idx, column=col_idx, value=h)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = center_align

        kpis = [
            ("Reporting Scope", f"{office_name}", "Hierarchy filter applied"),
            ("Orders in Scope", orders.count(), "Total order transactions"),
            ("Completed Orders", completed_orders.count(), "Fulfilled cafeteria orders"),
            ("Tokens Spent in Scope", total_tokens_spent if is_admin else sum(o.total_tokens for o in completed_orders), "Tokens redeemed"),
            ("Dishes in Catalog", menu_items.count(), "Menu items available in office hierarchy"),
        ]
        if is_admin:
            kpis.extend([
                ("Total Tokens Allocated", total_tokens_allocated, "Tokens credited to diner wallets"),
                ("Remaining Wallet Tokens", total_tokens_remaining, "Active diner wallet balances"),
                ("Overall Token Utilization", f"{overall_utilization}%", "Spent vs allocated"),
                ("Active Diners Count", len(token_allocations_data), "Total employee & guest accounts"),
            ])

        for kpi in kpis:
            row_idx += 1
            ws_sum.append(list(kpi))
            for col_idx in range(1, 4):
                c = ws_sum.cell(row=row_idx, column=col_idx)
                c.font = regular_font
                c.border = thin_border
                if col_idx == 2:
                    c.alignment = right_align
                    c.font = bold_font

        for col in ws_sum.columns:
            max_len = max(len(str(cell.value or '')) for cell in col)
            col_letter = col[0].column_letter
            ws_sum.column_dimensions[col_letter].width = max(max_len + 4, 14)

        # SHEET 2: Total Transactions Details (With Accepted By)
        ws_tx = wb.create_sheet(title="Food Transactions")
        ws_tx.views.sheetView[0].showGridLines = True

        tx_headers = [
            'Order ID', 'Date & Time (IST)', 'Employee ID', 'Customer Name', 'Username',
            'Role', 'Shift', 'Office', 'Status', 'Total Tokens', 'Dish Items Summary', 'Accepted / Fulfilled By'
        ]
        ws_tx.append(tx_headers)
        for col_idx in range(1, len(tx_headers) + 1):
            cell = ws_tx.cell(row=1, column=col_idx)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = center_align

        for r_idx, o in enumerate(orders, 2):
            items_str = ", ".join(
                f"{it.menu_item.name} [{'Veg' if getattr(it.menu_item, 'is_veg', True) else 'Non-Veg'}] x{it.quantity}"
                for it in o.order_items.all()
            )
            dt_str = o.created_at.astimezone(kolkata_tz).strftime('%Y-%m-%d %H:%M:%S')
            ws_tx.append([
                o.id,
                dt_str,
                sanitize(o.diner.badge_id if o.diner_id else ((o.user.user_id or '') if o.user else '')),
                sanitize((o.user.get_full_name() or o.user.username) if o.user else (o.diner.name if o.diner else 'Deleted User')),
                sanitize(o.user.username if o.user else (o.diner.badge_id if o.diner else 'Deleted User')),
                (o.diner.diner_type if o.diner_id else (o.user.role if o.user else 'diner')).capitalize(),
                (o.diner.work_shift if o.diner_id else ((o.user.work_shift or 'day') if o.user else 'day')).capitalize(),
                o.office.name if o.office else 'Unassigned',
                o.status.capitalize(),
                o.total_tokens,
                items_str,
                sanitize(get_accepted_by_str(o))
            ])
            use_zebra = (r_idx % 2 == 1)
            for col_idx in range(1, len(tx_headers) + 1):
                c = ws_tx.cell(row=r_idx, column=col_idx)
                c.font = regular_font
                c.border = thin_border
                if use_zebra:
                    c.fill = zebra_fill
                if col_idx in [1, 9, 10]:
                    c.alignment = center_align

        for col in ws_tx.columns:
            max_len = max(len(str(cell.value or '')) for cell in col)
            col_letter = col[0].column_letter
            ws_tx.column_dimensions[col_letter].width = min(max(max_len + 3, 12), 60)

        # SHEET 3: Office Food Menu Catalog
        ws_menu = wb.create_sheet(title="Office Food Menu")
        ws_menu.views.sheetView[0].showGridLines = True
        menu_headers = ['Dish ID', 'Dish Name', 'Category', 'Dietary', 'Token Price', 'Price (INR)', 'Status', 'Office']
        ws_menu.append(menu_headers)
        for col_idx in range(1, len(menu_headers) + 1):
            cell = ws_menu.cell(row=1, column=col_idx)
            cell.font = header_font
            cell.fill = sub_header_fill
            cell.alignment = center_align

        for r_idx, m in enumerate(menu_items, 2):
            ws_menu.append([
                m.id,
                sanitize(m.name),
                m.get_category_display() if hasattr(m, 'get_category_display') else m.category.capitalize(),
                'Veg' if m.is_veg else 'Non-Veg',
                m.price,
                float(m.price_inr or 0),
                'Live / Available' if m.is_available else 'Out of Stock',
                m.office.name if m.office else 'Unassigned'
            ])
            use_zebra = (r_idx % 2 == 1)
            for col_idx in range(1, len(menu_headers) + 1):
                c = ws_menu.cell(row=r_idx, column=col_idx)
                c.font = regular_font
                c.border = thin_border
                if use_zebra:
                    c.fill = zebra_fill
                if col_idx in [1, 4, 5, 6, 7]:
                    c.alignment = center_align

        for col in ws_menu.columns:
            max_len = max(len(str(cell.value or '')) for cell in col)
            col_letter = col[0].column_letter
            ws_menu.column_dimensions[col_letter].width = max(max_len + 3, 14)

        # SHEET 4: Token Allocated Details (For Admin & Staff Admin)
        if not is_staff and token_allocations_data:
            ws_tok = wb.create_sheet(title="Token Allocations")
            ws_tok.views.sheetView[0].showGridLines = True
            tok_headers = [
                'Employee ID', 'Employee Name', 'Username', 'Role', 'Work Shift',
                'Tokens Allocated', 'Tokens Spent (Cycle)', 'Tokens Remaining', 'Orders Placed', 'Utilization Rate'
            ]
            ws_tok.append(tok_headers)
            for col_idx in range(1, len(tok_headers) + 1):
                cell = ws_tok.cell(row=1, column=col_idx)
                cell.font = header_font
                cell.fill = header_fill
                cell.alignment = center_align

            for r_idx, row in enumerate(token_allocations_data, 2):
                ws_tok.append([
                    sanitize(row['user_id']),
                    sanitize(row['name']),
                    sanitize(row['username']),
                    row['role'].capitalize(),
                    row['shift'].capitalize() if row['shift'] else 'Day',
                    row['tokens_allocated'],
                    row['tokens_spent'],
                    row['tokens_remaining'],
                    row['orders_count'],
                    f"{row['utilization_pct']}%"
                ])
                use_zebra = (r_idx % 2 == 1)
                for col_idx in range(1, len(tok_headers) + 1):
                    c = ws_tok.cell(row=r_idx, column=col_idx)
                    c.font = regular_font
                    c.border = thin_border
                    if use_zebra:
                        c.fill = zebra_fill
                    if col_idx in [6, 7, 8, 9, 10]:
                        c.alignment = right_align

            for col in ws_tok.columns:
                max_len = max(len(str(cell.value or '')) for cell in col)
                col_letter = col[0].column_letter
                ws_tok.column_dimensions[col_letter].width = max(max_len + 3, 14)

        # SHEET 5: Financial Ledger & Transactions History (Finance & Admins)
        if is_admin and financial_rows:
            ws_fin = wb.create_sheet(title="Financial Ledger")
            ws_fin.views.sheetView[0].showGridLines = True
            fin_headers = [
                'Transaction ID', 'Date & Time (IST)', 'Account', 'Employee ID', 'Type',
                'Tokens', 'Amount (INR)', 'Method', 'Reference', 'Recorded By', 'Notes'
            ]
            ws_fin.append(fin_headers)
            for col_idx in range(1, len(fin_headers) + 1):
                cell = ws_fin.cell(row=1, column=col_idx)
                cell.font = header_font
                cell.fill = header_fill
                cell.alignment = center_align

            for r_idx, row in enumerate(financial_rows, 2):
                ws_fin.append([
                    row['id'],
                    sanitize(row['date']),
                    sanitize(row['account']),
                    sanitize(row['user_id']),
                    sanitize(row['type']),
                    row['tokens'],
                    row['amount_inr'],
                    sanitize(row['method']),
                    sanitize(row['reference']),
                    sanitize(row['recorded_by']),
                    sanitize(row['notes'])
                ])
                use_zebra = (r_idx % 2 == 1)
                for col_idx in range(1, len(fin_headers) + 1):
                    c = ws_fin.cell(row=r_idx, column=col_idx)
                    c.font = regular_font
                    c.border = thin_border
                    if use_zebra:
                        c.fill = zebra_fill
                    if col_idx in [1, 6, 7]:
                        c.alignment = right_align

            for col in ws_fin.columns:
                max_len = max(len(str(cell.value or '')) for cell in col)
                col_letter = col[0].column_letter
                ws_fin.column_dimensions[col_letter].width = min(max(max_len + 3, 12), 55)

        output = io.BytesIO()
        wb.save(output)
        output.seek(0)

        prefix = "VDart_Audit_Corporate" if is_admin else (f"VDart_Audit_Office_{office_name.replace(' ', '_')}" if is_staff_admin else f"VDart_Audit_Staff_{user.username}")
        response = HttpResponse(
            output.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        response['Content-Disposition'] = f'attachment; filename="{prefix}_{year}_{month:02d}.xlsx"'
        return response

    # 6. PDF EXPORT
    elif fmt == 'pdf':
        from reportlab.lib.pagesizes import letter, landscape
        from reportlab.lib import colors
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Table, TableStyle
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle

        buffer = io.BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=landscape(letter),
            rightMargin=20, leftMargin=20, topMargin=20, bottomMargin=20
        )
        elements = []
        styles = getSampleStyleSheet()

        title_style = ParagraphStyle(
            'TitleStyle',
            parent=styles['Heading1'],
            fontSize=15,
            leading=18,
            textColor=colors.HexColor('#1E3A8A'),
            spaceAfter=5
        )
        subtitle_style = ParagraphStyle(
            'SubTitleStyle',
            parent=styles['Normal'],
            fontSize=8.5,
            leading=11,
            textColor=colors.HexColor('#475569'),
            spaceAfter=10
        )
        cell_style = ParagraphStyle('CellText', parent=styles['Normal'], fontSize=7.5, leading=9.5)

        report_title = "VDart Cafe — Financial Ledger & Transactions Report" if (report_type == 'financial_ledger' and is_admin) else (
            "VDart Cafe — Corporate Monthly Audit & Revenue Report" if is_admin else (
                f"VDart Cafe — Office Operations & Orders Audit ({office_name})" if is_staff_admin else
                f"VDart Cafe — Staff Accepted Transactions & Activity ({user.get_full_name() or user.username})"
            )
        )

        elements.append(Paragraph(report_title, title_style))
        elements.append(Paragraph(
            f"<b>Scope:</b> {office_name} | <b>Period:</b> {period_start.strftime('%d %b %Y')} to {period_end.strftime('%d %b %Y')} | "
            f"<b>Orders:</b> {orders.count()} | <b>Completed:</b> {completed_orders.count()} | <b>Generated:</b> {now_kolkata.strftime('%Y-%m-%d %H:%M:%S IST')}",
            subtitle_style
        ))

        if report_type == 'menu':
            # PDF of Food Menu Catalog
            table_data = [
                ['ID', 'Dish Name', 'Category', 'Diet', 'Price (Tokens)', 'Price (INR)', 'Status', 'Office']
            ]
            for m in menu_items[:250]:
                table_data.append([
                    str(m.id),
                    Paragraph(m.name, cell_style),
                    m.category.capitalize(),
                    'Veg' if m.is_veg else 'Non-Veg',
                    f"{m.price} tk",
                    f"Rs. {float(m.price_inr or 0):.2f}",
                    'Available' if m.is_available else 'Out of Stock',
                    m.office.name if m.office else 'Unassigned'
                ])
            col_widths = [35, 180, 80, 60, 75, 75, 80, 115]
        elif report_type == 'financial_ledger' and is_admin:
            # PDF of Financial Ledger & Transactions History
            table_data = [
                ['Tx ID', 'Date & Time (IST)', 'Account', 'Employee ID', 'Type', 'Tokens', 'Amount (INR)', 'Method', 'Reference', 'Recorded By']
            ]
            for row in financial_rows[:250]:
                table_data.append([
                    str(row['id']),
                    row['date'],
                    str(row['account']),
                    str(row['user_id']),
                    row['type'],
                    str(row['tokens']),
                    f"{row['amount_inr']:.2f}",
                    row['method'],
                    str(row['reference'])[:40],
                    str(row['recorded_by'])
                ])
            col_widths = [40, 85, 100, 60, 60, 45, 60, 65, 100, 70]
        else:
            # PDF of Transactions
            table_data = [
                ['Order ID', 'Date & Time (IST)', 'Employee ID', 'Customer Name', 'Role', 'Status', 'Tokens', 'Items', 'Accepted By']
            ]
            for o in orders[:250]:
                items_str = ", ".join(f"{it.menu_item.name} x{it.quantity}" for it in o.order_items.all())
                dt_str = o.created_at.astimezone(kolkata_tz).strftime('%Y-%m-%d %H:%M')
                table_data.append([
                    str(o.id),
                    dt_str,
                    str(o.diner.badge_id if o.diner_id else ((o.user.user_id or '') if o.user else '')),
                    str((o.user.get_full_name() or o.user.username) if o.user else (o.diner.name if o.diner else 'Deleted User')),
                    str(o.diner.diner_type if o.diner_id else (o.user.role if o.user else 'diner')),
                    str(o.status),
                    str(o.total_tokens),
                    Paragraph(items_str[:70] + ('...' if len(items_str) > 70 else ''), cell_style),
                    str(get_accepted_by_str(o))
                ])
            col_widths = [45, 80, 55, 75, 50, 55, 45, 195, 100]

        report_table = Table(table_data, colWidths=col_widths, repeatRows=1)
        report_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1E3A8A')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, 0), 8),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('ALIGN', (-1, 1), (-1, -1), 'LEFT'),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 4),
            ('TOPPADDING', (0, 0), (-1, 0), 4),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#CBD5E1')),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#F8FAFC')]),
            ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
            ('FONTSIZE', (0, 1), (-1, -1), 7.5),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ]))

        elements.append(report_table)
        doc.build(elements)
        buffer.seek(0)

        prefix = "VDart_Audit_Corporate" if is_admin else (f"VDart_Audit_Office_{office_name.replace(' ', '_')}" if is_staff_admin else f"VDart_Audit_Staff_{user.username}")
        response = HttpResponse(buffer.getvalue(), content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="{prefix}_{year}_{month:02d}.pdf"'
        return response

    # 7. CSV EXPORT
    else:
        output = io.StringIO()
        prefix = "VDart_Audit_Corporate" if is_admin else (f"VDart_Audit_Office_{office_name.replace(' ', '_')}" if is_staff_admin else f"VDart_Audit_Staff_{user.username}")
        output.write(f"# VDart Cafe Corporate Hierarchy Audit & Operational Report\n")
        output.write(f"# Role: {role.upper()} | Scope: {office_name} | Billing Period: {period_start.strftime('%d %b %Y')} to {period_end.strftime('%d %b %Y')}\n")
        writer = csv.writer(output)

        if report_type == 'menu':
            writer.writerow([
                'Dish ID', 'Dish Name', 'Category', 'Dietary', 'Token Price', 'Price (INR)', 'Availability Status', 'Office Location'
            ])
            for m in menu_items:
                writer.writerow([
                    sanitize(m.id),
                    sanitize(m.name),
                    sanitize(m.get_category_display() if hasattr(m, 'get_category_display') else m.category.capitalize()),
                    sanitize('Veg' if m.is_veg else 'Non-Veg'),
                    sanitize(m.price),
                    sanitize(float(m.price_inr or 0)),
                    sanitize('Live / Available' if m.is_available else 'Out of Stock'),
                    sanitize(m.office.name if m.office else 'Unassigned')
                ])
            filename = f"{prefix}_Food_Menu_{year}_{month:02d}.csv"

        elif report_type == 'allocations' and not is_staff:
            writer.writerow([
                'Employee ID', 'Employee Name', 'Username', 'Role', 'Shift',
                'Tokens Allocated', 'Tokens Spent (Cycle)', 'Tokens Remaining', 'Orders Placed', 'Utilization Rate'
            ])
            for r in token_allocations_data:
                writer.writerow([
                    sanitize(r['user_id']),
                    sanitize(r['name']),
                    sanitize(r['username']),
                    sanitize(r['role']),
                    sanitize(r['shift']),
                    sanitize(r['tokens_allocated']),
                    sanitize(r['tokens_spent']),
                    sanitize(r['tokens_remaining']),
                    sanitize(r['orders_count']),
                    sanitize(f"{r['utilization_pct']}%")
                ])
            filename = f"{prefix}_Token_Allocations_{year}_{month:02d}.csv"

        elif report_type == 'financial_ledger' and is_admin:
            writer.writerow([
                'Transaction ID', 'Date & Time (IST)', 'Account', 'Username', 'Employee ID', 'Type',
                'Tokens', 'Amount (INR)', 'Payment Method', 'Reference', 'Recorded By', 'Notes'
            ])
            for row in financial_rows:
                writer.writerow([
                    sanitize(row['id']),
                    sanitize(row['date']),
                    sanitize(row['account']),
                    sanitize(row['username']),
                    sanitize(row['user_id']),
                    sanitize(row['type']),
                    sanitize(row['tokens']),
                    sanitize(row['amount_inr']),
                    sanitize(row['method']),
                    sanitize(row['reference']),
                    sanitize(row['recorded_by']),
                    sanitize(row['notes'])
                ])
            filename = f"{prefix}_Financial_Ledger_{year}_{month:02d}.csv"

        elif report_type == 'staff_accepted':
            writer.writerow([
                'Order ID', 'Date & Time (IST)', 'Employee ID', 'Customer Name', 'Username', 'Role', 'Shift',
                'Office', 'Status', 'Total Tokens', 'Dish Items Summary', 'Accepted / Fulfilled By'
            ])
            for o in orders:
                items_str = "; ".join(f"{it.menu_item.name} [{'Veg' if getattr(it.menu_item, 'is_veg', True) else 'Non-Veg'}] x{it.quantity}" for it in o.order_items.all())
                dt_str = o.created_at.astimezone(kolkata_tz).strftime('%Y-%m-%d %H:%M:%S')
                writer.writerow([
                    sanitize(o.id),
                    sanitize(dt_str),
                    sanitize(o.diner.badge_id if o.diner_id else ((o.user.user_id or '') if o.user else '')),
                    sanitize((o.user.get_full_name() or o.user.username) if o.user else (o.diner.name if o.diner else 'Deleted User')),
                    sanitize(o.user.username if o.user else (o.diner.badge_id if o.diner else 'Deleted User')),
                    sanitize(o.diner.diner_type if o.diner_id else (o.user.role if o.user else 'diner')),
                    sanitize(o.diner.work_shift if o.diner_id else ((o.user.work_shift or '') if o.user else '')),
                    sanitize(o.office.name if o.office else 'Unassigned'),
                    sanitize(o.status),
                    sanitize(o.total_tokens),
                    sanitize(items_str),
                    sanitize(get_accepted_by_str(o))
                ])
            filename = f"{prefix}_Accepted_Transactions_{year}_{month:02d}.csv"

        else:
            # Default: Transactions ledger with accepted_by
            writer.writerow([
                'Order ID', 'Date & Time (IST)', 'Employee ID', 'Customer Name', 'Username', 'Role', 'Shift',
                'Office', 'Status', 'Total Tokens', 'Dish Items Summary', 'Accepted / Fulfilled By'
            ])
            for o in orders:
                items_str = "; ".join(f"{it.menu_item.name} [{'Veg' if getattr(it.menu_item, 'is_veg', True) else 'Non-Veg'}] x{it.quantity}" for it in o.order_items.all())
                dt_str = o.created_at.astimezone(kolkata_tz).strftime('%Y-%m-%d %H:%M:%S')
                writer.writerow([
                    sanitize(o.id),
                    sanitize(dt_str),
                    sanitize(o.diner.badge_id if o.diner_id else ((o.user.user_id or '') if o.user else '')),
                    sanitize((o.user.get_full_name() or o.user.username) if o.user else (o.diner.name if o.diner else 'Deleted User')),
                    sanitize(o.user.username if o.user else (o.diner.badge_id if o.diner else 'Deleted User')),
                    sanitize(o.diner.diner_type if o.diner_id else (o.user.role if o.user else 'diner')),
                    sanitize(o.diner.work_shift if o.diner_id else ((o.user.work_shift or '') if o.user else '')),
                    sanitize(o.office.name if o.office else 'Unassigned'),
                    sanitize(o.status),
                    sanitize(o.total_tokens),
                    sanitize(items_str),
                    sanitize(get_accepted_by_str(o))
                ])
            filename = f"{prefix}_Transactions_{year}_{month:02d}.csv"

        response = HttpResponse(output.getvalue(), content_type='text/csv')
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        return response


monthly_audit_report_view = audit_export_view


class TokenAllocationPresetViewSet(viewsets.ModelViewSet):
    queryset = TokenAllocationPreset.objects.all().prefetch_related('offices', 'entities')
    serializer_class = TokenAllocationPresetSerializer
    permission_classes = [IsAdmin]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if self.action in {'create', 'update', 'partial_update', 'destroy'} and _allocation_mutations_frozen():
            raise DRFValidationError(
                'Allocation rules are frozen while the execution window is locked or completed.'
            )

    def get_queryset(self):
        qs = super().get_queryset()
        office_id = resolve_scoped_office_id(self.request)
        if office_id is not None:
            qs = qs.filter(Q(offices__isnull=True) | Q(offices__id=office_id)).distinct()
        return qs

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    def create(self, request, *args, **kwargs):
        data = request.data.copy() if hasattr(request.data, 'copy') else dict(request.data)
        is_super = getattr(request.user, 'is_superuser', False) or getattr(request.user, 'role', '') == 'super_admin'

        # Office resolution
        raw_office = data.get('office_id') if 'office_id' in data else data.get('office')
        scoped_office_id = resolve_scoped_office_id(request)
        if scoped_office_id is not None:
            office_id = scoped_office_id
        elif is_super and raw_office in ('all', '', None, 'null', 0, '0'):
            office_id = None
        elif raw_office not in (None, '', 'all', 'null', 0, '0'):
            try:
                office_id = int(raw_office)
            except (TypeError, ValueError):
                office_id = None
        else:
            office_id = None if is_super else getattr(Office.objects.filter(is_active=True).first(), 'id', None)

        # Quota validation
        raw_tokens = data.get('tokens_to_allocate') or data.get('rate')
        if raw_tokens is None:
            return Response({'error': 'tokens_to_allocate is required.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            tokens_to_allocate = int(raw_tokens)
            if tokens_to_allocate <= 0:
                return Response({'error': 'Tokens to allocate must be a positive integer.'}, status=status.HTTP_400_BAD_REQUEST)
        except (TypeError, ValueError):
            return Response({'error': 'Invalid tokens_to_allocate value.'}, status=status.HTTP_400_BAD_REQUEST)

        # Entity, Shift, Role normalization
        raw_entity = data.get('entity_id') if 'entity_id' in data else data.get('entity')
        if raw_entity in (None, '', 'all', 'null', 'undefined', 0, '0'):
            entity_id = None
        else:
            try:
                entity_id = int(raw_entity)
            except (TypeError, ValueError):
                entity_id = None

        raw_shift = data.get('work_shift') or data.get('shift') or ''
        shift_val = normalize_shift(raw_shift)
        if shift_val in ('all', 'all_shifts', ''):
            shift_val = ''

        raw_role = data.get('diner_type') if 'diner_type' in data else data.get('role')
        role_val = normalize_role(raw_role)
        if role_val in ('all', 'all roles', 'all_roles', '', None):
            role_val = ''

        shifts = [shift_val] if shift_val else []
        roles = [role_val] if role_val else []

        preset = TokenAllocationPreset.objects.create(
            tokens_to_allocate=tokens_to_allocate,
            shifts=shifts,
            roles=roles,
            diner_type=role_val,
            is_active=True,
            created_by=request.user
        )
        if office_id:
            try:
                off_obj = Office.objects.get(pk=office_id)
                preset.office = off_obj
                preset.offices.add(off_obj)
                preset.save(update_fields=['office'])
            except Office.DoesNotExist:
                pass
        if entity_id:
            try:
                ent_obj = Entity.objects.get(pk=entity_id)
                preset.entities.add(ent_obj)
            except Entity.DoesNotExist:
                pass

        # Link to active monthly batch if present
        batch_qs = MonthlyAllocationSchedule.objects.filter(
            status__in=['drafting', 'unscheduled', 'scheduled', 'locked']
        )
        if office_id:
            batch_qs = batch_qs.filter(office_id=office_id)
        else:
            batch_qs = batch_qs.filter(office__isnull=True)
        batch = batch_qs.order_by('-created_at').first()
        if batch:
            batch.group_rules.add(preset)

        # Dynamic calculation of matched diners and max tokens
        diners_qs = CafeteriaDiner.objects.filter(
            is_active=True, auth_user__is_active=True, auth_user__is_deleted=False
        )
        if office_id:
            diners_qs = diners_qs.filter(office_id=office_id)
        else:
            diners_qs = diners_qs.filter(office__is_active=True)
        if entity_id:
            diners_qs = diners_qs.filter(entity_id=entity_id)
        if shifts:
            diners_qs = diners_qs.filter(work_shift__in=shifts)
        if roles:
            diners_qs = diners_qs.filter(diner_type__in=roles)
        matched_diners = diners_qs.count()
        max_tokens = matched_diners * tokens_to_allocate

        serializer = self.get_serializer(preset)
        out = dict(serializer.data)
        out['matched_diners'] = matched_diners
        out['max_tokens'] = max_tokens
        return Response(out, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=['get'], url_path='summary')
    def summary(self, request):
        """
        Dynamic live summary of overall token allocations across active rules:
        Returns active_rules_count, total_eligible_users, and total_overall_tokens.
        """
        office_id = resolve_scoped_office_id(request)
        active_presets = _active_allocation_presets()
        if office_id is not None:
            active_presets = [
                preset for preset in active_presets
                if not preset._cache_office_ids or office_id in preset._cache_office_ids
            ]

        users = CafeteriaDiner.objects.filter(
            auth_user__is_deleted=False,
            auth_user__is_active=True,
            is_active=True,
        ).select_related('office', 'entity', 'auth_user')
        if office_id is not None:
            users = users.filter(office_id=office_id)

        matched_user_ids = set()
        total_tokens = 0

        for user in users:
            best_preset = None
            highest_score = -1
            best_key = None

            user_office_id = user.office_id
            user_entity_id = user.entity_id
            user_shift = (user.work_shift or 'day').lower()
            user_role = user.role

            for preset in active_presets:
                score = 0
                preset_offices = preset._cache_office_ids
                if preset_offices:
                    if not user_office_id or user_office_id not in preset_offices:
                        continue
                    score += 8

                preset_entities = preset._cache_entity_ids
                if preset_entities:
                    if not user_entity_id or user_entity_id not in preset_entities:
                        continue
                    score += 4

                preset_shifts = preset.shifts or []
                if preset_shifts:
                    if user_shift not in preset_shifts:
                        continue
                    score += 2

                preset_roles = preset.roles or []
                if preset_roles:
                    if user_role not in preset_roles:
                        continue
                    score += 1

                candidate_key = (score, preset.priority or 0, preset.created_at.timestamp() if preset.created_at else 0, preset.id or 0)
                if best_key is None or candidate_key > best_key:
                    highest_score = score
                    best_key = candidate_key
                    best_preset = preset

            if best_preset:
                matched_user_ids.add(user.id)
                total_tokens += best_preset.tokens_to_allocate

        return Response({
            'active_rules_count': len(active_presets),
            'total_eligible_users': len(matched_user_ids),
            'total_overall_tokens': total_tokens,
            'activeRulesCount': len(active_presets),
            'totalEligibleUsers': len(matched_user_ids),
            'totalOverallTokens': total_tokens,
        }, status=status.HTTP_200_OK)

    @action(detail=False, methods=['get', 'post'], url_path='simulate')
    def simulate(self, request):
        """
        Simulate rule impact across active presets (or an ad-hoc preset passed in POST).
        Returns total matched users, projected token spend, and user breakdown.
        """
        data = request.data if request.method == 'POST' else {}

        active_presets = _active_allocation_presets()

        if data and data.get('tokens_to_allocate') is not None:
            adhoc_preset = TokenAllocationPreset(
                name=data.get('name') or 'Proposed Draft Preset',
                tokens_to_allocate=int(data.get('tokens_to_allocate', 0)),
                shifts=data.get('shifts') or [],
                roles=data.get('roles') or [],
                is_active=True
            )
            office_ids = data.get('offices') or []
            entity_ids = data.get('entities') or []
            adhoc_preset._cache_office_ids = set(office_ids)
            adhoc_preset._cache_entity_ids = set(entity_ids)
            active_presets.append(adhoc_preset)

        users = (
            CafeteriaDiner.objects.filter(
                is_active=True,
                auth_user__is_deleted=False,
                auth_user__is_active=True,
            )
            .select_related('office', 'entity', 'auth_user')
            .order_by('auth_user_id')
        )

        matched_users = []
        total_tokens = 0
        preset_breakdown = {}

        for user in users:
            best_preset = None
            highest_score = -1
            best_key = None

            user_office_id = user.office_id
            user_entity_id = user.entity_id
            user_shift = (user.work_shift or 'day').lower()
            user_role = user.role

            for preset in active_presets:
                if not preset.is_active:
                    continue

                score = 0
                preset_offices = preset._cache_office_ids
                if preset_offices:
                    if not user_office_id or user_office_id not in preset_offices:
                        continue
                    score += 8

                preset_entities = preset._cache_entity_ids
                if preset_entities:
                    if not user_entity_id or user_entity_id not in preset_entities:
                        continue
                    score += 4

                preset_shifts = preset.shifts or []
                if preset_shifts:
                    if user_shift not in preset_shifts:
                        continue
                    score += 2

                preset_roles = preset.roles or []
                if preset_roles:
                    if user_role not in preset_roles:
                        continue
                    score += 1

                candidate_key = (score, preset.priority or 0, preset.created_at.timestamp() if preset.created_at else 0, preset.id or 0)
                if best_key is None or candidate_key > best_key:
                    highest_score = score
                    best_key = candidate_key
                    best_preset = preset

            if best_preset:
                allocated = best_preset.tokens_to_allocate
                total_tokens += allocated
                p_name = best_preset.name
                if p_name not in preset_breakdown:
                    preset_breakdown[p_name] = {'count': 0, 'tokens': 0, 'preset_id': getattr(best_preset, 'id', None)}
                preset_breakdown[p_name]['count'] += 1
                preset_breakdown[p_name]['tokens'] += allocated

                matched_users.append({
                    'id': user.auth_user_id,
                    'diner_id': user.id,
                    'username': user.username,
                    'name': user.auth_user.get_full_name() or user.username,
                    'user_id': user.user_id,
                    'role': user.role,
                    'work_shift': user.work_shift,
                    'office_name': user.office.name if user.office else '-',
                    'entity_name': user.entity.name if user.entity else '-',
                    'tokens_to_allocate': allocated,
                    'preset_name': best_preset.name,
                })

        return Response({
            'total_users': len(matched_users),
            'total_tokens': total_tokens,
            'preset_breakdown': preset_breakdown,
            'matched_users': matched_users[:100],
        }, status=status.HTTP_200_OK)


class MonthlyAllocationScheduleViewSet(viewsets.ModelViewSet):
    queryset = MonthlyAllocationSchedule.objects.all()
    serializer_class = MonthlyAllocationScheduleSerializer
    permission_classes = [IsAdmin]

    @action(detail=True, methods=['post'], url_path='toggle-freeze')
    def toggle_freeze(self, request, pk=None):
        schedule = self.get_object()
        if schedule.status in ['draft', 'open']:
            schedule.status = 'frozen'
        elif schedule.status == 'frozen':
            schedule.status = 'open'
        schedule.save(update_fields=['status', 'updated_at'])
        return Response(MonthlyAllocationScheduleSerializer(schedule).data)

    @action(detail=False, methods=['get'], url_path='current')
    def current(self, request):
        details = get_next_schedule_details()
        schedule = MonthlyAllocationSchedule.objects.get(id=details['schedule_id'])
        serialized = MonthlyAllocationScheduleSerializer(schedule).data
        serialized['schedule_config'] = details
        return Response(serialized)


def get_next_schedule_details():
    setting = CanteenSetting.get_settings()
    schedule = get_or_create_active_monthly_batch(create_if_missing=False)
    tz_name = getattr(setting, 'timezone_name', 'Asia/Kolkata') or 'Asia/Kolkata'
    tz = _allocation_timezone(setting)
    scheduled = schedule.scheduled_datetime
    if not scheduled and schedule.cycle_date and schedule.scheduled_time:
        scheduled = datetime.combine(schedule.cycle_date, schedule.scheduled_time).replace(tzinfo=tz)
        schedule.scheduled_datetime = scheduled
        schedule.scheduled_at = scheduled
        schedule.save(update_fields=['scheduled_datetime', 'scheduled_at'])

    if scheduled:
        scheduled_local = scheduled.astimezone(tz)
        time_diff = scheduled_local - timezone.now().astimezone(tz)
        total_seconds = max(0, int(time_diff.total_seconds()))
    else:
        scheduled_local = None
        total_seconds = 0
    days = total_seconds // 86400
    hours = (total_seconds % 86400) // 3600
    minutes = (total_seconds % 3600) // 60
    seconds = total_seconds % 60

    alloc_day = schedule.cycle_date.day if schedule.cycle_date else (setting.token_allocation_day or None)
    alloc_time = schedule.scheduled_time.strftime('%H:%M:%S') if schedule.scheduled_time else (
        setting.token_allocation_time.strftime('%H:%M:%S') if setting.token_allocation_time else None
    )

    return {
        'allocation_day': alloc_day,
        'allocation_time': alloc_time,
        'next_run_datetime': scheduled_local.isoformat() if scheduled_local else (scheduled.isoformat() if scheduled else None),
        'status': schedule.status,
        'timezone': tz_name,
        'cycle_date': schedule.cycle_date.isoformat() if schedule.cycle_date else None,
        'days_remaining': days,
        'hours_remaining': hours,
        'minutes_remaining': minutes,
        'seconds_remaining': seconds,
        'total_seconds_remaining': total_seconds,
        'schedule_id': schedule.id,
    }


@api_view(['GET', 'PATCH'])
@permission_classes([IsAdminOrSuperAdmin])
def token_schedule_config_view(request):
    setting = CanteenSetting.get_settings()

    if request.method == 'GET':
        data = get_next_schedule_details()
        return Response(data, status=status.HTTP_200_OK)

    elif request.method == 'PATCH':
        if _allocation_mutations_frozen():
            return Response(
                {'error': 'Allocation schedules are frozen while the execution window is locked or completed.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        from zoneinfo import ZoneInfo
        from datetime import datetime, date, time
        data = request.data
        day = data.get('allocation_day')
        time_str = data.get('allocation_time')
        tz_name = data.get('timezone')

        if day is not None:
            try:
                day_int = int(day)
            except (ValueError, TypeError):
                return Response({'error': 'Allocation day must be a valid integer.'}, status=status.HTTP_400_BAD_REQUEST)
            if day_int < 1 or day_int > 28:
                return Response(
                    {'error': 'Allocation day must be between 1 and 28 to ensure consistent monthly execution across all calendar months.'},
                    status=status.HTTP_400_BAD_REQUEST
                )
            setting.token_allocation_day = day_int

        if time_str is not None:
            parsed_time = None
            for fmt in ['%H:%M:%S', '%H:%M', '%I:%M %p', '%I:%M:%S %p']:
                try:
                    parsed_time = datetime.strptime(str(time_str).strip(), fmt).time()
                    break
                except ValueError:
                    continue
            if not parsed_time:
                return Response(
                    {'error': f"Invalid time format '{time_str}'. Please provide HH:MM or HH:MM:SS."},
                    status=status.HTTP_400_BAD_REQUEST
                )
            setting.token_allocation_time = parsed_time

        if tz_name is not None:
            try:
                ZoneInfo(str(tz_name).strip())
                setting.timezone_name = str(tz_name).strip()
            except Exception:
                return Response({'error': f"Invalid timezone '{tz_name}'."}, status=status.HTTP_400_BAD_REQUEST)

        setting.save()

        # Update active schedule with patched day and time
        schedule = get_or_create_active_monthly_batch(create_if_missing=True)
        tz = _allocation_timezone(setting)
        now_local = timezone.now().astimezone(tz)
        cycle_month = schedule.cycle_month or now_local.date().replace(day=1)
        alloc_day = setting.token_allocation_day or (schedule.cycle_date.day if schedule.cycle_date else now_local.day)
        alloc_day = min(28, max(1, alloc_day))
        alloc_date = date(cycle_month.year, cycle_month.month, alloc_day)
        schedule.cycle_date = alloc_date
        schedule.cycle_month = cycle_month

        alloc_time = setting.token_allocation_time or schedule.scheduled_time or time(9, 0)
        schedule.scheduled_time = alloc_time

        sched_dt_local = datetime.combine(alloc_date, alloc_time).replace(tzinfo=tz)
        schedule.scheduled_datetime = sched_dt_local
        schedule.scheduled_at = sched_dt_local
        if schedule.status in ('unscheduled', 'drafting'):
            schedule.status = 'scheduled'
        schedule.save()

        res_data = get_next_schedule_details()
        return Response(res_data, status=status.HTTP_200_OK)


def get_or_create_active_monthly_batch(create_if_missing=True):
    from zoneinfo import ZoneInfo
    from datetime import datetime, date, timedelta
    setting = CanteenSetting.get_settings()
    try:
        tz = ZoneInfo(setting.timezone_name or 'Asia/Kolkata')
    except Exception:
        tz = ZoneInfo('Asia/Kolkata')
    now_local = timezone.now().astimezone(tz)

    # 1. Search for an active upcoming batch
    active_batch = (
        MonthlyAllocationSchedule.objects.filter(
            status__in=['drafting', 'unscheduled', 'scheduled', 'locked', 'processing', 'failed', 'open', 'draft', 'frozen']
        )
        .order_by('scheduled_datetime', 'cycle_month', 'cycle_date')
        .first()
    )

    if not active_batch:
        # Determine target cycle month based on latest completed batch
        latest_completed = (
            MonthlyAllocationSchedule.objects.filter(status='completed')
            .order_by('-cycle_month', '-cycle_date', '-executed_at')
            .first()
        )
        current_month = date(now_local.year, now_local.month, 1)
        if (
            not create_if_missing
            and latest_completed
            and latest_completed.cycle_month
            and latest_completed.cycle_month.replace(day=1) == current_month
        ):
            return latest_completed
        if latest_completed and latest_completed.cycle_month:
            comp_m = latest_completed.cycle_month
            if comp_m.year == now_local.year and comp_m.month == now_local.month:
                next_m = 1 if now_local.month == 12 else now_local.month + 1
                next_y = now_local.year + 1 if now_local.month == 12 else now_local.year
                target_month = date(next_y, next_m, 1)
            else:
                target_month = date(now_local.year, now_local.month, 1)
        else:
            target_month = date(now_local.year, now_local.month, 1)

        active_batch = MonthlyAllocationSchedule.objects.create(
            batch_name=f"{target_month.strftime('%B %Y')} Monthly Allocation Batch",
            cycle_month=target_month,
            status='unscheduled',
        )

    # Ensure batch_name, cycle_month, scheduled_datetime are populated
    updated = False
    if not active_batch.cycle_month:
        active_batch.cycle_month = (active_batch.cycle_date or now_local.date()).replace(day=1)
        updated = True
    if not active_batch.batch_name:
        active_batch.batch_name = f"{active_batch.cycle_month.strftime('%B %Y')} Monthly Allocation Batch"
        updated = True
    # Lock status automatically in the final 15-minute pre-run window.
    scheduled = active_batch.scheduled_datetime
    if scheduled and active_batch.status in ['scheduled', 'open']:
        diff_secs = (scheduled - now_local).total_seconds()
        if 0 < diff_secs <= 900:
            active_batch.status = 'locked'
            updated = True

    if updated:
        active_batch.save()

    return active_batch


def _allocation_timezone(setting=None):
    setting = setting or CanteenSetting.get_settings()
    try:
        return ZoneInfo(setting.timezone_name or 'Asia/Kolkata')
    except Exception:
        return ZoneInfo('Asia/Kolkata')


def _allocation_mutations_frozen():
    setting = CanteenSetting.get_settings()
    batch = get_or_create_active_monthly_batch(create_if_missing=False)
    if not batch:
        return False
    return _allocation_window_state(batch, setting)['window_phase'] in {'locked', 'processing'}


def _canonical_batch_status(status_value):
    return {
        'open': 'scheduled',
        'draft': 'scheduled',
        'frozen': 'locked',
    }.get(status_value, status_value)


def _active_allocation_presets():
    presets = list(
        TokenAllocationPreset.objects.filter(is_active=True)
        .order_by('-priority', '-created_at', 'id')
        .prefetch_related('offices', 'entities')
    )
    for preset in presets:
        preset._cache_office_ids = set(preset.offices.values_list('id', flat=True))
        preset._cache_entity_ids = set(preset.entities.values_list('id', flat=True))
    return presets


def _preset_match_score(user, preset):
    score = 0
    if preset._cache_office_ids:
        if not user.office_id or user.office_id not in preset._cache_office_ids:
            return None
        score += 8
    if preset._cache_entity_ids:
        if not user.entity_id or user.entity_id not in preset._cache_entity_ids:
            return None
        score += 4
    user_shift = (user.work_shift or 'day').lower().replace('_shift', '')
    if preset.shifts:
        if user_shift not in preset.shifts:
            return None
        score += 2
    if preset.roles:
        if user.role not in preset.roles:
            return None
        score += 1
    return score


def _resolve_allocation_preset(user, presets):
    winner = None
    winning_key = None
    for preset in presets:
        score = _preset_match_score(user, preset)
        if score is None:
            continue
        key = (
            score,
            preset.priority or 0,
            preset.created_at.timestamp() if preset.created_at else 0,
            preset.id or 0,
        )
        if winning_key is None or key > winning_key:
            winner, winning_key = preset, key
    return winner


def _rule_scope_label(preset):
    parts = []
    if preset._cache_office_ids:
        parts.append('Office')
    if preset._cache_entity_ids:
        parts.append('Entity')
    if preset.shifts:
        parts.append('Shift')
    if preset.roles:
        parts.append('Role')
    return ' · '.join(parts) if parts else 'All eligible diners'


def _allocation_window_state(batch, setting, now_local=None):
    tz = _allocation_timezone(setting)
    now_local = now_local or timezone.now().astimezone(tz)
    scheduled = batch.scheduled_datetime if batch.status != 'unscheduled' else None
    if scheduled:
        scheduled = scheduled.astimezone(tz)
        remaining = max(0, int((scheduled - now_local).total_seconds()))
    else:
        remaining = None
    if remaining is None:
        days = hours = None
    else:
        days, remainder = divmod(remaining, 86400)
        hours = remainder // 3600
    if batch.status == 'completed':
        phase = 'completed'
        message = 'This allocation cycle has completed.'
    elif not scheduled:
        phase = 'unscheduled'
        message = 'No execution date or time has been configured. An admin must save the batch schedule.'
    elif batch.status in ['locked', 'frozen', 'processing'] or (scheduled and 0 <= remaining <= 900):
        phase = 'locked'
        message = 'Allocation window is locked for atomic processing.'
    elif scheduled and 0 < remaining <= (setting.reminder_days_before_reset or 3) * 86400:
        phase = 'reminder_active'
        message = f'Upcoming allocation executes in {days} days. Review category quotas before lock.'
    else:
        phase = 'open'
        message = 'Allocation window is open for rule and schedule updates.'
    return {
        'window_phase': phase,
        'days_remaining': days,
        'hours_remaining': hours,
        'time_remaining_seconds': remaining,
        'reminder_days_threshold': setting.reminder_days_before_reset or 3,
        'message': message,
        'scheduled_datetime': scheduled.isoformat() if scheduled else None,
    }


def _allocation_milestone_values(batch, setting, tz):
    scheduled = batch.scheduled_datetime
    if batch.status == 'unscheduled' or not scheduled:
        return {
            'scheduled_datetime': None,
            'scheduled_date': None,
            'scheduled_time': None,
            'window_opened_at': None,
            'reminder_window_at': None,
            'pre_run_lock_at': None,
            'scheduled_run_at': None,
        }

    from datetime import timedelta
    scheduled = scheduled.astimezone(tz)
    return {
        'scheduled_datetime': scheduled.isoformat(),
        'scheduled_date': scheduled.date().isoformat(),
        'scheduled_time': scheduled.strftime('%H:%M'),
        'window_opened_at': batch.created_at.astimezone(tz).isoformat() if batch.created_at else None,
        'reminder_window_at': (scheduled - timedelta(days=setting.reminder_days_before_reset or 3)).isoformat(),
        'pre_run_lock_at': (scheduled - timedelta(minutes=15)).isoformat(),
        'scheduled_run_at': scheduled.isoformat(),
    }


def _batch_top_up_metrics(cycle_month, office_id=None):
    distributions = TokenDistribution.objects.filter(allocation_month=cycle_month)
    if office_id is not None:
        distributions = distributions.filter(diner__office_id=office_id)
    totals = distributions.aggregate(
        top_up_tokens=Coalesce(Sum('top_up_tokens'), 0),
        top_up_count=Coalesce(Sum('top_up_count'), 0),
        base_tokens=Coalesce(Sum('base_allocated_tokens'), 0),
        users_credited=Count('diner_id'),
    )
    return {key: int(value or 0) for key, value in totals.items()}


def _batch_category_breakdown(cycle_month, office_id=None):
    if not cycle_month:
        return []
    distributions = TokenDistribution.objects.filter(allocation_month=cycle_month, diner__isnull=False)
    if office_id is not None:
        distributions = distributions.filter(diner__office_id=office_id)
    rows = (
        distributions
        .values('diner__diner_type', 'diner__work_shift', 'diner__office__name', 'diner__entity__name')
        .annotate(
            users_count=Count('diner_id'),
            base_tokens=Coalesce(Sum('base_allocated_tokens'), 0),
            top_up_tokens=Coalesce(Sum('top_up_tokens'), 0),
        )
        .order_by('diner__office__name', 'diner__entity__name', 'diner__work_shift', 'diner__diner_type')
    )
    return [{
        'scope_label': ' · '.join(filter(None, [
            row['diner__office__name'],
            row['diner__entity__name'],
            row['diner__work_shift'],
            row['diner__diner_type'],
        ])) or 'Unassigned',
        'role': row['diner__diner_type'] or '',
        'shift': row['diner__work_shift'] or '',
        'office': row['diner__office__name'] or '',
        'entity': row['diner__entity__name'] or '',
        'users_count': row['users_count'],
        'base_tokens': int(row['base_tokens'] or 0),
        'top_up_tokens': int(row['top_up_tokens'] or 0),
    } for row in rows]


@api_view(['POST'])
@permission_classes([IsAdminOrSuperAdmin])
def token_batch_create_view(request):
    is_super = getattr(request.user, 'is_superuser', False) or getattr(request.user, 'role', '') == 'super_admin'
    office_id = resolve_scoped_office_id(request)
    raw_office = request.data.get('office_id')
    if is_super and raw_office in ('all', '', None):
        office_id = None
    elif office_id is None and raw_office not in (None, '', 'all'):
        try:
            office_id = Office.objects.get(pk=int(raw_office), is_active=True).id
        except (ValueError, Office.DoesNotExist):
            return Response({'error': 'Select an active office.'}, status=400)
    elif office_id is None and not is_super:
        return Response({'error': 'Select an office before creating a distribution batch.'}, status=400)
    now_local = timezone.now().astimezone(_allocation_timezone())
    batch_name = f"{now_local.strftime('%B %Y')} Global Token Distribution" if (is_super and office_id is None) else f"{now_local.strftime('%B %Y')} Token Distribution"
    batch = MonthlyAllocationSchedule.objects.create(
        office_id=office_id, cycle_month=now_local.date().replace(day=1),
        batch_name=batch_name, status='drafting',
        scheduled_datetime=None, scheduled_at=None, scheduled_time=None,
    )
    return Response({'id': batch.id, 'status': batch.status}, status=201)


@api_view(['POST'])
@permission_classes([IsAdminOrSuperAdmin])
def token_batch_rule_create_view(request, batch_id):
    office_id = resolve_scoped_office_id(request)
    batches = MonthlyAllocationSchedule.objects.filter(pk=batch_id)
    if office_id is not None:
        batches = batches.filter(office_id=office_id)
    batch = batches.first()
    if not batch or batch.status not in ('drafting', 'unscheduled', 'scheduled'):
        return Response({'error': 'This batch cannot be edited.'}, status=400)
    try:
        quota = int(request.data.get('tokens_to_allocate') if 'tokens_to_allocate' in request.data else request.data.get('tokens'))
        if quota <= 0:
            raise ValueError()
    except (TypeError, ValueError):
        return Response({'error': 'Enter a positive monthly token quota.'}, status=400)

    raw_entity = request.data.get('entity_id') if 'entity_id' in request.data else request.data.get('entity')
    if raw_entity in (None, '', 'all', 'null', 'undefined', 0, '0'):
        entity_id = None
    else:
        try:
            entity_id = int(raw_entity)
        except (TypeError, ValueError):
            entity_id = None

    raw_shift = request.data.get('work_shift') or request.data.get('shift') or ''
    shift_val = normalize_shift(raw_shift)
    if shift_val in ('all', 'all_shifts', ''):
        shift_val = ''

    raw_role = request.data.get('diner_type') or request.data.get('role') or ''
    role_val = normalize_role(raw_role)
    if role_val in ('all', 'all roles', 'all_roles', '', None):
        role_val = ''

    shifts = [shift_val] if shift_val else []
    roles = [role_val] if role_val else []

    preset = TokenAllocationPreset.objects.create(
        name=f"{request.data.get('entity_name') or 'All Entities'} · {shift_val or 'all'} · {role_val or 'all'} · {quota} tk",
        tokens_to_allocate=quota,
        is_active=True,
        shifts=shifts,
        roles=roles,
        diner_type=role_val,
        created_by=request.user,
    )
    if entity_id:
        entity_qs = Entity.objects.filter(pk=entity_id, is_active=True)
        if batch.office_id:
            entity_qs = entity_qs.filter(Q(office_id=batch.office_id) | Q(office__isnull=True))
        entity = entity_qs.first()
        if not entity:
            preset.delete()
            return Response({'error': 'Entity is outside this office scope.'}, status=400)
        preset.entities.add(entity)
    raw_rule_office = request.data.get('office_id') if 'office_id' in request.data else request.data.get('office')
    if batch.office_id:
        preset.office = batch.office
        preset.offices.add(batch.office)
        preset.save(update_fields=['office'])
    elif raw_rule_office and raw_rule_office not in ('all', '', None, 0, '0'):
        try:
            rule_office = Office.objects.get(pk=int(raw_rule_office), is_active=True)
            preset.office = rule_office
            preset.offices.add(rule_office)
            preset.save(update_fields=['office'])
        except (ValueError, Office.DoesNotExist):
            pass
    batch.group_rules.add(preset)
    return Response({'id': preset.id}, status=201)


@api_view(['DELETE'])
@permission_classes([IsAdminOrSuperAdmin])
def token_batch_rule_delete_view(request, batch_id, rule_id):
    office_id = resolve_scoped_office_id(request)
    batches = MonthlyAllocationSchedule.objects.filter(pk=batch_id)
    if office_id is not None:
        batches = batches.filter(office_id=office_id)
    batch = batches.first()
    if not batch or batch.status not in ('drafting', 'unscheduled', 'scheduled'):
        return Response({'error': 'This batch cannot be edited.'}, status=400)
    batch.group_rules.remove(rule_id)
    return Response(status=204)


@api_view(['POST'])
@permission_classes([IsAdminOrSuperAdmin])
@parser_classes([MultiPartParser, FormParser])
def token_batch_upload_leaves_view(request, batch_id):
    office_id = resolve_scoped_office_id(request)
    batches = MonthlyAllocationSchedule.objects.filter(pk=batch_id)
    if office_id is not None:
        batches = batches.filter(office_id=office_id)
    batch = batches.first()
    uploaded = request.FILES.get('file')
    if not batch or not uploaded or batch.status in ('completed', 'failed'):
        return Response({'error': 'Choose a CSV file for a valid batch.'}, status=400)
    try:
        decoded = uploaded.read().decode('utf-8-sig')
        reader = csv.DictReader(io.StringIO(decoded))
        rows = list(reader)
        adjustments = []
        for row in rows:
            badge = (row.get('badge_id') or row.get('badge') or '').strip()
            days = int(row.get('leave_days') or 0)
            diner = CafeteriaDiner.objects.filter(badge_id=badge, office_id=batch.office_id, is_active=True).first()
            if diner and days >= 0:
                adjustments.append(DinerLeaveAdjustment(batch=batch, diner=diner, leave_days=days))
    except (UnicodeDecodeError, csv.Error, TypeError, ValueError):
        return Response({'error': 'CSV must contain badge_id and leave_days columns.'}, status=400)
    with transaction.atomic():
        DinerLeaveAdjustment.objects.filter(batch=batch).delete()
        DinerLeaveAdjustment.objects.bulk_create(adjustments)
    return Response({'count': len(adjustments)})


@api_view(['POST'])
@permission_classes([IsAdminOrSuperAdmin])
def token_batch_execute_now_view(request, batch_id):
    """
    Immediately execute token distribution for a MonthlyAllocationSchedule batch.
    - Locked to request.user.office for admin / operations
    - Allowed for any batch for super_admin
    """
    from .token_service import execute_allocation_batch

    office_id = resolve_scoped_office_id(request)
    batches = MonthlyAllocationSchedule.objects.filter(pk=batch_id)
    if office_id is not None:
        batches = batches.filter(office_id=office_id)
    batch = batches.first()
    if not batch:
        return Response({'error': 'Batch not found or outside your office scope.'}, status=status.HTTP_404_NOT_FOUND)

    try:
        result = execute_allocation_batch(batch.id, triggered_by=request.user)
        return Response(result, status=status.HTTP_200_OK)
    except Exception as exc:
        return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)


@api_view(['GET'])
@permission_classes([IsAdminOrSuperAdmin])
def token_allocation_workspace_view(request):
    """Canonical state for the allocation workspace and its lifecycle timeline."""
    setting = CanteenSetting.get_settings()
    tz = _allocation_timezone(setting)
    now_local = timezone.now().astimezone(tz)

    is_super = getattr(request.user, 'is_superuser', False) or getattr(request.user, 'role', '') == 'super_admin'
    raw_office_param = request.query_params.get('office_id')

    is_all_offices = is_super and (raw_office_param in ('all', '', None))

    if is_all_offices:
        office_id = None
    else:
        office_id = resolve_scoped_office_id(request)
        if office_id is None and not is_super:
            first_office = Office.objects.filter(is_active=True).first()
            if first_office:
                office_id = first_office.id

    batch_id = request.query_params.get('batch_id')
    if batch_id:
        batch_qs = MonthlyAllocationSchedule.objects.filter(pk=batch_id)
        if office_id is not None:
            batch_qs = batch_qs.filter(office_id=office_id)
        elif is_all_offices:
            batch_qs = batch_qs.filter(office__isnull=True)
        batch = batch_qs.first()
        if not batch:
            return Response({'error': 'Batch not found for the selected office.'}, status=404)
    else:
        batch_qs = MonthlyAllocationSchedule.objects.filter(status__in=['unscheduled', 'drafting', 'scheduled', 'locked'])
        if office_id is not None:
            batch_qs = batch_qs.filter(office_id=office_id)
        elif is_all_offices:
            batch_qs = batch_qs.filter(office__isnull=True)
        batch = batch_qs.order_by('-created_at').first()
        if not batch:
            batch = MonthlyAllocationSchedule.objects.create(
                office_id=office_id,
                cycle_month=now_local.date().replace(day=1),
                batch_name=f"{now_local.strftime('%B %Y')} Global Token Distribution" if is_all_offices else f"{now_local.strftime('%B %Y')} Token Distribution",
                status='drafting',
                scheduled_datetime=None,
                scheduled_at=None,
                scheduled_time=None,
            )

    if is_all_offices or (batch.office_id is None):
        office_name = 'All Offices'
        resp_office_id = 'all'
    else:
        office_name = batch.office.name if batch.office else (Office.objects.filter(pk=office_id).values_list('name', flat=True).first() if office_id else 'All Offices')
        resp_office_id = batch.office_id

    presets = list(batch.group_rules.all().prefetch_related('offices', 'entities').order_by('id'))
    if not presets:
        presets = _active_allocation_presets()
    diners_qs = CafeteriaDiner.objects.filter(
        is_active=True, auth_user__is_active=True, auth_user__is_deleted=False,
    ).select_related('entity', 'office', 'auth_user')
    if batch.office_id:
        diners_qs = diners_qs.filter(office_id=batch.office_id)
    else:
        diners_qs = diners_qs.filter(
            diner_type__in=['employee', 'intern', 'guest'],
            office__is_active=True,
        )
    diners = list(diners_qs)
    adjustments = dict(batch.leave_adjustments.values_list('diner_id', 'leave_days'))
    rules = []
    for preset in presets:
        office_ids = set(preset.offices.values_list('id', flat=True))
        if preset.office_id:
            office_ids.add(preset.office_id)
        entity_ids = set(preset.entities.values_list('id', flat=True))
        preset_shifts = [str(s).strip().lower() for s in (preset.shifts or []) if str(s).strip()]
        preset_shifts = [s for s in preset_shifts if s not in ('all', 'all_shifts', '')]
        preset_roles = [str(r).strip().lower() for r in (preset.roles or []) if str(r).strip()]
        preset_roles = [r for r in preset_roles if r not in ('all', 'all_roles', '')]

        matched = [
            d for d in diners
            if (not office_ids or d.office_id in office_ids)
            and (not entity_ids or d.entity_id in entity_ids)
            and (not preset_shifts or d.work_shift in preset_shifts)
            and (not preset_roles or d.diner_type in preset_roles)
        ]
        leave = sum(adjustments.get(d.id, 0) for d in matched)
        rate = int(preset.tokens_to_allocate)
        max_tokens = rate * len(matched)
        preset._cache_office_ids = office_ids
        preset._cache_entity_ids = entity_ids
        rules.append({
            'id': preset.id,
            'name': preset.name,
            'scope_label': _rule_scope_label(preset),
            'entity': ', '.join(e.name for e in preset.entities.all()) or 'All Entities',
            'entities': [{'id': e.id, 'name': e.name} for e in preset.entities.all()],
            'shift': ', '.join(preset.shifts) if preset.shifts else 'All Shifts',
            'shifts': preset.shifts,
            'role': ', '.join(preset.roles) if preset.roles else 'All Roles',
            'roles': preset.roles,
            'tokens_to_allocate': rate,
            'matched_diners': len(matched),
            'leave_days': leave,
            'max_tokens': max_tokens,
        })
    if batch.office_id:
        history_qs = MonthlyAllocationSchedule.objects.filter(office_id=batch.office_id, status__in=['scheduled', 'locked', 'completed']).exclude(pk=batch.pk).order_by('-scheduled_datetime', '-created_at')[:100]
    else:
        history_qs = MonthlyAllocationSchedule.objects.filter(office__isnull=True, status__in=['scheduled', 'locked', 'completed']).exclude(pk=batch.pk).order_by('-scheduled_datetime', '-created_at')[:100]

    history = [{'id': item.id, 'batch_name': item.batch_name, 'scheduled_datetime': item.scheduled_datetime.isoformat() if item.scheduled_datetime else None, 'executed_at': item.executed_at.isoformat() if item.executed_at else None, 'status': item.status, 'groups_count': item.group_rules.count(), 'total_diners': item.total_users_impacted, 'total_tokens': item.total_tokens_allocated} for item in history_qs]

    # Calculate non-overlapping matched diners and total tokens via resolve_preset_for_diner
    matched_diner_ids = set()
    total_planned = 0
    for diner in diners:
        p = resolve_preset_for_diner(diner, presets)
        if p:
            matched_diner_ids.add(diner.id)
            leave_d = adjustments.get(diner.id, 0)
            total_planned += max(0, int(p.tokens_to_allocate) - leave_d)
    total_diners = len(matched_diner_ids)
    if batch.office_id:
        entities_list = list(Entity.objects.filter(is_active=True).filter(Q(office_id=batch.office_id) | Q(office__isnull=True)).values('id', 'name'))
    else:
        entities_list = list(Entity.objects.filter(is_active=True).values('id', 'name'))

    milestones = _allocation_milestone_values(batch, setting, tz)
    timeline_nodes = [{
        'id': f'batch-{batch.id}',
        'batch_name': batch.batch_name,
        'status': batch.status,
        'scheduled_datetime': batch.scheduled_datetime.isoformat() if batch.scheduled_datetime else None,
        'milestones': [
            {'key': 'window_opened', 'label': 'Window Opened', 'datetime': milestones.get('window_opened_at')},
            {'key': 'reminder', 'label': 'Reminder Window', 'datetime': milestones.get('reminder_window_at')},
            {'key': 'pre_run_lock', 'label': 'Pre-run Lock', 'datetime': milestones.get('pre_run_lock_at')},
            {'key': 'scheduled_run', 'label': 'Scheduled Run', 'datetime': milestones.get('scheduled_run_at')},
        ],
    }]

    return Response({
        'office_id': resp_office_id,
        'office_name': office_name,
        'active_batch': {
            'id': batch.id,
            'status': batch.status,
            'batch_name': batch.batch_name,
            'scheduled_datetime': batch.scheduled_datetime.isoformat() if batch.scheduled_datetime else None,
            'leave_count': len(adjustments),
        },
        'rules': rules,
        'group_rules': rules,
        'grouped_rules': rules,
        'reminder_state': _allocation_window_state(batch, setting, now_local),
        'summary': {
            'active_rules_count': len(rules),
            'total_eligible_diners': len(diners),
            'matched_diners': total_diners if rules else len(diners),
            'total_diners': total_diners,
            'total_planned_tokens': total_planned,
            'total_tokens': total_planned,
            'grand_total_tokens': total_planned,
        },
        'timeline_nodes': timeline_nodes,
        'timeline_batches': history,
        'batches_history': history,
        'entities': entities_list,
        'shifts': [{'value': v, 'label': label} for v, label in CafeteriaDiner.SHIFT_CHOICES],
        'roles': [{'value': v, 'label': label} for v, label in CafeteriaDiner.DINER_TYPE_CHOICES],
        'audit_logs': list(SystemActivityLog.objects.filter(metadata__batch_id=batch.id).order_by('-created_at').values('id', 'action_category', 'description', 'metadata', 'created_at')[:50]),
        'activity_logs': list(SystemActivityLog.objects.filter(metadata__batch_id=batch.id).order_by('-created_at').values('id', 'action_category', 'description', 'created_at')[:50]),
    })


@api_view(['PATCH'])
@permission_classes([IsSuperAdmin])
def token_allocation_policies_view(request):
    """Update the policy values that drive the allocation reminder and reset behavior."""
    setting = CanteenSetting.get_settings()
    reminder_days = request.data.get('reminder_days_before_reset')
    carryover = request.data.get('allow_token_carryover')
    if reminder_days is not None:
        try:
            reminder_days = int(reminder_days)
        except (TypeError, ValueError):
            return Response({'error': 'Reminder lead time must be a whole number.'}, status=status.HTTP_400_BAD_REQUEST)
        if not 1 <= reminder_days <= 15:
            return Response({'error': 'Reminder lead time must be between 1 and 15 days.'}, status=status.HTTP_400_BAD_REQUEST)
        setting.reminder_days_before_reset = reminder_days
    if carryover is not None:
        setting.allow_token_carryover = bool(carryover) if not isinstance(carryover, str) else carryover.lower() in ['true', '1', 'yes', 'on']
    setting.updated_by = request.user
    setting.save(update_fields=['reminder_days_before_reset', 'allow_token_carryover', 'updated_by', 'updated_at'])
    log_system_activity(
        request.user, 'token_allocated', 'Updated token allocation reminder and carryover policy.',
        {'reminder_days_before_reset': setting.reminder_days_before_reset, 'allow_token_carryover': setting.allow_token_carryover},
    )
    return Response({
        'reminder_days_before_reset': setting.reminder_days_before_reset,
        'allow_token_carryover': setting.allow_token_carryover,
        'timezone_name': setting.timezone_name,
    })


@api_view(['POST'])
@permission_classes([IsSuperAdmin])
def initialize_next_allocation_batch_view(request):
    active = MonthlyAllocationSchedule.objects.filter(
        status__in=['scheduled', 'locked', 'processing', 'failed', 'open', 'draft', 'frozen']
    ).first()
    if active:
        return Response({'error': 'An allocation batch is already active.'}, status=status.HTTP_409_CONFLICT)
    if not MonthlyAllocationSchedule.objects.filter(status='completed').exists():
        return Response({'error': 'Complete an allocation cycle before initializing the next batch.'}, status=status.HTTP_400_BAD_REQUEST)
    batch = get_or_create_active_monthly_batch()
    return Response({
        'id': batch.id,
        'batch_name': batch.batch_name,
        'cycle_month': batch.cycle_month.isoformat() if batch.cycle_month else None,
        'status': batch.status,
    }, status=status.HTTP_201_CREATED)


@api_view(['GET'])
@permission_classes([IsAdminOrSuperAdmin])
def batch_timeline_view(request):
    """
    Unified Monthly Allocation Batch Timeline API:
    Retrieves the upcoming batch, category rules grouped in the batch,
    real-time user/token liability totals, and past completed batches.
    """
    setting = CanteenSetting.get_settings()
    tz = _allocation_timezone(setting)
    now_local = timezone.now().astimezone(tz)

    batch = get_or_create_active_monthly_batch(create_if_missing=False)

    active_presets = _active_allocation_presets()

    eligible_users = list(
        CafeteriaDiner.objects.filter(
            auth_user__is_deleted=False,
            auth_user__is_active=True,
            is_active=True,
        ).select_related('office', 'entity', 'auth_user')
    )

    grouped_rules = []
    matched_user_ids = set()
    total_tokens = 0

    for preset in active_presets:
        rule_matched_count = 0
        preset_offices = preset._cache_office_ids
        preset_entities = preset._cache_entity_ids
        preset_shifts = preset.shifts or []
        preset_roles = preset.roles or []

        for user in eligible_users:
            if preset_offices and (not user.office_id or user.office_id not in preset_offices):
                continue
            if preset_entities and (not user.entity_id or user.entity_id not in preset_entities):
                continue
            user_shift = (user.work_shift or 'day').lower()
            if preset_shifts and user_shift not in preset_shifts:
                continue
            if preset_roles and user.role not in preset_roles:
                continue
            rule_matched_count += 1

        subtotal = rule_matched_count * preset.tokens_to_allocate
        grouped_rules.append({
            'id': preset.id,
            'name': preset.name,
            'offices': [{'id': o.id, 'name': o.name, 'code': o.code} for o in preset.offices.all()],
            'entities': [{'id': e.id, 'name': e.name, 'code': e.code} for e in preset.entities.all()],
            'shifts': preset.shifts,
            'roles': preset.roles,
            'tokens_to_allocate': preset.tokens_to_allocate,
            'priority': preset.priority,
            'is_active': preset.is_active,
            'matched_users_count': rule_matched_count,
            'subtotal_tokens': subtotal,
        })

    # Priority resolution across all active category rules
    for user in eligible_users:
        best_preset = _resolve_allocation_preset(user, active_presets)

        if best_preset:
            matched_user_ids.add(user.id)
            total_tokens += best_preset.tokens_to_allocate

    # Persist live group totals into the active schedule record
    batch.total_rules_count = len(grouped_rules)
    batch.total_users_impacted = len(matched_user_ids)
    batch.total_tokens_allocated = total_tokens
    batch.save(update_fields=['total_rules_count', 'total_users_impacted', 'total_tokens_allocated', 'updated_at'])

    # Format timing & countdown
    sched_dt = batch.scheduled_datetime if batch.status != 'unscheduled' else None
    milestones_payload = _allocation_milestone_values(batch, setting, tz)
    if sched_dt:
        sched_dt_kolkata = sched_dt.astimezone(tz)
        diff = sched_dt_kolkata - now_local
        total_seconds = int(diff.total_seconds())
        is_due = total_seconds <= 0
        rem_seconds = max(0, total_seconds)
        days = rem_seconds // 86400
        hours = (rem_seconds % 86400) // 3600
        minutes = (rem_seconds % 3600) // 60
        seconds = rem_seconds % 60
        scheduled_date_str = sched_dt_kolkata.strftime('%Y-%m-%d')
        scheduled_time_str = sched_dt_kolkata.strftime('%H:%M')
        iso_dt = sched_dt_kolkata.isoformat()
    else:
        is_due = False
        days = hours = minutes = seconds = total_seconds = None
        scheduled_date_str = scheduled_time_str = None
        iso_dt = None

    past_batches_qs = (
        MonthlyAllocationSchedule.objects.filter(status='completed')
        .order_by('-executed_at', '-cycle_month')[:10]
    )
    past_batches = [
        {
            'id': pb.id,
            'batch_name': pb.batch_name or f"Allocation Batch {pb.cycle_month or pb.cycle_date}",
            'cycle_month': pb.cycle_month.isoformat() if pb.cycle_month else (pb.cycle_date.isoformat() if pb.cycle_date else None),
            'scheduled_datetime': pb.scheduled_datetime.isoformat() if pb.scheduled_datetime else (pb.scheduled_at.isoformat() if pb.scheduled_at else None),
            'executed_at': pb.executed_at.isoformat() if pb.executed_at else None,
            'status': pb.status,
            'status_display': pb.get_status_display(),
            'total_rules_count': pb.total_rules_count,
            'total_users_impacted': pb.total_users_impacted,
            'total_tokens_allocated': pb.total_tokens_allocated,
        }
        for pb in past_batches_qs
    ]

    return Response({
        'batch_id': batch.id,
        'batch_name': batch.batch_name,
        'cycle_month': batch.cycle_month.isoformat() if batch.cycle_month else None,
        'scheduled_datetime': iso_dt,
        'scheduled_date': scheduled_date_str,
        'scheduled_time': scheduled_time_str,
        'status': batch.status,
        'status_display': batch.get_status_display(),
        'reminder_state': _allocation_window_state(batch, setting, now_local),
        **milestones_payload,
        'countdown': {
            'is_due': is_due,
            'days': days,
            'hours': hours,
            'minutes': minutes,
            'seconds': seconds,
            'total_seconds': total_seconds,
        },
        'time_remaining_seconds': total_seconds,
        'grouped_rules': grouped_rules,
        'summary': {
            'total_categories': len(grouped_rules),
            'active_rules_count': sum(1 for rule in grouped_rules if rule.get('is_active')),
            'total_eligible_users': len(matched_user_ids),
            'grand_total_tokens': total_tokens,
        },
        'past_batches': past_batches,
    }, status=status.HTTP_200_OK)


@api_view(['PATCH'])
@permission_classes([IsAdminOrSuperAdmin])
def batch_timeline_schedule_view(request):
    """
    Configure the single unified Date and Time schedule for the active monthly batch.
    Payload: { "scheduled_date": "YYYY-MM-DD", "scheduled_time": "HH:MM" }
    """
    from datetime import datetime
    setting = CanteenSetting.get_settings()
    tz = _allocation_timezone(setting)
    now_local = timezone.now().astimezone(tz)

    data = request.data
    sched_date_str = data.get('scheduled_date')
    sched_time_str = data.get('scheduled_time')

    if not sched_date_str or not sched_time_str:
        return Response(
            {'error': 'Both scheduled_date (YYYY-MM-DD) and scheduled_time (HH:MM) are required.'},
            status=status.HTTP_400_BAD_REQUEST
        )

    try:
        parsed_date = datetime.strptime(str(sched_date_str).strip(), '%Y-%m-%d').date()
    except ValueError:
        return Response({'error': f"Invalid scheduled_date format '{sched_date_str}'. Expected YYYY-MM-DD."}, status=status.HTTP_400_BAD_REQUEST)

    parsed_time = None
    for fmt in ['%H:%M:%S', '%H:%M']:
        try:
            parsed_time = datetime.strptime(str(sched_time_str).strip(), fmt).time()
            break
        except ValueError:
            continue

    if not parsed_time:
        return Response({'error': f"Invalid scheduled_time format '{sched_time_str}'. Expected HH:MM or HH:MM:SS."}, status=status.HTTP_400_BAD_REQUEST)

    scheduled_dt = datetime.combine(parsed_date, parsed_time, tzinfo=tz)

    # Validate schedule is not in the past
    if scheduled_dt < (now_local - timezone.timedelta(minutes=15)):
        return Response({'error': 'Execution date and time cannot be scheduled in the past.'}, status=status.HTTP_400_BAD_REQUEST)

    batch_id = data.get('batch_id')
    if batch_id:
        batch_qs = MonthlyAllocationSchedule.objects.filter(pk=batch_id)
        office_id = resolve_scoped_office_id(request)
        if office_id is not None:
            batch_qs = batch_qs.filter(office_id=office_id)
        batch = batch_qs.first()
        if not batch:
            return Response({'error': 'Batch not found for the selected office.'}, status=404)
    else:
        batch = get_or_create_active_monthly_batch(create_if_missing=False)
    current_window = _allocation_window_state(batch, setting, now_local)
    if current_window['window_phase'] in ['locked', 'completed']:
        return Response({'error': 'Allocation window is locked or completed and cannot be rescheduled.'}, status=status.HTTP_400_BAD_REQUEST)

    if batch.status in ('completed', 'failed'):
        return Response({'error': 'Completed batches cannot be scheduled.'}, status=400)
    batch.scheduled_datetime = scheduled_dt
    batch.scheduled_at = scheduled_dt
    batch.scheduled_time = parsed_time
    batch.cycle_date = parsed_date
    batch.cycle_month = parsed_date.replace(day=1)
    batch.batch_name = f"{parsed_date.strftime('%B %Y')} Monthly Allocation Batch"
    batch.updated_by = request.user

    diff_sec = (scheduled_dt - now_local).total_seconds()
    if 0 < diff_sec <= 900:
        batch.status = 'locked'
    else:
        batch.status = 'scheduled'
    batch.save()

    log_system_activity(
        request.user,
        'token_allocated',
        f"Updated monthly allocation batch schedule to {scheduled_dt.strftime('%Y-%m-%d %H:%M %Z')}",
        metadata={'batch_id': batch.id, 'office_id': batch.office_id, 'scheduled_datetime': scheduled_dt.isoformat()}
    )

    return Response({
        'message': f"Batch schedule updated successfully: {scheduled_dt.strftime('%b %d, %Y at %I:%M %p %Z')}.",
        'batch_id': batch.id,
        'batch_name': batch.batch_name,
        'cycle_month': batch.cycle_month.isoformat(),
        'scheduled_datetime': scheduled_dt.isoformat(),
        'scheduled_date': sched_date_str,
        'scheduled_time': parsed_time.strftime('%H:%M'),
        'status': batch.status,
        'status_display': batch.get_status_display(),
    }, status=status.HTTP_200_OK)


@api_view(['GET'])
@permission_classes([IsAdminOrSuperAdmin])
def token_allocation_preview_view(request):
    """Live preview for the direct allocation form."""
    office_id = resolve_scoped_office_id(request)
    entity_id = request.query_params.get('entity_id') or None
    work_shift = request.query_params.get('work_shift', '')
    diner_type = request.query_params.get('diner_type', '')
    raw_tokens = request.query_params.get('tokens_per_user', 0)

    try:
        tokens = int(raw_tokens)
    except (TypeError, ValueError):
        raise DRFValidationError({'tokens_per_user': 'Enter a positive whole number.'})
    if tokens < 0:
        raise DRFValidationError({'tokens_per_user': 'Enter a positive whole number.'})

    return Response(get_direct_preview(
        office_id=office_id,
        entity_id=entity_id,
        work_shift=work_shift,
        diner_type=diner_type,
        tokens_per_user=tokens,
    ))


@api_view(['POST'])
@permission_classes([IsAdminOrSuperAdmin])
def token_allocate_direct_view(request):
    """One-step allocation: credit now or persist an exact-rule future schedule."""
    from .ws_events import broadcast_batch_event

    office_id = request.data.get('office_id', 'all')
    if not (request.user.is_superuser or request.user.role == 'super_admin'):
        office_id = request.user.office_id
        if not office_id:
            return Response({'detail': 'Your account is not assigned to an Office.'}, status=status.HTTP_400_BAD_REQUEST)

    mode = str(request.data.get('mode') or 'now').lower()
    if mode not in ('now', 'schedule'):
        return Response({'detail': 'mode must be "now" or "schedule".'}, status=status.HTTP_400_BAD_REQUEST)

    try:
        tokens = int(request.data.get('tokens_per_user'))
    except (TypeError, ValueError):
        return Response({'detail': 'tokens_per_user must be a positive integer.'}, status=status.HTTP_400_BAD_REQUEST)

    scheduled_datetime = None
    if mode == 'schedule':
        raw_schedule = request.data.get('scheduled_datetime')
        if not raw_schedule:
            return Response({'detail': 'scheduled_datetime is required for scheduled distribution.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            scheduled_datetime = datetime.fromisoformat(str(raw_schedule).replace('Z', '+00:00'))
        except ValueError:
            return Response({'detail': 'scheduled_datetime must be a valid ISO date and time.'}, status=status.HTTP_400_BAD_REQUEST)
        if timezone.is_naive(scheduled_datetime):
            scheduled_datetime = timezone.make_aware(scheduled_datetime, timezone.get_current_timezone())

    try:
        result = allocate_direct_tokens(
            admin_user=request.user,
            office_id=office_id,
            entity_id=request.data.get('entity_id') or None,
            work_shift=request.data.get('work_shift', ''),
            diner_type=request.data.get('diner_type', ''),
            tokens_per_user=tokens,
            mode=mode,
            scheduled_datetime=scheduled_datetime,
        )
    except ValueError as exc:
        return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

    broadcast_batch_event('allocation_created', None, {
        'allocation_kind': 'direct',
        'mode': mode,
        'office_id': office_id,
        'result': result,
    })
    return Response(result, status=status.HTTP_200_OK)


@api_view(['GET'])
@permission_classes([IsAdminOrSuperAdmin])
def token_direct_schedules_view(request):
    """Direct-allocation history for the admin tokens page."""
    office_id = resolve_scoped_office_id(request)
    qs = MonthlyAllocationSchedule.objects.filter(
        allocation_kind='direct',
    ).select_related('office', 'updated_by').order_by('-created_at')
    if office_id is not None:
        qs = qs.filter(office_id=office_id)
    return Response(MonthlyAllocationScheduleSerializer(qs, many=True, context={'request': request}).data)


def _get_scoped_direct_schedule(request, batch_id):
    batch = MonthlyAllocationSchedule.objects.filter(pk=batch_id, allocation_kind='direct').first()
    if not batch:
        return None, Response({'detail': 'Direct allocation schedule not found.'}, status=status.HTTP_404_NOT_FOUND)
    office_id = resolve_scoped_office_id(request)
    if office_id is not None and batch.office_id != office_id:
        return None, Response({'detail': 'You do not have access to this schedule.'}, status=status.HTTP_403_FORBIDDEN)
    return batch, None


@api_view(['POST'])
@permission_classes([IsAdminOrSuperAdmin])
def token_direct_schedule_run_now_view(request, batch_id):
    batch, error = _get_scoped_direct_schedule(request, batch_id)
    if error:
        return error
    if batch.status in ('completed', 'cancelled', 'failed'):
        return Response({'detail': 'This schedule can no longer be run.'}, status=status.HTTP_400_BAD_REQUEST)
    result = execute_direct_allocation_batch(batch.id, triggered_by=request.user)
    return Response(result, status=status.HTTP_200_OK)


@api_view(['POST'])
@permission_classes([IsAdminOrSuperAdmin])
def token_direct_schedule_cancel_view(request, batch_id):
    batch, error = _get_scoped_direct_schedule(request, batch_id)
    if error:
        return error
    try:
        result = cancel_direct_allocation_batch(batch.id, triggered_by=request.user)
    except ValueError as exc:
        return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
    return Response(result, status=status.HTTP_200_OK)


def _parse_grouped_datetime(raw_value):
    if not raw_value:
        raise ValueError('scheduled_datetime is required.')
    try:
        parsed = datetime.fromisoformat(str(raw_value).replace('Z', '+00:00'))
    except ValueError:
        raise ValueError('scheduled_datetime must be a valid ISO date and time.')
    if timezone.is_naive(parsed):
        parsed = timezone.make_aware(parsed, _allocation_timezone())
    return parsed


def _resolve_grouped_office_id(request):
    is_super = bool(request.user.is_superuser or getattr(request.user, 'role', '') == 'super_admin')
    if not is_super:
        office_id = getattr(request.user, 'office_id', None)
        if not office_id:
            raise ValueError('Your account is not assigned to an Office.')
        return office_id

    raw_office = request.data.get('office_id', 'all')
    if str(raw_office).strip().lower() in ('all', '', 'none', 'null', '0'):
        return None
    try:
        office_id = int(raw_office)
    except (TypeError, ValueError):
        raise ValueError('Select an active office.')
    if not Office.objects.filter(pk=office_id, is_active=True).exists():
        raise ValueError('Select an active office.')
    return office_id


def _get_scoped_grouped_batch(request, batch_id):
    qs = MonthlyAllocationSchedule.objects.filter(pk=batch_id)
    office_id = resolve_scoped_office_id(request)
    if office_id is not None:
        qs = qs.filter(office_id=office_id)
    batch = qs.first()
    if not batch:
        return None, Response({'detail': 'Batch not found or outside your office scope.'}, status=status.HTTP_404_NOT_FOUND)
    if not batch.rules.exists():
        return None, Response({'detail': 'This batch has no grouped rules to edit.'}, status=status.HTTP_400_BAD_REQUEST)
    return batch, None


@api_view(['POST'])
@permission_classes([IsAdminOrSuperAdmin])
def token_group_preview_view(request):
    rules = request.data.get('rules')
    if not isinstance(rules, list) or not rules:
        return Response({'detail': 'Add at least one rule to preview.'}, status=status.HTTP_400_BAD_REQUEST)
    try:
        office_id = _resolve_grouped_office_id(request)
        normalized = [
            normalize_grouped_rule(rule, fallback_office_id=office_id, is_super_admin=False)
            for rule in rules
        ]
        plan = compute_grouped_plan(normalized)
    except ValueError as exc:
        return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
    return Response(plan, status=status.HTTP_200_OK)


@api_view(['POST'])
@permission_classes([IsAdminOrSuperAdmin])
def token_group_schedule_view(request):
    rules = request.data.get('rules')
    if not isinstance(rules, list) or not rules:
        return Response({'detail': 'Add at least one rule before scheduling.'}, status=status.HTTP_400_BAD_REQUEST)
    try:
        office_id = _resolve_grouped_office_id(request)
        scheduled_datetime = _parse_grouped_datetime(request.data.get('scheduled_datetime'))
        result = create_grouped_batch(request.user, office_id, scheduled_datetime, rules)
    except ValueError as exc:
        return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
    return Response(result, status=status.HTTP_201_CREATED)


@api_view(['PUT'])
@permission_classes([IsAdminOrSuperAdmin])
def token_group_update_view(request, batch_id):
    batch, error = _get_scoped_grouped_batch(request, batch_id)
    if error:
        return error
    rules = request.data.get('rules')
    if not isinstance(rules, list) or not rules:
        return Response({'detail': 'A grouped batch must contain at least one rule.'}, status=status.HTTP_400_BAD_REQUEST)
    try:
        office_id = _resolve_grouped_office_id(request)
        scheduled_datetime = _parse_grouped_datetime(request.data.get('scheduled_datetime'))
        result = update_grouped_batch(request.user, batch, office_id, scheduled_datetime, rules)
    except ValueError as exc:
        return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
    return Response(result, status=status.HTTP_200_OK)


@api_view(['GET'])
@permission_classes([IsAdminOrSuperAdmin])
def token_group_batches_view(request):
    office_id = resolve_scoped_office_id(request)
    qs = MonthlyAllocationSchedule.objects.filter(
        rules__isnull=False
    ).distinct().select_related('office').prefetch_related(
        'rules', 'rules__offices', 'rules__entities', 'group_rules'
    )
    if office_id is not None:
        qs = qs.filter(office_id=office_id)

    scheduled_batches = [
        serialize_grouped_batch(batch)
        for batch in qs.filter(status__in=['scheduled', 'locked']).order_by('scheduled_datetime', 'id')
    ]
    past_batches = [
        serialize_grouped_batch(batch)
        for batch in qs.filter(status__in=['completed', 'cancelled', 'failed']).order_by('-executed_at', '-created_at')
    ]
    return Response({
        'scheduled_batches': scheduled_batches,
        'past_batches': past_batches,
    }, status=status.HTTP_200_OK)


@api_view(['POST'])
@permission_classes([IsAdminOrSuperAdmin])
def token_group_cancel_view(request, batch_id):
    batch, error = _get_scoped_grouped_batch(request, batch_id)
    if error:
        return error
    try:
        result = cancel_grouped_batch(request.user, batch)
    except ValueError as exc:
        return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
    return Response(result, status=status.HTTP_200_OK)

