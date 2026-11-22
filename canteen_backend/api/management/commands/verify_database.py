from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, connection
from django.db.migrations.recorder import MigrationRecorder

from api.models import CanteenSetting, Entity, MenuItem, Office


def _is_private_host(host):
    if not host:
        return False
    if host in ('localhost', '127.0.0.1', '::1', '0.0.0.0'):
        return True
    if host.startswith('10.') or host.startswith('192.168.'):
        return True
    if host.startswith('172.'):
        try:
            return 16 <= int(host.split('.')[1]) <= 31
        except (IndexError, ValueError):
            return False
    return False


class Command(BaseCommand):
    help = 'Check database connectivity, required schema, and the CanteenSetting singleton.'

    def handle(self, *args, **options):
        settings_dict = connection.settings_dict
        engine = settings_dict.get('ENGINE', '')
        name = settings_dict.get('NAME', '')
        host = settings_dict.get('HOST', '') or ''
        port = settings_dict.get('PORT', '') or ''
        user = settings_dict.get('USER', '') or ''

        try:
            connection.ensure_connection()
        except DatabaseError as exc:
            raise CommandError(
                f'Database connection failed ({engine} {host}:{port} {name}): {exc}'
            ) from exc

        self.stdout.write(f'Engine  : {engine}')
        self.stdout.write(f'Database: {name}')
        if host:
            self.stdout.write(f'Host    : {host}:{port or "(default)"}')
        if user:
            self.stdout.write(f'User    : {user}')

        if connection.vendor == 'postgresql':
            with connection.cursor() as cursor:
                cursor.execute('SELECT version(), current_database(), current_user')
                version, current_db, current_user = cursor.fetchone()
            self.stdout.write(f'Server  : {version.split(",")[0]}')
            self.stdout.write(f'Session : {current_user}@{current_db}')

        applied_migrations = MigrationRecorder(connection).applied_migrations()
        migrations_count = len(applied_migrations)
        table_names = set(connection.introspection.table_names())
        required_tables = {
            model._meta.db_table
            for model in (Office, Entity, MenuItem, CanteenSetting)
        }
        missing_tables = required_tables - table_names
        if missing_tables:
            raise CommandError(f'Missing required database tables: {", ".join(sorted(missing_tables))}')

        self.stdout.write(f'Migrations applied: {migrations_count}')
        self.stdout.write(f'Tables present    : {len(table_names)}')
        self.stdout.write(f'CanteenSetting id=1: {"present" if CanteenSetting.objects.filter(pk=1).exists() else "not initialized"}')

        if _is_private_host(host):
            self.stdout.write(self.style.WARNING(
                'Host is a private/loopback address. Cloud hosts such as Render cannot '
                'route to it directly; use a publicly reachable host there.'
            ))

        self.stdout.write(self.style.SUCCESS('Database connection OK.'))
