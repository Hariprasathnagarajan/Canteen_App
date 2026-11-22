from datetime import date
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework import status
from api.models import (
    Office, Entity, CustomUser,
    CafeteriaDiner, TokenAllocationPreset, MonthlyAllocationSchedule,
    FinancialTransaction, TokenDistribution
)
from django.core.management import call_command


class JWTAndMatrixAllocationTests(TestCase):
    def setUp(self):
        self.client = APIClient()

        self.office = Office.objects.create(name="Tiruchirappalli HQ", code="TRZ")
        self.entity = Entity.objects.create(office=self.office, name="VDart Tech", code="VDT")

        self.super_admin = CustomUser.objects.create_superuser(
            username="super_test",
            email="super@vdart.com",
            password="SuperPassword123!",
            role="super_admin",
            user_id="SA001"
        )
        self.admin = CustomUser.objects.create_user(
            username="admin_matrix",
            password="AdminPassword123!",
            role="admin",
            office=self.office,
            user_id="ADM001"
        )
        self.employee = CustomUser.objects.create_user(
            username="emp_matrix",
            password="EmpPassword123!",
            role="employee",
            work_shift="day",
            office=self.office,
            entity=self.entity,
            user_id="EMP101",
            monthly_tokens=0
        )
        self.intern = CustomUser.objects.create_user(
            username="intern_matrix",
            password="InternPassword123!",
            role="intern",
            work_shift="night",
            office=self.office,
            entity=self.entity,
            user_id="INT101",
            monthly_tokens=0
        )

    def test_jwt_auth_workflow(self):
        # 1. Obtain token with username
        resp = self.client.post("/api/auth/token/", {
            "username": "emp_matrix",
            "password": "EmpPassword123!"
        })
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("access", resp.data)
        self.assertIn("refresh", resp.data)
        self.assertEqual(resp.data["user"]["role"], "employee")
        access_token = resp.data["access"]
        refresh_token = resp.data["refresh"]

        # 2. Test authenticated endpoint with Bearer header
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access_token}")
        prof_resp = self.client.get("/api/profile/")
        self.assertEqual(prof_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(prof_resp.data["username"], "emp_matrix")

        # 3. Refresh token
        refresh_resp = self.client.post("/api/auth/token/refresh/", {
            "refresh": refresh_token
        })
        self.assertEqual(refresh_resp.status_code, status.HTTP_200_OK)
        self.assertIn("access", refresh_resp.data)

        # 4. Logout / Blacklist token
        logout_resp = self.client.post("/api/auth/logout/", {
            "refresh": refresh_token
        })
        self.assertEqual(logout_resp.status_code, status.HTTP_200_OK)

        # 5. Re-refresh should fail after blacklist
        re_refresh = self.client.post("/api/auth/token/refresh/", {
            "refresh": refresh_token
        })
        self.assertEqual(re_refresh.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_jwt_login_with_employee_id(self):
        # Intern and employee can log in with user_id
        resp = self.client.post("/api/auth/token/", {
            "username": "INT101",
            "password": "InternPassword123!"
        })
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["user"]["role"], "intern")

    def test_bootstrap_super_admin_guard(self):
        # If all users deleted, system only allows creation of SUPER_ADMIN
        CustomUser.objects.all().delete()
        self.assertEqual(CustomUser.objects.count(), 0)

        # Attempt to create an employee as the first user must fail
        resp_fail = self.client.post("/api/admin/users/", {
            "username": "first_emp",
            "role": "employee",
            "user_id": "FE001"
        })
        self.assertEqual(resp_fail.status_code, status.HTTP_403_FORBIDDEN)

        # Creating super_admin as first user succeeds
        resp_success = self.client.post("/api/admin/users/", {
            "username": "first_super",
            "role": "super_admin",
            "user_id": "FSA001"
        })
        self.assertEqual(resp_success.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp_success.data["role"], "super_admin")

    def test_matrix_presets_and_allocation_command(self):
        self.client.force_authenticate(user=self.admin)

        # 1. Create a generic employee preset: 250 tokens
        p1 = TokenAllocationPreset.objects.create(
            name="Day Shift Preset",
            tokens_to_allocate=250,
            shifts=["day"],
            roles=["employee"],
            is_active=True
        )

        # 2. Create an intern preset: 180 tokens
        p2 = TokenAllocationPreset.objects.create(
            name="Intern Night Preset",
            tokens_to_allocate=180,
            shifts=["night"],
            roles=["intern"],
            is_active=True
        )
        p2.offices.add(self.office)

        # 3. Test Simulation API
        sim_resp = self.client.get("/api/admin/token-presets/simulate/")
        self.assertEqual(sim_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(sim_resp.data["total_users"], 2)
        self.assertEqual(sim_resp.data["total_tokens"], 250 + 180)

        # 4. Execute Management Command
        call_command('execute_monthly_token_allocation')

        self.employee.refresh_from_db()
        self.intern.refresh_from_db()

        self.assertEqual(self.employee.monthly_tokens, 250)
        self.assertEqual(self.intern.monthly_tokens, 180)

        # 5. Check Financial Transactions logged
        tx_count = FinancialTransaction.objects.filter(transaction_type='manual_payment').count()
        self.assertEqual(tx_count, 2)

        # 6. Check Token Distributions logged
        dist_count = TokenDistribution.objects.filter(distribution_type='monthly_allocation').count()
        self.assertEqual(dist_count, 2)

    def test_schedule_config_get_and_patch(self):
        self.client.force_authenticate(user=self.admin)

        # GET config
        resp = self.client.get('/api/admin/tokens/schedule-config/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn('allocation_day', resp.data)
        self.assertIn('allocation_time', resp.data)
        self.assertIn('next_run_datetime', resp.data)
        self.assertIn('status', resp.data)

        # PATCH config with valid values
        patch_resp = self.client.patch('/api/admin/tokens/schedule-config/', {
            'allocation_day': 19,
            'allocation_time': '09:30:00',
            'timezone': 'Asia/Kolkata'
        }, format='json')
        self.assertEqual(patch_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(patch_resp.data['allocation_day'], 19)
        self.assertEqual(patch_resp.data['allocation_time'], '09:30:00')
        self.assertIn('2026', patch_resp.data['next_run_datetime'])

        # PATCH with invalid day > 28 (e.g. 30)
        invalid_resp = self.client.patch('/api/admin/tokens/schedule-config/', {
            'allocation_day': 30
        }, format='json')
        self.assertEqual(invalid_resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('error', invalid_resp.data)

        # Call management command with check-schedule and dry-run
        call_command('execute_monthly_token_allocation', '--check-schedule', '--dry-run')

    def test_office_creation_and_entity_association(self):
        self.client.force_authenticate(user=self.admin)

        # Create global entity without office first
        global_ent = Entity.objects.create(name="VDart Digital Global", code="VDG")
        self.assertIsNone(global_ent.office)

        # Create office and associate both global_ent and existing entity
        resp = self.client.post("/api/admin/offices/", {
            "name": "Bengaluru Tech Park",
            "code": "BLR",
            "location": "Whitefield",
            "entity_ids": [global_ent.id, self.entity.id]
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)

        new_office = Office.objects.get(code="BLR")

        # Entity association verification
        global_ent.refresh_from_db()
        self.entity.refresh_from_db()
        self.assertEqual(global_ent.office, new_office)
        self.assertEqual(self.entity.office, new_office)

        # Response entities serialization
        ent_names = [e["name"] for e in resp.data["entities"]]
        self.assertIn("VDart Digital Global", ent_names)
        self.assertIn("VDart Tech", ent_names)

    def test_admin_user_top_up_endpoint(self):
        self.client.force_authenticate(user=self.admin)

        # Ad-hoc top-up 75 tokens
        resp = self.client.post(f"/api/admin/tokens/users/{self.employee.id}/top-up/", {
            "amount": 75,
            "notes": "Ad-hoc project reward"
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["amount"], 75)
        self.assertEqual(resp.data["balance_after"], 75)

        self.employee.refresh_from_db()
        self.assertEqual(self.employee.monthly_tokens, 75)

        # Check FinancialTransaction
        tx = FinancialTransaction.objects.filter(user=self.employee, transaction_type='top_up').first()
        self.assertIsNotNone(tx)
        self.assertEqual(tx.amount_tokens, 75)

        # Check TokenDistribution
        dist = TokenDistribution.objects.filter(user=self.employee).first()
        self.assertIsNotNone(dist)
        self.assertEqual(dist.top_up_tokens, 75)
        self.assertEqual(dist.top_up_count, 1)
        self.assertEqual(dist.total_tokens, 75)

        # Subsequent top-up 25 tokens
        resp2 = self.client.post(f"/api/admin/tokens/users/{self.employee.id}/top-up/", {
            "amount": 25,
            "notes": "Extra allowance"
        }, format='json')
        self.assertEqual(resp2.status_code, status.HTTP_200_OK)

        self.employee.refresh_from_db()
        self.assertEqual(self.employee.monthly_tokens, 100)

        dist.refresh_from_db()
        self.assertEqual(dist.top_up_tokens, 100)
        self.assertEqual(dist.top_up_count, 2)
        self.assertEqual(dist.total_tokens, 100)

    def test_token_allocation_report_json_and_csv(self):
        self.client.force_authenticate(user=self.admin)

        # Setup token distribution for report
        today = timezone.now().date()
        TokenDistribution.objects.create(
            user=self.employee,
            distribution_type='monthly_allocation',
            base_allocated_tokens=150,
            top_up_tokens=50,
            top_up_count=1,
            allocation_month=today,
            status='completed'
        )

        month_str = today.strftime('%Y-%m')

        # JSON format
        resp_json = self.client.get(f"/api/admin/tokens/report/?month={month_str}&format=json")
        self.assertEqual(resp_json.status_code, status.HTTP_200_OK)
        self.assertIsInstance(resp_json.data, list)
        self.assertTrue(len(resp_json.data) >= 1)

        row = next(r for r in resp_json.data if r["employee_id"] == self.employee.user_id)
        self.assertEqual(row["base_allocated_tokens"], 150)
        self.assertEqual(row["top_up_tokens"], 50)
        self.assertEqual(row["top_up_count"], 1)
        self.assertEqual(row["net_total_tokens"], 200)
        self.assertIn("employee_id", row)
        self.assertIn("name", row)
        self.assertIn("role", row)
        self.assertIn("office", row)
        self.assertIn("entity", row)
        self.assertIn("shift", row)

        # CSV format
        resp_csv = self.client.get(f"/api/admin/tokens/report/?month={month_str}&format=csv")
        self.assertEqual(resp_csv.status_code, status.HTTP_200_OK)
        self.assertEqual(resp_csv["Content-Type"], "text/csv")
        self.assertIn(f'Token_Report_{month_str}.csv', resp_csv["Content-Disposition"])

        content = resp_csv.content.decode('utf-8')
        self.assertIn("employee_id,name,role,office,entity,shift,base_allocated_tokens,top_up_count,top_up_tokens,net_total_tokens,allocation_month", content)
        self.assertIn("EMP101", content)


class SeparatedDinerAndOperationsApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.office = Office.objects.create(name="North Campus", code="NORTH")
        self.entity = Entity.objects.create(office=self.office, name="VDart North", code="VDN")
        self.admin = CustomUser.objects.create_superuser(
            username="directory_admin",
            email="directory@example.com",
            password="AdminPassword123!",
            role="super_admin",
        )
        self.diner_user = CustomUser.objects.create_user(
            username="directory_diner",
            password="DinerPassword123!",
            role="employee",
            office=self.office,
            entity=self.entity,
            work_shift="day",
            user_id="DINER001",
            monthly_tokens=40,
        )
        self.diner = self.diner_user.diner_profile
        self.client.force_authenticate(user=self.admin)

    def test_jwt_profile_returns_canonical_diner_profile(self):
        response = self.client.post("/api/auth/token/", {
            "username": "directory_diner",
            "password": "DinerPassword123!",
        })

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        profile = response.data["user"]["diner_profile"]
        self.assertEqual(profile["id"], self.diner.id)
        self.assertEqual(profile["badge_id"], "DINER001")
        self.assertEqual(profile["office_id"], self.office.id)
        self.assertEqual(profile["monthly_tokens"], 40)

    def test_operations_office_assignment_syncs_staff_office(self):
        staff = CustomUser.objects.create_user(
            username="unassigned_staff",
            password="StaffPassword123!",
            role="staff",
        )
        response = self.client.patch(
            f"/api/admin/staff-users/{staff.id}/assign-office/",
            {"office_id": self.office.id},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        staff.refresh_from_db()
        self.assertEqual(staff.office_id, self.office.id)

    def test_diner_assignment_updates_office_entity_and_shift(self):
        other_office = Office.objects.create(name="South Campus", code="SOUTH")
        other_entity = Entity.objects.create(office=other_office, name="VDart South", code="VDS")
        response = self.client.patch(
            f"/api/admin/diners/{self.diner.id}/assign-office/",
            {
                "office_id": other_office.id,
                "entity_id": other_entity.id,
                "work_shift": "night",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.diner.refresh_from_db()
        self.assertEqual(self.diner.office_id, other_office.id)
        self.assertEqual(self.diner.entity_id, other_entity.id)
        self.assertEqual(self.diner.work_shift, "night")

    def test_create_diner_creates_separate_auth_and_wallet_records(self):
        response = self.client.post(
            "/api/admin/diners/",
            {
                "username": "new_directory_diner",
                "email": "new-diner@example.com",
                "badge_id": "NEW-DINER-02",
                "diner_type": "intern",
                "office": self.office.id,
                "entity": self.entity.id,
                "work_shift": "mid",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        diner = CafeteriaDiner.objects.get(badge_id="NEW-DINER-02")
        self.assertEqual(diner.auth_user.username, "new_directory_diner")
        self.assertEqual(diner.diner_type, "intern")
        self.assertEqual(diner.work_shift, "mid")
        self.assertEqual(diner.monthly_tokens, 0)
        self.assertNotIn("monthly_tokens", {field.name for field in CustomUser._meta.get_fields()})

    def test_diner_top_up_uses_diner_id_and_updates_wallet(self):
        response = self.client.post(
            f"/api/admin/tokens/diners/{self.diner.id}/top-up/",
            {"amount": 25, "notes": "Directory test"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.diner.refresh_from_db()
        self.assertEqual(self.diner.monthly_tokens, 65)
        self.assertEqual(response.data["diner"]["monthly_tokens"], 65)

    def test_bulk_diner_fields_update_profile_not_custom_user_columns(self):
        response = self.client.post(
            "/api/admin/users/bulk-update/",
            {
                "user_ids": [self.diner_user.id],
                "changes": {"work_shift": "mid", "entity": None},
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.diner.refresh_from_db()
        self.assertEqual(self.diner.work_shift, "mid")
        self.assertIsNone(self.diner.entity_id)

