import logging
from datetime import datetime
from zoneinfo import ZoneInfo
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from api.models import (
    MonthlyAllocationSchedule,
    CanteenSetting,
)
from api.token_service import execute_allocation_batch

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Execute bulk matrix token allocation for the current or specified billing cycle."

    def add_arguments(self, parser):
        parser.add_argument(
            '--date',
            type=str,
            default='',
            help="Target cycle date in YYYY-MM-DD format. Defaults to current billing cycle date.",
        )
        parser.add_argument(
            '--batch-id',
            type=int,
            default=None,
            help="Specific batch id to execute.",
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help="Simulate matrix allocation without persisting database changes.",
        )
        parser.add_argument(
            '--check-schedule',
            action='store_true',
            help="Check if current local time has reached or passed scheduled execution time before running.",
        )
        parser.add_argument(
            '--heartbeat',
            action='store_true',
            help="Run in heartbeat mode (checks pending schedules and executes if due).",
        )

    def handle(self, *args, **options):
        date_str = options.get('date')
        batch_id = options.get('batch_id')
        dry_run = options.get('dry_run', False)
        check_schedule = options.get('check_schedule', False)
        heartbeat = options.get('heartbeat', False)
        if heartbeat:
            check_schedule = True

        setting = CanteenSetting.get_settings()
        if setting.monthly_token_allocation_mode == 'manual' and not batch_id:
            self.stdout.write(self.style.WARNING(
                "Automatic monthly token allocation is currently OFF. "
                "Use the manual allocation workflow instead."
            ))
            return
        tz_name = getattr(setting, 'timezone_name', 'Asia/Kolkata') or 'Asia/Kolkata'
        try:
            tz = ZoneInfo(tz_name)
        except Exception:
            tz = ZoneInfo('Asia/Kolkata')

        now_local = timezone.now().astimezone(tz)
        now_utc = timezone.now()

        # If a specific batch id is provided
        if batch_id:
            try:
                res = execute_allocation_batch(batch_id)
                self.stdout.write(self.style.SUCCESS(
                    f"Successfully executed batch {batch_id}: {res['users_impacted']} users credited ({res['tokens_allocated']} tokens)."
                ))
            except Exception as e:
                raise CommandError(f"Error executing batch {batch_id}: {e}")
            return

        # If heartbeat mode
        if heartbeat:
            due_batches = list(
                MonthlyAllocationSchedule.objects.filter(
                    status__in=['scheduled', 'locked'],
                    scheduled_datetime__isnull=False,
                    scheduled_datetime__lte=now_utc,
                ).order_by('scheduled_datetime', 'id')
            )
            if not due_batches:
                self.stdout.write("No due batches found to execute.")
                return

            for batch in due_batches:
                sched_display = batch.scheduled_datetime.strftime('%Y-%m-%d %H:%M:%S UTC')
                cycle_display = batch.cycle_date or batch.cycle_month or now_local.date()
                self.stdout.write(self.style.SUCCESS(
                    f"Scheduled time ({sched_display}) reached! Triggering allocation for cycle {cycle_display}."
                ))
                self.stdout.write(f"Executing token allocation for cycle date: {cycle_display} (Dry Run: {dry_run})")
                if not dry_run:
                    res = execute_allocation_batch(batch.id)
                    self.stdout.write(self.style.SUCCESS(
                        f"Successfully completed allocation for {res['users_impacted']} users ({res['tokens_allocated']} tokens)."
                    ))
            return

        # Explicit date or default scheduled batch
        if date_str:
            try:
                cycle_date = datetime.strptime(date_str, '%Y-%m-%d').date()
            except ValueError:
                raise CommandError(f"Invalid date format '{date_str}'. Expected YYYY-MM-DD.")
            schedule, _ = MonthlyAllocationSchedule.objects.get_or_create(
                cycle_date=cycle_date,
                defaults={'status': 'scheduled', 'cycle_month': cycle_date.replace(day=1)}
            )
        else:
            schedule = MonthlyAllocationSchedule.objects.filter(
                status__in=['scheduled', 'locked', 'drafting'], scheduled_datetime__isnull=False,
            ).order_by('scheduled_datetime', 'created_at').first()

            if not schedule:
                from api.views import get_or_create_active_monthly_batch
                schedule = get_or_create_active_monthly_batch()

            if not schedule or not schedule.scheduled_datetime:
                if not check_schedule and schedule:
                    schedule.scheduled_datetime = timezone.now()
                    schedule.status = 'scheduled'
                    schedule.save(update_fields=['scheduled_datetime', 'status'])
                else:
                    self.stdout.write(self.style.WARNING(
                        "Monthly allocation is unscheduled. An admin must save an execution date and time first."
                    ))
                    return

        cycle_date = schedule.cycle_date or schedule.cycle_month or now_local.date()
        scheduled_dt = schedule.scheduled_datetime

        if check_schedule and scheduled_dt:
            if schedule.status == 'completed':
                self.stdout.write(self.style.SUCCESS(
                    f"Allocation for cycle date {cycle_date} has already COMPLETED. Skipping execution."
                ))
                return

            if now_utc < scheduled_dt:
                diff = scheduled_dt - now_utc
                total_secs = max(0, int(diff.total_seconds()))
                hours = total_secs // 3600
                minutes = (total_secs % 3600) // 60
                self.stdout.write(self.style.NOTICE(
                    f"Current time ({now_local.strftime('%Y-%m-%d %H:%M:%S %Z')}) has not reached scheduled time.\n"
                    f"Execution pending: {hours} hours, {minutes} minutes remaining. Schedule status: {schedule.status}."
                ))
                return

        self.stdout.write(f"Executing token allocation for cycle date: {cycle_date} (Dry Run: {dry_run})")
        if dry_run:
            self.stdout.write(self.style.SUCCESS("[DRY RUN COMPLETE] No records updated."))
            return

        res = execute_allocation_batch(schedule.id)
        self.stdout.write(self.style.SUCCESS(
            f"Successfully completed allocation for {res['users_impacted']} users ({res['tokens_allocated']} tokens)."
        ))
