from decouple import config
from django.core.management.base import BaseCommand, CommandError

from api.models import CustomUser


class Command(BaseCommand):
    help = (
        'Create or promote the bootstrap Super Admin using DJANGO_SUPERUSER_* '
        'environment variables. Safe to run on every deploy (idempotent).'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--update-password',
            action='store_true',
            help='Reset the existing account password to DJANGO_SUPERUSER_PASSWORD.',
        )
        parser.add_argument(
            '--username',
            default='',
            help='Super Admin username (defaults to DJANGO_SUPERUSER_USERNAME or superadmin)',
        )
        parser.add_argument(
            '--password',
            default='',
            help='Super Admin password (defaults to DJANGO_SUPERUSER_PASSWORD or Password@123)',
        )
        parser.add_argument(
            '--email',
            default='',
            help='Super Admin email',
        )

    def handle(self, *args, **options):
        username = (options.get('username') or config('DJANGO_SUPERUSER_USERNAME', default='superadmin')).strip()
        password = options.get('password') or config('DJANGO_SUPERUSER_PASSWORD', default='Password@123')
        email = (options.get('email') or config('DJANGO_SUPERUSER_EMAIL', default='superadmin@vdart.com')).strip()

        if not username or not password:
            self.stdout.write(self.style.WARNING(
                'Skipping super admin bootstrap: username and password required.'
            ))
            return

        user_id = config('DJANGO_SUPERUSER_USER_ID', default='').strip() or username

        user = CustomUser.objects.filter(username=username).first()
        if user is None:
            user = CustomUser.objects.filter(user_id=user_id).first()

        if user is None:
            conflict = CustomUser.objects.filter(user_id=user_id).exists()
            if conflict:
                raise CommandError(
                    f'Cannot create super admin: user_id "{user_id}" is already used by another account.'
                )
            CustomUser.objects.create_superuser(
                username=username,
                email=email,
                password=password,
                user_id=user_id,
                role='super_admin',
                is_password_changed=True,
                use_default_password=False,
            )
            self.stdout.write(self.style.SUCCESS(f'Created super admin "{username}".'))
            return

        updates = {}
        if user.role != 'super_admin':
            updates['role'] = 'super_admin'
        if not user.is_staff:
            updates['is_staff'] = True
        if not user.is_superuser:
            updates['is_superuser'] = True
        if not user.is_active:
            updates['is_active'] = True
        if user.is_deleted:
            updates['is_deleted'] = False
            updates['deleted_at'] = None
        if email and user.email != email:
            updates['email'] = email

        if updates:
            for field, value in updates.items():
                setattr(user, field, value)
            user.save(update_fields=list(updates.keys()))
            self.stdout.write(self.style.SUCCESS(
                f'Promoted existing account "{username}" to super admin '
                f'({", ".join(sorted(updates))}).'
            ))
        else:
            self.stdout.write(f'Super admin "{username}" already configured.')

        if options['update_password']:
            user.set_password(password)
            user.is_password_changed = True
            user.use_default_password = False
            user.save(update_fields=['password', 'is_password_changed', 'use_default_password'])
            self.stdout.write(self.style.SUCCESS(f'Password reset for "{username}".'))
