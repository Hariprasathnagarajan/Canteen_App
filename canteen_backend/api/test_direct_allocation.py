from datetime import timedelta

from django.test import TestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from api.models import (
    CanteenSetting,
    CafeteriaDiner,
    CustomUser,
    Entity,
    FinancialTransaction,
    MonthlyAllocationSchedule,
    Office,
    TokenAllocationPreset,
    TokenDistribution,
)


class DirectTokenAllocationTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.office_a = Office.objects.create(name="Campus A", code="CMP-A")
        self.office_b = Office.objects.create(name="Campus B", code="CMP-B")

        self.super_admin = CustomUser.objects.create_superuser(
            username="direct_super",
            email="direct-super@example.com",
            password="SuperPassword123!",
            role="super_admin",
            user_id="DSA001",
        )
        self.admin = CustomUser.objects.create_user(
            username="direct_admin",
            password="AdminPassword123!",
            role="admin",
            office=self.office_a,
            user_id="DAD001",
        )

        self.employee = self._create_diner("direct_emp", "employee", "day", self.office_a, "DEMP001")
        self.intern = self._create_diner("direct_intern", "intern", "night", self.office_a, "DINT001")
        self.guest = self._create_diner("direct_guest", "guest", "mid", self.office_b, "DGST001")
        self.inactive = self._create_diner("direct_inactive", "employee", "day", self.office_b, "DINA001")
        self.inactive.is_active = False
        self.inactive.save(update_fields=['is_active'])

    def _create_diner(self, username, role, shift, office, badge):
        user = CustomUser.objects.create_user(
            username=username,
            password="DinerPassword123!",
            role=role,
            work_shift=shift,
            office=office,
            user_id=badge,
            monthly_tokens=0,
        )
        return CafeteriaDiner.objects.get(auth_user=user)

    def _refresh(self):
        return {
            diner.id: diner.monthly_tokens
            for diner in CafeteriaDiner.objects.filter(id__in=[
                self.employee.id, self.intern.id, self.guest.id,
            ])
        }

    def test_preview_matches_every_active_diner_across_all_offices(self):
        self.client.force_authenticate(self.super_admin)
        response = self.client.get('/api/admin/tokens/preview/', {
            'office_id': 'all',
            'entity_id': '',
            'work_shift': '',
            'diner_type': '',
            'tokens_per_user': 2000,
        })

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['matched_count'], 3)
        self.assertEqual(response.data['total_tokens'], 6000)
        self.assertEqual({row['role'] for row in response.data['diners']}, {'employee', 'intern', 'guest'})
        self.assertEqual({row['office'] for row in response.data['diners']}, {'Campus A', 'Campus B'})
        self.assertTrue(all(row['new_balance'] == 2000 for row in response.data['diners']))

    def test_allocate_direct_now_sets_then_resets_balances(self):
        self.client.force_authenticate(self.super_admin)
        payload = {
            'office_id': 'all',
            'entity_id': None,
            'work_shift': '',
            'diner_type': '',
            'tokens_per_user': 2000,
            'mode': 'now',
        }

        response = self.client.post('/api/admin/tokens/allocate-direct/', payload, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['users_impacted'], 3)
        self.assertEqual(response.data['total_tokens_allocated'], 6000)
        self.assertEqual(set(self._refresh().values()), {2000})

        payload['tokens_per_user'] = 550
        response = self.client.post('/api/admin/tokens/allocate-direct/', payload, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(set(self._refresh().values()), {550})

        self.assertEqual(TokenDistribution.objects.count(), 3)
        self.assertEqual(FinancialTransaction.objects.count(), 6)
        self.assertTrue(FinancialTransaction.objects.filter(notes='Monthly Token Allocation (550 tk)').exists())
        completed = MonthlyAllocationSchedule.objects.filter(
            allocation_kind='direct', status='completed',
        ).latest('created_at')
        self.assertEqual(completed.total_users_impacted, 3)
        self.assertEqual(completed.total_tokens_allocated, 1650)

    def test_admin_is_forced_to_own_office(self):
        self.client.force_authenticate(self.admin)
        response = self.client.post('/api/admin/tokens/allocate-direct/', {
            'office_id': 'all',
            'entity_id': None,
            'work_shift': '',
            'diner_type': '',
            'tokens_per_user': 2000,
            'mode': 'now',
        }, format='json')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['users_impacted'], 2)
        self.assertEqual(CafeteriaDiner.objects.get(pk=self.employee.pk).monthly_tokens, 2000)
        self.assertEqual(CafeteriaDiner.objects.get(pk=self.guest.pk).monthly_tokens, 0)

    def test_schedule_and_run_now_use_the_same_diner_query(self):
        self.client.force_authenticate(self.super_admin)
        scheduled_at = (timezone.now() + timedelta(days=2)).isoformat()
        response = self.client.post('/api/admin/tokens/allocate-direct/', {
            'office_id': 'all',
            'entity_id': None,
            'work_shift': '',
            'diner_type': '',
            'tokens_per_user': 2000,
            'mode': 'schedule',
            'scheduled_datetime': scheduled_at,
        }, format='json')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        schedule_id = response.data['schedule_id']
        late_diner = self._create_diner("direct_late", "employee", "day", self.office_b, "DLTE001")

        run_response = self.client.post(f'/api/admin/tokens/direct-schedules/{schedule_id}/run-now/', {}, format='json')
        self.assertEqual(run_response.status_code, status.HTTP_200_OK)
        self.assertEqual(run_response.data['users_impacted'], 4)

        schedule = MonthlyAllocationSchedule.objects.get(pk=schedule_id)
        self.assertEqual(schedule.status, 'completed')
        self.assertEqual(CafeteriaDiner.objects.get(pk=late_diner.pk).monthly_tokens, 2000)
        self.assertEqual(schedule.group_rules.count(), 1)

    def test_cancel_scheduled_distribution(self):
        self.client.force_authenticate(self.super_admin)
        scheduled_at = (timezone.now() + timedelta(days=2)).isoformat()
        response = self.client.post('/api/admin/tokens/allocate-direct/', {
            'office_id': 'all',
            'entity_id': None,
            'work_shift': '',
            'diner_type': '',
            'tokens_per_user': 550,
            'mode': 'schedule',
            'scheduled_datetime': scheduled_at,
        }, format='json')
        schedule_id = response.data['schedule_id']

        cancel_response = self.client.post(f'/api/admin/tokens/direct-schedules/{schedule_id}/cancel/', {}, format='json')
        self.assertEqual(cancel_response.status_code, status.HTTP_200_OK)
        self.assertEqual(MonthlyAllocationSchedule.objects.get(pk=schedule_id).status, 'cancelled')
        self.assertEqual(set(self._refresh().values()), {0})

    def test_specific_filters_create_accurate_preset_and_run_now(self):
        entity_a = Entity.objects.create(office=self.office_a, name='Entity A', code='ENT-A')
        self.employee.entity = entity_a
        self.employee.save(update_fields=['entity'])
        self.client.force_authenticate(self.super_admin)

        filters = {
            'office_id': self.office_a.id,
            'entity_id': entity_a.id,
            'work_shift': 'day',
            'diner_type': 'employee',
            'tokens_per_user': 800,
        }
        preview = self.client.get('/api/admin/tokens/preview/', filters)
        self.assertEqual(preview.status_code, status.HTTP_200_OK)
        self.assertEqual(preview.data['matched_count'], 1)
        self.assertEqual(preview.data['diners'][0]['id'], self.employee.id)
        self.assertEqual(preview.data['total_tokens'], 800)

        scheduled_at = (timezone.now() + timedelta(days=3)).isoformat()
        schedule_response = self.client.post('/api/admin/tokens/allocate-direct/', {
            **filters,
            'mode': 'schedule',
            'scheduled_datetime': scheduled_at,
        }, format='json')
        self.assertEqual(schedule_response.status_code, status.HTTP_200_OK)
        schedule_id = schedule_response.data['schedule_id']

        preset = TokenAllocationPreset.objects.latest('created_at')
        self.assertEqual(preset.office, self.office_a)
        self.assertEqual(preset.entity, entity_a)
        self.assertEqual(preset.diner_type, 'employee')
        self.assertEqual(preset.shifts, ['day'])
        self.assertEqual(preset.tokens_to_allocate, 800)

        run_response = self.client.post(
            f'/api/admin/tokens/direct-schedules/{schedule_id}/run-now/', {}, format='json',
        )
        self.assertEqual(run_response.status_code, status.HTTP_200_OK)
        self.assertEqual(run_response.data['users_impacted'], 1)
        self.assertEqual(run_response.data['tokens_allocated'], 800)
        self.assertEqual(CafeteriaDiner.objects.get(pk=self.employee.pk).monthly_tokens, 800)
        self.assertEqual(CafeteriaDiner.objects.get(pk=self.intern.pk).monthly_tokens, 0)
        self.assertEqual(CafeteriaDiner.objects.get(pk=self.guest.pk).monthly_tokens, 0)

    def test_dashboard_stats_endpoint_returns_200(self):
        self.client.force_authenticate(self.super_admin)
        response = self.client.get('/api/admin/dashboard/stats/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['status'], 'success')

    def test_token_history_endpoint_handles_completed_batch(self):
        self.client.force_authenticate(self.super_admin)
        self.client.post('/api/admin/tokens/allocate-direct/', {
            'office_id': 'all',
            'entity_id': None,
            'work_shift': '',
            'diner_type': '',
            'tokens_per_user': 550,
            'mode': 'now',
        }, format='json')

        response = self.client.get('/api/admin/tokens/history/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(any(cycle['actual_allocated_tokens'] >= 1650 for cycle in response.data['cycles']))

    def test_grouped_batch_create_edit_and_distribute_now(self):
        self.client.force_authenticate(self.super_admin)
        scheduled_at = (timezone.now() + timedelta(days=4)).isoformat()
        rules = [
            {'entity_id': None, 'work_shift': '', 'diner_type': 'employee', 'tokens_per_user': 2000},
            {'entity_id': None, 'work_shift': '', 'diner_type': 'intern', 'tokens_per_user': 1500},
            {'entity_id': None, 'work_shift': '', 'diner_type': 'guest', 'tokens_per_user': 500},
        ]

        preview = self.client.post('/api/admin/tokens/groups/preview/', {
            'office_id': 'all', 'rules': rules,
        }, format='json')
        self.assertEqual(preview.status_code, status.HTTP_200_OK)
        self.assertEqual(preview.data['matched_users_count'], 3)
        self.assertEqual(preview.data['planned_total_tokens'], 4000)

        created = self.client.post('/api/admin/tokens/batches/schedule-group/', {
            'office_id': 'all',
            'scheduled_datetime': scheduled_at,
            'rules': rules,
        }, format='json')
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        batch_id = created.data['id']
        self.assertEqual(created.data['matched_users_count'], 3)
        self.assertEqual(created.data['planned_total_tokens'], 4000)
        self.assertEqual(len(created.data['rules']), 3)

        batch = MonthlyAllocationSchedule.objects.get(pk=batch_id)
        self.assertEqual(batch.status, 'scheduled')
        self.assertEqual(batch.rules.count(), 3)
        self.assertEqual(batch.group_rules.count(), 3)

        edited_rules = [
            {**rules[0], 'id': created.data['rules'][0]['id'], 'tokens_per_user': 2500},
            {**rules[1], 'id': created.data['rules'][1]['id']},
            {**rules[2], 'id': created.data['rules'][2]['id']},
            {'entity_id': None, 'work_shift': '', 'diner_type': 'guest', 'tokens_per_user': 900, 'office_id': self.office_b.id},
        ]
        edited = self.client.put(f'/api/admin/tokens/batch/{batch_id}/update-group/', {
            'office_id': 'all',
            'scheduled_datetime': scheduled_at,
            'rules': edited_rules,
        }, format='json')
        self.assertEqual(edited.status_code, status.HTTP_200_OK)
        self.assertEqual(edited.data['total_rules_count'], 4)
        self.assertEqual(edited.data['planned_total_tokens'], 4900)
        self.assertEqual(batch.rules.count(), 4)

        setting = CanteenSetting.get_settings()
        setting.allow_token_carryover = True
        setting.save(update_fields=['allow_token_carryover'])
        self.employee.monthly_tokens = 999
        self.employee.save(update_fields=['monthly_tokens'])

        executed = self.client.post(f'/api/admin/tokens/batch/{batch_id}/execute-now/', {}, format='json')
        self.assertEqual(executed.status_code, status.HTTP_200_OK)
        self.assertEqual(executed.data['users_impacted'], 3)
        self.assertEqual(executed.data['tokens_allocated'], 4900)
        self.assertEqual(CafeteriaDiner.objects.get(pk=self.employee.pk).monthly_tokens, 2500)
        self.assertEqual(CafeteriaDiner.objects.get(pk=self.intern.pk).monthly_tokens, 1500)
        self.assertEqual(CafeteriaDiner.objects.get(pk=self.guest.pk).monthly_tokens, 900)

        listing = self.client.get('/api/admin/tokens/batches/', {'office_id': 'all'})
        self.assertEqual(listing.status_code, status.HTTP_200_OK)
        self.assertEqual(listing.data['scheduled_batches'], [])
        self.assertEqual(len(listing.data['past_batches']), 1)
        self.assertEqual(len(listing.data['past_batches'][0]['rules']), 4)

        rejected = self.client.put(f'/api/admin/tokens/batch/{batch_id}/update-group/', {
            'office_id': 'all',
            'scheduled_datetime': scheduled_at,
            'rules': edited_rules,
        }, format='json')
        self.assertEqual(rejected.status_code, status.HTTP_400_BAD_REQUEST)

    def test_grouped_batch_is_locked_to_admin_office(self):
        self.client.force_authenticate(self.admin)
        scheduled_at = (timezone.now() + timedelta(days=2)).isoformat()

        created = self.client.post('/api/admin/tokens/batches/schedule-group/', {
            'office_id': 'all',
            'scheduled_datetime': scheduled_at,
            'rules': [
                {'entity_id': None, 'work_shift': '', 'diner_type': '', 'tokens_per_user': 2000},
            ],
        }, format='json')
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        self.assertEqual(created.data['office_id'], self.office_a.id)
        self.assertEqual(created.data['matched_users_count'], 2)

        cross_office = self.client.post('/api/admin/tokens/batch/999999/execute-now/', {}, format='json')
        self.assertEqual(cross_office.status_code, status.HTTP_404_NOT_FOUND)
