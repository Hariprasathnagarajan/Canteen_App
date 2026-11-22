import os
import sys
import threading
import time
import logging
from django.apps import AppConfig

logger = logging.getLogger('api.token_scheduler')


def _start_background_token_scheduler():
    # Avoid starting scheduler during migration, testing, or maintenance commands
    ignored_commands = {'migrate', 'makemigrations', 'test', 'collectstatic', 'createsuperuser', 'check', 'verify_system_e2e'}
    for arg in sys.argv:
        base_arg = os.path.basename(arg)
        if base_arg in ignored_commands or arg in ignored_commands:
            return

    # In development runserver, RUN_MAIN is set in the active child process (unless --noreload is passed)
    if 'runserver' in sys.argv and os.environ.get('RUN_MAIN') != 'true' and '--noreload' not in sys.argv:
        return

    def _scheduler_loop():
        # Small startup grace period so database connections and migrations settle
        time.sleep(5)
        while True:
            try:
                from django.utils import timezone
                from api.models import MonthlyAllocationSchedule
                from api.token_service import execute_allocation_batch

                now = timezone.now()
                due_batches = list(
                    MonthlyAllocationSchedule.objects.filter(
                        status__in=['scheduled', 'locked'],
                        scheduled_datetime__isnull=False,
                        scheduled_datetime__lte=now,
                    ).values_list('id', flat=True)
                )
                for batch_id in due_batches:
                    try:
                        res = execute_allocation_batch(batch_id)
                        logger.info(f"Auto-scheduler executed batch {batch_id}: {res}")
                    except Exception as exc:
                        logger.error(f"Auto-scheduler failed on batch {batch_id}: {exc}")
            except Exception as e:
                logger.debug(f"Auto-scheduler loop iteration error: {e}")
            time.sleep(30)

    thread = threading.Thread(target=_scheduler_loop, daemon=True, name="TokenBatchAutoScheduler")
    thread.start()


class ApiConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'api'

    def ready(self):
        import api.signals  # noqa
        _start_background_token_scheduler()
