from datetime import date, timedelta, time
from zoneinfo import ZoneInfo
from django.utils import timezone
from django.db import transaction
from django.db.models import Sum, Count, Q
from .models import (
    CustomUser,
    CafeteriaDiner,
    Entity,
    Office,
    TokenDistribution, 
    FinancialTransaction, 
    Order,
    CanteenSetting,
    MonthlyAllocationSchedule,
    TokenAllocationPreset,
    SystemActivityLog,
)

def _to_date(val):
    """Safely normalizes date or datetime to a datetime.date object."""
    if val is None:
        return None
    if hasattr(val, 'date') and callable(val.date):
        return val.date()
    return val

def _parse_time(val):
    """Safely normalizes string or time object to datetime.time."""
    if not val:
        return None
    if isinstance(val, time):
        return val
    try:
        val_str = str(val).strip()
        parts = val_str.split(':')
        if len(parts) >= 2:
            return time(hour=int(parts[0]), minute=int(parts[1]))
    except Exception:
        pass
    return None

def _format_time(val):
    """Returns (HH:MM 24h string, 12h display string) safely for any time object or string."""
    if not val:
        return (None, None)
    if isinstance(val, time):
        return (val.strftime('%H:%M'), val.strftime('%I:%M %p'))
    parsed = _parse_time(val)
    if parsed:
        return (parsed.strftime('%H:%M'), parsed.strftime('%I:%M %p'))
    return (None, None)

def get_current_month_start(target_date=None):
    """Returns the 1st of the month for the given date (defaults to current date)."""
    d = _to_date(target_date) or timezone.now().date()
    return d.replace(day=1)

def get_last_token_reset_date():
    """
    Returns the date when tokens were last actually reset and distributed,
    or None if tokens have never been reset yet.
    """
    completed_batch = MonthlyAllocationSchedule.objects.filter(status='completed').order_by('-executed_at').first()
    if completed_batch and completed_batch.executed_at:
        return completed_batch.executed_at.date()
    latest_user_reset = (
        CafeteriaDiner.objects.all()
        .exclude(last_token_reset=None)
        .order_by('-last_token_reset')
        .values_list('last_token_reset', flat=True)
        .first()
    )
    return latest_user_reset

def get_current_cycle_start(target_date=None):
    """Return the first calendar day of the reporting month."""
    return get_billing_cycle_dates(target_date)['cycle_start']


def get_active_allocation_cycle():
    """Return the most recent explicitly scheduled allocation cycle, if any."""
    schedule = (
        MonthlyAllocationSchedule.objects
        .filter(status__in=['scheduled', 'locked', 'completed'])
        .exclude(scheduled_datetime__isnull=True)
        .order_by('-scheduled_datetime', '-created_at')
        .first()
    )
    if not schedule:
        return {
            'cycle_label': None,
            'cycle_status': 'unscheduled',
            'scheduled_datetime': None,
            'cycle_month': None,
            'batch_name': None,
        }

    scheduled = timezone.localtime(schedule.scheduled_datetime)
    cycle_month = schedule.cycle_month or scheduled.date().replace(day=1)
    return {
        'cycle_label': schedule.batch_name or cycle_month.strftime('%B %Y'),
        'cycle_status': schedule.status,
        'scheduled_datetime': scheduled,
        'cycle_month': cycle_month,
        'batch_name': schedule.batch_name or None,
    }

def get_billing_cycle_dates(target_date=None, allocation_day=None, reference_date=None):
    """Return standard calendar-month reporting dates and configured schedule data.

    ``allocation_day`` remains accepted for compatibility but does not affect
    reporting boundaries, which always use the calendar month.
    """
    kolkata_tz = ZoneInfo("Asia/Kolkata")
    now_kolkata = timezone.now().astimezone(kolkata_tz)

    if target_date is None:
        target_date = reference_date if reference_date is not None else now_kolkata.date()

    if isinstance(target_date, str):
        target_date = date.fromisoformat(target_date)
    elif hasattr(target_date, 'date') and callable(target_date.date):
        target_date = target_date.date()

    setting = CanteenSetting.get_settings()
    active_cycle = get_active_allocation_cycle()
    cycle_start = target_date.replace(day=1)
    next_month_start = (cycle_start.replace(day=28) + timedelta(days=4)).replace(day=1)
    cycle_end = next_month_start - timedelta(days=1)
    reminder_days = getattr(setting, 'reminder_days_before_reset', 3) or 3
    days_elapsed = max(1, (target_date - cycle_start).days + 1)
    total_days = max(1, (cycle_end - cycle_start).days + 1)

    # Calendar-month boundaries are used for historical and reporting filters.
    prev_cycle_end = cycle_start - timedelta(days=1)
    prev_cycle_start = prev_cycle_end.replace(day=1)
    upcoming_cycle_start = next_month_start
    upcoming_next_start = (upcoming_cycle_start.replace(day=28) + timedelta(days=4)).replace(day=1)
    upcoming_cycle_end = upcoming_next_start - timedelta(days=1)

    # When tokens were last actually reset - display metadata, never a key.
    last_reset_date = get_last_token_reset_date()
    has_past_reset = last_reset_date is not None

    scheduled_dt = active_cycle['scheduled_datetime']
    allocation_day_value = scheduled_dt.day if scheduled_dt else None
    alloc_time_str = scheduled_dt.strftime('%H:%M') if scheduled_dt else None
    alloc_time_display = scheduled_dt.strftime('%I:%M %p') if scheduled_dt else None
    next_configured = scheduled_dt is not None
    next_allocation_date = scheduled_dt.date() if scheduled_dt else None
    days_remaining = max(0, (next_allocation_date - target_date).days) if next_allocation_date else None
    schedule_label = (
        f"{scheduled_dt.strftime('%d %b %Y')} at {alloc_time_display}"
        if scheduled_dt else None
    )

    cycle_data = {
        'cycle_start': cycle_start,
        'cycle_end': cycle_end,
        'next_allocation_date': next_allocation_date,
        'current_date': target_date,
        'days_elapsed': days_elapsed,
        'total_days': total_days,
        'days_remaining': days_remaining,
        'allocation_day': allocation_day_value,
        'token_allocation_date': next_allocation_date.isoformat() if next_allocation_date else None,
        'token_allocation_time': alloc_time_str,
        'token_allocation_time_display': alloc_time_display,
        'next_cycle_tokens_configured': next_configured,
        'next_allocation_datetime_label': schedule_label,
        'reminder_days_before_reset': reminder_days,
        'prev_cycle_start': prev_cycle_start,
        'prev_cycle_end': prev_cycle_end,
        'upcoming_cycle_start': upcoming_cycle_start,
        'upcoming_cycle_end': upcoming_cycle_end,
        'cycle_status': active_cycle['cycle_status'],
        'scheduled_datetime': scheduled_dt,
        'active_cycle_month': active_cycle['cycle_month'],
        'active_batch_name': active_cycle['batch_name'],
        'calendar_month_label': cycle_start.strftime('%B %Y'),
        'cycle_label': active_cycle['cycle_label'],
        'prev_cycle_label': f"{prev_cycle_start.strftime('%d %b %Y')} – {prev_cycle_end.strftime('%d %b %Y')}",
        'upcoming_cycle_label': f"{upcoming_cycle_start.strftime('%d %b %Y')} – {upcoming_cycle_end.strftime('%d %b %Y')}",
        'last_token_allocated_date': last_reset_date,
        'has_past_reset': has_past_reset,
        'planned_cycle_start': cycle_start,
    }

    # The accounting period is a calendar month; this label identifies only an
    # explicitly configured allocation batch.
    cycle_data['cycle_label'] = active_cycle['cycle_label']
    return cycle_data

def get_shift_monthly_quota(shift, month_start=None):
    """
    Finds the allocated monthly tokens for a shift for the given billing cycle.
    If explicitly allocated for this cycle, returns that allocated amount.
    Otherwise, returns the SAVED POLICY QUOTA for that shift from CanteenSetting.
    NEVER falls back to previous cycle's historical actual allocation!
    """
    month_start = _to_date(month_start) or get_current_cycle_start()
    shift = (shift or 'day').lower().replace('_shift', '')

    setting = CanteenSetting.get_settings()
    return setting.get_shift_policy_quota(shift)

def get_entity_monthly_quota(entity, shift, month_start=None):
    """
    Finds the monthly quota for a specific entity + shift + billing cycle.
    Returns get_shift_monthly_quota(shift, cycle).
    """
    month_start = _to_date(month_start) or get_current_cycle_start()
    shift = (shift or 'day').lower().replace('_shift', '')

    return get_shift_monthly_quota(shift, month_start)

def get_allocation_proposal(cycle_start=None):
    """
    Calculates proposed monthly allocation for a cycle using saved token policy,
    active eligible personnel, and shift assignments.
    """
    cycle_start = _to_date(cycle_start) or get_current_cycle_start()
    setting = CanteenSetting.get_settings()

    active_users = CafeteriaDiner.objects.filter(
        is_active=True,
        auth_user__is_active=True,
        auth_user__is_deleted=False,
    )

    shift_breakdown = {}
    total_proposed = 0

    for s in ['day', 'mid', 'night']:
        s_users = active_users.filter(work_shift=s)
        users_count = s_users.count()
        policy_quota = setting.get_shift_policy_quota(s)
        shift_total = policy_quota * users_count
        total_proposed += shift_total

        # Check if actual allocation already exists for this cycle
        alloc = None

        shift_breakdown[s] = {
            'users_count': users_count,
            'policy_quota': policy_quota,
            'proposed_total': shift_total,
            'actual_allocated': alloc.tokens_per_user if alloc else 0,
            'is_allocated': alloc is not None and alloc.tokens_per_user > 0
        }

    # Optional entity breakdown
    entity_breakdown = {}
    for ent in Entity.objects.filter(is_active=True).select_related('office'):
        ent_users = active_users.filter(entity=ent)
        ent_info = {
            'id': ent.id,
            'name': ent.name,
            'code': ent.code,
            'office_id': ent.office_id,
            'office_name': ent.office.name if ent.office else '',
            'shifts': {}
        }
        for s in ['day', 'mid', 'night']:
            u_count = ent_users.filter(work_shift=s).count()
            q = get_entity_monthly_quota(ent, s, cycle_start)
            ent_info['shifts'][s] = {
                'users_count': u_count,
                'quota': q,
                'proposed_total': u_count * q
            }
        entity_breakdown[str(ent.id)] = ent_info

    return {
        'cycle_start': cycle_start.isoformat(),
        'total_proposed': total_proposed,
        'total_proposed_tokens': total_proposed,
        'eligible_users_count': active_users.count(),
        'total_eligible_diners': active_users.count(),
        'shift_breakdown': shift_breakdown,
        'entity_breakdown': entity_breakdown,
        'policy_snapshot': {
            'day': setting.day_shift_policy_quota,
            'mid': setting.mid_shift_policy_quota,
            'night': setting.night_shift_policy_quota,
            'allocation_day': setting.token_allocation_day,
            'mode': setting.monthly_token_allocation_mode,
        }
    }

def get_past_cycle_token_metrics(target_date=None, office_id=None):
    """
    Computes precise token accounting for the past cycle:
    - Tokens spent by diners in the previous cycle
    - Tokens allocated in the previous cycle
    - Current unused token wallet balance
    - Order counts
    - Shift-wise breakdown (Day, Mid, Night)
    If no token reset has happened yet (no past data), returns 0.
    """
    cycle_info = get_billing_cycle_dates(target_date)
    prev_start = cycle_info['prev_cycle_start']
    prev_end = cycle_info['prev_cycle_end']
    target_month_start = cycle_info['cycle_start']

    # 1. Orders completed in previous cycle
    if not cycle_info['has_past_reset'] or not prev_start:
        past_orders = Order.objects.none()
        past_total_spent = 0
        past_orders_count = 0
        past_total_allocated = 0
    else:
        past_orders = Order.objects.filter(
            created_at__date__gte=prev_start,
            created_at__date__lte=prev_end,
            status__in=['approved', 'completed']
        )
        if office_id is not None:
            past_orders = past_orders.filter(kitchen__office_id=office_id)
        past_total_spent = past_orders.aggregate(total=Sum('total_tokens'))['total'] or 0
        past_orders_count = past_orders.count()
        past_dists = TokenDistribution.objects.filter(allocation_month=prev_start)
        if office_id is not None:
            past_dists = past_dists.filter(diner__office_id=office_id)
        past_total_allocated = past_dists.aggregate(total=Sum('tokens_allocated'))['total'] or 0

    # 3. Active diners
    active_users = CafeteriaDiner.objects.filter(
        is_active=True,
        auth_user__is_active=True,
        auth_user__is_deleted=False,
    )
    if office_id is not None:
        active_users = active_users.filter(office_id=office_id)
    current_unused_total = active_users.aggregate(total=Sum('monthly_tokens'))['total'] or 0

    # 4. Shift breakdown
    shift_breakdown = {}
    total_proposed = 0

    for shift_key in ['day', 'mid', 'night']:
        shift_users = active_users.filter(work_shift=shift_key)
        users_count = shift_users.count()

        shift_spent = past_orders.filter(diner__work_shift=shift_key).aggregate(total=Sum('total_tokens'))['total'] or 0 if past_orders.exists() else 0
        shift_allocated = past_dists.filter(diner__work_shift=shift_key).aggregate(total=Sum('tokens_allocated'))['total'] or 0 if (cycle_info['has_past_reset'] and prev_start) else 0
        shift_unused = shift_users.aggregate(total=Sum('monthly_tokens'))['total'] or 0
        proposed_per_user = get_shift_monthly_quota(shift_key, target_month_start)
        shift_proposed_total = proposed_per_user * users_count
        total_proposed += shift_proposed_total

        shift_breakdown[shift_key] = {
            'users_count': users_count,
            'past_spent': int(shift_spent),
            'past_allocated': int(shift_allocated),
            'current_unused': int(shift_unused),
            'proposed_per_user': proposed_per_user,
            'total_proposed': shift_proposed_total,
        }

    return {
        'prev_cycle_start': prev_start.isoformat() if prev_start else None,
        'prev_cycle_end': prev_end.isoformat() if prev_end else None,
        'past_total_spent': int(past_total_spent),
        'past_total_allocated': int(past_total_allocated),
        'current_unused_total': int(current_unused_total),
        'past_orders_count': past_orders_count,
        'active_users_count': active_users.count(),
        'total_proposed': total_proposed,
        'shift_breakdown': shift_breakdown,
        'cycle_info': {
            'cycle_start': cycle_info['cycle_start'].isoformat() if cycle_info['cycle_start'] else None,
            'cycle_end': cycle_info['cycle_end'].isoformat() if cycle_info['cycle_end'] else None,
            'next_allocation_date': cycle_info['next_allocation_date'].isoformat() if cycle_info['next_allocation_date'] else None,
            'last_token_allocated_date': cycle_info['last_token_allocated_date'].isoformat() if cycle_info['last_token_allocated_date'] else None,
            'has_past_reset': cycle_info['has_past_reset'],
            'allocation_day': cycle_info['allocation_day'],
            'days_remaining': cycle_info['days_remaining'],
        }
    }

def get_token_reset_status_and_reminder(target_date=None):
    """
    Checks token reset status for the current billing cycle and returns:
    - Persisted Monthly Token Allocation Mode (automatic vs manual)
    - Next billing cycle dates and next allocation run date
    - Last successful allocation date
    - Approval status
    - Calculated proposal for Day, Mid, Night shifts
    """
    cycle_info = get_billing_cycle_dates(target_date)
    today = cycle_info['current_date']
    cycle_month = cycle_info['cycle_start']
    next_date = cycle_info['next_allocation_date']
    days_remaining = cycle_info['days_remaining']
    reminder_days = cycle_info['reminder_days_before_reset']
    setting = CanteenSetting.get_settings()
    mode = setting.monthly_token_allocation_mode

    # Check for completed batch for current cycle
    batch = MonthlyAllocationSchedule.objects.filter(cycle_month=cycle_month).order_by('-created_at').first()
    approval = batch
    is_approved = (batch is not None and batch.status == 'completed')
    approval_status = 'approved' if is_approved else (batch.status if batch else 'pending')

    # Reminder status
    is_reminder_active = (days_remaining is not None and days_remaining <= reminder_days) and not is_approved
    is_due = (next_date is not None and today == next_date) and not is_approved
    is_overdue = (next_date is not None and today > next_date) and not is_approved

    proposal = get_allocation_proposal(cycle_month)
    past_metrics = get_past_cycle_token_metrics(target_date)
    latest_approval = MonthlyAllocationSchedule.objects.filter(status='completed').order_by('-cycle_month', '-executed_at').first()

    mode_explanation = (
        "Automatic Mode: Token allocations are calculated automatically from saved shift policy quotas and active diner headcounts. Wallets are credited strictly upon Super Admin review and approval."
        if mode == 'automatic' else
        "Manual Mode: Scheduled automated token runs are disabled. Authorized Super Admins must enter token amounts manually and submit the allocation for each billing cycle."
    )

    return {
        'mode': mode,
        'allocation_mode': mode,
        'mode_display': 'Automatic' if mode == 'automatic' else 'Manual',
        'mode_explanation': mode_explanation,
        'is_approved': is_approved,
        'status': approval_status,
        'approval_status': approval_status,
        'cycle_status': cycle_info['cycle_status'],
        'next_cycle_tokens_configured': cycle_info['next_cycle_tokens_configured'],
        'token_allocation_date': cycle_info['token_allocation_date'],
        'token_allocation_time': cycle_info['token_allocation_time'],
        'token_allocation_time_display': cycle_info['token_allocation_time_display'],
        'next_allocation_datetime_label': cycle_info['next_allocation_datetime_label'],
        'requires_admin_popup': not cycle_info['next_cycle_tokens_configured'] and not is_approved,
        'billing_cycle': {
            'cycle_start': cycle_info['cycle_start'].isoformat() if cycle_info['cycle_start'] else None,
            'cycle_end': cycle_info['cycle_end'].isoformat() if cycle_info['cycle_end'] else None,
            'cycle_label': cycle_info['cycle_label'],
            'cycle_status': cycle_info['cycle_status'],
            'token_allocation_day': cycle_info['allocation_day'],
            'token_allocation_date': cycle_info['token_allocation_date'],
            'token_allocation_time': cycle_info['token_allocation_time'],
            'token_allocation_time_display': cycle_info['token_allocation_time_display'],
            'next_cycle_tokens_configured': cycle_info['next_cycle_tokens_configured'],
            'next_allocation_datetime_label': cycle_info['next_allocation_datetime_label'],
            'next_allocation_run_date': next_date.isoformat() if next_date else None,
            'last_successful_allocation_date': cycle_info['last_token_allocated_date'].isoformat() if cycle_info['last_token_allocated_date'] else None,
        },
        'approval_record': {
            'id': approval.id if approval else None,
            'status': approval.status if approval else 'pending',
            'allocation_mode': mode,
            'reset_date': (
                approval.cycle_date.isoformat()
                if approval and approval.cycle_date else
                approval.cycle_month.isoformat() if approval and approval.cycle_month else None
            ),
            'scheduled_allocation_date': (
                approval.scheduled_datetime.date().isoformat()
                if approval and approval.scheduled_datetime else
                approval.scheduled_at.date().isoformat() if approval and approval.scheduled_at else None
            ),
            'scheduled_allocation_time': (
                approval.scheduled_time.strftime('%H:%M')
                if approval and approval.scheduled_time else
                approval.scheduled_datetime.strftime('%H:%M') if approval and approval.scheduled_datetime else '00:00'
            ),
            'approved_at': approval.executed_at.isoformat() if approval and approval.executed_at else None,
            'allocated_at': approval.executed_at.isoformat() if approval and approval.executed_at else None,
            'approved_by': approval.updated_by.username if approval and approval.updated_by else None,
            'distributed_tokens': approval.total_tokens_allocated if approval else 0,
            'affected_users_count': approval.total_users_impacted if approval else 0,
            'notes': approval.direct_rule_summary or approval.batch_name if approval else '',
        } if approval else None,
        'proposal': proposal,
        'reminder': {
            'is_active': is_reminder_active,
            'is_due': is_due,
            'is_overdue': is_overdue,
            'days_remaining': days_remaining,
            'reminder_days_before_reset': reminder_days,
            'token_allocation_day': cycle_info['allocation_day'],
            'token_allocation_date': cycle_info['token_allocation_date'],
            'token_allocation_time': cycle_info['token_allocation_time'],
            'token_allocation_time_display': cycle_info['token_allocation_time_display'],
            'next_cycle_tokens_configured': cycle_info['next_cycle_tokens_configured'],
            'next_allocation_datetime_label': cycle_info['next_allocation_datetime_label'],
            'next_allocation_date': next_date.isoformat() if next_date else None,
            'cycle_start': cycle_info['cycle_start'].isoformat() if cycle_info['cycle_start'] else None,
            'cycle_end': cycle_info['cycle_end'].isoformat() if cycle_info['cycle_end'] else None,
            'cycle_label': cycle_info['cycle_label'],
            'cycle_status': cycle_info['cycle_status'],
            'last_token_allocated_date': cycle_info['last_token_allocated_date'].isoformat() if cycle_info['last_token_allocated_date'] else None,
            'has_past_reset': cycle_info['has_past_reset'],
            'upcoming_cycle_start': cycle_info['upcoming_cycle_start'].isoformat(),
            'upcoming_cycle_end': cycle_info['upcoming_cycle_end'].isoformat(),
            'upcoming_cycle_label': cycle_info['upcoming_cycle_label'],
        },
        'past_month_metrics': past_metrics,
        'last_approved_reset': {
            'cycle_month': latest_approval.cycle_month.isoformat() if latest_approval and latest_approval.cycle_month else None,
            'reset_date': (
                latest_approval.cycle_date.isoformat()
                if latest_approval and latest_approval.cycle_date else
                latest_approval.cycle_month.isoformat() if latest_approval and latest_approval.cycle_month else None
            ),
            'status': latest_approval.status if latest_approval else 'none',
            'allocation_mode': mode,
            'distributed_tokens': latest_approval.total_tokens_allocated if latest_approval else 0,
            'approved_by': latest_approval.updated_by.username if latest_approval and latest_approval.updated_by else None,
            'approved_at': latest_approval.executed_at.isoformat() if latest_approval and latest_approval.executed_at else None,
        } if latest_approval else None
    }

def distribute_approved_monthly_tokens(admin_user, custom_quotas=None, target_date=None, notes='', mode=None, scheduled_date=None, scheduled_time=None):
    """
    Distributes tokens to all active diners for the billing cycle ONLY AFTER admin approval.
    Records the actual token reset date, updates user balances, and creates audit entry.
    Snapshots policy, eligible personnel, and actual allocations.
    """
    cycle_info = get_billing_cycle_dates(target_date)
    cycle_month = cycle_info['cycle_start']
    cycle_end = cycle_info['cycle_end']
    today = timezone.now().date()
    month_name = cycle_month.strftime('%B %Y')
    setting = CanteenSetting.get_settings()
    alloc_mode = mode or setting.monthly_token_allocation_mode

    past_metrics = get_past_cycle_token_metrics(target_date)
    approval_rec = None

    quotas = {}
    for shift in ['day', 'mid', 'night']:
        if custom_quotas and shift in custom_quotas and custom_quotas[shift] is not None and str(custom_quotas[shift]).strip() != '':
            quotas[shift] = max(0, int(custom_quotas[shift]))
        elif approval_rec and approval_rec.draft_quotas and shift in approval_rec.draft_quotas:
            quotas[shift] = max(0, int(approval_rec.draft_quotas[shift]))
        else:
            quotas[shift] = setting.get_shift_policy_quota(shift)

    entity_quotas = {}

    policy_snapshot = {
        'day': setting.day_shift_policy_quota,
        'mid': setting.mid_shift_policy_quota,
        'night': setting.night_shift_policy_quota,
        'allocation_day': setting.token_allocation_day,
        'mode': alloc_mode,
        'entity_quotas': entity_quotas,
    }

    total_distributed = 0
    updated_users = 0
    details = {'day': 0, 'mid': 0, 'night': 0}

    with transaction.atomic():
        active_diners = CafeteriaDiner.objects.select_for_update(of=('self',)).filter(
            is_active=True,
            auth_user__is_active=True,
            auth_user__is_deleted=False,
        ).select_related('auth_user', 'entity', 'office')

        # 1. Quotas prepared for this cycle

        # 2. Allocate tokens to all diners
        for diner in active_diners:
            user = diner.auth_user
            shift = (diner.work_shift or 'day').replace('_shift', '')
            user_ent_id = diner.entity_id
            if user_ent_id and user_ent_id in entity_quotas and shift in entity_quotas[user_ent_id]:
                tokens_to_assign = entity_quotas[user_ent_id][shift]
            else:
                tokens_to_assign = quotas.get(shift, 0)

            dist = TokenDistribution.objects.filter(
                diner=diner,
                allocation_month=cycle_month
            ).first()

            already_reset = _to_date(diner.last_token_reset) == cycle_month
            if dist is not None and (already_reset or dist.tokens_allocated == tokens_to_assign):
                continue

            if dist is None:
                TokenDistribution.objects.create(
                    user=user,
                    diner=diner,
                    allocation_month=cycle_month,
                    tokens_allocated=tokens_to_assign,
                )
            else:
                dist.tokens_allocated = tokens_to_assign
                dist.save(update_fields=['tokens_allocated'])

            FinancialTransaction.objects.create(
                user=user,
                diner=diner,
                transaction_type='manual_payment',
                amount_tokens=tokens_to_assign,
                amount_inr=tokens_to_assign,
                payment_method='token_transfer',
                payment_reference=f"ALLOC-{cycle_month.strftime('%Y%m%d')}-{user.id}",
                notes=f"Admin approved monthly token allocation for {month_name} on {today.strftime('%Y-%m-%d')} by {admin_user.username}",
                created_by=admin_user
            )

            # The configured cycle policy determines whether unused balance expires.
            diner.monthly_tokens = (
                (diner.monthly_tokens or 0) + tokens_to_assign
                if setting.allow_token_carryover else tokens_to_assign
            )
            diner.last_token_reset = cycle_month  # cycle marker
            diner.save(update_fields=['monthly_tokens', 'last_token_reset'])

            try:
                broadcast_diner_wallet_update(diner, credited_tokens=tokens_to_assign, reason=f"Monthly Token Allocation ({month_name})")
            except Exception:
                pass

            total_distributed += tokens_to_assign
            updated_users += 1
            if shift in details:
                details[shift] += 1

        # 3. Token reset recorded for cycle

        setting.next_cycle_tokens_configured = True
        if scheduled_date:
            setting.token_allocation_date = _to_date(scheduled_date)
        if scheduled_time:
            parsed_time = _parse_time(scheduled_time)
            if parsed_time:
                setting.token_allocation_time = parsed_time
        setting.save()

        # 4. Create SystemActivityLog entry
        SystemActivityLog.objects.create(
            actor=admin_user if admin_user and getattr(admin_user, 'is_authenticated', False) else None,
            actor_role=getattr(admin_user, 'role', 'admin') if admin_user else 'system',
            action_category='token_allocated',
            description=notes or f"Allocated monthly tokens for {month_name} ({total_distributed} tokens to {updated_users} diners)",
            metadata={
                'mode': alloc_mode,
                'distributed_tokens': total_distributed,
                'affected_users_count': updated_users,
                'quotas': quotas,
                'entity_quotas': entity_quotas,
                'policy_snapshot': policy_snapshot,
                'billing_cycle_start': str(cycle_month),
            }
        )

    return {
        'status': 'success',
        'message': f'Monthly tokens approved and distributed for {month_name} ({total_distributed} tk to {updated_users} diners on reset day {today.strftime("%d %b %Y")})',
        'cycle_month': cycle_month.strftime('%Y-%m-%d'),
        'reset_date': today.strftime('%Y-%m-%d'),
        'total_tokens_distributed': total_distributed,
        'total_users_allocated': updated_users,
        'quotas_applied': quotas,
        'details': details,
        'approval_id': None
    }

def reject_token_reset(admin_user, target_date=None, notes=''):
    """
    Super Admin action to reject proposed monthly token allocation.
    """
    cycle_info = get_billing_cycle_dates(target_date)
    cycle_month = cycle_info['cycle_start']
    cycle_end = cycle_info['cycle_end']

    with transaction.atomic():
        SystemActivityLog.objects.create(
            actor=admin_user if admin_user and getattr(admin_user, 'is_authenticated', False) else None,
            actor_role=getattr(admin_user, 'role', 'admin') if admin_user else 'system',
            action_category='token_allocation',
            description=notes or f"Rejected monthly allocation proposal for {cycle_month.strftime('%B %Y')}",
            metadata={'status': 'rejected', 'billing_cycle_start': str(cycle_month)}
        )

    return {
        'status': 'success',
        'message': f'Monthly allocation proposal rejected for cycle {cycle_month.strftime("%B %Y")}',
        'cycle_month': cycle_month.strftime('%Y-%m-%d'),
        'approval_id': None
    }

def ensure_user_monthly_tokens(user):
    """
    Checks if this user's current billing cycle has an approved token distribution.
    Only credits tokens if the admin has already approved the distribution for this cycle!
    """
    if not user or not user.is_authenticated or user.role not in CustomUser.DINER_ROLES:
        return False

    try:
        diner = CafeteriaDiner.objects.get(auth_user=user, is_active=True)
    except CafeteriaDiner.DoesNotExist:
        return False
        
    cycle_info = get_billing_cycle_dates()
    cycle_month = cycle_info['cycle_start']
    
    # Check if an approved distribution exists for this cycle!
    has_approval = MonthlyAllocationSchedule.objects.filter(
        cycle_month=cycle_month,
        status='completed'
    ).exists()
    
    if not has_approval:
        return False
        
    has_distribution = TokenDistribution.objects.filter(diner=diner, allocation_month=cycle_month).exists()
    reset_date = _to_date(diner.last_token_reset)
    already_reset = (reset_date and reset_date == cycle_month)
    
    if has_distribution or already_reset:
        return False

    with transaction.atomic():
        diner = CafeteriaDiner.objects.select_for_update().get(pk=diner.pk)
        if TokenDistribution.objects.filter(diner=diner, allocation_month=cycle_month).exists():
            return False
        shift = (diner.work_shift or 'day').replace('_shift', '')
        tokens_to_assign = get_shift_monthly_quota(shift, cycle_month)
        
        dist, _ = TokenDistribution.objects.update_or_create(
            diner=diner,
            allocation_month=cycle_month,
            defaults={'user': user, 'tokens_allocated': tokens_to_assign}
        )
        
        FinancialTransaction.objects.create(
            user=user,
            diner=diner,
            transaction_type='manual_payment',
            amount_tokens=tokens_to_assign,
            amount_inr=tokens_to_assign,
            payment_method='token_transfer',
            payment_reference=f"AUTO-SYNC-{cycle_month.strftime('%Y%m%d')}-{user.id}",
            notes=f"Synced with approved monthly distribution for {cycle_month.strftime('%B %Y')}",
        )
        
        setting = CanteenSetting.get_settings()
        diner.monthly_tokens = (
            (diner.monthly_tokens or 0) + tokens_to_assign
            if setting.allow_token_carryover else tokens_to_assign
        )
        diner.last_token_reset = cycle_month  # cycle marker, not wall clock
        diner.save(update_fields=['monthly_tokens', 'last_token_reset'])
        return True

def get_user_token_metrics(user, month_start=None):
    """
    Computes precise token accounting for a single user:
    - tokens_distributed: tokens allocated for the given month
    - tokens_spent: tokens consumed in orders for the given month
    - tokens_unused: current available tokens in user wallet
    - total_spent_all_time: cumulative token consumption across all orders
    """
    month_start = _to_date(month_start) or get_current_cycle_start()
    cycle_info = get_billing_cycle_dates(month_start)
    cycle_end = cycle_info['cycle_end']
    try:
        diner = user.diner_profile
    except CafeteriaDiner.DoesNotExist as exc:
        raise ValueError(f"Diner account '{user.username}' has no diner profile.") from exc

    dist = TokenDistribution.objects.filter(diner=diner, allocation_month=month_start).first()
    if dist and dist.tokens_allocated > 0:
        tokens_distributed = dist.tokens_allocated
    else:
        shift = (diner.work_shift or 'day').replace('_shift', '')
        tokens_distributed = get_shift_monthly_quota(shift, month_start)
        
    month_orders = Order.objects.filter(
        user=user,
        created_at__date__gte=month_start,
        created_at__date__lte=cycle_end
    ).exclude(status__in=['cancelled', 'declined'])
    tokens_spent = month_orders.aggregate(total=Sum('total_tokens'))['total'] or 0
    
    tokens_unused = diner.monthly_tokens
    
    all_time_spent = Order.objects.filter(
        user=user
    ).exclude(status__in=['cancelled', 'declined']).aggregate(total=Sum('total_tokens'))['total'] or 0

    return {
        'tokens_distributed': tokens_distributed,
        'tokens_spent': tokens_spent,
        'tokens_unused': tokens_unused,
        'all_time_spent': all_time_spent,
        'month_orders_count': month_orders.count()
    }

def get_monthly_allocation_history(filters=None):
    """
    Returns structured historical records for:
    - Previous cycle
    - Current cycle
    - Upcoming cycle
    - Historical completed cycles
    With full support for the 13 required audit columns and expandable per-user records.
    """
    filters = filters or {}
    shift_filter = filters.get('shift')
    mode_filter = filters.get('mode')
    status_filter = filters.get('status')
    cycle_filter = filters.get('cycle')

    setting = CanteenSetting.get_settings()
    current_dates = get_billing_cycle_dates()
    
    # Collect distinct cycle start dates from monthly batches and distributions
    cycle_starts = set(MonthlyAllocationSchedule.objects.values_list('cycle_month', flat=True))
    cycle_starts.update(TokenDistribution.objects.values_list('allocation_month', flat=True))
    cycle_starts.add(current_dates['cycle_start'])
    if current_dates['prev_cycle_start']:
        cycle_starts.add(current_dates['prev_cycle_start'])
    if current_dates['upcoming_cycle_start']:
        cycle_starts.add(current_dates['upcoming_cycle_start'])
    
    sorted_cycles = sorted([c for c in cycle_starts if c is not None], reverse=True)
    history_records = []

    for c_start in sorted_cycles:
        dates = get_billing_cycle_dates(c_start)
        c_end = dates['cycle_end']
        cycle_label = f"{c_start.strftime('%d %b %Y')} – {c_end.strftime('%d %b %Y')}"

        approval = MonthlyAllocationSchedule.objects.filter(cycle_month=c_start).order_by('-created_at').first()
        is_current = (c_start == current_dates['cycle_start'])
        is_upcoming = (c_start == current_dates['upcoming_cycle_start'])
        is_past = (c_start < current_dates['cycle_start'])

        # Mode
        alloc_mode = setting.monthly_token_allocation_mode
        alloc_mode_display = 'Automatic' if alloc_mode == 'automatic' else 'Manual'

        # Approval Status
        if approval:
            if approval.status == 'completed':
                alloc_status = 'Allocated'
            elif approval.status == 'cancelled':
                alloc_status = 'Cancelled'
            elif approval.status == 'failed':
                alloc_status = 'Failed'
            else:
                alloc_status = 'Awaiting Super Admin Approval'
        else:
            if is_upcoming:
                alloc_status = 'Upcoming Proposal'
            elif is_current:
                alloc_status = 'Awaiting Super Admin Approval' if alloc_mode == 'automatic' else 'Draft (Manual)'
            else:
                alloc_status = 'Historical'

        # Query orders completed during this cycle
        cycle_orders = Order.objects.filter(
            created_at__date__gte=c_start,
            created_at__date__lte=c_end,
            status__in=['approved', 'completed']
        )
        total_cycle_spent = cycle_orders.aggregate(total=Sum('total_tokens'))['total'] or 0

        # Query distributions for this cycle
        cycle_dists = TokenDistribution.objects.filter(allocation_month=c_start)
        total_cycle_allocated = cycle_dists.aggregate(total=Sum('tokens_allocated'))['total'] or 0
        if approval and approval.total_tokens_allocated > 0:
            total_cycle_allocated = max(total_cycle_allocated, approval.total_tokens_allocated)

        # Unused tokens
        if is_current:
            active_d = CafeteriaDiner.objects.filter(
                is_active=True,
                auth_user__is_active=True,
                auth_user__is_deleted=False,
            )
            total_unused = active_d.aggregate(total=Sum('monthly_tokens'))['total'] or 0
        else:
            total_unused = max(0, total_cycle_allocated - total_cycle_spent)

        # Shift breakdown calculations
        shift_rows = []
        for s in ['day', 'mid', 'night']:
            policy_q = setting.get_shift_policy_quota(s)
            s_users = CafeteriaDiner.objects.filter(
                is_active=True,
                auth_user__is_active=True,
                auth_user__is_deleted=False,
                work_shift=s,
            )
            s_count = s_users.count()
            s_proposed = policy_q * s_count

            s_actual_rate = approval.direct_tokens_per_user if (approval and approval.allocation_kind == 'direct') else 0

            s_dists = cycle_dists.filter(diner__work_shift=s)
            s_actual_total = s_dists.aggregate(total=Sum('tokens_allocated'))['total'] or (s_actual_rate * s_count)

            s_spent = cycle_orders.filter(diner__work_shift=s).aggregate(total=Sum('total_tokens'))['total'] or 0
            if is_current:
                s_unused = s_users.aggregate(total=Sum('monthly_tokens'))['total'] or 0
            else:
                s_unused = max(0, s_actual_total - s_spent)

            shift_rows.append({
                'shift': s,
                'shift_name': f"{s.capitalize()} Shift",
                'eligible_count': s_count,
                'policy_quota': policy_q,
                'proposed_allocation': s_proposed,
                'actual_allocated': s_actual_total,
                'tokens_spent': s_spent,
                'unused_tokens': s_unused,
            })

        # Overall proposal
        total_eligible = sum(r['eligible_count'] for r in shift_rows)
        total_proposed = sum(r['proposed_allocation'] for r in shift_rows)

        # Per-user allocation records for expandable view
        user_records = []
        for d in cycle_dists.select_related('user', 'diner'):
            if d.diner_id:
                user = d.diner.auth_user
                u_spent = cycle_orders.filter(diner=d.diner).aggregate(total=Sum('total_tokens'))['total'] or 0
                user_records.append({
                    'id': user.id,
                    'diner_id': d.diner_id,
                    'user_id': d.diner.badge_id or 'N/A',
                    'username': user.username,
                    'name': user.get_full_name() or user.username,
                    'shift': (d.diner.work_shift or 'day').capitalize(),
                    'tokens_allocated': d.tokens_allocated,
                    'tokens_spent': u_spent,
                    'current_wallet': d.diner.monthly_tokens,
                })

        # Audit events for this cycle
        audit_events = list(SystemActivityLog.objects.filter(
            action_category__in=['token_allocated', 'token_topup', 'token_allocation'],
            metadata__billing_cycle_start=str(c_start)
        ).values('id', 'action_category', 'description', 'metadata', 'created_at', 'actor__username'))

        record = {
            'id': f"cycle-{c_start.strftime('%Y%m%d')}",
            'billing_cycle': cycle_label,
            'cycle_start': c_start.isoformat(),
            'cycle_end': c_end.isoformat(),
            'is_current': is_current,
            'is_upcoming': is_upcoming,
            'is_past': is_past,
            'allocation_mode': alloc_mode_display,
            'allocation_mode_raw': alloc_mode,
            'eligible_personnel_count': total_eligible,
            'policy_quota_summary': f"Day: {setting.day_shift_policy_quota} · Mid: {setting.mid_shift_policy_quota} · Night: {setting.night_shift_policy_quota} tk",
            'proposed_allocation': total_proposed,
            'actual_allocated_tokens': total_cycle_allocated,
            'tokens_spent': total_cycle_spent,
            'unused_or_expired_tokens': total_unused,
            'allocation_status': alloc_status,
            'approved_by': approval.updated_by.username if (approval and approval.updated_by) else None,
            'approved_at': approval.executed_at.isoformat() if (approval and approval.executed_at) else None,
            'allocated_at': approval.executed_at.isoformat() if (approval and approval.executed_at) else None,
            'notes': approval.direct_rule_summary or approval.batch_name if approval else '',
            'shift_breakdown': shift_rows,
            'user_records': user_records,
            'audit_events': audit_events,
        }

        # Apply filters
        if mode_filter and mode_filter != 'all' and alloc_mode != mode_filter:
            continue
        if status_filter and status_filter != 'all':
            if status_filter == 'approved' and alloc_status != 'Allocated':
                continue
            if status_filter == 'pending' and 'Approval' not in alloc_status and 'Draft' not in alloc_status:
                continue
            if status_filter == 'rejected' and alloc_status != 'Rejected':
                continue
        if cycle_filter and cycle_filter not in [c_start.isoformat(), cycle_label]:
            continue

        history_records.append(record)

    return history_records


def schedule_next_cycle_allocation(admin_user, allocation_day=None, allocation_date=None, allocation_time=None, quotas=None, notes=''):
    """
    Super Admin function to fix the date (day picker) and time (time picker) of token allocation
    along with shift quotas for the upcoming cycle.
    Persists configuration and marks next_cycle_tokens_configured = True so timeline reflects it.
    """
    setting = CanteenSetting.get_settings()
    if allocation_day is not None and str(allocation_day).strip() != '':
        setting.token_allocation_day = max(1, min(28, int(allocation_day)))
    if allocation_date:
        setting.token_allocation_date = _to_date(allocation_date)
    if allocation_time:
        parsed_time = _parse_time(allocation_time)
        if parsed_time:
            setting.token_allocation_time = parsed_time

    if quotas and isinstance(quotas, dict):
        if 'day' in quotas and quotas['day'] is not None and str(quotas['day']).strip() != '':
            setting.day_shift_policy_quota = max(0, int(quotas['day']))
        if 'mid' in quotas and quotas['mid'] is not None and str(quotas['mid']).strip() != '':
            setting.mid_shift_policy_quota = max(0, int(quotas['mid']))
        if 'night' in quotas and quotas['night'] is not None and str(quotas['night']).strip() != '':
            setting.night_shift_policy_quota = max(0, int(quotas['night']))

    setting.next_cycle_tokens_configured = True
    setting.updated_by = admin_user
    setting.save()

    cycle_info = get_billing_cycle_dates()
    cycle_month = cycle_info['cycle_start']

    alloc_str, alloc_dsp = _format_time(setting.token_allocation_time)

    SystemActivityLog.objects.create(
        actor=admin_user if admin_user and getattr(admin_user, 'is_authenticated', False) else None,
        actor_role=getattr(admin_user, 'role', 'admin') if admin_user else 'system',
        action_category='schedule_set',
        description=notes or f"Token allocation date & time scheduled by {admin_user.username if admin_user else 'Admin'}",
        metadata={
            'allocation_day': setting.token_allocation_day,
            'allocation_date': setting.token_allocation_date.isoformat() if setting.token_allocation_date else None,
            'allocation_time': alloc_str,
            'quotas': quotas or {
                'day': setting.day_shift_policy_quota,
                'mid': setting.mid_shift_policy_quota,
                'night': setting.night_shift_policy_quota
            },
            'billing_cycle_start': str(cycle_month),
        }
    )

    return {
        'status': 'success',
        'message': 'Token allocation schedule and quotas successfully configured for the next cycle.',
        'cycle_info': cycle_info,
        'settings': {
            'token_allocation_day': setting.token_allocation_day,
            'token_allocation_date': setting.token_allocation_date.isoformat() if setting.token_allocation_date else None,
            'token_allocation_time': alloc_str,
            'token_allocation_time_display': alloc_dsp,
            'next_cycle_tokens_configured': setting.next_cycle_tokens_configured,
            'day_shift_policy_quota': setting.day_shift_policy_quota,
            'mid_shift_policy_quota': setting.mid_shift_policy_quota,
            'night_shift_policy_quota': setting.night_shift_policy_quota,
        }
    }


def normalize_shift(shift, default=''):
    if not shift:
        return default
    s = str(shift).lower().strip()
    s = s.replace('_shift', '').replace(' shift', '').strip()
    if s in ('all', 'all_shifts', 'all shifts', '*'):
        return ''
    if 'mid' in s:
        return 'mid'
    if 'night' in s:
        return 'night'
    if 'day' in s:
        return 'day'
    return s


def normalize_role(role):
    if not role:
        return ''
    r = str(role).lower().strip()
    if 'employee' in r:
        return 'employee'
    if 'intern' in r:
        return 'intern'
    if 'guest' in r:
        return 'guest'
    return r


_ALL_SCOPE_VALUES = {'', 'all', 'all offices', 'all entities', 'all shifts', 'all roles', 'null', 'none', '0'}


def _is_all_scope(value):
    return value is None or str(value).strip().lower() in _ALL_SCOPE_VALUES


def get_matched_diners_for_rule(office_id=None, entity_id=None, work_shift='', diner_type=''):
    """
    Single source of truth for direct allocations and their live preview.

    Only active cafeteria diners (employee/intern/guest) with active, non-deleted
    auth users are eligible. Blank/"all" scope values are ignored so a completely
    empty rule represents every office, entity, shift and role.
    """
    qs = CafeteriaDiner.objects.filter(
        is_active=True,
        diner_type__in=['employee', 'intern', 'guest'],
        auth_user__is_active=True,
        auth_user__is_deleted=False,
    ).select_related('auth_user', 'office', 'entity')

    if not _is_all_scope(office_id):
        try:
            qs = qs.filter(office_id=int(office_id))
        except (TypeError, ValueError):
            return CafeteriaDiner.objects.none()

    if not _is_all_scope(entity_id):
        try:
            qs = qs.filter(entity_id=int(entity_id))
        except (TypeError, ValueError):
            return CafeteriaDiner.objects.none()

    shift = str(work_shift or '').strip()
    if shift.lower() not in _ALL_SCOPE_VALUES:
        qs = qs.filter(work_shift__iexact=shift)

    role = str(diner_type or '').strip()
    if role.lower() not in _ALL_SCOPE_VALUES:
        qs = qs.filter(diner_type__iexact=role)

    return qs.distinct()


def get_direct_preview(office_id=None, entity_id=None, work_shift='', diner_type='', tokens_per_user=0):
    """Build the live preview payload from the same query used for actual allocation."""
    diners = list(get_matched_diners_for_rule(office_id, entity_id, work_shift, diner_type))
    try:
        tokens = int(tokens_per_user or 0)
    except (TypeError, ValueError):
        tokens = 0

    allow_carryover = bool(getattr(CanteenSetting.get_settings(), 'allow_token_carryover', False))
    rows = []
    for diner in diners:
        user = diner.auth_user
        name = getattr(user, 'name', '') or user.get_full_name() or user.username
        current = diner.monthly_tokens or 0
        rows.append({
            'id': diner.id,
            'name': name,
            'office': diner.office.name if diner.office_id else '',
            'entity': diner.entity.name if diner.entity_id else '',
            'shift': diner.work_shift,
            'role': diner.diner_type,
            'current_tokens': current,
            'new_balance': current + tokens if allow_carryover else tokens,
        })

    return {
        'matched_count': len(rows),
        'total_tokens': len(rows) * tokens,
        'diners': rows,
    }


def _scope_label(value, model, all_label):
    if _is_all_scope(value):
        return all_label
    try:
        obj = model.objects.filter(pk=int(value)).first()
    except (TypeError, ValueError):
        obj = None
    return obj.name if obj else str(value)


def _direct_rule_summary(office_id, entity_id, work_shift, diner_type):
    office = _scope_label(office_id, Office, 'All Offices')
    entity = _scope_label(entity_id, Entity, 'All Entities')
    shift = 'All Shifts' if _is_all_scope(work_shift) else str(work_shift).strip()
    role = 'All Roles' if _is_all_scope(diner_type) else str(diner_type).strip()
    return f"{office} / {entity} / {shift} / {role}"


def _credit_direct_diners(diners, tokens_per_user, triggered_by=None, cycle_date=None, notes=None):
    """Credit wallets and write the matching audit records. Call inside an atomic block."""
    setting = CanteenSetting.get_settings()
    allow_carryover = bool(getattr(setting, 'allow_token_carryover', False))
    now_dt = timezone.now()
    cycle = cycle_date or now_dt.date().replace(day=1)
    allocation_note = notes or f"Monthly Token Allocation ({tokens_per_user} tk)"
    credited = []

    for diner in diners:
        balance_before = diner.monthly_tokens or 0
        new_balance = balance_before + tokens_per_user if allow_carryover else tokens_per_user
        diner.monthly_tokens = new_balance
        diner.last_token_reset = cycle
        diner.save(update_fields=['monthly_tokens', 'last_token_reset', 'updated_at'])

        TokenDistribution.objects.update_or_create(
            diner=diner,
            allocation_month=cycle,
            defaults={
                'user': diner.auth_user,
                'distribution_type': 'monthly_allocation',
                'base_allocated_tokens': tokens_per_user,
                'top_up_tokens': 0,
                'tokens_allocated': tokens_per_user,
                'allocation_date': now_dt.date(),
                'status': 'completed',
                'notes': allocation_note,
                'created_by': triggered_by,
                'updated_by': triggered_by,
            },
        )

        FinancialTransaction.objects.create(
            user=diner.auth_user,
            diner=diner,
            transaction_type='manual_payment',
            amount_tokens=tokens_per_user,
            amount_inr=tokens_per_user,
            payment_method='token_transfer',
            payment_reference=f"DIRECT-{cycle.strftime('%Y%m%d')}-{diner.id}-{now_dt.strftime('%H%M%S')}",
            notes=allocation_note,
            created_by=triggered_by,
        )
        credited.append(diner)

    return credited, now_dt


def _broadcast_direct_wallet_updates(diners, tokens_per_user, notes):
    import logging
    logger = logging.getLogger(__name__)
    for diner in diners:
        try:
            broadcast_diner_wallet_update(
                diner=diner,
                credited_tokens=tokens_per_user,
                reason=notes,
            )
        except Exception as exc:
            logger.debug("Could not broadcast wallet update for diner %s: %s", diner.id, exc)


def allocate_direct_tokens(
    admin_user,
    office_id=None,
    entity_id=None,
    work_shift='',
    diner_type='',
    tokens_per_user=0,
    mode='now',
    scheduled_datetime=None,
):
    """Validate, then either credit matched diners immediately or persist an exact-rule schedule."""
    try:
        tokens = int(tokens_per_user)
    except (TypeError, ValueError):
        raise ValueError('tokens_per_user must be a positive integer.')

    if tokens <= 0:
        raise ValueError('tokens_per_user must be a positive integer.')

    diners = list(get_matched_diners_for_rule(office_id, entity_id, work_shift, diner_type))
    if not diners:
        raise ValueError('No active diners matched the selected filters.')

    office_value = '' if _is_all_scope(office_id) else str(office_id)
    entity_value = '' if _is_all_scope(entity_id) else str(entity_id)
    shift_value = '' if _is_all_scope(work_shift) else str(work_shift).strip()
    role_value = '' if _is_all_scope(diner_type) else str(diner_type).strip()
    summary = _direct_rule_summary(office_value, entity_value, shift_value, role_value)
    now_dt = timezone.now()
    notes = f"Monthly Token Allocation ({tokens} tk)"

    batch_fields = {
        'batch_name': f"Direct Allocation - {summary}"[:120],
        'office_id': int(office_value) if office_value else None,
        'cycle_date': now_dt.date(),
        'cycle_month': now_dt.date().replace(day=1),
        'total_rules_count': 1,
        'total_users_impacted': len(diners),
        'total_tokens_allocated': len(diners) * tokens,
        'updated_by': admin_user,
        'allocation_kind': 'direct',
        'direct_office': office_value,
        'direct_entity': entity_value,
        'direct_work_shift': shift_value,
        'direct_diner_type': role_value,
        'direct_tokens_per_user': tokens,
        'direct_rule_summary': summary,
    }

    if str(mode or 'now').lower() == 'schedule':
        if scheduled_datetime is None:
            raise ValueError('scheduled_datetime is required when mode is "schedule".')

        with transaction.atomic():
            preset = TokenAllocationPreset.objects.create(
                name=f"Direct: {summary} ({tokens} tk)"[:120],
                office_id=int(office_value) if office_value else None,
                entity_id=int(entity_value) if entity_value else None,
                diner_type=normalize_role(role_value),
                shifts=[normalize_shift(shift_value)] if shift_value else [],
                tokens_to_allocate=tokens,
                created_by=admin_user,
            )
            batch = MonthlyAllocationSchedule.objects.create(
                **batch_fields,
                scheduled_datetime=scheduled_datetime,
                scheduled_time=scheduled_datetime.time() if hasattr(scheduled_datetime, 'time') else None,
                status='scheduled',
            )
            batch.group_rules.add(preset)

        return {
            'status': 'scheduled',
            'schedule_id': batch.id,
            'scheduled_datetime': batch.scheduled_datetime.isoformat(),
            'users_matched': len(diners),
            'tokens_per_user': tokens,
            'total_tokens_allocated': len(diners) * tokens,
        }

    with transaction.atomic():
        batch = MonthlyAllocationSchedule.objects.create(
            **batch_fields,
            status='completed',
            executed_at=now_dt,
        )
        credited, _ = _credit_direct_diners(
            diners,
            tokens,
            triggered_by=admin_user,
            cycle_date=batch_fields['cycle_month'],
            notes=notes,
        )
        SystemActivityLog.objects.create(
            actor=admin_user,
            actor_role=getattr(admin_user, 'role', 'admin'),
            action_category='token_allocated',
            description=f"Direct allocation credited {len(credited)} diners with {tokens} tokens each ({summary}).",
            metadata={
                'batch_id': batch.id,
                'allocation_kind': 'direct',
                'filters': {
                    'office_id': office_value or 'all',
                    'entity_id': entity_value or 'all',
                    'work_shift': shift_value or 'all',
                    'diner_type': role_value or 'all',
                },
                'total_users_impacted': len(credited),
                'total_tokens_allocated': len(credited) * tokens,
                'event_type': 'allocated',
            },
        )
        transaction.on_commit(lambda: _broadcast_direct_wallet_updates(credited, tokens, notes))

    return {
        'status': 'completed',
        'users_impacted': len(credited),
        'tokens_per_user': tokens,
        'total_tokens_allocated': len(credited) * tokens,
    }


def execute_direct_allocation_batch(batch_id, triggered_by=None):
    """Auto-runner entry point for a scheduled direct allocation."""
    with transaction.atomic():
        try:
            batch = MonthlyAllocationSchedule.objects.select_for_update().get(pk=batch_id)
        except MonthlyAllocationSchedule.DoesNotExist:
            raise ValueError(f"Batch with id {batch_id} does not exist.")

        if batch.status == 'completed':
            return {
                'status': 'completed',
                'already_completed': True,
                'users_impacted': batch.total_users_impacted,
                'tokens_allocated': batch.total_tokens_allocated,
            }

        diners = list(get_matched_diners_for_rule(
            batch.direct_office,
            batch.direct_entity,
            batch.direct_work_shift,
            batch.direct_diner_type,
        ))
        tokens = batch.direct_tokens_per_user or 0
        notes = f"Monthly Token Allocation ({tokens} tk)"

        if not diners or tokens <= 0:
            batch.status = 'failed'
            batch.executed_at = timezone.now()
            batch.save(update_fields=['status', 'executed_at', 'updated_at'])
            return {'status': 'failed', 'users_impacted': 0, 'tokens_allocated': 0}

        credited, now_dt = _credit_direct_diners(
            diners,
            tokens,
            triggered_by=triggered_by,
            cycle_date=batch.cycle_date or batch.cycle_month,
            notes=notes,
        )
        batch.status = 'completed'
        batch.executed_at = now_dt
        batch.total_users_impacted = len(credited)
        batch.total_tokens_allocated = len(credited) * tokens
        batch.total_rules_count = max(1, batch.group_rules.count())
        batch.save(update_fields=[
            'status', 'executed_at', 'total_users_impacted',
            'total_tokens_allocated', 'total_rules_count', 'updated_at',
        ])

        SystemActivityLog.objects.create(
            actor=triggered_by if triggered_by and getattr(triggered_by, 'is_authenticated', False) else None,
            actor_role=getattr(triggered_by, 'role', 'system') if triggered_by else 'system',
            action_category='token_allocated',
            description=f"Scheduled direct allocation '{batch.batch_name}' credited {len(credited)} diners with {tokens} tokens each.",
            metadata={
                'batch_id': batch.id,
                'allocation_kind': 'direct',
                'total_users_impacted': len(credited),
                'total_tokens_allocated': len(credited) * tokens,
                'event_type': 'allocated',
            },
        )
        transaction.on_commit(lambda: _broadcast_direct_wallet_updates(credited, tokens, notes))

    return {
        'status': 'completed',
        'users_impacted': len(credited),
        'tokens_allocated': len(credited) * tokens,
    }


def cancel_direct_allocation_batch(batch_id, triggered_by=None):
    with transaction.atomic():
        try:
            batch = MonthlyAllocationSchedule.objects.select_for_update().get(pk=batch_id)
        except MonthlyAllocationSchedule.DoesNotExist:
            raise ValueError(f"Batch with id {batch_id} does not exist.")

        if batch.allocation_kind != 'direct':
            raise ValueError('Only direct allocation schedules can be cancelled here.')
        if batch.status in ('completed', 'cancelled', 'failed'):
            raise ValueError('This schedule can no longer be cancelled.')

        batch.status = 'cancelled'
        batch.updated_by = triggered_by
        batch.save(update_fields=['status', 'updated_by', 'updated_at'])

    return {
        'status': 'cancelled',
        'schedule_id': batch.id,
        'users_matched': batch.total_users_impacted,
        'tokens_per_user': batch.direct_tokens_per_user,
    }


def _grouped_scope_id(value, field_name):
    if _is_all_scope(value):
        return None
    try:
        scope_id = int(value)
    except (TypeError, ValueError):
        raise ValueError(f'{field_name} must be a valid id.')
    if scope_id <= 0:
        raise ValueError(f'{field_name} must be a valid id.')
    return scope_id


def normalize_grouped_rule(raw, fallback_office_id=None, is_super_admin=False):
    data = raw or {}
    office_value = fallback_office_id if not is_super_admin else data.get('office_id', fallback_office_id)
    office_id = _grouped_scope_id(office_value, 'office_id')
    entity_id = _grouped_scope_id(data.get('entity_id'), 'entity_id')

    work_shift = normalize_shift(data.get('work_shift') or data.get('shift') or '')
    diner_type = normalize_role(data.get('diner_type') or data.get('role') or '')
    if work_shift and work_shift not in ('day', 'mid', 'night'):
        raise ValueError('work_shift must be day, mid, night, or empty.')
    if diner_type and diner_type not in ('employee', 'intern', 'guest'):
        raise ValueError('diner_type must be employee, intern, guest, or empty.')

    try:
        tokens = int(data.get('tokens_per_user', data.get('tokens', 0)))
    except (TypeError, ValueError):
        raise ValueError('tokens_per_user must be a positive whole number.')
    if tokens <= 0:
        raise ValueError('tokens_per_user must be a positive whole number.')

    rule_id = data.get('id')
    if rule_id not in (None, '', 0, '0'):
        try:
            rule_id = int(rule_id)
        except (TypeError, ValueError):
            raise ValueError('id must be a valid rule id.')
    else:
        rule_id = None

    return {
        'id': rule_id,
        'office_id': office_id,
        'entity_id': entity_id,
        'work_shift': work_shift,
        'diner_type': diner_type,
        'tokens_per_user': tokens,
    }


def _grouped_rule_score(rule):
    return (
        (8 if rule.get('office_id') else 0)
        + (4 if rule.get('entity_id') else 0)
        + (2 if rule.get('work_shift') else 0)
        + (1 if rule.get('diner_type') else 0)
    )


def compute_grouped_plan(rules):
    normalized = [normalize_grouped_rule(rule, is_super_admin=True) for rule in (rules or [])]
    winners = {}
    for index in sorted(range(len(normalized)), key=lambda idx: (
        _grouped_rule_score(normalized[idx]),
        normalized[idx].get('id') or idx,
    )):
        rule = normalized[index]
        diners = get_matched_diners_for_rule(
            office_id=rule['office_id'],
            entity_id=rule['entity_id'],
            work_shift=rule['work_shift'],
            diner_type=rule['diner_type'],
        )
        for diner in diners:
            winners[diner.id] = (index, rule['tokens_per_user'])

    rule_counts = [0] * len(normalized)
    for index, _ in winners.values():
        rule_counts[index] += 1

    rule_plans = []
    for index, rule in enumerate(normalized):
        rule_plans.append({
            **rule,
            'matched_users_count': rule_counts[index],
            'planned_tokens': rule_counts[index] * rule['tokens_per_user'],
        })

    return {
        'matched_users_count': len(winners),
        'planned_total_tokens': sum(tokens for _, tokens in winners.values()),
        'rule_plans': rule_plans,
    }


def _grouped_rule_summary(rule):
    parts = []
    if rule.get('office_id'):
        office = Office.objects.filter(pk=rule['office_id']).values_list('name', flat=True).first()
        parts.append(office or f"Office {rule['office_id']}")
    if rule.get('entity_id'):
        entity = Entity.objects.filter(pk=rule['entity_id']).values_list('name', flat=True).first()
        parts.append(entity or f"Entity {rule['entity_id']}")
    if rule.get('work_shift'):
        parts.append(f"{rule['work_shift'].capitalize()} Shift")
    if rule.get('diner_type'):
        parts.append(rule['diner_type'].capitalize())
    if not parts:
        parts.append('All Roles')
    parts.append(f"{rule['tokens_per_user']} tk")
    return ' / '.join(parts)


def serialize_grouped_rule(rule):
    office_id = rule.office_id
    if not office_id:
        office = rule.offices.first()
        office_id = office.id if office else None
    entity_id = rule.entity_id
    return {
        'id': rule.id,
        'office_id': office_id,
        'entity_id': entity_id,
        'work_shift': rule.work_shift or '',
        'diner_type': rule.diner_type or '',
        'tokens_per_user': rule.tokens_to_allocate,
        'summary': _grouped_rule_summary({
            'office_id': office_id,
            'entity_id': entity_id,
            'work_shift': rule.work_shift or '',
            'diner_type': rule.diner_type or '',
            'tokens_per_user': rule.tokens_to_allocate,
        }),
    }


def _grouped_batch_rules(batch):
    rules = list(batch.rules.all().prefetch_related('offices', 'entities'))
    if not rules:
        rules = list(batch.group_rules.all().prefetch_related('offices', 'entities'))
    return rules


def serialize_grouped_batch(batch):
    rules = _grouped_batch_rules(batch)
    rule_rows = [serialize_grouped_rule(rule) for rule in rules]
    plan = compute_grouped_plan(rule_rows)
    counts = {row['id']: row for row in plan['rule_plans']}
    for row, rule in zip(rule_rows, rules):
        match = counts.get(rule.id) or {}
        row['matched_users_count'] = match.get('matched_users_count', 0)
        row['planned_tokens'] = match.get('planned_tokens', 0)

    return {
        'id': batch.id,
        'batch_name': batch.batch_name,
        'status': batch.status,
        'status_display': batch.get_status_display(),
        'allocation_kind': batch.allocation_kind,
        'office_id': batch.office_id,
        'office_name': batch.office.name if batch.office_id and batch.office else None,
        'office_scope': batch.office.name if batch.office_id and batch.office else 'All Offices',
        'scheduled_datetime': batch.scheduled_datetime.isoformat() if batch.scheduled_datetime else None,
        'scheduled_time': batch.scheduled_time.strftime('%H:%M') if batch.scheduled_time else None,
        'cycle_month': batch.cycle_month.isoformat() if batch.cycle_month else None,
        'executed_at': batch.executed_at.isoformat() if batch.executed_at else None,
        'created_at': batch.created_at.isoformat() if batch.created_at else None,
        'status_can_edit': batch.status in ('scheduled', 'locked'),
        'rules': rule_rows,
        'rule_summary': ' · '.join(row['summary'] for row in rule_rows),
        'matched_users_count': plan['matched_users_count'],
        'planned_total_tokens': plan['planned_total_tokens'],
        'total_rules_count': batch.total_rules_count,
        'total_users_impacted': batch.total_users_impacted,
        'total_tokens_allocated': batch.total_tokens_allocated,
    }


def create_grouped_batch(admin_user, office_id, scheduled_datetime, rules):
    normalized = [normalize_grouped_rule(rule, fallback_office_id=office_id, is_super_admin=False) for rule in rules]
    plan = compute_grouped_plan(normalized)
    from .ws_events import broadcast_batch_event

    with transaction.atomic():
        batch = MonthlyAllocationSchedule.objects.create(
            office_id=office_id,
            batch_name=f"Grouped Allocation - {scheduled_datetime.strftime('%d %b %Y %H:%M')}",
            cycle_month=scheduled_datetime.date().replace(day=1),
            cycle_date=scheduled_datetime.date(),
            scheduled_datetime=scheduled_datetime,
            scheduled_time=scheduled_datetime.time(),
            status='scheduled',
            allocation_kind='rule',
            total_rules_count=len(normalized),
            total_users_impacted=plan['matched_users_count'],
            total_tokens_allocated=plan['planned_total_tokens'],
            updated_by=admin_user,
        )
        for index, rule in enumerate(normalized):
            rule_office = office_id if office_id is not None else rule['office_id']
            preset = TokenAllocationPreset.objects.create(
                batch=batch,
                name=f"Rule {index + 1} - {_grouped_rule_summary(rule)}",
                office_id=rule_office,
                entity_id=rule['entity_id'],
                work_shift=rule['work_shift'],
                diner_type=rule['diner_type'],
                tokens_to_allocate=rule['tokens_per_user'],
                priority=len(normalized) - index,
                is_active=True,
                created_by=admin_user,
            )
            batch.group_rules.add(preset)

        batch.refresh_from_db()

    SystemActivityLog.objects.create(
        actor=admin_user,
        actor_role=getattr(admin_user, 'role', 'admin'),
        action_category='token_allocation',
        description=f"Grouped allocation batch '{batch.batch_name}' scheduled with {len(normalized)} rules.",
        metadata={
            'batch_id': batch.id,
            'allocation_kind': 'rule',
            'action': 'group_created',
            'matched_users_count': plan['matched_users_count'],
            'planned_total_tokens': plan['planned_total_tokens'],
        },
    )
    broadcast_batch_event('batch_created', batch, {
        'allocation_kind': 'rule',
        'action': 'group_created',
        'matched_users_count': plan['matched_users_count'],
    })
    return serialize_grouped_batch(batch)


def update_grouped_batch(admin_user, batch, office_id, scheduled_datetime, rules):
    if batch.status not in ('scheduled', 'locked'):
        raise ValueError('Only scheduled or locked batches can be edited.')
    normalized = [normalize_grouped_rule(rule, fallback_office_id=office_id, is_super_admin=False) for rule in rules]
    plan = compute_grouped_plan(normalized)
    from .ws_events import broadcast_batch_event

    with transaction.atomic():
        batch.office_id = office_id
        batch.scheduled_datetime = scheduled_datetime
        batch.scheduled_time = scheduled_datetime.time()
        batch.cycle_month = scheduled_datetime.date().replace(day=1)
        batch.cycle_date = scheduled_datetime.date()
        batch.total_rules_count = len(normalized)
        batch.total_users_impacted = plan['matched_users_count']
        batch.total_tokens_allocated = plan['planned_total_tokens']
        batch.updated_by = admin_user
        batch.save(update_fields=[
            'office', 'scheduled_datetime', 'scheduled_time', 'cycle_month', 'cycle_date',
            'total_rules_count', 'total_users_impacted', 'total_tokens_allocated',
            'updated_by', 'updated_at',
        ])

        existing = {rule.id: rule for rule in batch.rules.all()}
        keep_ids = {rule['id'] for rule in normalized if rule['id'] in existing}
        removable = batch.rules.exclude(id__in=keep_ids) if keep_ids else batch.rules.all()
        removable.delete()

        for index, rule in enumerate(normalized):
            rule_office = office_id if office_id is not None else rule['office_id']
            office = Office.objects.filter(pk=rule_office).first() if rule_office else None
            entity = Entity.objects.filter(pk=rule['entity_id']).first() if rule['entity_id'] else None
            values = {
                'name': f"Rule {index + 1} - {_grouped_rule_summary(rule)}",
                'office_id': rule_office,
                'diner_type': rule['diner_type'],
                'shifts': [rule['work_shift']] if rule['work_shift'] else [],
                'roles': [rule['diner_type']] if rule['diner_type'] else [],
                'tokens_to_allocate': rule['tokens_per_user'],
                'priority': len(normalized) - index,
                'is_active': True,
            }
            preset = existing.get(rule['id'])
            if preset:
                for field, value in values.items():
                    setattr(preset, field, value)
                preset.save()
            else:
                preset = TokenAllocationPreset.objects.create(batch=batch, created_by=admin_user, **values)
            preset.offices.set([office] if office else [])
            preset.entities.set([entity] if entity else [])

        batch.group_rules.set(batch.rules.all())
        batch.refresh_from_db()

    SystemActivityLog.objects.create(
        actor=admin_user,
        actor_role=getattr(admin_user, 'role', 'admin'),
        action_category='token_allocation',
        description=f"Grouped allocation batch '{batch.batch_name}' was edited.",
        metadata={
            'batch_id': batch.id,
            'allocation_kind': 'rule',
            'action': 'group_updated',
            'matched_users_count': plan['matched_users_count'],
            'planned_total_tokens': plan['planned_total_tokens'],
        },
    )
    broadcast_batch_event('batch_updated', batch, {
        'allocation_kind': 'rule',
        'action': 'group_updated',
        'matched_users_count': plan['matched_users_count'],
    })
    return serialize_grouped_batch(batch)


def cancel_grouped_batch(admin_user, batch):
    if batch.status not in ('scheduled', 'locked'):
        raise ValueError('Only scheduled or locked batches can be cancelled.')
    from .ws_events import broadcast_batch_event

    batch.status = 'cancelled'
    batch.updated_by = admin_user
    batch.save(update_fields=['status', 'updated_by', 'updated_at'])

    SystemActivityLog.objects.create(
        actor=admin_user,
        actor_role=getattr(admin_user, 'role', 'admin'),
        action_category='token_allocation',
        description=f"Grouped allocation batch '{batch.batch_name}' was cancelled.",
        metadata={
            'batch_id': batch.id,
            'allocation_kind': 'rule',
            'action': 'group_cancelled',
        },
    )
    broadcast_batch_event('batch_cancelled', batch, {
        'allocation_kind': 'rule',
        'action': 'group_cancelled',
    })
    return serialize_grouped_batch(batch)


def resolve_preset_for_diner(diner, active_presets):
    """
    Returns the highest-scoring matching TokenAllocationPreset for a diner.
    Specificity score:
      - Base score: 1
      - Specific office: +8 points (None/empty matches all offices, +0)
      - Specific entity: +4 points (None/empty = "All Entities", matches all in office, +0)
      - Specific shift: +2 points (None/empty = "All Shifts", matches all, +0)
    Tie-breaker: higher preset.id
    """
    diner_role = (diner.diner_type or '').strip().lower()
    diner_shift = (diner.work_shift or '').strip().lower()
    best_score = -1
    best_preset = None

    for preset in active_presets:
        if not preset.is_active:
            continue

        # 1. Office check: None/empty matches all offices
        preset_offices = getattr(preset, '_cache_office_ids', None)
        if preset_offices is None:
            preset_offices = set(preset.offices.values_list('id', flat=True)) if hasattr(preset, 'offices') else set()
        preset_office_id = getattr(preset, 'office_id', None)
        if preset_offices and diner.office_id not in preset_offices:
            continue
        if preset_office_id is not None and preset_office_id != diner.office_id:
            continue

        # 2. Role check (employee, intern, guest)
        preset_roles = [str(r).strip().lower() for r in (getattr(preset, 'roles', None) or []) if str(r).strip()]
        preset_roles = [r for r in preset_roles if r not in ('all', 'all_roles', '')]
        preset_role = (getattr(preset, 'diner_type', None) or (preset_roles[0] if preset_roles else '') or '').strip().lower()
        if preset_role and preset_role not in ('all', 'all_roles', ''):
            if preset_role != diner_role:
                continue
        elif preset_roles:
            if diner_role not in preset_roles:
                continue

        # 3. Entity check: None/empty means "All Entities" in the office
        preset_entities = getattr(preset, '_cache_entity_ids', None)
        if preset_entities is None:
            preset_entities = set(preset.entities.values_list('id', flat=True)) if hasattr(preset, 'entities') else set()
        preset_entity_id = getattr(preset, 'entity_id', None)
        if preset_entities and diner.entity_id not in preset_entities:
            continue
        if preset_entity_id is not None and preset_entity_id != diner.entity_id:
            continue

        # 4. Shift check: blank/None means "All Shifts"
        preset_shifts = [str(s).strip().lower() for s in (getattr(preset, 'shifts', None) or []) if str(s).strip()]
        preset_shifts = [s for s in preset_shifts if s not in ('all', 'all_shifts', '')]
        preset_shift = (getattr(preset, 'work_shift', None) or (preset_shifts[0] if preset_shifts else '') or '').strip().lower()
        if preset_shift and preset_shift not in ('all', 'all_shifts', '') and preset_shift != diner_shift:
            continue
        elif preset_shifts and diner_shift not in preset_shifts:
            continue

        score = 1
        if preset_offices or preset_office_id is not None:
            score += 8
        if preset_entities or preset_entity_id is not None:
            score += 4
        if (preset_shift and preset_shift not in ('all', 'all_shifts', '')) or preset_shifts:
            score += 2
        if (preset_role and preset_role not in ('all', 'all_roles', '')) or preset_roles:
            score += 1

        if score > best_score or (score == best_score and best_preset and preset.id > best_preset.id):
            best_score = score
            best_preset = preset

    return best_preset


def resolve_tokens_for_diner(diner, active_presets, leave_map=None):
    """Convenience helper returning resolved tokens count for a diner."""
    best_preset = resolve_preset_for_diner(diner, active_presets)
    if not best_preset:
        return 0
    deduction = (leave_map or {}).get(diner.id, 0)
    return max(0, (best_preset.tokens_to_allocate or 0) - deduction)


def get_diner_wallet_metrics(diner):
    """
    Computes effective daily limit, tokens used today, and daily remaining for a diner.
    """
    from .models import CanteenSetting, Order, OrderItem
    from django.db.models import Sum
    from datetime import datetime, time, timedelta
    from zoneinfo import ZoneInfo
    from django.utils import timezone

    if not diner:
        return {
            'monthly_tokens': 0,
            'daily_limit': 0,
            'tokens_used_today': 0,
            'daily_remaining': 0,
            'category_limits': {'meal': 0, 'snack': 0, 'beverage': 0},
            'category_usage': {'meal': 0, 'snack': 0, 'beverage': 0},
            'category_remaining': {'meal': 0, 'snack': 0, 'beverage': 0},
        }

    setting = CanteenSetting.get_settings()
    tz = ZoneInfo("Asia/Kolkata")
    now_kolkata = timezone.now().astimezone(tz)
    today = now_kolkata.date()
    if now_kolkata.hour >= 6:
        shift_start_dt = datetime.combine(today, time(6, 0)).replace(tzinfo=tz)
    else:
        yesterday = today - timedelta(days=1)
        shift_start_dt = datetime.combine(yesterday, time(6, 0)).replace(tzinfo=tz)

    daily_limit = setting.get_daily_token_limit_for_user(diner) or 0
    tokens_used_today = Order.objects.filter(
        diner=diner,
        created_at__gte=shift_start_dt
    ).exclude(status__in=['cancelled', 'declined']).aggregate(total=Sum('total_tokens'))['total'] or 0

    daily_remaining = max(0, daily_limit - tokens_used_today) if daily_limit > 0 else 0

    category_codes = ['meal', 'snack', 'beverage']
    category_limits = {code: setting.get_category_daily_limit(code) for code in category_codes}
    category_usage = {code: 0 for code in category_codes}
    for item in OrderItem.objects.filter(
        order__diner=diner,
        order__created_at__gte=shift_start_dt,
    ).exclude(order__status__in=['cancelled', 'declined']).select_related('menu_item'):
        category = item.menu_item.category
        if category in category_usage:
            category_usage[category] += item.tokens_per_item * item.quantity
    category_remaining = {
        code: max(0, category_limits[code] - category_usage[code]) if category_limits[code] > 0 else 0
        for code in category_codes
    }

    return {
        'monthly_tokens': diner.monthly_tokens,
        'daily_limit': daily_limit,
        'tokens_used_today': tokens_used_today,
        'daily_remaining': daily_remaining,
        'category_limits': category_limits,
        'category_usage': category_usage,
        'category_remaining': category_remaining,
    }


def broadcast_diner_wallet_update(diner, credited_tokens=0, reason="Token Allocation"):
    """
    Broadcasts real-time wallet update to the diner's personal channel group.
    """
    import logging
    from channels.layers import get_channel_layer
    from asgiref.sync import async_to_sync
    from .ws_events import broadcast_token_event

    logger = logging.getLogger(__name__)

    try:
        diner.refresh_from_db()
    except Exception:
        pass

    metrics = get_diner_wallet_metrics(diner)
    channel_layer = get_channel_layer()

    payload = {
        "type": "wallet_updated",
        "user_id": diner.auth_user_id,
        "monthly_tokens": metrics['monthly_tokens'],
        "credited_tokens": credited_tokens,
        "reason": reason,
        "daily_limit": metrics['daily_limit'],
        "tokens_used_today": metrics['tokens_used_today'],
        "daily_remaining": metrics['daily_remaining'],
        "category_limits": metrics['category_limits'],
        "category_usage": metrics['category_usage'],
        "category_remaining": metrics['category_remaining'],
    }

    if channel_layer:
        groups = {f"user_{diner.auth_user_id}"}
        if getattr(diner, 'badge_id', None):
            groups.add(f"user_{diner.badge_id}")
        if getattr(diner.auth_user, 'user_id', None):
            groups.add(f"user_{diner.auth_user.user_id}")
        for grp in groups:
            try:
                async_to_sync(channel_layer.group_send)(
                    grp,
                    payload
                )
            except Exception as e:
                logger.debug(f"Failed to broadcast wallet update to {grp}: {e}")

    try:
        broadcast_token_event(
            user_id=diner.auth_user_id,
            balance=metrics['monthly_tokens'],
            action='wallet_update',
        )
    except Exception as e:
        logger.debug(f"Legacy broadcast_token_event error: {e}")


def execute_allocation_batch(batch_id, triggered_by=None):
    """
    Reusable atomic function to execute a MonthlyAllocationSchedule batch.
    - Dispatches direct allocations through get_matched_diners_for_rule()
    - Locks batch row with select_for_update()
    - Idempotent: returns immediately if already completed
    - Evaluates office-scoped & attached group rules with specificity matching
    - Deducts leave adjustments if any
    - Updates diner monthly tokens (carryover or reset)
    - Records TokenDistribution and FinancialTransaction
    - Broadcasts websocket events
    """
    from .ws_events import broadcast_token_event
    import logging
    logger = logging.getLogger(__name__)

    kind = MonthlyAllocationSchedule.objects.filter(pk=batch_id).values_list('allocation_kind', flat=True).first()
    if kind == 'direct':
        return execute_direct_allocation_batch(batch_id, triggered_by=triggered_by)

    with transaction.atomic():
        try:
            batch = MonthlyAllocationSchedule.objects.select_for_update().get(pk=batch_id)
        except MonthlyAllocationSchedule.DoesNotExist:
            raise ValueError(f"Batch with id {batch_id} does not exist.")

        if batch.status == 'completed':
            return {
                "status": "completed",
                "already_completed": True,
                "users_impacted": batch.total_users_impacted,
                "tokens_allocated": batch.total_tokens_allocated,
            }

        setting = CanteenSetting.get_settings()
        grouped_rules = list(batch.rules.all().prefetch_related('offices', 'entities'))
        is_grouped_batch = bool(grouped_rules)
        allow_carryover = False if is_grouped_batch else bool(getattr(setting, 'allow_token_carryover', False))

        if is_grouped_batch:
            active_presets = []
            for preset in grouped_rules:
                p_offices = set(preset.offices.values_list('id', flat=True))
                if preset.office_id:
                    p_offices.add(preset.office_id)
                if batch.office_id and p_offices and batch.office_id not in p_offices:
                    continue
                preset._cache_office_ids = p_offices
                preset._cache_entity_ids = set(preset.entities.values_list('id', flat=True))
                active_presets.append(preset)

        else:
            batch_rules = list(batch.group_rules.all().prefetch_related('offices', 'entities'))
            all_presets = list(TokenAllocationPreset.objects.filter(is_active=True).prefetch_related('offices', 'entities').order_by('-priority', '-created_at', 'id'))
            seen_rule_ids = set()
            active_presets = []
            for p in (batch_rules + all_presets):
                if p.id not in seen_rule_ids:
                    p_offices = set(p.offices.values_list('id', flat=True))
                    if p.office_id:
                        p_offices.add(p.office_id)
                    if batch.office_id and p_offices and batch.office_id not in p_offices:
                        continue
                    seen_rule_ids.add(p.id)
                    p._cache_office_ids = p_offices
                    p._cache_entity_ids = set(p.entities.values_list('id', flat=True))
                    active_presets.append(p)

        # Diners in batch office (or all active diners across all active offices if global)
        diners_qs = (
            CafeteriaDiner.objects.filter(
                is_active=True,
                auth_user__is_active=True,
                auth_user__is_deleted=False,
                diner_type__in=['employee', 'intern', 'guest'],
            )
            .select_related('office', 'entity', 'auth_user')
            .order_by('id')
        )
        if batch.office_id:
            diners_qs = diners_qs.filter(office_id=batch.office_id)
        else:
            diners_qs = diners_qs.filter(
                diner_type__in=['employee', 'intern', 'guest'],
                office__is_active=True,
            )

        leave_days_by_diner = dict(batch.leave_adjustments.values_list('diner_id', 'leave_days'))

        user_allocations = []
        total_users_impacted = 0
        total_tokens_allocated = 0

        for diner in diners_qs:
            matched_preset = resolve_preset_for_diner(diner, active_presets)
            if matched_preset:
                leave_days = leave_days_by_diner.get(diner.id, 0)
                final_tokens = max(0, matched_preset.tokens_to_allocate - leave_days)
                if final_tokens <= 0:
                    continue
                total_users_impacted += 1
                total_tokens_allocated += final_tokens
                user_allocations.append((diner, final_tokens, matched_preset))

        now_dt = timezone.now()
        today_date = now_dt.date()
        cycle_date = batch.cycle_date or batch.cycle_month or today_date.replace(day=1)

        tx_to_create = []
        diners_to_update = []

        for diner, final_tokens, preset in user_allocations:
            user = diner.auth_user
            balance_before = diner.monthly_tokens or 0
            if allow_carryover:
                new_balance = balance_before + final_tokens
            else:
                new_balance = final_tokens
            diner.monthly_tokens = new_balance
            diner.last_token_reset = cycle_date
            diners_to_update.append(diner)

            tx_to_create.append(
                FinancialTransaction(
                    user=user,
                    diner=diner,
                    transaction_type='manual_payment',
                    amount_tokens=final_tokens,
                    notes=f"Monthly Token Allocation ({final_tokens} tk, Balance: {new_balance} tk) [{preset.name}] for {batch.batch_name or cycle_date}",
                    created_by=triggered_by,
                )
            )

            TokenDistribution.objects.update_or_create(
                diner=diner,
                allocation_month=cycle_date,
                defaults={
                    'user': user,
                    'distribution_type': 'monthly_allocation',
                    'base_allocated_tokens': final_tokens,
                    'total_tokens': new_balance,
                    'tokens_allocated': final_tokens,
                    'allocation_date': today_date,
                    'status': 'completed',
                    'notes': f"Monthly Token Allocation ({final_tokens} tk, Balance: {new_balance} tk) [{preset.name}] for {batch.batch_name or cycle_date}",
                }
            )

        if diners_to_update:
            CafeteriaDiner.objects.bulk_update(
                diners_to_update,
                ['monthly_tokens', 'last_token_reset'],
                batch_size=500
            )

        if tx_to_create:
            FinancialTransaction.objects.bulk_create(tx_to_create, batch_size=500)

        batch.status = 'completed'
        batch.executed_at = now_dt
        batch.total_users_impacted = total_users_impacted
        batch.total_tokens_allocated = total_tokens_allocated
        batch.total_rules_count = len(active_presets)
        batch.save(update_fields=['status', 'executed_at', 'total_users_impacted', 'total_tokens_allocated', 'total_rules_count', 'updated_at'])

        SystemActivityLog.objects.create(
            actor=triggered_by if triggered_by and getattr(triggered_by, 'is_authenticated', False) else None,
            actor_role=getattr(triggered_by, 'role', 'admin') if triggered_by else 'system',
            action_category='token_allocated',
            description=f"Batch '{batch.batch_name}' executed successfully. {total_users_impacted} diners credited with {total_tokens_allocated} tokens.",
            metadata={
                'batch_id': batch.id,
                'batch_name': batch.batch_name,
                'office_id': batch.office_id,
                'total_users_impacted': total_users_impacted,
                'total_tokens_allocated': total_tokens_allocated,
                'active_presets_count': len(active_presets),
                'triggered_by': triggered_by.username if triggered_by else 'system_scheduler',
                'event_type': 'allocated',
                'billing_cycle_start': str(cycle_date),
            }
        )

    # Broadcast websocket wallet updates
    for diner, final_tokens, _ in user_allocations:
        try:
            broadcast_diner_wallet_update(
                diner=diner,
                credited_tokens=final_tokens,
                reason=f"Monthly Token Allocation ({batch.batch_name})"
            )
        except Exception as e:
            logger.debug(f"Could not broadcast wallet update for diner {diner.id}: {e}")

    return {
        "status": "completed",
        "users_impacted": total_users_impacted,
        "tokens_allocated": total_tokens_allocated,
    }

