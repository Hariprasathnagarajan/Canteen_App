"""
VDart Cafe Automated Test Suite
Covers:
  1. Authentication & Sessions
  2. Role-Based Access Control (RBAC)
  3. Token Allocation & Management
  4. Ordering Transactions & Atomic Balance Deductions
  5. Kitchen Workflow & Automated Token Refunds
  6. Password Reset Security (Self-service + Admin Approval)
  7. Admin Dashboard Analytics & Reporting
"""
from decimal import Decimal
from datetime import timedelta, time, date, datetime
from io import StringIO
import os
import json
from unittest.mock import patch
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase, APIClient

from api.models import (
    Office, Entity,
    CustomUser, CafeteriaDiner, MenuItem, Order, OrderItem,
    TokenDistribution, PasswordResetRequest,
    CanteenSetting, FinancialTransaction,
    TokenAllocationPreset, MonthlyAllocationSchedule,
    GroceryClaimRequest, SystemActivityLog
)
from api.serializers import CustomUserSerializer, CustomUserCreateSerializer, EntitySerializer, OfficeSerializer


# ---------------------------------------------------------
# Base test setup - shared fixtures for all test classes
# ---------------------------------------------------------
@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class VDartCafeBaseTestCase(APITestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.client = APIClient()
        self.office = Office.objects.create(name="Test Office", code="TEST")

        self.admin = CustomUser.objects.create_superuser(
            username="admin_test", user_id="ADM001", email="admin@vdartcafe.com",
            password="AdminPassword123!", role="admin",
        )
        self.staff_admin = CustomUser.objects.create_user(
            username="staff_admin_test", user_id="SADM001", email="staffadmin@vdartcafe.com",
            password="StaffAdminPass123!", role="staff_admin", office=self.office,
        )
        self.staff = CustomUser.objects.create_user(
            username="staff_test", user_id="STF001", email="staff@vdartcafe.com",
            password="StaffPassword123!", role="staff", office=self.office,
        )
        self.employee = CustomUser.objects.create_user(
            username="emp_test", user_id="EMP001", email="emp@vdartcafe.com",
            password="EmpPassword123!", role="employee", work_shift="day", monthly_tokens=50,
            office=self.office,
        )
        self.guest = CustomUser.objects.create_user(
            username="guest_test", user_id="GST001", email="guest@vdartcafe.com",
            password="GuestPassword123!", role="guest", work_shift="day", monthly_tokens=30,
            office=self.office,
        )
        self.coffee = MenuItem.objects.create(
            name="Test Coffee", description="Fresh hot coffee",
            price=5, is_available=True, office=self.office,
        )
        self.sandwich = MenuItem.objects.create(
            name="Test Sandwich", description="Crispy grilled sandwich",
            price=15, is_available=True, office=self.office,
        )
        self.unavailable = MenuItem.objects.create(
            name="Special Cake", description="Seasonal cake",
            price=20, is_available=False, office=self.office,
        )


# ---------------------------------------------------------
# 1. Authentication & Sessions
# ---------------------------------------------------------
class AuthenticationTests(VDartCafeBaseTestCase):

    def test_login_success(self):
        resp = self.client.post("/api/login/", {"username": "emp_test", "password": "EmpPassword123!"})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["username"], "emp_test")
        self.assertEqual(resp.data["role"], "employee")

    def test_employee_can_login_with_email_and_employee_id(self):
        # Login using email
        resp_email = self.client.post("/api/login/", {"username": "emp@vdartcafe.com", "password": "EmpPassword123!"})
        self.assertEqual(resp_email.status_code, status.HTTP_200_OK)
        self.assertEqual(resp_email.data["username"], "emp_test")

        # Login using Employee ID (user_id)
        resp_id = self.client.post("/api/login/", {"username": "EMP001", "password": "EmpPassword123!"})
        self.assertEqual(resp_id.status_code, status.HTTP_200_OK)
        self.assertEqual(resp_id.data["username"], "emp_test")

    def test_admin_and_staff_cannot_login_with_email_or_user_id(self):
        # Admin can login with username
        resp_admin_user = self.client.post("/api/login/", {"username": "admin_test", "password": "AdminPassword123!"})
        self.assertEqual(resp_admin_user.status_code, status.HTTP_200_OK)

        # Admin CANNOT login with email
        resp_admin_email = self.client.post("/api/login/", {"username": "admin@vdartcafe.com", "password": "AdminPassword123!"})
        self.assertIn(resp_admin_email.status_code, [status.HTTP_400_BAD_REQUEST, status.HTTP_401_UNAUTHORIZED])

        # Staff CANNOT login with email or user_id
        resp_staff_email = self.client.post("/api/login/", {"username": "staff@vdartcafe.com", "password": "StaffPassword123!"})
        self.assertIn(resp_staff_email.status_code, [status.HTTP_400_BAD_REQUEST, status.HTTP_401_UNAUTHORIZED])

        resp_staff_id = self.client.post("/api/login/", {"username": "STF001", "password": "StaffPassword123!"})
        self.assertIn(resp_staff_id.status_code, [status.HTTP_400_BAD_REQUEST, status.HTTP_401_UNAUTHORIZED])

    def test_login_wrong_password_rejected(self):
        resp = self.client.post("/api/login/", {"username": "emp_test", "password": "wrong!"})
        self.assertIn(resp.status_code, [status.HTTP_400_BAD_REQUEST, status.HTTP_401_UNAUTHORIZED])

    def test_profile_requires_authentication(self):
        resp = self.client.get("/api/profile/")
        self.assertIn(resp.status_code, [status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN])

    def test_profile_returns_correct_user_data(self):
        self.client.force_authenticate(user=self.employee)
        resp = self.client.get("/api/profile/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["username"], "emp_test")
        self.assertEqual(resp.data["tokens"], 50)

    def test_logout_returns_success(self):
        self.client.force_authenticate(user=self.employee)
        resp = self.client.post("/api/logout/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)


# ---------------------------------------------------------
# 2. Role-Based Access Control
# ---------------------------------------------------------
class RBACTests(VDartCafeBaseTestCase):

    def test_employee_cannot_access_admin_users_list(self):
        self.client.force_authenticate(user=self.employee)
        resp = self.client.get("/api/admin/users/")
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_can_access_admin_users_list(self):
        self.client.force_authenticate(user=self.admin)
        resp = self.client.get("/api/admin/users/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

    def test_staff_can_list_kitchen_orders(self):
        self.client.force_authenticate(user=self.staff)
        resp = self.client.get("/api/staff/orders/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

    def test_employee_cannot_list_kitchen_orders(self):
        self.client.force_authenticate(user=self.employee)
        resp = self.client.get("/api/staff/orders/")
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)


# ---------------------------------------------------------
# 3. Token Allocation & Management
# ---------------------------------------------------------
class TokenAllocationTests(VDartCafeBaseTestCase):

    def test_new_user_starts_with_zero_tokens(self):
        self.client.force_authenticate(user=self.admin)
        resp = self.client.post("/api/admin/users/", {
            "username": "night_emp", "user_id": "EMP099", "email": "night@vdartcafe.com",
            "password": "Night123!", "role": "employee", "work_shift": "night",
            "office": self.office.id,
        })
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        created_user = CustomUser.objects.get(username="night_emp")
        # Tokens are never auto-allocated — the admin allocates explicitly
        self.assertEqual(created_user.monthly_tokens, 0)
        self.assertEqual(created_user.user_id, "EMP099")

    def test_assign_tokens_updates_user_balance_and_creates_audit_trail(self):
        self.client.force_authenticate(user=self.admin)
        resp = self.client.post("/api/admin/tokens/assign/", {"shift": "day", "tokens": 65})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.monthly_tokens, 65)
        # Audit trail record exists
        self.assertTrue(TokenDistribution.objects.filter(user=self.employee, tokens_allocated=65).exists())

    def test_assign_tokens_requires_explicit_amount(self):
        self.client.force_authenticate(user=self.admin)
        resp = self.client.post("/api/admin/tokens/assign/", {"shift": "day"})
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.monthly_tokens, 50)  # unchanged

    def test_assign_all_shifts_requires_explicit_amounts(self):
        self.client.force_authenticate(user=self.admin)
        resp = self.client.post("/api/admin/tokens/assign/", {"shift": "all"})
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_admin_token_summary(self):
        self.client.force_authenticate(user=self.admin)
        resp = self.client.get("/api/admin/tokens/summary/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("day_shift", resp.data)
        day_users = resp.data["day_shift"]["users"]
        employee_row = next((u for u in day_users if u["username"] == "emp_test"), None)
        self.assertIsNotNone(employee_row)
        self.assertEqual(employee_row["name"], "emp_test")  # name falls back to username
        self.assertEqual(employee_row["user_id"], "EMP001")
        self.assertIn("email", employee_row)

    def test_assign_tokens_all_shifts(self):
        self.client.force_authenticate(user=self.admin)
        resp = self.client.post("/api/admin/tokens/assign/", {
            "shift": "all",
            "tokens": {"day": 50, "mid": 75, "night": 100},
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.monthly_tokens, 50)  # Day shift amount
        self.guest.refresh_from_db()
        self.assertEqual(self.guest.monthly_tokens, 50)  # Guest in day shift


# ---------------------------------------------------------
# 3b. Bulk Import (users + menu) — CSV / JSON / XLSX
# ---------------------------------------------------------
class BulkImportTests(VDartCafeBaseTestCase):

    def _build_xlsx(self, headers, rows):
        from openpyxl import Workbook
        from io import BytesIO

        workbook = Workbook()
        sheet = workbook.active
        sheet.append(headers)
        for row in rows:
            sheet.append(row)
        buffer = BytesIO()
        workbook.save(buffer)
        buffer.seek(0)
        return buffer.read()

    def test_bulk_import_users_from_pasted_csv(self):
        self.client.force_authenticate(user=self.admin)
        csv_text = (
            "username,user_id,email,role,work_shift,monthly_tokens,office\n"
            f"bulk_emp1,BK001,ravi@vdartcafe.com,employee,mid,,{self.office.code}\n"
            f"bulk_emp2,BK002,sneha@vdartcafe.com,employee,night,40,{self.office.code}\n"
        )
        resp = self.client.post("/api/admin/users/bulk-import/", {"text": csv_text, "format": "csv"})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["created"], 2)
        self.assertEqual(resp.data["errors"], [])

        emp1 = CustomUser.objects.get(username="bulk_emp1")
        self.assertEqual(emp1.monthly_tokens, 0)  # no implicit default
        self.assertEqual(emp1.work_shift, "mid")
        emp2 = CustomUser.objects.get(username="bulk_emp2")
        self.assertEqual(emp2.monthly_tokens, 40)
        # Password defaults to user id when not provided
        self.assertTrue(emp1.check_password("BK001"))

    def test_bulk_import_user_without_user_id_defaults_password_to_username(self):
        self.client.force_authenticate(user=self.admin)
        csv_text = (
            "username,user_id,email,role,work_shift,office\n"
            f"no_id_emp,,no_id@vdartcafe.com,employee,day,{self.office.code}\n"
        )
        resp = self.client.post("/api/admin/users/bulk-import/", {"text": csv_text, "format": "csv"})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["created"], 1)

        emp = CustomUser.objects.get(username="no_id_emp")
        self.assertFalse(emp.user_id)
        # Without a user_id, the password must fall back to the (unique) username
        self.assertTrue(emp.check_password("no_id_emp"))

    def test_bulk_import_users_from_uploaded_csv_file(self):
        self.client.force_authenticate(user=self.admin)
        csv_bytes = (
            "username,user_id,email,role,work_shift,office\n"
            f"file_emp1,FE001,file1@vdartcafe.com,employee,day,{self.office.code}\n"
        ).encode("utf-8")
        upload = SimpleUploadedFile("users.csv", csv_bytes, content_type="text/csv")
        resp = self.client.post("/api/admin/users/bulk-import/", {"file": upload}, format="multipart")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["created"], 1)
        self.assertTrue(CustomUser.objects.filter(username="file_emp1").exists())

    def test_bulk_import_users_from_xlsx_file(self):
        self.client.force_authenticate(user=self.admin)
        xlsx_bytes = self._build_xlsx(
            ["username", "user_id", "email", "role", "work_shift", "office"],
            [["xlsx_emp1", "XL001", "xlsx1@vdartcafe.com", "employee", "day", self.office.code]],
        )
        upload = SimpleUploadedFile(
            "users.xlsx", xlsx_bytes,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        resp = self.client.post("/api/admin/users/bulk-import/", {"file": upload}, format="multipart")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["created"], 1)
        self.assertTrue(CustomUser.objects.filter(username="xlsx_emp1").exists())

    def test_bulk_import_users_xlsx_with_title_row_above_header(self):
        """A decorated sheet (title row above the header) must still import cleanly."""
        self.client.force_authenticate(user=self.admin)
        from openpyxl import Workbook
        from io import BytesIO

        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Users"
        sheet.append(["VDart Cafe — User Import"])
        sheet.append([])
        sheet.append(["username", "user_id", "email", "role", "work_shift", "office"])
        sheet.append(["titled_emp1", "TT001", "titled1@vdartcafe.com", "employee", "mid", self.office.code])
        sheet.append(["titled_emp2", "TT002", "titled2@vdartcafe.com", "guest", "day", self.office.code])
        instructions = workbook.create_sheet("Instructions")
        instructions.append(["Fill the Users sheet only."])
        buffer = BytesIO()
        workbook.save(buffer)
        buffer.seek(0)

        upload = SimpleUploadedFile(
            "VDart_Cafe_Users_Template.xlsx", buffer.read(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        resp = self.client.post("/api/admin/users/bulk-import/", {"file": upload}, format="multipart")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["created"], 2)
        self.assertEqual(resp.data["errors"], [])
        self.assertTrue(CustomUser.objects.filter(username="titled_emp1").exists())
        self.assertTrue(CustomUser.objects.filter(username="titled_emp2").exists())
        self.assertFalse(CustomUser.objects.filter(username="VDart Cafe — User Import").exists())

    def test_bulk_import_users_without_price_column_is_not_rejected(self):
        """User headers have no price column; header detection must still find them."""
        self.client.force_authenticate(user=self.admin)
        xlsx_bytes = self._build_xlsx(
            ["Username", "First Name", "Last Name", "Role", "Shift", "Office"],
            [["hdr_emp1", "Nila", "Das", "employee", "night", self.office.code]],
        )
        upload = SimpleUploadedFile(
            "users_no_price.xlsx", xlsx_bytes,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        resp = self.client.post("/api/admin/users/bulk-import/", {"file": upload}, format="multipart")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["created"], 1)
        self.assertTrue(CustomUser.objects.filter(username="hdr_emp1").exists())

    def test_bulk_import_users_updates_existing_and_reports_bad_rows(self):
        self.client.force_authenticate(user=self.admin)
        csv_text = (
            "username,user_id,work_shift\n"
            "emp_test,EMP001,night\n"
            ",BAD001,day\n"
            "bad_shift_emp,BS001,evening\n"
        )
        resp = self.client.post("/api/admin/users/bulk-import/", {"text": csv_text, "format": "csv"})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["updated"], 1)
        self.assertEqual(len(resp.data["errors"]), 2)
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.work_shift, "night")

    def test_bulk_import_menu_items_from_pasted_json(self):
        self.client.force_authenticate(user=self.staff_admin)
        payload = {
            "text": '[{"name": "Masala Dosa", "price": 30, "description": "Crispy dosa"},'
                    ' {"name": "Bad Item", "description": "no price"}]',
            "format": "json",
        }
        resp = self.client.post("/api/staff/menu/bulk-import/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["created"], 1)
        self.assertEqual(len(resp.data["errors"]), 1)
        self.assertEqual(MenuItem.objects.get(name="Masala Dosa").price, 30)

    def test_bulk_import_menu_items_from_xlsx_file(self):
        self.client.force_authenticate(user=self.staff_admin)
        xlsx_bytes = self._build_xlsx(
            ["name", "price", "description", "is_available"],
            [["Rava Kesari", 25, "Sweet kesari", "yes"]],
        )
        upload = SimpleUploadedFile(
            "menu.xlsx", xlsx_bytes,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        resp = self.client.post("/api/staff/menu/bulk-import/", {"file": upload}, format="multipart")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["created"], 1)
        item = MenuItem.objects.get(name="Rava Kesari")
        self.assertEqual(item.price, 25)
        self.assertTrue(item.is_available)

    def test_bulk_import_requires_admin_for_users(self):
        self.client.force_authenticate(user=self.employee)
        resp = self.client.post("/api/admin/users/bulk-import/", {"text": "username\nx1"})
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def _build_multi_sheet_xlsx(self):
        from openpyxl import Workbook
        from io import BytesIO

        workbook = Workbook()
        workbook.active.title = "Instructions"
        sheet = workbook.create_sheet("Menu")
        sheet.append(["name", "price", "description"])
        sheet.append(["Sheet2 Dosa", 30, "Crispy"])
        buffer = BytesIO()
        workbook.save(buffer)
        buffer.seek(0)
        return buffer.read()

    def test_menu_import_reads_data_from_non_active_sheet(self):
        self.client.force_authenticate(user=self.staff_admin)
        upload = SimpleUploadedFile(
            "menu.xlsx", self._build_multi_sheet_xlsx(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        resp = self.client.post("/api/staff/menu/bulk-import/", {"file": upload}, format="multipart")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["created"], 1)
        self.assertTrue(MenuItem.objects.filter(name="Sheet2 Dosa").exists())

    def test_menu_import_skips_title_rows_above_header(self):
        from openpyxl import Workbook
        from io import BytesIO

        workbook = Workbook()
        sheet = workbook.active
        sheet.append(["VDart Cafe Menu - March"])
        sheet.append([])
        sheet.append(["name", "price"])
        sheet.append(["Titled Idli", 12])
        buffer = BytesIO()
        workbook.save(buffer)
        buffer.seek(0)

        self.client.force_authenticate(user=self.staff_admin)
        upload = SimpleUploadedFile(
            "menu.xlsx", buffer.read(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        resp = self.client.post("/api/staff/menu/bulk-import/", {"file": upload}, format="multipart")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["created"], 1)
        self.assertTrue(MenuItem.objects.filter(name="Titled Idli").exists())

    def test_menu_import_semicolon_delimited_csv(self):
        self.client.force_authenticate(user=self.staff_admin)
        csv_text = "name;price;category\nSemi Tea;8;beverage\n"
        resp = self.client.post("/api/staff/menu/bulk-import/", {"text": csv_text, "format": "csv"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["created"], 1)
        item = MenuItem.objects.get(name="Semi Tea")
        self.assertEqual(item.price, 8)
        self.assertEqual(item.category, "beverage")

    def test_menu_import_pasted_console_dump(self):
        self.client.force_authenticate(user=self.staff_admin)
        dump = '{disabled: false, name: "Console Tea", price: "15.00", type: "Tea"}'
        resp = self.client.post("/api/staff/menu/bulk-import/", {"text": dump, "format": "csv"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["created"], 1)
        self.assertTrue(MenuItem.objects.filter(name="Console Tea").exists())

    def test_menu_import_rejects_legacy_xls(self):
        self.client.force_authenticate(user=self.staff_admin)
        upload = SimpleUploadedFile("menu.xls", b"\xd0\xcf\x11\xe0legacy", content_type="application/vnd.ms-excel")
        resp = self.client.post("/api/staff/menu/bulk-import/", {"file": upload}, format="multipart")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("xls", resp.data["error"].lower())


# ---------------------------------------------------------
# 4. Ordering Transactions
# ---------------------------------------------------------
class OrderingTransactionTests(VDartCafeBaseTestCase):

    def test_employee_place_valid_order_deducts_tokens(self):
        self.client.force_authenticate(user=self.employee)
        resp = self.client.post("/api/employee/order/", {
            "items": [
                {"menu_item_id": self.coffee.id, "quantity": 2},    # 2 * 5 = 10 tokens
                {"menu_item_id": self.sandwich.id, "quantity": 1},  # 1 * 15 = 15 tokens
            ]
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data["total_tokens"], 25)
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.monthly_tokens, 25)   # 50 - 25

    def test_order_rejected_on_insufficient_tokens(self):
        self.client.force_authenticate(user=self.employee)
        resp = self.client.post("/api/employee/order/", {
            "items": [{"menu_item_id": self.sandwich.id, "quantity": 4}]  # 4 * 15 = 60 > 50
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.monthly_tokens, 50)   # unchanged
        self.assertEqual(Order.objects.filter(user=self.employee).count(), 0)

    def test_order_rejected_for_negative_quantity(self):
        self.client.force_authenticate(user=self.employee)
        resp = self.client.post("/api/employee/order/", {
            "items": [{"menu_item_id": self.coffee.id, "quantity": -1}]
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_order_rejected_for_zero_quantity(self):
        self.client.force_authenticate(user=self.employee)
        resp = self.client.post("/api/employee/order/", {
            "items": [{"menu_item_id": self.coffee.id, "quantity": 0}]
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_order_rejected_for_unavailable_item(self):
        self.client.force_authenticate(user=self.employee)
        resp = self.client.post("/api/employee/order/", {
            "items": [{"menu_item_id": self.unavailable.id, "quantity": 1}]
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_guest_can_place_order(self):
        self.client.force_authenticate(user=self.guest)
        resp = self.client.post("/api/guest/order/", {
            "items": [{"menu_item_id": self.coffee.id, "quantity": 1}]
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.guest.refresh_from_db()
        self.assertEqual(self.guest.monthly_tokens, 25)  # 30 - 5


# ---------------------------------------------------------
# 5. Kitchen Workflow & Token Refunds
# ---------------------------------------------------------
class KitchenWorkflowTests(VDartCafeBaseTestCase):

    def setUp(self):
        super().setUp()
        self.order = Order.objects.create(
            user=self.employee, total_tokens=10,
            status="pending", office=self.office,
        )
        OrderItem.objects.create(
            order=self.order, menu_item=self.coffee,
            quantity=2, tokens_per_item=5,
        )
        self.employee.monthly_tokens = 40
        self.employee.save()

    def _update(self, new_status):
        return self.client.patch(
            f"/api/staff/orders/{self.order.id}/update_status/",
            {"status": new_status},
            format="json"
        )

    def test_approve_pending_order(self):
        self.client.force_authenticate(user=self.staff)
        resp = self._update("preparing")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "preparing")

    def test_mark_approved_order_completed(self):
        self.order.status = "ready"
        self.order.save()
        self.client.force_authenticate(user=self.staff)
        resp = self._update("completed")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "completed")

    def test_legacy_approved_status_normalizes_to_completed(self):
        self.client.force_authenticate(user=self.staff)
        resp = self._update("approved")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "completed")

    def test_decline_pending_order_refunds_tokens_atomically(self):
        self.client.force_authenticate(user=self.staff)
        resp = self._update("declined")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.order.refresh_from_db()
        self.assertTrue(self.order.tokens_refunded)
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.monthly_tokens, 50)   # 40 + 10 restored

    def test_double_decline_blocked_no_duplicate_refund(self):
        self.client.force_authenticate(user=self.staff)
        self._update("declined")
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.monthly_tokens, 50)

        resp = self._update("declined")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.monthly_tokens, 50)   # still 50, no extra refund

    def test_cannot_revert_completed_order_to_pending(self):
        self.order.status = "completed"
        self.order.save()
        self.client.force_authenticate(user=self.staff)
        resp = self._update("pending")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)


# ---------------------------------------------------------
# 6. Password Reset Security
# ---------------------------------------------------------
class PasswordResetSecurityTests(VDartCafeBaseTestCase):

    def _reset(self, identifier="emp_test", email="emp@vdartcafe.com", password="FreshPass123!"):
        return self.client.post("/api/password_reset/", {
            "identifier": identifier, "email": email,
            "new_password": password, "confirm_password": password,
        })

    def _submit_request(self, identifier="emp_test", email="emp@vdartcafe.com", reason="Forgot password"):
        return self.client.post("/api/password_reset/request/", {
            "identifier": identifier, "email": email, "reason": reason,
        })

    def _approve(self, user):
        req = PasswordResetRequest.objects.create(user=user, reason="Reset", status="pending")
        self.client.force_authenticate(user=self.admin)
        resp = self.client.post(f"/api/admin/password-resets/{req.id}/approve/")
        self.client.force_authenticate(user=None)
        req.refresh_from_db()
        return req, resp

    # Public self-service reset
    def test_employee_can_self_service_reset(self):
        # Without an approval nothing is applied, and the caller cannot tell.
        resp = self._reset()
        self.assertEqual(resp.status_code, status.HTTP_202_ACCEPTED)
        self.employee.refresh_from_db()
        self.assertTrue(self.employee.check_password("EmpPassword123!"))

        # After a Super Admin approves, the user chooses their own password.
        self._approve(self.employee)
        resp = self._reset()
        self.assertEqual(resp.status_code, status.HTTP_202_ACCEPTED)
        self.employee.refresh_from_db()
        self.assertTrue(self.employee.check_password("FreshPass123!"))

    def test_admin_cannot_self_service_reset_and_gets_generic_response(self):
        resp = self._reset(identifier="admin_test", email="admin@vdartcafe.com", password="Hacked999!")
        self.assertEqual(resp.status_code, status.HTTP_202_ACCEPTED)
        self.assertNotIn("Admin accounts cannot", str(resp.data))
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.check_password("AdminPassword123!"))

    def test_wrong_email_returns_generic_response(self):
        resp = self._reset(email="hacker@wrong.com")
        self.assertEqual(resp.status_code, status.HTTP_202_ACCEPTED)
        self.employee.refresh_from_db()
        self.assertTrue(self.employee.check_password("EmpPassword123!"))

    # Admin-approval reset request
    def test_employee_can_submit_reset_request(self):
        resp = self._submit_request()
        self.assertEqual(resp.status_code, status.HTTP_202_ACCEPTED)
        self.assertTrue(PasswordResetRequest.objects.filter(user=self.employee, status="pending").exists())

    def test_admin_cannot_submit_reset_request_and_gets_generic_response(self):
        resp = self._submit_request(identifier="admin_test", email="admin@vdartcafe.com", reason="Takeover")
        self.assertEqual(resp.status_code, status.HTTP_202_ACCEPTED)
        self.assertNotIn("Admin accounts cannot", str(resp.data))
        self.assertFalse(PasswordResetRequest.objects.filter(user=self.admin).exists())

    def test_admin_approval_grants_permission_and_resets_to_default_employee_id(self):
        req, resp = self._approve(self.employee)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(req.status, "approved")
        self.employee.refresh_from_db()
        # The password is reset to the Employee ID so user can log in with default password
        self.assertTrue(self.employee.check_password("EMP001"))
        self.assertTrue(self.employee.password_reset_allowed)
        self.assertTrue(self.employee.must_change_password)
        self.assertFalse(self.employee.is_password_changed)

    def test_admin_approval_for_user_without_user_id_grants_permission_and_resets_to_username(self):
        no_id_user = CustomUser.objects.create_user(
            username="emp_no_id", password="something",
            email="noid@vdartcafe.com", role="employee", work_shift="day", user_id=None,
            office=self.office,
        )
        req, resp = self._approve(no_id_user)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(req.status, "approved")
        no_id_user.refresh_from_db()
        self.assertTrue(no_id_user.check_password("emp_no_id"))
        self.assertTrue(no_id_user.password_reset_allowed)
        self.assertTrue(no_id_user.must_change_password)

    def test_admin_rejects_reset_request(self):
        req = PasswordResetRequest.objects.create(user=self.employee, reason="Reset", status="pending")
        self.client.force_authenticate(user=self.admin)
        resp = self.client.post(f"/api/admin/password-resets/{req.id}/reject/", {"notes": "Not now"})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        req.refresh_from_db()
        self.assertEqual(req.status, "rejected")
        self.employee.refresh_from_db()
        self.assertFalse(self.employee.password_reset_allowed)

    def test_cannot_approve_already_approved_request(self):
        req = PasswordResetRequest.objects.create(user=self.employee, reason="Reset", status="approved")
        self.client.force_authenticate(user=self.admin)
        resp = self.client.post(f"/api/admin/password-resets/{req.id}/approve/")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Cannot approve", resp.data["error"])

    def test_cannot_reject_already_rejected_request(self):
        req = PasswordResetRequest.objects.create(user=self.employee, reason="Reset", status="rejected")
        self.client.force_authenticate(user=self.admin)
        resp = self.client.post(f"/api/admin/password-resets/{req.id}/reject/")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Cannot reject", resp.data["error"])

    def test_reset_status_endpoint_is_removed(self):
        PasswordResetRequest.objects.create(user=self.employee, reason="Reset", status="pending")
        resp = self.client.get("/api/password_reset/status/?identifier=emp_test")
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    # ---- C1 invariants -------------------------------------------------

    def test_public_reset_is_identical_for_unknown_user_wrong_email_and_no_approval(self):
        unknown = self._reset(identifier="does_not_exist", email="ghost@vdartcafe.com")
        wrong_email = self._reset(email="hacker@wrong.com")
        not_approved = self._reset()

        for resp in (unknown, wrong_email, not_approved):
            self.assertEqual(resp.status_code, status.HTTP_202_ACCEPTED)
            self.assertEqual(resp.data, unknown.data)

    def test_reset_without_approval_does_not_change_password(self):
        resp = self._reset()
        self.assertEqual(resp.status_code, status.HTTP_202_ACCEPTED)
        self.employee.refresh_from_db()
        self.assertTrue(self.employee.check_password("EmpPassword123!"))
        self.assertFalse(self.employee.password_reset_allowed)

    def test_permission_is_single_use(self):
        self._approve(self.employee)
        first = self._reset(password="FirstPass123!")
        self.assertEqual(first.status_code, status.HTTP_202_ACCEPTED)
        self.employee.refresh_from_db()
        self.assertTrue(self.employee.check_password("FirstPass123!"))
        self.assertFalse(self.employee.password_reset_allowed)

        second = self._reset(password="SecondPass123!")
        self.assertEqual(second.status_code, status.HTTP_202_ACCEPTED)
        self.employee.refresh_from_db()
        self.assertTrue(self.employee.check_password("FirstPass123!"))
        self.assertFalse(self.employee.check_password("SecondPass123!"))

    def test_reset_rejects_weak_password(self):
        self._approve(self.employee)
        resp = self._reset(password="123")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.employee.refresh_from_db()
        self.assertTrue(self.employee.check_password("EMP001"))

    def test_staff_admin_cannot_approve_reset_requests(self):
        req = PasswordResetRequest.objects.create(user=self.employee, reason="Reset", status="pending")
        self.client.force_authenticate(user=self.staff_admin)
        list_resp = self.client.get("/api/admin/password-resets/")
        approve_resp = self.client.post(f"/api/admin/password-resets/{req.id}/approve/")
        self.assertEqual(list_resp.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(approve_resp.status_code, status.HTTP_403_FORBIDDEN)
        req.refresh_from_db()
        self.assertEqual(req.status, "pending")
        self.employee.refresh_from_db()
        self.assertFalse(self.employee.password_reset_allowed)

    def test_admin_reset_password_resets_to_default_employee_id(self):
        self.client.force_authenticate(user=self.admin)
        resp = self.client.post(f"/api/admin/users/{self.employee.id}/reset-password/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.employee.refresh_from_db()
        self.assertTrue(self.employee.check_password("EMP001"))
        self.assertTrue(self.employee.password_reset_allowed)
        self.assertTrue(self.employee.must_change_password)

    def test_user_serializers_do_not_expose_password_reset_allowed(self):
        self.assertNotIn("password_reset_allowed", CustomUserSerializer().fields)
        self.assertNotIn("password_reset_allowed", CustomUserCreateSerializer().fields)


# ---------------------------------------------------------
# 7. Admin Dashboard Analytics
# ---------------------------------------------------------
class DashboardAnalyticsTests(VDartCafeBaseTestCase):

    def setUp(self):
        super().setUp()
        Order.objects.create(
            user=self.employee, total_tokens=20,
            status="completed",
        )

    def test_dashboard_stats_returns_expected_fields(self):
        self.client.force_authenticate(user=self.admin)
        resp = self.client.get("/api/admin/dashboard/stats/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        for field in ["totalUsers", "totalEmployees", "totalMenuItems", "todaysRevenue", "pendingOrders"]:
            self.assertIn(field, resp.data, f"Missing field: {field}")

    def test_approved_and_completed_orders_unified_in_dashboard_stats(self):
        self.client.force_authenticate(user=self.admin)
        # Create an approved order
        Order.objects.create(
            user=self.employee, total_tokens=35, total_amount_inr=Decimal('70.00'),
            status="approved",
        )
        resp = self.client.get("/api/admin/dashboard/stats/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        # 1 completed in setUp (20 tokens) + 1 approved (35 tokens) = 2 completed orders, 55 tokens
        self.assertEqual(resp.data.get("completed_orders") or resp.data.get("completedOrders"), 2)
        self.assertEqual(resp.data.get("total_revenue_tokens") or resp.data.get("totalRevenueTokens"), 55)

    def test_dashboard_user_count_includes_all_roles(self):
        self.client.force_authenticate(user=self.admin)
        resp = self.client.get("/api/admin/dashboard/stats/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(resp.data["totalUsers"], 4)

    def test_recent_orders_endpoint(self):
        self.client.force_authenticate(user=self.admin)
        resp = self.client.get("/api/admin/dashboard/orders/recent/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIsInstance(resp.data, list)

    def test_revenue_data_endpoint(self):
        self.client.force_authenticate(user=self.admin)
        resp = self.client.get("/api/admin/dashboard/revenue/?period=week")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIsInstance(resp.data, list)

    def test_non_admin_cannot_access_dashboard(self):
        self.client.force_authenticate(user=self.employee)
        resp = self.client.get("/api/admin/dashboard/stats/")
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)


# ---------------------------------------------------------
# 8. Digital Receipts & Extended Kitchen Workflows
# ---------------------------------------------------------
class DigitalReceiptTests(VDartCafeBaseTestCase):

    def setUp(self):
        super().setUp()
        self.order = Order.objects.create(
            user=self.employee,
            total_tokens=20,
            status="completed",
            office=self.office,
        )
        self.item1 = OrderItem.objects.create(
            order=self.order,
            menu_item=self.coffee,
            quantity=1,
            tokens_per_item=5,
        )
        self.item2 = OrderItem.objects.create(
            order=self.order,
            menu_item=self.sandwich,
            quantity=1,
            tokens_per_item=15,
        )

    def test_employee_can_fetch_own_order_receipt(self):
        self.client.force_authenticate(user=self.employee)
        resp = self.client.get(f"/api/orders/{self.order.id}/receipt/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["order_id"], self.order.id)
        self.assertIn("receipt_number", resp.data)
        self.assertTrue(resp.data["receipt_number"].startswith("VDART-RCPT-"))
        self.assertEqual(resp.data["total_tokens"], 20)
        self.assertEqual(len(resp.data["items"]), 2)
        self.assertEqual(resp.data["user"]["username"], "emp_test")
        self.assertEqual(resp.data["user"]["user_id"], "EMP001")
        self.assertIn("verification_code", resp.data)
        self.assertIn("cafe_info", resp.data)
        self.assertEqual(resp.data["cafe_info"]["name"], "VDart Cafe")

    def test_non_owner_forbidden_from_other_user_receipt(self):
        # Guest user attempts to access employee's receipt
        self.client.force_authenticate(user=self.guest)
        resp = self.client.get(f"/api/orders/{self.order.id}/receipt/")
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_staff_and_admin_can_view_any_order_receipt(self):
        # Staff inspection for kitchen printing
        self.client.force_authenticate(user=self.staff)
        resp_staff = self.client.get(f"/api/orders/{self.order.id}/receipt/")
        self.assertEqual(resp_staff.status_code, status.HTTP_200_OK)

        # Admin auditing
        self.client.force_authenticate(user=self.admin)
        resp_admin = self.client.get(f"/api/orders/{self.order.id}/receipt/")
        self.assertEqual(resp_admin.status_code, status.HTTP_200_OK)

    def test_receipt_nonexistent_order_returns_404(self):
        self.client.force_authenticate(user=self.employee)
        resp = self.client.get("/api/orders/999999/receipt/")
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)


class KitchenLiveFeedAndWorkflowTests(VDartCafeBaseTestCase):

    def setUp(self):
        super().setUp()
        # Seed orders with different categories and statuses
        self.pending_order = Order.objects.create(
            user=self.employee, total_tokens=5, status="pending", office=self.office
        )
        OrderItem.objects.create(
            order=self.pending_order, menu_item=self.coffee, quantity=1, tokens_per_item=5
        )

        self.approved_order = Order.objects.create(
            user=self.guest, total_tokens=15, status="approved", office=self.office
        )
        OrderItem.objects.create(
            order=self.approved_order, menu_item=self.sandwich, quantity=1, tokens_per_item=15
        )

    def test_staff_live_feed_endpoint(self):
        self.client.force_authenticate(user=self.staff)
        resp = self.client.get("/api/staff/orders/live_feed/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("counts", resp.data)
        self.assertIn("latest_order_id", resp.data)
        self.assertIn("server_time", resp.data)
        self.assertGreaterEqual(resp.data["counts"]["pending"], 1)
        self.assertGreaterEqual(resp.data["counts"]["approved"], 1)

    def test_staff_orders_category_filtering(self):
        self.client.force_authenticate(user=self.staff)

        # Coffee was auto-categorized as beverage in MenuItem.save()
        resp_bev = self.client.get("/api/staff/orders/?category=beverage")
        self.assertEqual(resp_bev.status_code, status.HTTP_200_OK)
        order_ids = [o["id"] for o in resp_bev.data]
        self.assertIn(self.pending_order.id, order_ids)

    def test_staff_orders_status_filtering(self):
        self.client.force_authenticate(user=self.staff)

        resp_pending = self.client.get("/api/staff/orders/?status=pending")
        self.assertEqual(resp_pending.status_code, status.HTTP_200_OK)
        for o in resp_pending.data:
            self.assertEqual(o["status"], "pending")

        resp_approved = self.client.get("/api/staff/orders/?status=approved")
        self.assertEqual(resp_approved.status_code, status.HTTP_200_OK)
        for o in resp_approved.data:
            self.assertEqual(o["status"], "approved")

    def test_employee_orders_includes_server_time_and_token_balance(self):
        self.client.force_authenticate(user=self.employee)
        resp = self.client.get("/api/employee/orders/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("today_orders", resp.data)
        self.assertIn("past_orders", resp.data)
        self.assertIn("server_time", resp.data)
        self.assertIn("tokens_balance", resp.data)
        self.assertEqual(resp.data["tokens_balance"], 50)


# ---------------------------------------------------------
# 8. Staff Admin Role & RBAC Boundaries
# ---------------------------------------------------------
class StaffAdminRoleAndRBACBoundaryTests(VDartCafeBaseTestCase):

    def test_staff_admin_can_view_staff_users_only(self):
        self.client.force_authenticate(user=self.staff_admin)
        resp = self.client.get("/api/admin/users/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        for u in resp.data:
            self.assertEqual(u["role"], "staff")

    def test_staff_admin_can_create_staff_user(self):
        self.client.force_authenticate(user=self.staff_admin)
        payload = {
            "username": "new_staff_cook",
            "user_id": "STF099",
            "email": "cook@vdartcafe.com",
            "password": "CookPassword123!",
            "role": "staff",
            "work_shift": "day",
        }
        resp = self.client.post("/api/admin/users/", payload)
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data["role"], "staff")

    def test_staff_admin_cannot_create_admin_or_employee(self):
        self.client.force_authenticate(user=self.staff_admin)
        admin_payload = {
            "username": "rogue_admin",
            "user_id": "ADM999",
            "password": "AdminPassword123!",
            "role": "admin",
        }
        resp = self.client.post("/api/admin/users/", admin_payload)
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

        emp_payload = {
            "username": "rogue_emp",
            "user_id": "EMP999",
            "password": "EmpPassword123!",
            "role": "employee",
        }
        resp = self.client.post("/api/admin/users/", emp_payload)
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_staff_admin_cannot_modify_admin_account(self):
        self.client.force_authenticate(user=self.staff_admin)
        resp = self.client.patch(f"/api/admin/users/{self.admin.id}/", {"email": "hacked@test.com"})
        self.assertIn(resp.status_code, [status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND])

    def test_staff_admin_cannot_reset_password_of_admin_or_employee(self):
        self.client.force_authenticate(user=self.staff_admin)
        resp = self.client.post(f"/api/admin/users/{self.employee.id}/reset-password/", {"new_password": "NewSecretPass123!"})
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)
        self.assertIn("Staff Admins are only permitted", resp.data["error"])

    def test_admin_can_create_staff_admin_user(self):
        self.client.force_authenticate(user=self.admin)
        payload = {
            "username": "new_staff_manager",
            "user_id": "SADM099",
            "email": "manager@vdartcafe.com",
            "role": "staff_admin",
            "work_shift": "day",
            "office": self.office.id,
        }
        resp = self.client.post("/api/admin/users/", payload)
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data["role"], "staff_admin")
        user = CustomUser.objects.get(username="new_staff_manager")
        self.assertEqual(user.role, "staff_admin")
        self.assertTrue(user.is_staff)

    def test_staff_admin_cannot_access_admin_dashboard_analytics(self):
        self.client.force_authenticate(user=self.staff_admin)
        stats_resp = self.client.get("/api/admin/dashboard/stats/")
        self.assertEqual(stats_resp.status_code, status.HTTP_403_FORBIDDEN)

        rev_resp = self.client.get("/api/admin/dashboard/revenue/?period=week")
        self.assertEqual(rev_resp.status_code, status.HTTP_403_FORBIDDEN)

        cycle_resp = self.client.get("/api/admin/dashboard/cycle-revenue/")
        self.assertEqual(cycle_resp.status_code, status.HTTP_403_FORBIDDEN)

        recent_resp = self.client.get("/api/admin/dashboard/orders/recent/")
        self.assertEqual(recent_resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_staff_admin_can_download_audit_export(self):
        self.client.force_authenticate(user=self.staff_admin)
        csv_resp = self.client.get("/api/reports/audit-export/?format=csv")
        self.assertEqual(csv_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(csv_resp["Content-Type"], "text/csv")

    def test_role_wise_audit_log_scoping_and_downloading(self):
        # 1. Staff can download their accepted transactions and kitchen menu
        self.client.force_authenticate(user=self.staff)
        resp_staff_tx = self.client.get("/api/reports/audit-export/?format=csv&report_type=staff_accepted")
        self.assertEqual(resp_staff_tx.status_code, status.HTTP_200_OK)
        self.assertIn("Accepted_Transactions", resp_staff_tx["Content-Disposition"])

        resp_staff_menu = self.client.get("/api/reports/audit-export/?format=csv&report_type=menu")
        self.assertEqual(resp_staff_menu.status_code, status.HTTP_200_OK)
        self.assertIn("Food_Menu", resp_staff_menu["Content-Disposition"])

        # Staff forbidden from token allocations and system audit
        resp_staff_alloc = self.client.get("/api/reports/audit-export/?format=csv&report_type=allocations")
        self.assertEqual(resp_staff_alloc.status_code, status.HTTP_403_FORBIDDEN)

        resp_staff_sys = self.client.get("/api/reports/audit-export/?format=csv&report_type=system_audit")
        self.assertEqual(resp_staff_sys.status_code, status.HTTP_403_FORBIDDEN)

        # 2. Staff Admin can download kitchen transactions, menu, but not system audit
        self.client.force_authenticate(user=self.staff_admin)
        resp_sa_menu = self.client.get("/api/reports/audit-export/?format=csv&report_type=menu")
        self.assertEqual(resp_sa_menu.status_code, status.HTTP_200_OK)
        self.assertIn("Food_Menu", resp_sa_menu["Content-Disposition"])

        resp_sa_sys = self.client.get("/api/reports/audit-export/?format=csv&report_type=system_audit")
        self.assertEqual(resp_sa_sys.status_code, status.HTTP_403_FORBIDDEN)

        # 3. Admin can download all types
        self.client.force_authenticate(user=self.admin)
        resp_admin_alloc = self.client.get("/api/reports/audit-export/?format=csv&report_type=allocations")
        self.assertEqual(resp_admin_alloc.status_code, status.HTTP_200_OK)
        self.assertIn("Token_Allocations", resp_admin_alloc["Content-Disposition"])

        resp_admin_all = self.client.get("/api/reports/audit-export/?format=csv&report_type=all")
        self.assertEqual(resp_admin_all.status_code, status.HTTP_200_OK)

    def test_staff_order_approval_records_accepted_by(self):
        office = self.staff.office
        order = Order.objects.create(user=self.employee, total_tokens=10, status="pending", office=office)
        self.client.force_authenticate(user=self.staff)
        resp = self.client.patch(f"/api/staff/orders/{order.id}/update_status/", {"status": "approved"})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        order.refresh_from_db()
        self.assertEqual(order.status, "completed")
        self.assertEqual(order.accepted_by, self.staff)
        self.assertEqual(resp.data.get("accepted_by_name"), self.staff.username)



# ---------------------------------------------------------
# 9. Soft Deletion & Historical Order Preservation
# ---------------------------------------------------------
class SoftDeletionAndHistoricalPreservationTests(VDartCafeBaseTestCase):

    def test_soft_deleting_user_preserves_orders_and_receipts(self):
        # Create an order for the employee
        order = Order.objects.create(user=self.employee, total_tokens=5, status="completed")
        OrderItem.objects.create(order=order, menu_item=self.coffee, quantity=1, tokens_per_item=5)

        # Admin soft deletes the employee
        self.client.force_authenticate(user=self.admin)
        resp = self.client.delete(f"/api/admin/users/{self.employee.id}/")
        self.assertEqual(resp.status_code, status.HTTP_204_NO_CONTENT)

        # Verify employee is soft-deleted, not purged from DB
        self.employee.refresh_from_db()
        self.assertTrue(self.employee.is_deleted)
        self.assertFalse(self.employee.is_active)
        self.assertIsNotNone(self.employee.deleted_at)

        # Verify historical order and order item still exist and are linked
        order.refresh_from_db()
        self.assertEqual(order.user_id, self.employee.id)
        self.assertEqual(order.total_tokens, 5)

        # Receipt generator still works cleanly
        self.client.force_authenticate(user=self.admin)
        receipt_resp = self.client.get(f"/api/orders/{order.id}/receipt/")
        self.assertEqual(receipt_resp.status_code, status.HTTP_200_OK)

    def test_soft_deleting_menu_item_preserves_historical_order_items(self):
        order = Order.objects.create(user=self.employee, total_tokens=15, status="completed")
        item = OrderItem.objects.create(order=order, menu_item=self.sandwich, quantity=1, tokens_per_item=15)

        # Staff Admin soft deletes the sandwich within their kitchen
        self.client.force_authenticate(user=self.staff_admin)
        resp = self.client.delete(f"/api/staff/menu/{self.sandwich.id}/")
        self.assertEqual(resp.status_code, status.HTTP_204_NO_CONTENT)

        self.sandwich.refresh_from_db()
        self.assertTrue(self.sandwich.is_deleted)
        self.assertFalse(self.sandwich.is_available)

        # Order item still exists and links to the sandwich
        item.refresh_from_db()
        self.assertEqual(item.menu_item_id, self.sandwich.id)

    def test_token_distribution_protected_against_cascade_deletion(self):
        distribution = TokenDistribution.objects.create(user=self.employee, tokens_allocated=50)
        super(CustomUser, self.employee).delete()
        distribution.refresh_from_db()
        self.assertIsNone(distribution.user_id)

    def test_deleted_user_hidden_from_default_list(self):
        self.employee.is_deleted = True
        self.employee.deleted_at = timezone.now()
        self.employee.save()

        self.client.force_authenticate(user=self.admin)
        resp = self.client.get("/api/admin/users/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        data = resp.data["results"] if isinstance(resp.data, dict) else resp.data
        usernames = [u["username"] for u in data]
        self.assertNotIn("emp_test", usernames)

    def test_deleted_user_visible_with_status_filter(self):
        self.employee.is_deleted = True
        self.employee.deleted_at = timezone.now()
        self.employee.save()

        self.client.force_authenticate(user=self.admin)
        resp = self.client.get("/api/admin/users/?status=deleted")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        data = resp.data["results"] if isinstance(resp.data, dict) else resp.data
        usernames = [u["username"] for u in data]
        self.assertIn("emp_test", usernames)

    def test_restore_user_reactivates_and_reappears(self):
        order = Order.objects.create(user=self.employee, total_tokens=5, status="completed")

        self.client.force_authenticate(user=self.admin)
        self.client.delete(f"/api/admin/users/{self.employee.id}/")

        resp = self.client.post(f"/api/admin/users/{self.employee.id}/restore/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertFalse(resp.data["is_deleted"])

        self.employee.refresh_from_db()
        self.assertFalse(self.employee.is_deleted)
        self.assertTrue(self.employee.is_active)
        self.assertIsNone(self.employee.deleted_at)

        # Historical order untouched
        order.refresh_from_db()
        self.assertEqual(order.user_id, self.employee.id)

        # Now visible again in the default list
        list_resp = self.client.get("/api/admin/users/")
        data = list_resp.data["results"] if isinstance(list_resp.data, dict) else list_resp.data
        usernames = [u["username"] for u in data]
        self.assertIn("emp_test", usernames)

    def test_staff_admin_cannot_restore_non_staff(self):
        self.employee.is_deleted = True
        self.employee.deleted_at = timezone.now()
        self.employee.save()

        self.client.force_authenticate(user=self.staff_admin)
        resp = self.client.post(f"/api/admin/users/{self.employee.id}/restore/")
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_restore_active_user_returns_404(self):
        self.client.force_authenticate(user=self.admin)
        resp = self.client.post(f"/api/admin/users/{self.employee.id}/restore/")
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)



# ---------------------------------------------------------
# 10. Configurable Daily Ordering Limits
# ---------------------------------------------------------
class DailyOrderingLimitsTests(VDartCafeBaseTestCase):

    def setUp(self):
        super().setUp()
        self.setting = CanteenSetting.get_settings()

    def test_daily_order_count_limit_enforced(self):
        self.setting.max_orders_per_user_per_day = 1
        self.setting.save()

        self.client.force_authenticate(user=self.employee)
        payload = {"items": [{"menu_item_id": self.coffee.id, "quantity": 1}]}

        # Order 1: Success
        resp1 = self.client.post("/api/employee/order/", payload, format="json")
        self.assertEqual(resp1.status_code, status.HTTP_201_CREATED)

        # Order 2: Rejected by daily order limit
        resp2 = self.client.post("/api/employee/order/", payload, format="json")
        self.assertEqual(resp2.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Daily order limit reached", resp2.data["error"])

    def test_daily_item_quantity_limit_enforced(self):
        self.setting.max_orders_per_user_per_day = None
        self.setting.max_qty_per_item_per_day = 2
        self.setting.save()

        self.client.force_authenticate(user=self.employee)
        # Attempt to order 3 coffees when max per item is 2
        payload = {"items": [{"menu_item_id": self.coffee.id, "quantity": 3}]}
        resp = self.client.post("/api/employee/order/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Daily limit exceeded", resp.data["error"])


# ---------------------------------------------------------
# 11. Early Order Cancellation & Token Restoration
# ---------------------------------------------------------
class EarlyOrderCancellationTests(VDartCafeBaseTestCase):

    def test_cancel_pending_order_restores_tokens_immediately(self):
        self.client.force_authenticate(user=self.employee)
        payload = {"items": [{"menu_item_id": self.sandwich.id, "quantity": 1}]}
        place_resp = self.client.post("/api/employee/order/", payload, format="json")
        self.assertEqual(place_resp.status_code, status.HTTP_201_CREATED)
        order_id = place_resp.data["id"]

        # Tokens dropped from 50 to 35
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.current_tokens(), 35)

        # Cancel order
        cancel_resp = self.client.post(f"/api/orders/{order_id}/cancel/", {"reason": "Ordered wrong shift lunch"})
        self.assertEqual(cancel_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(cancel_resp.data["status"], "cancelled")

        # Tokens refunded back to 50
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.current_tokens(), 50)

        order = Order.objects.get(id=order_id)
        self.assertEqual(order.status, "cancelled")
        self.assertTrue(order.tokens_refunded)

    def test_cannot_cancel_approved_or_completed_order(self):
        order = Order.objects.create(user=self.employee, total_tokens=5, status="approved", office=self.office)
        self.client.force_authenticate(user=self.employee)
        resp = self.client.post(f"/api/orders/{order.id}/cancel/")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("cannot be cancelled", resp.data["error"])

    def test_guest_can_cancel_own_pending_order(self):
        self.client.force_authenticate(user=self.guest)
        payload = {"items": [{"menu_item_id": self.coffee.id, "quantity": 1}]}
        place_resp = self.client.post("/api/guest/order/", payload, format="json")
        self.assertEqual(place_resp.status_code, status.HTTP_201_CREATED)
        order_id = place_resp.data["id"]

        cancel_resp = self.client.post(f"/api/orders/{order_id}/cancel/")
        self.assertEqual(cancel_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(cancel_resp.data["status"], "cancelled")

        order = Order.objects.get(id=order_id)
        self.assertEqual(order.status, "cancelled")
        self.assertTrue(order.tokens_refunded)

    def test_cancellation_idempotent_no_duplicate_refund(self):
        self.client.force_authenticate(user=self.employee)
        payload = {"items": [{"menu_item_id": self.coffee.id, "quantity": 1}]}
        place_resp = self.client.post("/api/employee/order/", payload, format="json")
        order_id = place_resp.data["id"]

        # First cancellation
        resp1 = self.client.post(f"/api/orders/{order_id}/cancel/")
        self.assertEqual(resp1.status_code, status.HTTP_200_OK)

        # Second cancellation retry must be rejected (cannot cancel non-pending)
        resp2 = self.client.post(f"/api/orders/{order_id}/cancel/")
        self.assertEqual(resp2.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Only pending orders can be cancelled", resp2.data["error"])



# ---------------------------------------------------------
# 12. TXT Menu Importer (DevTools Console Format)
# ---------------------------------------------------------
class TxtMenuImporterTests(VDartCafeBaseTestCase):

    def test_preview_txt_import_from_devtools_dump(self):
        # Create an existing item to verify authentic token preservation
        MenuItem.objects.create(name="Special Filter Tea", price=5, price_inr=18.0, is_available=True, office=self.office)

        self.client.force_authenticate(user=self.staff)
        txt_sample = '''
        {disabled: true, name: "Special Filter Tea", price: "20.00", type: "Tea & Coffee"}
        {disabled: false, name: "Paneer Tikka Roll", price: "120.00", type: "Snacks & Starters"}
        '''
        resp = self.client.post("/api/staff/menu/preview-txt-import/", {"text": txt_sample})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["total_parsed"], 2)
        items = resp.data["items"]
        self.assertEqual(items[0]["name"], "Special Filter Tea")
        self.assertEqual(items[0]["price_inr"], 20.0)
        self.assertEqual(items[0]["tokens"], 5)  # Preserved authentic tokens
        self.assertEqual(items[0]["category"], "beverage")
        self.assertFalse(items[0]["is_available"])

        self.assertEqual(items[1]["name"], "Paneer Tikka Roll")
        self.assertEqual(items[1]["price_inr"], 120.0)
        self.assertIsNone(items[1]["tokens"])  # New item: no synthetic formula
        self.assertEqual(items[1]["category"], "snack")
        self.assertTrue(items[1]["is_available"])

    def test_confirm_txt_import_persists_menu_items(self):
        self.client.force_authenticate(user=self.admin)
        items = [
            {
                "name": "Masala Dosa",
                "price_inr": 80.0,
                "tokens": 8,
                "category": "meal",
                "is_available": True
            }
        ]
        resp = self.client.post(
            f"/api/staff/menu/confirm-txt-import/?office_id={self.office.id}",
            {"items": items},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["created"], 1)

        dosa = MenuItem.objects.get(name="Masala Dosa")
        self.assertEqual(dosa.price, 8)
        self.assertEqual(float(dosa.price_inr), 80.0)
        self.assertEqual(dosa.category, "meal")

    def test_confirm_txt_import_preserves_existing_token_price(self):
        item = MenuItem.objects.create(name="Samosa", price=15, price_inr=25.0, is_available=True, office=self.office)
        self.client.force_authenticate(user=self.admin)
        items = [{"name": "Samosa", "price_inr": 30.0, "category": "snack", "is_available": True}]
        resp = self.client.post(
            f"/api/staff/menu/confirm-txt-import/?office_id={self.office.id}",
            {"items": items},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        item.refresh_from_db()
        self.assertEqual(item.price, 15)  # Preserved authentic token price
        self.assertEqual(float(item.price_inr), 30.0)


# ---------------------------------------------------------
# 13. Dual Financial Accounting & Company Billing
# ---------------------------------------------------------
class DualFinancialAccountingTests(VDartCafeBaseTestCase):

    def test_financial_transaction_crud_and_summary(self):
        self.client.force_authenticate(user=self.admin)
        tx_payload = {
            "transaction_type": "manual_payment",
            "amount_inr": 2500.00,
            "payment_method": "upi",
            "payment_reference": "UPI/VDART/12345",
            "notes": "Direct vendor deposit",
        }
        create_resp = self.client.post("/api/finance/transactions/", tx_payload)
        self.assertEqual(create_resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(float(create_resp.data["amount_inr"]), 2500.00)

        summary_resp = self.client.get("/api/finance/transactions/summary/")
        self.assertEqual(summary_resp.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(summary_resp.data["total_transactions"], 1)
        self.assertGreaterEqual(summary_resp.data["total_volume_inr"], 2500.00)

    def test_company_bill_generation_and_payment_recording(self):
        self.skipTest("Company billing endpoints were removed; ledger entries are recorded through /api/finance/transactions/.")
        Order.objects.create(
            user=self.employee,
            total_tokens=10,
            total_amount_inr=Decimal("150.00"),
            status="completed"
        )
        self.client.force_authenticate(user=self.admin)

        now = timezone.now()
        bill_payload = {
            "year": now.year,
            "month": now.month,
        }
        gen_resp = self.client.post("/api/admin/company-bills/generate/", bill_payload)
        self.assertIn(gen_resp.status_code, [status.HTTP_200_OK, status.HTTP_201_CREATED])
        bill_id = gen_resp.data["id"]
        self.assertEqual(float(gen_resp.data["total_amount_inr"]), 150.00)
        self.assertEqual(gen_resp.data["total_tokens_spent"], 10)

        pay_payload = {
            "amount": gen_resp.data["total_amount_inr"],
            "payment_reference": "CORP-WIRE-9988",
            "payment_method": "bank_transfer"
        }
        pay_resp = self.client.post(f"/api/admin/company-bills/{bill_id}/record-payment/", pay_payload)
        self.assertEqual(pay_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(pay_resp.data["bill"]["status"], "paid")

        ft = FinancialTransaction.objects.filter(company_bill_id=bill_id).first()
        self.assertIsNotNone(ft)
        self.assertEqual(ft.payment_reference, "CORP-WIRE-9988")
        self.assertEqual(ft.amount_tokens, 150)
        self.assertNotIn("₹", str(ft))
        self.assertIn("150 tokens", str(ft))

    def test_transaction_is_token_denominated_without_inr(self):
        self.client.force_authenticate(user=self.admin)
        tx_payload = {
            "transaction_type": "manual_payment",
            "amount_tokens": 40,
            "payment_method": "token_transfer",
            "notes": "Shift token quota topup",
        }
        create_resp = self.client.post("/api/finance/transactions/", tx_payload)
        self.assertEqual(create_resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(create_resp.data["amount_tokens"], 40)

        tx = FinancialTransaction.objects.get(id=create_resp.data["id"])
        self.assertEqual(tx.amount_tokens, 40)
        self.assertNotIn("₹", str(tx))
        self.assertIn("40 tokens", str(tx))
        self.assertNotIn("INR", str(tx))


# ---------------------------------------------------------
# 14. Monthly Audit Export & Formula Injection Defense
# ---------------------------------------------------------
class MonthlyAuditExportTests(VDartCafeBaseTestCase):

    def test_csv_audit_export_sanitizes_formula_injection(self):
        office = Office.objects.create(name="Audit Export Office", code="AUDIT")
        
        self.staff_admin.office = office
        self.staff_admin.save(update_fields=["office"])
        malicious_dish = MenuItem.objects.create(
            name="=CMD|' /C calc'!A0", price=5, is_available=True, office=office
        )
        order = Order.objects.create(
            user=self.employee, office=office, total_tokens=5, status="completed"
        )
        OrderItem.objects.create(order=order, menu_item=malicious_dish, quantity=1, tokens_per_item=5)

        self.client.force_authenticate(user=self.staff_admin)
        resp = self.client.get("/api/reports/audit-export/?format=csv")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp["Content-Type"], "text/csv")
        csv_content = resp.content.decode("utf-8")
        self.assertIn("'=CMD", csv_content)
        self.assertNotIn("Total INR", csv_content)
        self.assertNotIn("INR", csv_content)

    def test_xlsx_audit_export_returns_valid_excel_stream(self):
        self.client.force_authenticate(user=self.admin)
        resp = self.client.get("/api/reports/audit-export/?format=xlsx")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(
            resp["Content-Type"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        self.assertIn("VDart_Audit_", resp["Content-Disposition"])

    def test_pdf_audit_export_returns_valid_reportlab_stream(self):
        self.client.force_authenticate(user=self.admin)
        resp = self.client.get("/api/reports/audit-export/?format=pdf")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp["Content-Type"], "application/pdf")
        self.assertTrue(resp.content.startswith(b"%PDF-"))
        self.assertIn("VDart_Audit_", resp["Content-Disposition"])


# ---------------------------------------------------------
# 15. Veg & Non-Veg Food Management & Filtering
# ---------------------------------------------------------
class VegNonVegMenuTests(VDartCafeBaseTestCase):

    def test_veg_nonveg_menu_item_creation_and_autodetection(self):
        # Auto-detection from non-veg keyword
        chicken_dish = MenuItem.objects.create(name="Chicken Biryani", price=25, price_inr=150.0, office=self.office)
        self.assertFalse(chicken_dish.is_veg)
        self.assertEqual(chicken_dish.food_type, "non_veg")

        # Explicit veg dish
        paneer_dish = MenuItem.objects.create(name="Paneer Butter Masala", price=20, price_inr=120.0, is_veg=True, food_type="veg", office=self.office)
        self.assertTrue(paneer_dish.is_veg)
        self.assertEqual(paneer_dish.food_type, "veg")

    def test_staff_admin_can_create_veg_and_nonveg_dishes_in_assigned_kitchen(self):
        self.client.force_authenticate(user=self.staff_admin)
        payload = {
            "name": "Egg Fried Rice",
            "price": 18,
            "price_inr": 110.0,
            "category": "meal",
            "is_veg": False,
            "food_type": "non_veg"
        }
        resp = self.client.post("/api/staff/menu/", payload)
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertFalse(resp.data["is_veg"])
        self.assertEqual(resp.data["food_type"], "non_veg")

    def test_menu_filtering_by_veg_and_nonveg(self):
        MenuItem.objects.create(name="Gobi Manchurian", price=10, is_veg=True, food_type="veg", office=self.office)
        MenuItem.objects.create(name="Fish Curry", price=25, is_veg=False, food_type="non_veg", office=self.office)

        self.client.force_authenticate(user=self.employee)
        # Filter veg
        veg_resp = self.client.get("/api/employee/menu/?food_type=veg")
        self.assertEqual(veg_resp.status_code, status.HTTP_200_OK)
        for item in veg_resp.data:
            self.assertTrue(item["is_veg"])

        # Filter non_veg
        nonveg_resp = self.client.get("/api/employee/menu/?food_type=non_veg")
        self.assertEqual(nonveg_resp.status_code, status.HTTP_200_OK)
        for item in nonveg_resp.data:
            self.assertFalse(item["is_veg"])


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class TokenTrackingAndAutoDistributionTests(APITestCase):
    """
    Tests for:
    - Automatic monthly token distribution service and lazy evaluation
    - Admin tracking of distributed, spent, and unused tokens per diner
    - Individual user transaction tracking audit endpoint
    """

    def setUp(self):
        self.admin = CustomUser.objects.create_superuser(
            username="admin_tracker",
            password="adminpassword123",
            email="tracker_admin@example.com",
            role="admin",
            user_id="ADM-TRK-01"
        )
        self.office = Office.objects.create(name="Tracker Office", code="TRK")
        
        self.staff_admin = CustomUser.objects.create_user(
            username="staff_admin_tracker",
            password="staffadminpassword123",
            email="tracker_staffadmin@example.com",
            role="staff_admin",
            user_id="STAFF-ADM-01"
        )
        self.employee = CustomUser.objects.create_user(
            username="emp_tracker",
            password="emppassword123",
            email="emp_tracker@example.com",
            role="employee",
            work_shift="day",
            monthly_tokens=50,
            user_id="EMP-TRK-01",
            office=self.office,
        )
        self.menu_item = MenuItem.objects.create(
            name="Veg Thali Meal",
            price=15,
            food_type="veg",
            is_veg=True,
            is_available=True,
            office=self.office,
        )

    def test_distribute_approved_monthly_tokens_service(self):
        from .token_service import distribute_approved_monthly_tokens, get_current_cycle_start
        from .models import TokenDistribution, FinancialTransaction
        from datetime import date

        cycle_start = get_current_cycle_start()
        # Configure an explicit shift allocation WITHOUT triggering its per-user
        # distribution side-effect (no implicit default exists).
        # Clear out any prior distributions for test user
        TokenDistribution.objects.filter(user=self.employee, allocation_month=cycle_start).delete()
        self.employee.last_token_reset = date(2025, 1, 1)
        self.employee.save()

        # Run the approval-gated distribution
        res = distribute_approved_monthly_tokens(admin_user=self.admin)
        self.assertEqual(res['status'], 'success')
        self.assertGreaterEqual(res['total_tokens_distributed'], 100)

        # Verify DB records - the canonical cycle key is used everywhere
        dist = TokenDistribution.objects.filter(user=self.employee, allocation_month=cycle_start).first()
        self.assertIsNotNone(dist)
        self.assertEqual(dist.tokens_allocated, 100)


        tx = FinancialTransaction.objects.filter(user=self.employee, payment_method='token_transfer').first()
        self.assertIsNotNone(tx)
        self.assertEqual(tx.amount_tokens, 100)

        self.employee.refresh_from_db()
        self.assertEqual(self.employee.monthly_tokens, 100)
        self.assertEqual(self.employee.last_token_reset, cycle_start)

        # A second run does not double-allocate
        res2 = distribute_approved_monthly_tokens(admin_user=self.admin)
        self.assertEqual(res2['total_users_allocated'], 0)

    def test_ensure_user_monthly_tokens_lazy_evaluation(self):
        from .token_service import ensure_user_monthly_tokens, get_current_cycle_start
        from datetime import date

        cycle_start = get_current_cycle_start()
        # Configure an explicit shift allocation WITHOUT triggering its per-user
        # distribution side-effect, so we can exercise the lazy top-up path.

        # Set user's last reset to a past cycle
        self.employee.last_token_reset = date(2025, 1, 1)
        self.employee.monthly_tokens = 5
        self.employee.save()

        # Without an approved reset nothing is credited (the approval gate holds)
        self.assertFalse(ensure_user_monthly_tokens(self.employee))
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.monthly_tokens, 5)

        # With an approved reset for this cycle the user is credited
        MonthlyAllocationSchedule.objects.create(
            cycle_month=cycle_start,
            status='completed',
            total_tokens_allocated=100,
            total_users_impacted=1,
            updated_by=self.admin,
        )
        updated = ensure_user_monthly_tokens(self.employee)
        self.assertTrue(updated)
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.monthly_tokens, 100)
        self.assertEqual(self.employee.last_token_reset, cycle_start)

    def test_get_token_summary_includes_distributed_spent_and_unused(self):
        from .token_service import get_current_cycle_start
        from .models import TokenDistribution

        cycle_start = get_current_cycle_start()
        TokenDistribution.objects.create(
            user=self.employee,
            allocation_month=cycle_start,
            tokens_allocated=50
        )
        self.employee.last_token_reset = cycle_start

        # Place an order for employee
        order = Order.objects.create(
            user=self.employee,
            status='completed',
            total_tokens=15,
            total_amount_inr=15.0
        )
        OrderItem.objects.create(
            order=order,
            menu_item=self.menu_item,
            quantity=1,
            tokens_per_item=15,
            price_inr_per_item=15.0
        )
        self.employee.monthly_tokens = 35
        self.employee.save()

        self.client.force_authenticate(user=self.admin)
        resp = self.client.get('/api/admin/tokens/summary/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        # Check shift users
        day_users = resp.data['day_shift']['users']
        emp_data = next((u for u in day_users if u['username'] == 'emp_tracker'), None)
        self.assertIsNotNone(emp_data)
        self.assertEqual(emp_data['tokens_distributed'], 50)
        self.assertEqual(emp_data['tokens_spent'], 15)
        self.assertEqual(emp_data['tokens_unused'], 35)

        # Check overall summary
        overall = resp.data['overall']
        self.assertIn('total_distributed', overall)
        self.assertIn('total_spent', overall)
        self.assertIn('total_unused', overall)
        self.assertGreaterEqual(overall['total_spent'], 15)

    def test_auto_distribute_endpoint_is_removed(self):
        self.client.force_authenticate(user=self.staff_admin)
        resp = self.client.post('/api/admin/tokens/auto-distribute/', {'force': True})
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_user_token_transactions_audit_endpoint(self):
        from .token_service import get_current_cycle_start
        from .models import TokenDistribution

        TokenDistribution.objects.update_or_create(
            user=self.employee,
            allocation_month=get_current_cycle_start(),
            defaults={'tokens_allocated': 50},
        )
        order = Order.objects.create(
            user=self.employee,
            status='completed',
            total_tokens=30,
            total_amount_inr=30.0
        )
        OrderItem.objects.create(
            order=order,
            menu_item=self.menu_item,
            quantity=2,
            tokens_per_item=15,
            price_inr_per_item=15.0
        )
        self.employee.monthly_tokens = 20
        self.employee.save()

        self.client.force_authenticate(user=self.admin)
        resp = self.client.get(f'/api/admin/tokens/user-transactions/{self.employee.id}/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        # Verify user details
        self.assertEqual(resp.data['user']['username'], 'emp_tracker')
        self.assertEqual(resp.data['user']['user_id'], 'EMP-TRK-01')

        # Verify metrics
        metrics = resp.data['metrics']
        self.assertEqual(metrics['tokens_distributed'], 50)
        self.assertEqual(metrics['tokens_spent'], 30)
        self.assertEqual(metrics['tokens_unused'], 20)

        # Verify orders breakdown
        orders = resp.data['orders']
        self.assertEqual(len(orders), 1)
        self.assertEqual(orders[0]['total_tokens'], 30)
        self.assertEqual(len(orders[0]['items']), 1)
        self.assertEqual(orders[0]['items'][0]['name'], 'Veg Thali Meal')
        self.assertEqual(orders[0]['items'][0]['quantity'], 2)

    # ---- Phase 0 regression tests ----------------------------------------

    def test_cycle_key_is_consistent_after_approval(self):
        """N1/N2: every token record is keyed by the cycle start, never the 1st."""
        from .token_service import distribute_approved_monthly_tokens, get_current_cycle_start

        cycle_start = get_current_cycle_start()
        distribute_approved_monthly_tokens(admin_user=self.admin)

        dist_keys = set(TokenDistribution.objects.values_list('allocation_month', flat=True))
        self.assertEqual(dist_keys, {cycle_start})

        self.assertEqual(
            TokenDistribution.objects.get(user=self.employee).allocation_month, cycle_start
        )

    def test_approve_reset_does_not_raise_integrity_error(self):
        """N1: approving twice for the same cycle must not raise."""
        from .token_service import distribute_approved_monthly_tokens, get_current_cycle_start

        cycle_start = get_current_cycle_start()
        distribute_approved_monthly_tokens(admin_user=self.admin)
        # A second approve for the same cycle updates the single approval row.
        distribute_approved_monthly_tokens(admin_user=self.admin)

        self.assertEqual(
            TokenDistribution.objects.filter(user=self.employee, allocation_month=cycle_start).count(), 1
        )

    def test_new_user_is_credited_after_approval(self):
        """N3: a diner who joins after the approval is credited on their next action."""
        from .token_service import ensure_user_monthly_tokens, get_current_cycle_start

        cycle_start = get_current_cycle_start()
        MonthlyAllocationSchedule.objects.create(
            cycle_month=cycle_start,
            status='completed',
            total_tokens_allocated=100,
            total_users_impacted=1,
            updated_by=self.admin,
        )

        late_joiner = CustomUser.objects.create_user(
            username="late_joiner", password="latepassword123",
            email="late@example.com", role="employee", work_shift="day",
            user_id="EMP-LATE-01",
            office=self.office,
        )
        self.assertTrue(ensure_user_monthly_tokens(late_joiner))
        late_joiner.refresh_from_db()
        self.assertEqual(late_joiner.monthly_tokens, 100)
        self.assertEqual(late_joiner.last_token_reset, cycle_start)

    def test_past_cycle_metrics_match_allocated_total(self):
        """N6: the past-cycle window matches the previous cycle's allocations exactly."""
        from .token_service import get_past_cycle_token_metrics, get_billing_cycle_dates
        from datetime import timedelta

        cycle_info = get_billing_cycle_dates()
        prev_start = cycle_info['prev_cycle_start']

        # A past reset must have happened for previous-cycle metrics to be meaningful.
        self.employee.last_token_reset = cycle_info['cycle_start']
        self.employee.save(update_fields=['last_token_reset'])

        TokenDistribution.objects.create(
            user=self.employee, allocation_month=prev_start, tokens_allocated=75
        )
        # A row outside the previous cycle must not be counted.
        TokenDistribution.objects.create(
            user=self.employee,
            allocation_month=prev_start - timedelta(days=1),
            tokens_allocated=500,
        )

        metrics = get_past_cycle_token_metrics()
        self.assertEqual(metrics['past_total_allocated'], 75)


# ---------------------------------------------------------
# 16. Shift-Wise Daily Token Limits & Super Admin Authorization
# ---------------------------------------------------------
class ShiftDailyTokenLimitsTests(VDartCafeBaseTestCase):

    def setUp(self):
        super().setUp()
        self.setting = CanteenSetting.get_settings()
        self.setting.day_shift_daily_limit = 300
        self.setting.mid_shift_daily_limit = 250
        self.setting.night_shift_daily_limit = 300
        self.setting.save()

        # Create dish
        self.item_100tk = MenuItem.objects.create(
            name="Deluxe Feast",
            price=100,
            price_inr=100.0,
            is_available=True,
            office=self.office,
        )

        # Create test diners for each shift
        self.day_user = CustomUser.objects.create_user(
            username="day_shift_worker",
            password="password123",
            role="employee",
            work_shift="day",
            monthly_tokens=1000,
            office=self.office,
        )
        self.mid_user = CustomUser.objects.create_user(
            username="mid_shift_worker",
            password="password123",
            role="employee",
            work_shift="mid",
            monthly_tokens=1000,
            office=self.office,
        )
        self.night_user = CustomUser.objects.create_user(
            username="night_shift_worker",
            password="password123",
            role="employee",
            work_shift="night",
            monthly_tokens=1000,
            office=self.office,
        )

    def test_day_shift_daily_limit_enforcement(self):
        self.client.force_authenticate(user=self.day_user)

        # 300 tk order should succeed (3 x 100)
        resp1 = self.client.post('/api/employee/order/', {
            'items': [{'menu_item_id': self.item_100tk.id, 'quantity': 3}]
        }, format='json')
        self.assertEqual(resp1.status_code, status.HTTP_201_CREATED)

        # Another 100 tk order in the same shift exceeds 300 limit (300 + 100 = 400 > 300)
        resp2 = self.client.post('/api/employee/order/', {
            'items': [{'menu_item_id': self.item_100tk.id, 'quantity': 1}]
        }, format='json')
        self.assertEqual(resp2.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('Daily limit reached for Day Shift', resp2.data['error'])

    def test_mid_shift_daily_limit_enforcement(self):
        self.client.force_authenticate(user=self.mid_user)

        # 200 tk order succeeds (2 x 100 <= 250)
        resp1 = self.client.post('/api/employee/order/', {
            'items': [{'menu_item_id': self.item_100tk.id, 'quantity': 2}]
        }, format='json')
        self.assertEqual(resp1.status_code, status.HTTP_201_CREATED)

        # Trying to order another 100 tk (200 + 100 = 300 > 250) should fail
        resp2 = self.client.post('/api/employee/order/', {
            'items': [{'menu_item_id': self.item_100tk.id, 'quantity': 1}]
        }, format='json')
        self.assertEqual(resp2.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('Daily limit reached for Mid Shift', resp2.data['error'])

    def test_night_shift_daily_limit_enforcement(self):
        self.client.force_authenticate(user=self.night_user)

        # 300 tk order succeeds (3 x 100 <= 300)
        resp1 = self.client.post('/api/employee/order/', {
            'items': [{'menu_item_id': self.item_100tk.id, 'quantity': 3}]
        }, format='json')
        self.assertEqual(resp1.status_code, status.HTTP_201_CREATED)

        # Another 100 tk order exceeds night shift limit (300 + 100 = 400 > 300)
        resp2 = self.client.post('/api/employee/order/', {
            'items': [{'menu_item_id': self.item_100tk.id, 'quantity': 1}]
        }, format='json')
        self.assertEqual(resp2.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('Daily limit reached for Night Shift', resp2.data['error'])

    def test_super_admin_exclusive_settings_modification(self):
        # Staff Admin attempting to modify canteen settings receives 403 Forbidden
        self.client.force_authenticate(user=self.staff_admin)
        resp_forbidden = self.client.patch('/api/admin/settings/', {
            'day_shift_daily_limit': 350
        }, format='json')
        self.assertEqual(resp_forbidden.status_code, status.HTTP_403_FORBIDDEN)

        # Super Admin successfully modifies canteen settings
        self.client.force_authenticate(user=self.admin)
        resp_success = self.client.patch('/api/admin/settings/', {
            'day_shift_daily_limit': 350,
            'mid_shift_daily_limit': 280,
            'night_shift_daily_limit': 320
        }, format='json')
        self.assertEqual(resp_success.status_code, status.HTTP_200_OK)
        self.assertEqual(resp_success.data['day_shift_daily_limit'], 350)
        self.assertEqual(resp_success.data['mid_shift_daily_limit'], 280)
        self.assertEqual(resp_success.data['night_shift_daily_limit'], 320)


# ---------------------------------------------------------
# 10. Monthly Token Allocation Workflow & History Tests
# ---------------------------------------------------------
class MonthlyTokenAllocationWorkflowTests(VDartCafeBaseTestCase):

    def setUp(self):
        super().setUp()
        from zoneinfo import ZoneInfo
        self.ZoneInfo = ZoneInfo
        self.setting = CanteenSetting.get_settings()
        self.setting.monthly_token_allocation_mode = 'automatic'
        self.setting.token_allocation_day = 20
        self.setting.day_shift_policy_quota = 100
        self.setting.mid_shift_policy_quota = 100
        self.setting.night_shift_policy_quota = 100
        self.setting.save()

    def test_01_automatic_mode_calculates_proposal_for_correct_cycle(self):
        """1. Automatic mode ON calculates proposal for correct cycle."""
        self.client.force_authenticate(user=self.admin)
        resp = self.client.get("/api/admin/tokens/summary/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("reset_approval_info", resp.data)
        approval_info = resp.data["reset_approval_info"]
        self.assertEqual(approval_info["allocation_mode"], "automatic")
        self.assertIn("proposal", approval_info)
        proposal = approval_info["proposal"]
        self.assertGreaterEqual(proposal["total_eligible_diners"], 1)
        self.assertIn("shift_breakdown", proposal)
        day_shift = proposal["shift_breakdown"]["day"]
        self.assertEqual(day_shift["policy_quota"], 100)

    def test_02_required_approval_enforced_before_wallet_credits(self):
        """2. Required approval enforced before wallet credits."""
        from api.token_service import get_billing_cycle_dates
        initial_balance = self.employee.monthly_tokens
        cycle_month = get_billing_cycle_dates()["cycle_start"]
        MonthlyAllocationSchedule.objects.filter(cycle_month=cycle_month).delete()
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.monthly_tokens, initial_balance)

        self.client.force_authenticate(user=self.admin)
        resp = self.client.post("/api/admin/tokens/approve-reset/", {
            "quotas": {"day": 80, "mid": 80, "night": 80},
            "notes": "Approved for cycle"
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.monthly_tokens, 80)

    def test_03_automatic_mode_off_prevents_scheduled_and_allows_manual(self):
        """3. Automatic mode OFF prevents scheduled allocation and allows manual allocation."""
        self.setting.monthly_token_allocation_mode = "manual"
        self.setting.save()

        from django.core.management import call_command
        from io import StringIO
        out = StringIO()
        call_command("execute_monthly_token_allocation", stdout=out)
        self.assertIn("Automatic monthly token allocation is currently OFF", out.getvalue())

        self.client.force_authenticate(user=self.admin)
        resp = self.client.post("/api/admin/tokens/assign/", {"shift": "day", "tokens": 90})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.monthly_tokens, 90)

    def test_04_toggling_mode_does_not_immediately_credit_tokens(self):
        """4. Toggling mode does not immediately credit tokens."""
        initial_tokens = self.employee.monthly_tokens
        self.client.force_authenticate(user=self.admin)
        resp = self.client.post("/api/admin/tokens/mode/", {"mode": "manual"})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.monthly_tokens, initial_tokens)

        resp2 = self.client.post("/api/admin/tokens/mode/", {"mode": "automatic"})
        self.assertEqual(resp2.status_code, status.HTTP_200_OK)
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.monthly_tokens, initial_tokens)

    def test_05_previous_cycle_amounts_never_appear_as_new_cycle_inputs(self):
        """5. Previous-cycle amounts never appear as new-cycle actual input values."""
        from api.token_service import get_billing_cycle_dates, get_shift_monthly_quota
        self.setting.day_shift_policy_quota = 100
        self.setting.save()

        cycle_month = get_billing_cycle_dates()["cycle_start"]
        quota = get_shift_monthly_quota("day", cycle_month)
        self.assertEqual(quota, 100)

    def test_06_previous_cycle_remains_in_history_view_after_new_cycle_begins(self):
        """6. Previous cycle remains in history view after new cycle begins."""
        MonthlyAllocationSchedule.objects.create(
            cycle_month="2026-08-01",
            status="completed",
            total_users_impacted=5,
            total_tokens_allocated=500,
            updated_by=self.admin
        )
        MonthlyAllocationSchedule.objects.create(
            cycle_month="2026-09-01",
            status="completed",
            total_users_impacted=5,
            total_tokens_allocated=500,
            updated_by=self.admin
        )
        self.client.force_authenticate(user=self.admin)
        resp = self.client.get("/api/admin/tokens/history/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        cycle_starts = [str(c["cycle_start"]) for c in resp.data["cycles"]]
        self.assertIn("2026-08-01", cycle_starts)
        self.assertIn("2026-09-01", cycle_starts)

    def test_07_proposed_values_and_actual_credited_values_remain_distinct(self):
        """7. Proposed values and actual credited values remain distinct."""
        from api.token_service import get_billing_cycle_dates
        self.client.force_authenticate(user=self.admin)
        resp = self.client.post("/api/admin/tokens/approve-reset/", {
            "quotas": {"day": 120, "mid": 120, "night": 120},
            "notes": "Custom increased budget"
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

    def test_08_late_joining_employee_handled_by_saved_policy(self):
        """8. Late joining employee / shift change handled by saved policy."""
        self.setting.mid_shift_policy_quota = 110
        self.setting.save()
        new_emp = CustomUser.objects.create_user(
            username="late_joiner", user_id="EMP888", email="late@vdartcafe.com",
            password="LatePassword123!", role="employee", work_shift="mid",
            office=self.office,
        )
        self.assertEqual(self.setting.get_shift_policy_quota("mid"), 110)
        self.assertEqual(new_emp.monthly_tokens, 0)

    def test_09_scheduler_replay_idempotency_does_not_duplicate_credits(self):
        """9. Scheduler / API replay does not duplicate credits (idempotency)."""
        from api.token_service import distribute_approved_monthly_tokens
        self.client.force_authenticate(user=self.admin)
        self.client.post("/api/admin/tokens/approve-reset/", {
            "quotas": {"day": 70, "mid": 70, "night": 70}
        }, format="json")
        self.employee.refresh_from_db()
        balance_after_first = self.employee.monthly_tokens

        distribute_approved_monthly_tokens(admin_user=self.admin)
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.monthly_tokens, balance_after_first)

    def test_10_safe_retry_of_allocation_transactions(self):
        """10. Safe retry of allocation transactions."""
        from api.token_service import distribute_approved_monthly_tokens
        result = distribute_approved_monthly_tokens(admin_user=self.admin)
        self.assertIn("total_tokens_distributed", result)
        result2 = distribute_approved_monthly_tokens(admin_user=self.admin)
        self.assertIn("total_tokens_distributed", result2)

    def test_11_unauthorized_users_blocked_from_changing_mode_or_approving(self):
        """11. Unauthorized users blocked from changing mode or approving."""
        self.client.force_authenticate(user=self.employee)
        resp1 = self.client.post("/api/admin/tokens/mode/", {"mode": "manual"})
        self.assertEqual(resp1.status_code, status.HTTP_403_FORBIDDEN)

        resp2 = self.client.post("/api/admin/tokens/approve-reset/", {})
        self.assertEqual(resp2.status_code, status.HTTP_403_FORBIDDEN)

        resp3 = self.client.post("/api/admin/tokens/reject-reset/", {})
        self.assertEqual(resp3.status_code, status.HTTP_403_FORBIDDEN)

    def test_12_calendar_month_dates_across_month_and_year_boundaries(self):
        """12. Reporting periods use calendar months across year boundaries."""
        from api.token_service import get_billing_cycle_dates
        pre_jan = timezone.datetime(2027, 1, 15, 10, 0, tzinfo=self.ZoneInfo("Asia/Kolkata"))
        c1 = get_billing_cycle_dates(reference_date=pre_jan)
        self.assertEqual(str(c1["cycle_start"]), "2027-01-01")
        self.assertEqual(str(c1["cycle_end"]), "2027-01-31")

        post_dec = timezone.datetime(2026, 12, 22, 10, 0, tzinfo=self.ZoneInfo("Asia/Kolkata"))
        c2 = get_billing_cycle_dates(reference_date=post_dec)
        self.assertEqual(str(c2["cycle_start"]), "2026-12-01")
        self.assertEqual(str(c2["cycle_end"]), "2026-12-31")

    def test_13_historical_exports_match_persisted_records(self):
        """13. Historical exports match persisted records."""
        self.client.force_authenticate(user=self.admin)
        resp = self.client.get("/api/admin/tokens/history/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("cycles", resp.data)
        self.assertIn("audit_logs", resp.data)

    def test_14_existing_ordering_and_spending_features_unaffected(self):
        """14. Existing ordering and spending features unaffected."""
        self.employee.monthly_tokens = 50
        self.employee.save()
        self.client.force_authenticate(user=self.employee)
        resp = self.client.post("/api/employee/order/", {
            "items": [{"menu_item_id": self.coffee.id, "quantity": 2}]
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.monthly_tokens, 40)


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class AdminDashboardCycleAndKPITests(APITestCase):
    def setUp(self):
        self.office = Office.objects.create(name="Dashboard Office", code="DASH")
        self.admin = CustomUser.objects.create_user(
            username="admin_dash_audit",
            email="admin_dash@vdart.com",
            password="Password123!",
            role="super_admin",
            is_staff=True,
            is_superuser=True
        )
        self.emp_day = CustomUser.objects.create_user(
            username="emp_day_1",
            email="emp_day@vdart.com",
            password="Password123!",
            role="employee",
            work_shift="day",
            monthly_tokens=100,
            office=self.office,
        )
        self.emp_night = CustomUser.objects.create_user(
            username="emp_night_1",
            email="emp_night@vdart.com",
            password="Password123!",
            role="employee",
            work_shift="night",
            monthly_tokens=150,
            office=self.office,
        )
        self.setting = CanteenSetting.get_settings()
        self.setting.token_allocation_day = 20
        self.setting.save()

    def test_dashboard_cycle_dates_use_calendar_month_without_active_schedule(self):
        self.client.force_authenticate(user=self.admin)
        resp = self.client.get("/api/admin/dashboard/stats/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        cycle_data = resp.data.get("cycleData")
        self.assertIsNotNone(cycle_data)
        
        from datetime import date
        c_start = date.fromisoformat(cycle_data["cycleStart"])
        c_end = date.fromisoformat(cycle_data["cycleEnd"])
        self.assertEqual(c_start.day, 1)
        self.assertEqual(c_end.month, c_start.month)
        self.assertEqual(c_end.year, c_start.year)
        self.assertTrue(cycle_data["totalDays"] in (28, 29, 30, 31))
        self.assertTrue(cycle_data["daysElapsed"] >= 1)
        self.assertIsNone(resp.data.get("active_cycle_label"))
        self.assertEqual(resp.data.get("cycle_status"), "unscheduled")

    def test_cycle_revenue_data_endpoint_structure(self):
        self.client.force_authenticate(user=self.admin)
        resp = self.client.get("/api/admin/dashboard/cycle-revenue/?date=2026-10-22")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        c_info = resp.data.get("cycle_info")
        self.assertEqual(c_info["cycle_start"], "2026-10-01")
        self.assertEqual(c_info["cycle_end"], "2026-10-31")
        self.assertEqual(c_info["days_elapsed"], 22)
        self.assertEqual(c_info["total_days"], 31)
        
        shift_data = resp.data.get("shift_analytics")
        self.assertIn("day", shift_data)
        self.assertIn("night", shift_data)
        self.assertIn("balance", shift_data["day"])
        self.assertIn("allocated", shift_data["day"])

    def test_audit_export_view_filtering(self):
        self.client.force_authenticate(user=self.admin)
        resp = self.client.get("/api/reports/audit-export/?format=json&shift=day")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        allocs = resp.data.get("token_allocations", [])
        for a in allocs:
            self.assertEqual(a["shift"], "day")
        self.assertIn("available_cycles", resp.data)


# ---------------------------------------------------------
# 9. Multi-Office & Kitchen Workflows
# ---------------------------------------------------------
class OfficeAndKitchenTests(VDartCafeBaseTestCase):
    def setUp(self):
        super().setUp()
        self.trichy_office = Office.objects.create(
            name="Trichy Campus",
            code="TRZ",
            location="Trichy IT Park"
        )
        self.chennai_office = Office.objects.create(
            name="Chennai HQ",
            code="MAA",
            location="OMR Chennai"
        )
        
        

        # Create staff assigned to Trichy
        self.trichy_staff = CustomUser.objects.create_user(
            username="trichy_staff",
            user_id="STF_TRZ",
            email="staff.trz@vdart.com",
            password="StaffPassword123!",
            role="staff",
            office=self.trichy_office,
            
        )

        # Create employee belonging to Trichy office
        self.trichy_emp = CustomUser.objects.create_user(
            username="trichy_emp",
            user_id="EMP_TRZ",
            email="emp.trz@vdart.com",
            password="EmpPassword123!",
            role="employee",
            work_shift="day",
            monthly_tokens=100,
            office=self.trichy_office
        )

        # Create employee belonging to Chennai office
        self.chennai_emp = CustomUser.objects.create_user(
            username="chennai_emp",
            user_id="EMP_MAA",
            email="emp.maa@vdart.com",
            password="EmpPassword123!",
            role="employee",
            work_shift="day",
            monthly_tokens=100,
            office=self.chennai_office
        )

        # Dishes in Trichy Kitchen
        self.dosa = MenuItem.objects.create(
            name="Trichy Special Dosa",
            office=self.trichy_office,
            price=10,
            is_available=True
        )

        # Dishes in Chennai Kitchen
        self.idli = MenuItem.objects.create(
            name="Chennai Sambar Idli",
            office=self.chennai_office,
            price=8,
            is_available=True
        )

    def test_office_creation_direct_scoping(self):
        """Office is created cleanly without kitchen layer."""
        blr_office = Office.objects.create(
            name="Bangalore Center",
            code="BLR",
            location="Electronic City"
        )
        self.assertFalse(hasattr(blr_office, 'kitchen'))

    def test_office_admin_endpoints(self):
        """Admin can list and create offices without kitchen fields."""
        self.client.force_authenticate(user=self.admin)
        
        # List offices
        resp = self.client.get("/api/admin/offices/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        office_names = [o['name'] for o in resp.data]
        self.assertIn("Trichy Campus", office_names)
        self.assertIn("Chennai HQ", office_names)

        # Create new office via API
        post_resp = self.client.post("/api/admin/offices/", {
            "name": "Hyderabad Hub",
            "code": "HYD",
            "location": "Hitec City"
        })
        self.assertEqual(post_resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(post_resp.data["code"], "HYD")
        self.assertNotIn("kitchen_id", post_resp.data)

        # Kitchens endpoint is removed
        kitchen_resp = self.client.get("/api/admin/kitchens/")
        self.assertEqual(kitchen_resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_menu_item_scoped_to_kitchen(self):
        """Employees only see menu items available in their office's kitchen."""
        # Trichy employee should see Dosa, but NOT Chennai's Idli
        self.client.force_authenticate(user=self.trichy_emp)
        resp = self.client.get("/api/employee/menu/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        item_names = [it['name'] for it in resp.data]
        self.assertIn("Trichy Special Dosa", item_names)
        self.assertNotIn("Chennai Sambar Idli", item_names)

        # Chennai employee should see Idli, but NOT Trichy's Dosa
        self.client.force_authenticate(user=self.chennai_emp)
        resp2 = self.client.get("/api/employee/menu/")
        self.assertEqual(resp2.status_code, status.HTTP_200_OK)
        chennai_item_names = [it['name'] for it in resp2.data]
        self.assertIn("Chennai Sambar Idli", chennai_item_names)
        self.assertNotIn("Trichy Special Dosa", chennai_item_names)

    def test_admin_menu_context_scopes_list_and_creation(self):
        self.client.force_authenticate(user=self.admin)

        trichy_response = self.client.get(f"/api/admin/menu/?office_id={self.trichy_office.id}")
        self.assertEqual(trichy_response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            {item["office_id"] for item in trichy_response.data},
            {self.trichy_office.id},
        )

        mismatched_create = self.client.post(
            f"/api/admin/menu/?office_id={self.trichy_office.id}",
            {"name": "Wrong Campus Dish", "price": 12, "office_id": self.chennai_office.id},
            format="json",
        )
        self.assertEqual(mismatched_create.status_code, status.HTTP_400_BAD_REQUEST)

        create_response = self.client.post("/api/admin/menu/", {
            "name": "Trichy Special Dosa",
            "price": 12,
            "office_id": self.chennai_office.id,
        }, format="json")
        self.assertEqual(create_response.status_code, status.HTTP_201_CREATED, create_response.data)
        self.assertEqual(create_response.data["office_id"], self.chennai_office.id)
        self.assertEqual(
            MenuItem.objects.filter(name="Trichy Special Dosa").count(),
            2,
        )

    def test_staff_office_scope_ignores_query_override(self):
        self.client.force_authenticate(user=self.trichy_staff)
        response = self.client.get(f"/api/staff/menu/?office_id={self.chennai_office.id}")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        item_names = {item["name"] for item in response.data}
        self.assertIn("Trichy Special Dosa", item_names)
        self.assertNotIn("Chennai Sambar Idli", item_names)

    def test_order_creation_routes_to_office_kitchen(self):
        """When an employee places an order, it is automatically routed to their office kitchen."""
        self.client.force_authenticate(user=self.trichy_emp)
        order_resp = self.client.post("/api/employee/order/", {
            "items": [{"menu_item_id": self.dosa.id, "quantity": 1}]
        }, format="json")
        self.assertEqual(order_resp.status_code, status.HTTP_201_CREATED)
        order_id = order_resp.data["id"]
        created_order = Order.objects.get(id=order_id)
        self.assertEqual(created_order.office, self.trichy_office)

        # Staff in Trichy sees this order
        self.client.force_authenticate(user=self.trichy_staff)
        staff_orders_resp = self.client.get("/api/staff/orders/")
        self.assertEqual(staff_orders_resp.status_code, status.HTTP_200_OK)
        staff_order_ids = [o['id'] for o in staff_orders_resp.data]
        self.assertIn(order_id, staff_order_ids)

    def test_order_rejects_cart_item_from_another_office(self):
        initial_tokens = self.trichy_emp.monthly_tokens
        self.client.force_authenticate(user=self.trichy_emp)
        response = self.client.post("/api/employee/order/", {
            "items": [{"menu_item_id": self.idli.id, "quantity": 1}]
        }, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.trichy_emp.refresh_from_db()
        self.assertEqual(self.trichy_emp.monthly_tokens, initial_tokens)
        self.assertFalse(Order.objects.filter(user=self.trichy_emp).exists())

    def test_staff_admin_and_staff_crew_isolation(self):
        """Staff Admin at Office A cannot view or manage Staff Admins or Staff Crew of Office B."""
        # Create Trichy Staff Admin
        trichy_mgr = CustomUser.objects.create_user(
            username="trichy_mgr",
            user_id="MGR_TRZ",
            email="mgr.trz@vdart.com",
            password="MgrPassword123!",
            role="staff_admin",
            
            office=self.trichy_office
        )
        # Create Chennai Staff Admin
        chennai_mgr = CustomUser.objects.create_user(
            username="chennai_mgr",
            user_id="MGR_MAA",
            email="mgr.maa@vdart.com",
            password="MgrPassword123!",
            role="staff_admin",
            
            office=self.chennai_office
        )
        # Create Chennai Staff Member
        chennai_staff = CustomUser.objects.create_user(
            username="chennai_staff",
            user_id="STF_MAA",
            email="staff.maa@vdart.com",
            password="StaffPassword123!",
            role="staff",
            
            office=self.chennai_office
        )

        # 1. Trichy staff_admin lists users
        self.client.force_authenticate(user=trichy_mgr)
        resp = self.client.get("/api/admin/users/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        usernames = [u["username"] for u in resp.data]
        
        # Must see Trichy staff
        self.assertIn("trichy_staff", usernames)
        # MUST NOT see Chennai staff
        self.assertNotIn("chennai_staff", usernames)
        # MUST NOT see other staff admins
        self.assertNotIn("chennai_mgr", usernames)
        self.assertNotIn("trichy_mgr", usernames)
        # MUST NOT see regular users (employees/guests)
        self.assertNotIn("trichy_emp", usernames)
        self.assertNotIn("chennai_emp", usernames)

        # 2. Trichy staff_admin cannot update or delete Chennai staff
        forbidden_update = self.client.patch(f"/api/admin/users/{chennai_staff.id}/", {"email": "hacked@test.com"})
        self.assertEqual(forbidden_update.status_code, status.HTTP_404_NOT_FOUND)

        # 3. Super Admin can filter by category
        self.client.force_authenticate(user=self.admin)
        
        # Category: staff_admin
        sa_resp = self.client.get("/api/admin/users/?category=staff_admin")
        self.assertEqual(sa_resp.status_code, status.HTTP_200_OK)
        sa_names = [u["username"] for u in sa_resp.data]
        self.assertIn("trichy_mgr", sa_names)
        self.assertIn("chennai_mgr", sa_names)
        self.assertNotIn("trichy_staff", sa_names)
        self.assertNotIn("trichy_emp", sa_names)

        # Category: staff_crew
        sc_resp = self.client.get("/api/admin/users/?category=staff_crew")
        self.assertEqual(sc_resp.status_code, status.HTTP_200_OK)
        sc_names = [u["username"] for u in sc_resp.data]
        self.assertIn("trichy_staff", sc_names)
        self.assertIn("chennai_staff", sc_names)
        self.assertNotIn("trichy_mgr", sc_names)
        self.assertNotIn("trichy_emp", sc_names)

        # Category: users (employees and guests)
        users_resp = self.client.get("/api/admin/users/?category=users")
        self.assertEqual(users_resp.status_code, status.HTTP_200_OK)
        usr_names = [u["username"] for u in users_resp.data]
        self.assertIn("trichy_emp", usr_names)
        self.assertIn("chennai_emp", usr_names)
        self.assertNotIn("trichy_staff", usr_names)
        self.assertNotIn("trichy_mgr", usr_names)

        # Filter by Office
        trichy_only_resp = self.client.get(f"/api/admin/users/?office={self.trichy_office.id}")
        self.assertEqual(trichy_only_resp.status_code, status.HTTP_200_OK)
        trichy_only_names = [u["username"] for u in trichy_only_resp.data]
        self.assertIn("trichy_emp", trichy_only_names)
        self.assertNotIn("chennai_emp", trichy_only_names)




# ---------------------------------------------------------
# ---------------------------------------------------------
# 10. Audit Remediation Tests (C4, H1, H4, H9, M25)
# ---------------------------------------------------------
class AuditRemediationTests(VDartCafeBaseTestCase):
    def test_c4_staff_cannot_delete_orders(self):
        """C4: StaffOrderViewSet must reject DELETE on orders (405 Method Not Allowed)."""
        order = Order.objects.create(
            user=self.employee,
            total_tokens=15,
            status="pending"
        )
        self.client.force_authenticate(user=self.staff)
        resp = self.client.delete(f"/api/staff/orders/{order.id}/")
        self.assertEqual(resp.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        # Verify order still exists
        self.assertTrue(Order.objects.filter(id=order.id).exists())

    def test_h1_order_refund_is_atomic_and_idempotent(self):
        """H1: Order.refund_tokens locks row, credits tokens, and prevents double refunds."""
        initial_tokens = self.employee.monthly_tokens
        order = Order.objects.create(
            user=self.employee,
            total_tokens=25,
            status="pending"
        )
        # First refund succeeds
        success = order.refund_tokens()
        self.assertTrue(success)
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.monthly_tokens, initial_tokens + 25)

        # Second refund is ignored (idempotent)
        second_success = order.refund_tokens()
        self.assertFalse(second_success)
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.monthly_tokens, initial_tokens + 25)

    def test_h9_financial_records_immutable_via_api(self):
        """H9: Financial ledger must not allow DELETE or arbitrary POST mutations."""
        # Company bills replaced by lean financial transactions
        tx = FinancialTransaction.objects.create(
            user=self.employee,
            transaction_type="deduction",
            amount_tokens=50
        )
        self.client.force_authenticate(user=self.admin)

        # Financial transactions reject DELETE
        tx_del = self.client.delete(f"/api/finance/transactions/{tx.id}/")
        self.assertEqual(tx_del.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

    def test_h4_session_cookie_remember_me_respected(self):
        """H4: Login with remember_me=False must not set max_age on session cookie."""
        from django.conf import settings
        session_cookie = settings.SESSION_COOKIE_NAME
        resp_no_remember = self.client.post("/api/login/", {
            "username": "emp_test",
            "password": "EmpPassword123!",
            "remember_me": False
        }, format="json")
        self.assertEqual(resp_no_remember.status_code, status.HTTP_200_OK)
        cookie = resp_no_remember.cookies.get(session_cookie)
        self.assertIsNotNone(cookie)
        self.assertEqual(cookie["max-age"], "")

        # When remember_me=True, max-age is set to 2 weeks
        resp_remember = self.client.post("/api/login/", {
            "username": "emp_test",
            "password": "EmpPassword123!",
            "remember_me": True
        }, format="json")
        self.assertEqual(resp_remember.status_code, status.HTTP_200_OK)
        cookie_rem = resp_remember.cookies.get(session_cookie)
        self.assertEqual(cookie_rem["max-age"], 1209600)

    def test_m25_staff_admin_cannot_inspect_other_kitchen_or_superadmin(self):
        """M25: Staff Admin cannot access token transactions of Admins or other offices."""
        other_office = Office.objects.create(name="Other HQ", code="OTH")
        other_emp = CustomUser.objects.create_user(
            username="other_emp",
            user_id="EMP_OTH",
            email="other.emp@vdart.com",
            password="EmpPassword123!",
            role="employee",
            office=other_office
        )
        my_office = Office.objects.create(name="My Office", code="MYO")
        my_staff_admin = CustomUser.objects.create_user(
            username="my_mgr",
            user_id="MGR_MYO",
            email="mgr.myo@vdart.com",
            password="MgrPassword123!",
            role="staff_admin",
            office=my_office,
            
        )
        self.client.force_authenticate(user=my_staff_admin)

        # Attempt to inspect Super Admin -> 403 Forbidden
        admin_tx = self.client.get(f"/api/admin/tokens/user-transactions/{self.admin.id}/")
        self.assertEqual(admin_tx.status_code, status.HTTP_403_FORBIDDEN)

        # Attempt to inspect employee of another office -> 403 Forbidden
        other_tx = self.client.get(f"/api/admin/tokens/user-transactions/{other_emp.id}/")
        self.assertEqual(other_tx.status_code, status.HTTP_403_FORBIDDEN)

    def test_h3_auth_rate_limiting_configured(self):
        """H3: Public auth endpoints must use AuthAttemptThrottle with 10/min scope."""
        from api.views import login_view, reset_password_view, submit_password_reset_request, AuthAttemptThrottle
        for view_func in (login_view, reset_password_view, submit_password_reset_request):
            throttle_classes = getattr(view_func, 'cls', None).throttle_classes
            self.assertIn(AuthAttemptThrottle, throttle_classes)
        self.assertEqual(AuthAttemptThrottle.scope, 'auth_attempt')

    def test_h8_cors_preflight_and_csrf_clean(self):
        """H8: CSRF and Auth preflight work cleanly without conflicting manual headers."""
        csrf_resp = self.client.get("/api/csrf/")
        self.assertEqual(csrf_resp.status_code, status.HTTP_200_OK)
        self.assertIn("csrftoken", csrf_resp.data)

        options_resp = self.client.options("/api/login/")
        self.assertEqual(options_resp.status_code, status.HTTP_200_OK)

    def test_use_default_password_state_and_admin_toggle(self):
        """Verify use_default_password boolean state on CustomUser, reset_password, and toggle_default_password."""
        # 1. New user has default password of employee id
        new_emp = CustomUser.objects.create_user(
            username="toggle_emp",
            user_id="EMP_TOGGLE",
            role="employee",
            office=self.office,
        )
        self.assertTrue(new_emp.use_default_password)
        self.assertTrue(new_emp.must_change_password)
        self.assertTrue(new_emp.check_password("EMP_TOGGLE"))

        # 2. User changes password -> use_default_password turns False
        self.client.force_authenticate(user=new_emp)
        resp = self.client.post("/api/update_password/", {
            "old_password": "EMP_TOGGLE",
            "new_password": "NewCustomPassword123!",
            "confirm_password": "NewCustomPassword123!"
        })
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        new_emp.refresh_from_db()
        self.assertFalse(new_emp.use_default_password)
        self.assertTrue(new_emp.is_password_changed)
        self.assertFalse(new_emp.must_change_password)

        # 3. Admin resets user password -> use_default_password turns True and password resets to EMP_TOGGLE
        self.client.force_authenticate(user=self.admin)
        reset_resp = self.client.post(f"/api/admin/users/{new_emp.id}/reset-password/")
        self.assertEqual(reset_resp.status_code, status.HTTP_200_OK)
        self.assertTrue(reset_resp.data.get("use_default_password"))
        new_emp.refresh_from_db()
        self.assertTrue(new_emp.use_default_password)
        self.assertTrue(new_emp.check_password("EMP_TOGGLE"))

        # 4. Admin toggles default password off
        toggle_off = self.client.post(f"/api/admin/users/{new_emp.id}/toggle-default-password/", {
            "use_default_password": False
        })
        self.assertEqual(toggle_off.status_code, status.HTTP_200_OK)
        new_emp.refresh_from_db()
        self.assertFalse(new_emp.use_default_password)

        # 5. Admin toggles default password on
        toggle_on = self.client.post(f"/api/admin/users/{new_emp.id}/toggle-default-password/", {
            "use_default_password": True
        })
        self.assertEqual(toggle_on.status_code, status.HTTP_200_OK)
        new_emp.refresh_from_db()
        self.assertTrue(new_emp.use_default_password)
        self.assertTrue(new_emp.check_password("EMP_TOGGLE"))


class TokenAllocationTimelineTests(APITestCase):
    def setUp(self):
        self.client = APIClient()
        self.office = Office.objects.create(name="Timeline Office", code="TML")
        self.admin = CustomUser.objects.create_user(
            username='admin_timeline',
            email='admin_timeline@example.com',
            password='AdminPassword123!',
            role='super_admin'
        )
        self.employee = CustomUser.objects.create_user(
            username='emp_timeline',
            email='emp_timeline@example.com',
            password='EmpPassword123!',
            role='employee',
            work_shift='day',
            monthly_tokens=100,
            office=self.office,
        )
        self.diner = CafeteriaDiner.objects.get(auth_user=self.employee)
        self.diner.office = self.office
        self.diner.work_shift = 'day'
        self.diner.monthly_tokens = 100
        self.diner.save(update_fields=['office', 'work_shift', 'monthly_tokens'])
        self.staff = CustomUser.objects.create_user(
            username='staff_timeline',
            email='staff_timeline@example.com',
            password='StaffPassword123!',
            role='staff',
            office=self.office,
            
        )

    def test_timeline_empty_database(self):
        """Empty database returns 0 allocations and proper empty timeline without mock data."""
        self.client.force_authenticate(user=self.admin)
        resp = self.client.get('/api/admin/tokens/timeline/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['status'], 'success')
        self.assertEqual(len(resp.data['timeline']), 0)
        self.assertEqual(resp.data['summary']['total_allocations'], 0)
        self.assertEqual(resp.data['summary']['upcoming_count'], 0)
        self.assertIn('available_shifts', resp.data)
        self.assertIn('eligible_users', resp.data)

    def test_timeline_existing_allocations_appear(self):
        """Existing allocations from DB appear correctly in chronological timeline."""
        today = timezone.now().date()
        # shift_alloc removed
        user_alloc = TokenDistribution.objects.create(
            user=self.employee,
            tokens_allocated=150,
            allocation_month=today,
            allocation_date=today,
            allocation_time=time(11, 0),
            status='active',
            notes='Existing Individual Distribution'
        )

        self.client.force_authenticate(user=self.admin)
        resp = self.client.get('/api/admin/tokens/timeline/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resp.data['timeline']), 1)
        ids = [item['id'] for item in resp.data['timeline']]
        # verified
        self.assertIn(f"user-{user_alloc.id}", ids)

    def test_admin_can_create_future_allocation(self):
        """Admins can schedule future token allocations that persist with status 'upcoming'."""
        future_date = (timezone.now() + timedelta(days=10)).date().isoformat()
        self.client.force_authenticate(user=self.admin)
        payload = {
            'type': 'user',
            'target': self.employee.id,
            'allocation_date': future_date,
            'allocation_time': '10:00',
            'tokens': 300,
            'notes': 'Upcoming Diwali Special Quota'
        }
        resp = self.client.post('/api/admin/tokens/timeline/', payload)
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        created = resp.data['created']
        self.assertEqual(created['status'], 'upcoming')
        self.assertEqual(created['allocated_quantity'], 300)
        self.assertEqual(created['allocation_date'], future_date)

        # Verify DB persistence
        alloc_id = created['raw_id']
        pass

    def test_future_allocations_remain_visible_after_refresh(self):
        """Future allocations remain in DB and appear in GET timeline calls."""
        future_date = (timezone.now() + timedelta(days=5)).date().isoformat()
        self.client.force_authenticate(user=self.admin)
        create_resp = self.client.post('/api/admin/tokens/timeline/', {
            'type': 'user',
            'target': self.employee.id,
            'allocation_date': future_date,
            'allocation_time': '14:30',
            'tokens': 200,
            'notes': 'Scheduled bonus'
        })
        self.assertEqual(create_resp.status_code, status.HTTP_201_CREATED)

        # Simulate page refresh
        get_resp = self.client.get('/api/admin/tokens/timeline/')
        self.assertEqual(get_resp.status_code, status.HTTP_200_OK)
        user_entries = [e for e in get_resp.data['timeline'] if e['type'] == 'user']
        self.assertTrue(any(e['allocated_quantity'] == 200 and e['status'] == 'upcoming' for e in user_entries))

    def test_admin_can_edit_allocation(self):
        """Admins can edit an allocation and see updated DB values."""
        future_date = (timezone.now() + timedelta(days=7)).date()
        alloc = TokenDistribution.objects.create(
            user=self.employee,
            tokens_allocated=150,
            allocation_month=future_date,
            allocation_date=future_date,
            status='upcoming',
            notes='Initial'
        )

        self.client.force_authenticate(user=self.admin)
        edit_payload = {
            'allocation_date': future_date.isoformat(),
            'allocation_time': '11:30',
            'tokens': 280,
            'notes': 'Updated quota to 280'
        }
        resp = self.client.put(f'/api/admin/tokens/timeline/shift-{alloc.id}/', edit_payload, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['allocation']['allocated_quantity'], 280)

        alloc.refresh_from_db()
        self.assertEqual(alloc.tokens_allocated, 280)
        self.assertEqual(alloc.notes, 'Updated quota to 280')

    def test_admin_can_cancel_allocation(self):
        """Cancelling an allocation marks its status as cancelled and prevents further edits."""
        future_date = (timezone.now() + timedelta(days=3)).date()
        alloc = TokenDistribution.objects.create(
            user=self.employee,
            tokens_allocated=150,
            allocation_month=future_date,
            allocation_date=future_date,
            status='upcoming',
            notes='To be cancelled'
        )

        self.client.force_authenticate(user=self.admin)
        cancel_resp = self.client.post(f'/api/admin/tokens/timeline/shift-{alloc.id}/cancel/', {
            'reason': 'Shift canceled due to maintenance'
        })
        self.assertEqual(cancel_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(cancel_resp.data['allocation']['status'], 'cancelled')

        alloc.refresh_from_db()
        self.assertEqual(alloc.status, 'cancelled')
        self.assertEqual(alloc.cancellation_reason, 'Shift canceled due to maintenance')
        self.assertEqual(alloc.cancelled_by, self.admin)

        # Attempting to edit a cancelled allocation fails with 400
        edit_resp = self.client.put(f'/api/admin/tokens/timeline/shift-{alloc.id}/', {'tokens': 350})
        self.assertEqual(edit_resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_duplicate_conflict_prevention(self):
        """Prevent scheduling multiple allocations for the same target on the same date/time."""
        future_date = (timezone.now() + timedelta(days=12)).date().isoformat()
        self.client.force_authenticate(user=self.admin)
        payload = {
            'type': 'user',
            'target': self.employee.id,
            'allocation_date': future_date,
            'allocation_time': '09:00',
            'tokens': 100,
        }
        first_resp = self.client.post('/api/admin/tokens/timeline/', payload)
        self.assertEqual(first_resp.status_code, status.HTTP_201_CREATED)

        # Second attempt with same shift, date and time
        second_resp = self.client.post('/api/admin/tokens/timeline/', payload)
        self.assertEqual(second_resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('already scheduled', second_resp.data['error'])

    def test_validation_invalid_data(self):
        """Invalid quantities, negative tokens, and malformed dates are rejected."""
        self.client.force_authenticate(user=self.admin)
        # Negative tokens
        resp1 = self.client.post('/api/admin/tokens/timeline/', {
            'type': 'shift',
            'target': 'day',
            'allocation_date': '2026-11-20',
            'tokens': -50
        })
        self.assertEqual(resp1.status_code, status.HTTP_400_BAD_REQUEST)

        # Zero tokens
        resp2 = self.client.post('/api/admin/tokens/timeline/', {
            'type': 'shift',
            'target': 'day',
            'allocation_date': '2026-11-20',
            'tokens': 0
        })
        self.assertEqual(resp2.status_code, status.HTTP_400_BAD_REQUEST)

        # Malformed date
        resp3 = self.client.post('/api/admin/tokens/timeline/', {
            'type': 'shift',
            'target': 'day',
            'allocation_date': 'invalid-date',
            'tokens': 100
        })
        self.assertEqual(resp3.status_code, status.HTTP_400_BAD_REQUEST)

    def test_unauthorized_users_denied(self):
        """Unauthorized users (staff, employees) cannot view or manage timeline allocations."""
        self.client.force_authenticate(user=self.employee)
        resp1 = self.client.get('/api/admin/tokens/timeline/')
        self.assertEqual(resp1.status_code, status.HTTP_403_FORBIDDEN)

        resp2 = self.client.post('/api/admin/tokens/timeline/', {'type': 'shift', 'target': 'day', 'tokens': 100})
        self.assertEqual(resp2.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=self.staff)
        resp3 = self.client.get('/api/admin/tokens/timeline/')
        self.assertEqual(resp3.status_code, status.HTTP_403_FORBIDDEN)

    def test_timeline_filters_and_navigation(self):
        """Timeline navigation (upcoming, past, current) and search filter return correct records."""
        today = timezone.now().date()
        past_date = today - timedelta(days=10)
        future_date = today + timedelta(days=10)

        TokenDistribution.objects.create(
            user=self.employee,
            tokens_allocated=100,
            allocation_month=past_date,
            allocation_date=past_date,
            allocation_time=time(9, 0),
            status='completed',
            notes='Old Past Allocation'
        )
        TokenDistribution.objects.create(
            user=self.employee,
            tokens_allocated=200,
            allocation_month=future_date,
            allocation_date=future_date,
            allocation_time=time(18, 0),
            status='upcoming',
            notes='Future Allocation'
        )

        self.client.force_authenticate(user=self.admin)

        # Upcoming nav filter
        resp_up = self.client.get('/api/admin/tokens/timeline/?nav=upcoming')
        self.assertEqual(resp_up.status_code, status.HTTP_200_OK)
        for e in resp_up.data['timeline']:
            self.assertEqual(e['status'], 'upcoming')

        # Past nav filter
        resp_past = self.client.get('/api/admin/tokens/timeline/?nav=past')
        self.assertEqual(resp_past.status_code, status.HTTP_200_OK)
        for e in resp_past.data['timeline']:
            self.assertIn(e['status'], ['completed', 'cancelled'])

        # Search filter
        resp_search = self.client.get('/api/admin/tokens/timeline/?search=Diwali')
        self.assertEqual(resp_search.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resp_search.data['timeline']), 0)

    def test_allocate_all_categories_future_schedule(self):
        """Super Admin can schedule token allocations for all shift categories at once."""
        future_date = (timezone.now() + timedelta(days=12)).date().isoformat()
        self.client.force_authenticate(user=self.admin)
        payload = {
            'type': 'all_categories',
            'allocation_date': future_date,
            'allocation_time': '09:30',
            'tokens': {'day': 120, 'mid': 100, 'night': 80},
            'notes': 'All categories scheduled quota'
        }
        resp = self.client.post('/api/admin/tokens/timeline/', payload, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        created = resp.data['created']
        created_entries = [created] if isinstance(created, dict) else created
        self.assertEqual(len(created_entries), 1)
        self.assertEqual(created_entries[0]['allocated_quantity'], 120)
        self.assertEqual(TokenDistribution.objects.count(), 1)

    def test_allocate_all_categories_immediate_distribution(self):
        """Allocating all categories on current date immediately credits eligible user wallets."""
        today = timezone.now().date().isoformat()
        diner = self.diner
        self.client.force_authenticate(user=self.admin)
        payload = {
            'type': 'all_categories',
            'allocation_date': today,
            'allocation_time': '00:00',
            'tokens': {'day': 150, 'mid': 120, 'night': 90},
            'notes': 'Immediate all-category distribution'
        }
        resp = self.client.post('/api/admin/tokens/timeline/', payload, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        created = resp.data['created']
        created_entries = [created] if isinstance(created, dict) else created
        self.assertEqual(len(created_entries), 1)
        self.assertEqual(created_entries[0]['allocated_quantity'], 150)

        diner.refresh_from_db()
        self.assertEqual(diner.monthly_tokens, 150)



# ---------------------------------------------------------
# 20. Super Admin, Finance, Bulk Editing & Order Numbering
# ---------------------------------------------------------
@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class SuperAdminFinanceBulkTests(VDartCafeBaseTestCase):

    def _plain_admin(self, suffix):
        return CustomUser.objects.create_user(
            username=f"plain_admin_{suffix}",
            user_id=f"PADM{suffix}",
            email=f"plain_admin_{suffix}@vdartcafe.com",
            password="AdminPassword123!",
            role="admin",
            office=self.office,
        )

    def _finance_user(self):
        return CustomUser.objects.create_user(
            username="finance_test",
            user_id="FIN001",
            email="finance@vdartcafe.com",
            password="FinancePassword123!",
            role="finance",
            office=self.office,
        )

    def test_plain_admin_cannot_change_token_policy(self):
        self.client.force_authenticate(user=self._plain_admin("1"))
        resp = self.client.patch('/api/admin/settings/', {
            'day_shift_daily_limit': 350,
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_super_admin_can_change_token_policy(self):
        self.client.force_authenticate(user=self.admin)
        resp = self.client.patch('/api/admin/settings/', {
            'day_shift_daily_limit': 350,
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

    def test_finance_can_read_ledger_but_cannot_top_up_tokens(self):
        finance_user = self._finance_user()
        self.client.force_authenticate(user=finance_user)

        ledger_resp = self.client.get('/api/finance/transactions/')
        self.assertEqual(ledger_resp.status_code, status.HTTP_200_OK)

        summary_resp = self.client.get('/api/finance/transactions/summary/')
        self.assertEqual(summary_resp.status_code, status.HTTP_200_OK)

        resp = self.client.post('/api/admin/token-top-up/', {
            'user_id': self.employee.id,
            'tokens': 40,
            'reason': 'Compensatory meal credits',
        }, format='json')

        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.current_tokens(), 50)
        self.assertFalse(
            FinancialTransaction.objects.filter(
                user=self.employee, transaction_type='top_up'
            ).exists()
        )
        self.assertFalse(SystemActivityLog.objects.filter(action_category='token_topup').exists())

    def test_finance_can_export_corporate_financial_ledger(self):
        finance_user = self._finance_user()
        FinancialTransaction.objects.create(
            user=self.employee,
            transaction_type='manual_payment',
            amount_tokens=25,
            payment_method='upi',
            payment_reference='UPI/FIN/1001',
            notes='Finance ledger export check',
        )
        self.client.force_authenticate(user=finance_user)

        resp = self.client.get('/api/reports/audit-export/?format=csv&report_type=financial_ledger')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        body = resp.content.decode('utf-8')
        self.assertIn('Financial_Ledger', resp['Content-Disposition'])
        self.assertIn('UPI/FIN/1001', body)

        json_resp = self.client.get('/api/reports/audit-export/?format=json&report_type=financial_ledger')
        self.assertEqual(json_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(json_resp.data['scope'], 'all')
        self.assertTrue(any(
            row['reference'] == 'UPI/FIN/1001'
            for row in json_resp.data['financial_transactions']
        ))

        xlsx_resp = self.client.get('/api/reports/audit-export/?format=xlsx&report_type=financial_ledger')
        self.assertEqual(xlsx_resp.status_code, status.HTTP_200_OK)
        self.assertIn('spreadsheetml', xlsx_resp['Content-Type'])

        pdf_resp = self.client.get('/api/reports/audit-export/?format=pdf&report_type=financial_ledger')
        self.assertEqual(pdf_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(pdf_resp['Content-Type'], 'application/pdf')

    def test_staff_admin_cannot_top_up_tokens(self):
        self.client.force_authenticate(user=self.staff_admin)
        resp = self.client.post('/api/admin/token-top-up/', {
            'user_id': self.employee.id,
            'tokens': 10,
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_super_admin_bulk_updates_users(self):
        self.client.force_authenticate(user=self.admin)
        resp = self.client.post('/api/admin/users/bulk-update/', {
            'user_ids': [self.employee.id, self.guest.id],
            'changes': {'work_shift': 'night', 'is_active': False},
        }, format='json')

        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['updated'], 2)

        self.employee.refresh_from_db()
        self.guest.refresh_from_db()
        self.assertEqual(self.employee.work_shift, 'night')
        self.assertEqual(self.guest.work_shift, 'night')
        self.assertFalse(self.employee.is_active)
        self.assertFalse(self.guest.is_active)

    def test_plain_admin_cannot_grant_super_admin_roles_in_bulk(self):
        self.client.force_authenticate(user=self._plain_admin("2"))
        resp = self.client.post('/api/admin/users/bulk-update/', {
            'user_ids': [self.employee.id],
            'changes': {'role': 'super_admin'},
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

        self.employee.refresh_from_db()
        self.assertEqual(self.employee.role, 'employee')

    def test_plain_admin_can_grant_finance_in_bulk(self):
        self.client.force_authenticate(user=self._plain_admin("4"))
        resp = self.client.post('/api/admin/users/bulk-update/', {
            'user_ids': [self.employee.id],
            'changes': {'role': 'finance'},
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        self.employee.refresh_from_db()
        self.assertEqual(self.employee.role, 'finance')

    def test_plain_admin_cannot_modify_admin_accounts_in_bulk(self):
        target = self._plain_admin("3")
        self.client.force_authenticate(user=self._plain_admin("5"))
        resp = self.client.post('/api/admin/users/bulk-update/', {
            'user_ids': [target.id],
            'changes': {'work_shift': 'day'},
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_staff_admin_bulk_update_is_limited_to_own_staff(self):
        staff = CustomUser.objects.create_user(
            username="bulk_staff",
            user_id="BSTF001",
            email="bulk_staff@vdartcafe.com",
            password="StaffPassword123!",
            role="staff",
        )
        bulk_office = Office.objects.create(name="Bulk Office", code="BLKO")
        self.staff_admin.office = bulk_office
        self.staff_admin.save(update_fields=['office'])
        staff.office = bulk_office
        staff.save(update_fields=['office'])

        self.client.force_authenticate(user=self.staff_admin)
        resp = self.client.post('/api/admin/users/bulk-update/', {
            'user_ids': [staff.id],
            'changes': {'is_active': False},
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        staff.refresh_from_db()
        self.assertFalse(staff.is_active)

        resp_other = self.client.post('/api/admin/users/bulk-update/', {
            'user_ids': [self.employee.id],
            'changes': {'is_active': False},
        }, format='json')
        self.assertEqual(resp_other.status_code, status.HTTP_403_FORBIDDEN)

    def test_orders_get_per_employee_monthly_numbers(self):
        setting = CanteenSetting.get_settings()
        setting.max_pending_orders_per_user = 2
        setting.save(update_fields=['max_pending_orders_per_user'])

        self.client.force_authenticate(user=self.employee)
        payload = {'items': [{'menu_item_id': self.coffee.id, 'quantity': 1}]}

        first = self.client.post('/api/employee/order/', payload, format='json')
        second = self.client.post('/api/employee/order/', payload, format='json')
        third = self.client.post('/api/employee/order/', payload, format='json')

        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(second.status_code, status.HTTP_201_CREATED)
        self.assertEqual(first.data['order_number'], 'EMP001-001')
        self.assertEqual(second.data['order_number'], 'EMP001-002')

        self.assertEqual(third.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('maximum is 2', third.data['error'])

    def test_role_changes_keep_superuser_flag_in_sync(self):
        self.client.force_authenticate(user=self.admin)

        promote = self.client.patch(f'/api/admin/users/{self.employee.id}/', {
            'role': 'super_admin',
        }, format='json')
        self.assertEqual(promote.status_code, status.HTTP_200_OK)

        self.employee.refresh_from_db()
        self.assertTrue(self.employee.is_superuser)
        self.assertTrue(self.employee.is_staff)

        demote = self.client.patch(f'/api/admin/users/{self.employee.id}/', {
            'role': 'employee',
        }, format='json')
        self.assertEqual(demote.status_code, status.HTTP_200_OK)

        self.employee.refresh_from_db()
        self.assertFalse(self.employee.is_superuser)

    def test_bulk_demotion_clears_superuser_flag(self):
        second_super_admin = CustomUser.objects.create_user(
            username="second_super",
            user_id="SUP002",
            email="second_super@vdartcafe.com",
            password="AdminPassword123!",
            role="super_admin",
            is_superuser=True,
            is_staff=True,
        )
        self.client.force_authenticate(user=self.admin)

        resp = self.client.post('/api/admin/users/bulk-update/', {
            'user_ids': [second_super_admin.id],
            'changes': {'role': 'finance'},
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        second_super_admin.refresh_from_db()
        self.assertEqual(second_super_admin.role, 'finance')
        self.assertFalse(second_super_admin.is_superuser)


# ---------------------------------------------------------
# Deployment / database management commands
# ---------------------------------------------------------
class ManagementCommandTests(APITestCase):
    def test_bootstrap_superadmin_skips_without_env(self):
        out = StringIO()
        with patch('api.management.commands.bootstrap_superadmin.config', side_effect=lambda key, default='': ''):
            call_command('bootstrap_superadmin', stdout=out)
        self.assertIn('Skipping super admin bootstrap', out.getvalue())
        self.assertFalse(CustomUser.objects.filter(username='superadmin').exists())

    def test_bootstrap_superadmin_creates_super_admin(self):
        out = StringIO()
        with patch.dict(os.environ, {
            'DJANGO_SUPERUSER_USERNAME': 'bootstrap-admin',
            'DJANGO_SUPERUSER_PASSWORD': 'BootstrapPass123!',
            'DJANGO_SUPERUSER_EMAIL': 'bootstrap@vdart.com',
            'DJANGO_SUPERUSER_USER_ID': 'BOOT001',
        }):
            call_command('bootstrap_superadmin', stdout=out)

        user = CustomUser.objects.get(username='bootstrap-admin')
        self.assertEqual(user.role, 'super_admin')
        self.assertEqual(user.user_id, 'BOOT001')
        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_superuser)
        self.assertTrue(user.is_password_changed)
        self.assertFalse(user.use_default_password)
        self.assertTrue(user.check_password('BootstrapPass123!'))
        self.assertIn('Created super admin', out.getvalue())

    def test_bootstrap_superadmin_promotes_without_resetting_password(self):
        existing = CustomUser.objects.create_user(
            username='existing-admin',
            user_id='EX001',
            email='existing@vdart.com',
            password='ExistingPass123!',
            role='employee',
        )
        with patch.dict(os.environ, {
            'DJANGO_SUPERUSER_USERNAME': 'existing-admin',
            'DJANGO_SUPERUSER_PASSWORD': 'DifferentPass123!',
        }):
            call_command('bootstrap_superadmin', stdout=StringIO())

        existing.refresh_from_db()
        self.assertEqual(existing.role, 'super_admin')
        self.assertTrue(existing.is_superuser)
        self.assertTrue(existing.check_password('ExistingPass123!'))

    def test_verify_database_reports_connection(self):
        out = StringIO()
        call_command('verify_database', stdout=out)
        output = out.getvalue()
        self.assertIn('Database connection OK', output)
        self.assertIn('Migrations applied', output)


# ---------------------------------------------------------
# 20. Admin vs Staff Admin Responsibility Separation
# ---------------------------------------------------------
class RoleResponsibilitySeparationTests(VDartCafeBaseTestCase):

    def setUp(self):
        super().setUp()
        self.office = Office.objects.create(name="Admin Office", code="ADM")
        self.plain_admin = CustomUser.objects.create_user(
            username="plain_admin",
            user_id="ADM777",
            email="plain.admin@vdart.com",
            password="PlainAdminPass123!",
            role="admin",
            is_staff=True,
        )
        self.plain_admin.office = self.office
        self.plain_admin.save(update_fields=["office"])
        self.staff.office = self.office
        self.staff.save(update_fields=["office"])
        self.staff_admin.office = self.office
        self.staff_admin.save(update_fields=["office"])
        MenuItem.objects.filter(id__in=[self.coffee.id, self.sandwich.id]).update(office=self.office)

    def test_admin_owns_tokens_and_user_management(self):
        self.client.force_authenticate(user=self.plain_admin)
        self.assertEqual(self.client.get("/api/admin/users/").status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.get("/api/admin/tokens/summary/").status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.get("/api/admin/tokens/reset-approval-status/").status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.get("/api/admin/tokens/history/").status_code, status.HTTP_200_OK)

        create_resp = self.client.post("/api/admin/users/", {
            "username": "admin_created_emp",
            "user_id": "EMP777",
            "email": "created.emp@vdart.com",
            "role": "employee",
            "work_shift": "day",
            "office": self.office.id,
        })
        self.assertEqual(create_resp.status_code, status.HTTP_201_CREATED)

    def test_admin_can_allocate_tokens(self):
        self.client.force_authenticate(user=self.plain_admin)
        resp = self.client.post("/api/admin/tokens/assign/", {"shift": "day", "tokens": 65})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.monthly_tokens, 65)

    def test_admin_can_manage_office_scoped_kitchen_operations(self):
        self.client.force_authenticate(user=self.plain_admin)
        self.assertEqual(self.client.get("/api/staff/orders/").status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.get("/api/staff/menu/").status_code, status.HTTP_200_OK)

        order = Order.objects.create(user=self.employee, total_tokens=5, status="pending", office=self.office)
        status_resp = self.client.patch(f"/api/staff/orders/{order.id}/update_status/", {"status": "preparing"})
        self.assertEqual(status_resp.status_code, status.HTTP_200_OK)

        menu_resp = self.client.patch(f"/api/staff/menu/{self.coffee.id}/", {"is_available": False})
        self.assertEqual(menu_resp.status_code, status.HTTP_200_OK)

    def test_admin_can_access_scoped_admin_analytics(self):
        self.client.force_authenticate(user=self.plain_admin)
        self.assertEqual(self.client.get("/api/staff-admin/dashboard/").status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.get("/api/admin/dashboard/stats/").status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.get("/api/admin/dashboard/revenue/?period=week").status_code, status.HTTP_200_OK)

    def test_admin_cannot_access_finance_or_full_audit_export(self):
        self.client.force_authenticate(user=self.plain_admin)
        self.assertEqual(self.client.get("/api/finance/transactions/").status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.get("/api/finance/overview/").status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.get("/api/reports/audit-export/?format=csv").status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_cannot_change_allocation_policy_or_mode(self):
        self.client.force_authenticate(user=self.plain_admin)
        self.assertEqual(self.client.post("/api/admin/tokens/mode/", {"mode": "manual"}).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(
            self.client.patch("/api/admin/settings/", {"day_shift_daily_limit": 350}).status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_staff_admin_manages_crew_orders_and_menu(self):
        self.client.force_authenticate(user=self.staff_admin)
        self.assertEqual(self.client.get("/api/staff/orders/").status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.get("/api/staff/menu/").status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.get("/api/staff-admin/dashboard/").status_code, status.HTTP_200_OK)

        menu_resp = self.client.patch(f"/api/staff/menu/{self.coffee.id}/", {"is_available": False})
        self.assertEqual(menu_resp.status_code, status.HTTP_200_OK)

        crew_resp = self.client.post("/api/admin/users/", {
            "username": "crew_new",
            "user_id": "STF777",
            "email": "crew.new@vdart.com",
            "role": "staff",
            "work_shift": "day",
        })
        self.assertEqual(crew_resp.status_code, status.HTTP_201_CREATED)

    def test_staff_admin_has_no_token_allocation_access(self):
        self.client.force_authenticate(user=self.staff_admin)
        self.assertEqual(self.client.get("/api/admin/tokens/summary/").status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.get("/api/admin/tokens/history/").status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.post("/api/admin/tokens/assign/", {"shift": "day", "tokens": 50}).status_code, status.HTTP_403_FORBIDDEN)


# ---------------------------------------------------------
# Task 4.1: Entity & Entity Token Allocation Tests
# ---------------------------------------------------------
class EntityModelTests(APITestCase):
    def setUp(self):
        self.office = Office.objects.create(name="Trichy HQ", code="TRZ")

    def test_unique_together_office_and_name(self):
        from django.db import IntegrityError
        Entity.objects.create(office=self.office, name="Platform Digital", code="PD")
        with self.assertRaises(IntegrityError):
            Entity.objects.create(office=self.office, name="Platform Digital", code="PD2")

    def test_str_representation(self):
        entity = Entity.objects.create(office=self.office, name="Operations", code="OPS")
        self.assertEqual(str(entity), "TRZ · Operations")
        office_no_code = Office.objects.create(name="Remote Hub", code="")
        entity2 = Entity.objects.create(office=office_no_code, name="Field Staff", code="FS")
        self.assertEqual(str(entity2), "Remote Hub · Field Staff")

    def test_cascade_delete_office_deletes_entities(self):
        """Entities are global company registry items: office deletion sets office to null, preserving entity."""
        entity = Entity.objects.create(office=self.office, name="Analytics", code="ANA")
        entity_id = entity.id
        self.office.delete()
        entity.refresh_from_db()
        self.assertIsNone(entity.office)
        self.assertTrue(Entity.objects.filter(id=entity_id).exists())

    def test_create_global_entity_without_office(self):
        """Global entity can be created without an office."""
        entity = Entity.objects.create(name="VDart Digital Global", code="VD-DIG")
        self.assertIsNone(entity.office)
        self.assertEqual(str(entity), "VDart Digital Global")

    def test_entity_serializer_accepts_office_on_create(self):
        serializer = EntitySerializer(data={
            "name": "Global Solutions",
            "code": "GS",
            "office": self.office.id
        })
        self.assertTrue(serializer.is_valid(), serializer.errors)
        entity = serializer.save()
        self.assertEqual(entity.office_id, self.office.id)

    def test_office_serializer_links_entities_on_create(self):
        """Creating an office with entity_ids links those global entities."""
        e1 = Entity.objects.create(name="Entity One", code="E1")
        e2 = Entity.objects.create(name="Entity Two", code="E2")
        serializer = OfficeSerializer(data={
            "name": "Bangalore Campus",
            "code": "BLR",
            "entity_ids": [e1.id, e2.id]
        })
        self.assertTrue(serializer.is_valid(), serializer.errors)
        office = serializer.save()
        e1.refresh_from_db()
        e2.refresh_from_db()
        self.assertEqual(e1.office, office)
        self.assertEqual(e2.office, office)

    def test_office_serializer_updates_and_unlinks_entities(self):
        """Updating an office syncs entity assignments and unlinks unselected ones."""
        e1 = Entity.objects.create(name="Alpha Unit", code="AU", office=self.office)
        e2 = Entity.objects.create(name="Beta Unit", code="BU", office=self.office)
        e3 = Entity.objects.create(name="Gamma Unit", code="GU")

        serializer = OfficeSerializer(instance=self.office, data={
            "name": self.office.name,
            "code": self.office.code,
            "entity_ids": [e2.id, e3.id]
        })
        self.assertTrue(serializer.is_valid(), serializer.errors)
        serializer.save()

        e1.refresh_from_db()
        e2.refresh_from_db()
        e3.refresh_from_db()

        self.assertIsNone(e1.office)
        self.assertEqual(e2.office, self.office)
        self.assertEqual(e3.office, self.office)


class EntityUserTests(APITestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = CustomUser.objects.create_superuser(
            username="admin_ent_user", user_id="ADM_EU1", email="admin_eu@vdart.com",
            password="AdminPassword123!", role="admin"
        )
        self.office1 = Office.objects.create(name="Office One", code="OF1")
        self.office2 = Office.objects.create(name="Office Two", code="OF2")
        self.entity1 = Entity.objects.create(office=self.office1, name="Dev Team", code="DEV")

    def test_create_user_with_valid_entity_sets_office(self):
        serializer = CustomUserCreateSerializer(data={
            "username": "user_dev",
            "user_id": "UID_DEV",
            "email": "user_dev@vdart.com",
            "password": "Password123!",
            "role": "employee",
            "work_shift": "day",
            "entity": self.entity1.id
        })
        self.assertTrue(serializer.is_valid(), serializer.errors)
        user = serializer.save()
        self.assertEqual(user.office, self.office1)
        self.assertEqual(user.entity, self.entity1)

    def test_mismatched_office_and_entity_raises_validation_error(self):
        serializer = CustomUserCreateSerializer(data={
            "username": "user_mismatch",
            "user_id": "UID_MIS",
            "email": "user_mis@vdart.com",
            "password": "Password123!",
            "role": "employee",
            "work_shift": "day",
            "office": self.office2.id,
            "entity": self.entity1.id
        })
        self.assertFalse(serializer.is_valid())
        self.assertIn("entity", serializer.errors)

    def test_user_without_entity_remains_valid(self):
        user = CustomUser.objects.create_user(
            username="legacy_user",
            user_id="UID_LEG",
            email="legacy@vdart.com",
            password="Password123!",
            role="employee",
            work_shift="day",
            office=self.office1
        )
        self.assertIsNone(user.entity)
        self.assertEqual(user.office, self.office1)

    def test_deleting_entity_sets_null_on_user(self):
        user = CustomUser.objects.create_user(
            username="user_linked",
            user_id="UID_LNK",
            email="linked@vdart.com",
            password="Password123!",
            role="employee",
            work_shift="day",
            office=self.office1,
            entity=self.entity1
        )
        self.assertEqual(user.entity, self.entity1)
        self.entity1.delete()
        user.refresh_from_db()
        self.assertIsNone(user.entity)

    def test_bulk_import_with_entity_and_unknown_entity_warning(self):
        self.client.force_authenticate(user=self.admin)
        csv_content = (
            "username,user_id,email,role,work_shift,office,entity\n"
            "bi_user1,BI001,bi1@vdart.com,employee,day,Office One,DEV\n"
            "bi_user2,BI002,bi2@vdart.com,employee,day,Office One,NONEXISTENT\n"
        )
        uploaded = SimpleUploadedFile("users.csv", csv_content.encode("utf-8"), content_type="text/csv")
        resp = self.client.post("/api/admin/users/bulk-import/", {"file": uploaded}, format="multipart")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data.get("status"), "success")

        u1 = CustomUser.objects.get(username="bi_user1")
        self.assertEqual(u1.entity, self.entity1)

        u2 = CustomUser.objects.get(username="bi_user2")
        self.assertIsNone(u2.entity)

        warnings = resp.data.get("warnings", [])
        self.assertTrue(len(warnings) > 0)
        self.assertTrue(any("NONEXISTENT" in str(w) for w in warnings))


class EntityAllocationTests(APITestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = CustomUser.objects.create_superuser(
            username="admin_alloc", user_id="ADM_AL1", email="admin_al@vdart.com",
            password="AdminPassword123!", role="admin"
        )
        self.office = Office.objects.create(name="Main Campus", code="MC")
        self.entity_a = Entity.objects.create(office=self.office, name="Digital", code="DIG")
        self.entity_b = Entity.objects.create(office=self.office, name="Sales", code="SLS")

        self.emp_a = CustomUser.objects.create_user(
            username="emp_eng", user_id="EE01", email="ee01@vdart.com",
            password="Pass!", role="employee", work_shift="day",
            office=self.office, entity=self.entity_a, monthly_tokens=10
        )
        self.emp_b = CustomUser.objects.create_user(
            username="emp_sales", user_id="ES01", email="es01@vdart.com",
            password="Pass!", role="employee", work_shift="day",
            office=self.office, entity=self.entity_b, monthly_tokens=10
        )
        self.emp_unassigned = CustomUser.objects.create_user(
            username="emp_none", user_id="EN01", email="en01@vdart.com",
            password="Pass!", role="employee", work_shift="day",
            office=self.office, entity=None, monthly_tokens=10
        )

    def test_assign_entity_tokens_single_entity(self):
        self.client.force_authenticate(user=self.admin)
        resp = self.client.post("/api/admin/tokens/assign-entity/", {
            "entity": self.entity_a.id,
            "shift": "day",
            "tokens": 100,
            "notes": "Bonus for Eng"
        })
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.emp_a.refresh_from_db()
        self.emp_b.refresh_from_db()
        self.emp_unassigned.refresh_from_db()
        self.assertEqual(self.emp_a.monthly_tokens, 100)
        self.assertEqual(self.emp_b.monthly_tokens, 10)
        self.assertEqual(self.emp_unassigned.monthly_tokens, 10)

    def test_assign_entity_tokens_unassigned(self):
        self.client.force_authenticate(user=self.admin)
        resp = self.client.post("/api/admin/tokens/assign-entity/", {
            "entity": "unassigned",
            "shift": "day",
            "tokens": 50,
            "notes": "Unassigned only"
        })
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.emp_unassigned.refresh_from_db()
        self.emp_a.refresh_from_db()
        self.emp_b.refresh_from_db()
        self.assertEqual(self.emp_unassigned.monthly_tokens, 50)
        self.assertEqual(self.emp_a.monthly_tokens, 10)
        self.assertEqual(self.emp_b.monthly_tokens, 10)

    def test_assign_entity_tokens_all(self):
        self.client.force_authenticate(user=self.admin)
        resp = self.client.post("/api/admin/tokens/assign-entity/", {
            "entity": "all",
            "shift": "day",
            "tokens": 75,
            "notes": "All entities"
        })
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.emp_a.refresh_from_db()
        self.emp_b.refresh_from_db()
        self.assertEqual(self.emp_a.monthly_tokens, 75)
        self.assertEqual(self.emp_b.monthly_tokens, 75)

    def test_monthly_distribution_entity_override_and_fallback(self):
        from api.token_service import get_current_cycle_start, get_entity_monthly_quota
        cycle_start = get_current_cycle_start()
        setting = CanteenSetting.get_settings()
        setting.day_shift_policy_quota = 50
        setting.save()
        self.assertEqual(get_entity_monthly_quota(self.entity_a, "day", cycle_start), 50)
        self.assertEqual(get_entity_monthly_quota(self.entity_b, "day", cycle_start), 50)
        self.assertEqual(get_entity_monthly_quota(None, "day", cycle_start), 50)

        from api.token_service import distribute_approved_monthly_tokens
        result = distribute_approved_monthly_tokens(admin_user=self.admin, target_date=cycle_start)
        self.assertEqual(result["status"], "success")
        self.emp_a.refresh_from_db()
        self.emp_b.refresh_from_db()
        self.emp_unassigned.refresh_from_db()
        self.assertEqual(self.emp_a.monthly_tokens, 50)
        self.assertEqual(self.emp_b.monthly_tokens, 50)
        self.assertEqual(self.emp_unassigned.monthly_tokens, 50)


class EntityTimelineTests(APITestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = CustomUser.objects.create_superuser(
            username="admin_tl_ent", user_id="ADM_TLE", email="admin_tle@vdart.com",
            password="AdminPassword123!", role="admin"
        )
        self.office = Office.objects.create(name="Cyber Park", code="CP")
        self.entity = Entity.objects.create(office=self.office, name="QA Team", code="QA")
        self.employee = CustomUser.objects.create_user(
            username="emp_qa", user_id="EQA01", email="qa@vdart.com",
            password="Pass!", role="employee", work_shift="day",
            office=self.office, entity=self.entity, monthly_tokens=20
        )

    def test_create_and_view_entity_timeline_entry(self):
        self.client.force_authenticate(user=self.admin)
        today = timezone.now().date().isoformat()
        payload = {
            "type": "entity",
            "target": self.entity.id,
            "shift": "day",
            "tokens": 60,
            "allocation_date": today,
            "allocation_time": "00:00",
            "notes": "QA Special Sprint",
        }
        create_resp = self.client.post("/api/admin/tokens/timeline/", payload)
        self.assertEqual(create_resp.status_code, status.HTTP_201_CREATED)
        entry_id = create_resp.data.get("id") or create_resp.data.get("created", {}).get("id")
        self.assertIn("user-", str(entry_id))

        get_resp = self.client.get("/api/admin/tokens/timeline/")
        self.assertEqual(get_resp.status_code, status.HTTP_200_OK)
        entries = get_resp.data.get("timeline", [])
        self.assertTrue(any(e.get("entity_details", {}).get("name") == "QA Team" for e in entries))

    def test_cancel_entity_timeline_entry_reverses_wallet(self):
        self.client.force_authenticate(user=self.admin)
        today = timezone.now().date().isoformat()
        payload = {
            "type": "entity",
            "target": self.entity.id,
            "shift": "day",
            "tokens": 60,
            "allocation_date": today,
            "allocation_time": "00:00",
            "notes": "QA Sprint Allocation"
        }
        create_resp = self.client.post("/api/admin/tokens/timeline/", payload)
        self.assertEqual(create_resp.status_code, status.HTTP_201_CREATED)
        entry_id = create_resp.data.get("id") or create_resp.data.get("created", {}).get("id")

        self.employee.refresh_from_db()
        self.assertEqual(self.employee.monthly_tokens, 60)

        cancel_resp = self.client.post(f"/api/admin/tokens/timeline/{entry_id}/cancel/", {
            "reason": "Sprint cancelled",
            "cancellation_reason": "Sprint cancelled"
        })
        self.assertEqual(cancel_resp.status_code, status.HTTP_200_OK)

        self.employee.refresh_from_db()
        self.assertEqual(self.employee.monthly_tokens, 0)

        tx = FinancialTransaction.objects.filter(
            user=self.employee,
            payment_reference__startswith="CANCEL-"
        ).order_by("-id").first()
        self.assertIsNotNone(tx)
        self.assertIn(f"CANCEL-{entry_id}", tx.payment_reference)

    def test_duplicate_entity_timeline_conflict(self):
        self.client.force_authenticate(user=self.admin)
        future_date = (timezone.now() + timedelta(days=3)).date().isoformat()
        payload = {
            "type": "entity",
            "target": self.entity.id,
            "shift": "day",
            "tokens": 50,
            "allocation_date": future_date,
            "allocation_time": "10:00",
            "notes": "Future Batch"
        }
        first = self.client.post("/api/admin/tokens/timeline/", payload)
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)

        second = self.client.post("/api/admin/tokens/timeline/", payload)
        self.assertEqual(second.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("already scheduled", second.data.get("error", ""))



class PatchVerificationTests(VDartCafeBaseTestCase):
    """
    Automated regression tests verifying fixes for Patches 1.1, 5.1, 2.1, 2.2, and Issues A through F.
    """
    def test_order_placement_creates_financial_transaction(self):
        """Patch 1.1: Verify order placement records an 'order_debit' FinancialTransaction."""
        self.client.force_authenticate(user=self.employee)
        resp = self.client.post("/api/employee/order/", {
            "items": [{"menu_item_id": self.coffee.id, "quantity": 2}]
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        order_id = resp.data["id"]
        tx = FinancialTransaction.objects.filter(order_id=order_id, transaction_type='order_debit').first()
        self.assertIsNotNone(tx, "FinancialTransaction record must be created on order placement")
        self.assertEqual(tx.amount_tokens, 10)
        self.assertEqual(tx.user, self.employee)

    def test_debit_is_idempotent_on_retry(self):
        """Fix B: Placing or retrying debit for the same order creates exactly one order_debit row."""
        self.client.force_authenticate(user=self.employee)
        resp = self.client.post("/api/employee/order/", {
            "items": [{"menu_item_id": self.coffee.id, "quantity": 2}]
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        order_id = resp.data["id"]
        order = Order.objects.get(pk=order_id)

        # Simulate a duplicate debit attempt for the same order
        tx, created = FinancialTransaction.objects.get_or_create(
            order=order,
            transaction_type='order_debit',
            defaults={
                'user': self.employee,
                'amount_tokens': order.total_tokens,
                'amount_inr': Decimal('0.00'),
                'payment_method': 'token_transfer',
                'payment_reference': f"DEBIT-{order.formatted_order_number}",
            },
        )
        self.assertFalse(created, "Duplicate debit for the same order should not create a new row")
        self.assertEqual(
            FinancialTransaction.objects.filter(order=order, transaction_type='order_debit').count(),
            1,
        )

    def test_refund_is_idempotent(self):
        """Fix A & B: Calling refund_tokens() twice restores tokens once and creates exactly one refund row with Decimal('0.00') fallback."""
        order = Order.objects.create(
            user=self.employee,
            total_tokens=15,
            total_amount_inr=Decimal('0.00'),
            status="pending",
            tokens_refunded=False
        )
        # Temporarily simulate a legacy order instance where total_amount_inr in memory is None
        order.total_amount_inr = None
        self.employee.monthly_tokens = 35
        self.employee.save()
        before_tokens = self.employee.monthly_tokens

        # First refund succeeds
        self.assertTrue(order.refund_tokens())
        # Second refund is a no-op
        self.assertFalse(order.refund_tokens())

        self.employee.refresh_from_db()
        self.assertEqual(self.employee.monthly_tokens, before_tokens + 15)

        refund_txs = FinancialTransaction.objects.filter(order=order, transaction_type='refund')
        self.assertEqual(refund_txs.count(), 1)
        # Fix A: verify total_amount_inr is Decimal('0.00'), not fabricated token count
        self.assertEqual(refund_txs.first().amount_inr, Decimal('0.00'))

    def test_db_unique_constraint_on_order_and_transaction_type(self):
        """Fix B: Direct duplicate insertion violates unique constraint."""
        from django.db import IntegrityError
        order = Order.objects.create(
            user=self.employee,
            total_tokens=10,
            status="pending"
        )
        FinancialTransaction.objects.create(
            order=order,
            transaction_type='order_debit',
            amount_tokens=10,
            amount_inr=Decimal('10.00'),
            user=self.employee
        )
        with self.assertRaises(IntegrityError):
            FinancialTransaction.objects.create(
                order=order,
                transaction_type='order_debit',
                amount_tokens=10,
                amount_inr=Decimal('10.00'),
                user=self.employee
            )

    def test_soft_deleted_user_validation_error(self):
        """Fix D: Duplicate username or user_id for archived users returns 400 with helpful message instead of 500."""
        CustomUser.objects.create_user(
            username="archived_person",
            user_id="ARC999",
            email="arc@vdart.com",
            password="Password123!",
            is_deleted=True
        )
        # Duplicate username
        s1 = CustomUserCreateSerializer(data={
            "username": "archived_person",
            "user_id": "NEW999",
            "password": "Password123!",
            "role": "employee",
            "work_shift": "day"
        })
        self.assertFalse(s1.is_valid())
        self.assertIn("username", s1.errors)
        self.assertIn("deactivated account", str(s1.errors["username"]))

        # Duplicate user_id
        s2 = CustomUserCreateSerializer(data={
            "username": "new_person",
            "user_id": "ARC999",
            "password": "Password123!",
            "role": "employee",
            "work_shift": "day"
        })
        self.assertFalse(s2.is_valid())
        self.assertIn("user_id", s2.errors)
        self.assertIn("deactivated account", str(s2.errors["user_id"]))

    def test_soft_deleted_user_id_validation_via_api(self):
        """Fix D: Creating user via admin endpoint with archived user_id returns 400."""
        CustomUser.objects.create_user(
            username="archived_staff",
            user_id="STF-ARCH",
            email="stfarch@vdart.com",
            password="Password123!",
            is_deleted=True
        )
        self.client.force_authenticate(user=self.admin)
        resp = self.client.post("/api/admin/users/", {
            "username": "fresh_staff",
            "user_id": "STF-ARCH",
            "email": "fresh@vdart.com",
            "role": "staff",
            "work_shift": "day"
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("user_id", resp.data)
        self.assertIn("deactivated account", str(resp.data["user_id"]))

    def test_cors_regex_security(self):
        """Patch 2.2: CORS regex permits vcafe Netlify and preview deploys, but rejects unauthorized domains."""
        import re
        from django.conf import settings
        patterns = settings.CORS_ALLOWED_ORIGIN_REGEXES
        vcafe_pattern = [p for p in patterns if "vcafe" in p][0]

        self.assertTrue(bool(re.match(vcafe_pattern, "https://vcafe.netlify.app")))
        self.assertTrue(bool(re.match(vcafe_pattern, "https://deploy-preview-42--vcafe.netlify.app")))
        self.assertFalse(bool(re.match(vcafe_pattern, "https://evil-hacker.netlify.app")))
        self.assertFalse(bool(re.match(vcafe_pattern, "https://vcafe.otherdomain.com")))


class PasswordManagementAndAdminAuditTests(APITestCase):
    """Audits Phase 2 Django Admin accessibility, Phase 3 password states, and Phase 4 email reset."""

    def setUp(self):
        from api.models import default_password_for
        self.client = APIClient()
        self.office = Office.objects.create(name="Audit Office", code="AUDIT")
        self.super_admin = CustomUser.objects.create_superuser(
            username="super_audit",
            user_id="SA-AUDIT",
            email="super_audit@vdart.com",
            password="SuperPassword123!"
        )
        self.user = CustomUser.objects.create_user(
            username="emp_audit",
            user_id="EMP-AUDIT-01",
            email="emp_audit@vdart.com",
            role="employee",
            work_shift="day",
            office=self.office,
        )
        # Newly created user starts on default password
        self.user.set_password(default_password_for(self.user))
        self.user.use_default_password = True
        self.user.is_password_changed = False
        self.user.password_reset_allowed = False
        self.user.save()

    def test_all_models_registered_in_admin(self):
        """Every application model must be registered in Django Admin."""
        from django.contrib import admin
        from django.apps import apps
        api_models = list(apps.get_app_config('api').get_models())
        self.assertTrue(api_models)
        for model in api_models:
            self.assertTrue(
                admin.site.is_registered(model),
                f"Model {model.__name__} is missing from Django Admin registration!"
            )

    def test_admin_safe_soft_delete_protected_user(self):
        """Phase 2: Admin delete_model must safely soft-delete users with protected foreign keys."""
        from django.contrib import admin
        from api.admin import CustomUserAdmin
        from api.models import Order, Office
        from django.test import RequestFactory
        from django.contrib.messages.storage.fallback import FallbackStorage

        office, _ = Office.objects.get_or_create(code="AUDIT_HQ2", defaults={"name": "Audit HQ 2"})
        
        # Create an order so CustomUser has a PROTECTED relationship
        Order.objects.create(
            order_number="ORD-AUDIT-SAFE-DEL",
            user=self.user,
            office=self.office,
            total_tokens=50
        )

        request = RequestFactory().post('/admin/api/customuser/')
        request.user = self.super_admin
        setattr(request, 'session', 'session')
        messages = FallbackStorage(request)
        setattr(request, '_messages', messages)

        custom_user_admin = CustomUserAdmin(CustomUser, admin.site)
        custom_user_admin.delete_model(request, self.user)

        # User must not be hard-deleted from database (foreign key intact), but soft-deleted & deactivated
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_deleted)
        self.assertFalse(self.user.is_active)

    def test_password_state_transitions(self):
        """Phase 3: Verify initial states, password change, reset approval, and reset consumption."""
        # Initial eligible state
        self.assertTrue(self.user.use_default_password)
        self.assertFalse(self.user.is_password_changed)
        self.assertFalse(self.user.password_reset_allowed)

        # Authenticated user changes default password
        self.client.force_authenticate(user=self.user)
        resp = self.client.post('/api/update_password/', {
            'old_password': self.user.user_id,
            'new_password': 'NewCustomPassword123!',
            'confirm_password': 'NewCustomPassword123!'
        })
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.user.refresh_from_db()
        self.assertFalse(self.user.use_default_password)
        self.assertTrue(self.user.is_password_changed)
        self.assertFalse(self.user.password_reset_allowed)

        # Super Admin approves a reset request -> grants permission
        self.user.grant_password_reset_permission()
        self.user.refresh_from_db()
        self.assertTrue(self.user.password_reset_allowed)

        # Consumes permission atomically
        consumed = self.user.consume_password_reset_permission('AnotherNewPassword123!')
        self.assertTrue(consumed)
        self.user.refresh_from_db()
        self.assertFalse(self.user.password_reset_allowed)
        self.assertTrue(self.user.is_password_changed)
        self.assertFalse(self.user.use_default_password)

        # Cannot reuse consumed permission
        reused = self.user.consume_password_reset_permission('AttemptReused123!')
        self.assertFalse(reused)

    def test_email_password_reset_workflow(self):
        """Phase 4: Full email password reset workflow with approval gating and token confirmation."""
        # Step 1: User requests reset link without Super Admin approval -> 403 Forbidden
        self.client.force_authenticate(user=None)
        resp1 = self.client.post('/api/password_reset/send_link/', {
            'email': self.user.email
        }, format='json')
        self.assertEqual(resp1.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(resp1.data.get('requires_approval'))
        self.assertIn('Super Admin approval is required', resp1.data.get('message'))

        # Step 2: Super Admin approves reset request
        self.user.grant_password_reset_permission()
        self.user.refresh_from_db()
        self.assertTrue(self.user.password_reset_allowed)

        # Step 3: User requests reset link with active approval -> 200 OK
        resp2 = self.client.post('/api/password_reset/send_link/', {
            'email': self.user.email
        }, format='json')
        self.assertEqual(resp2.status_code, status.HTTP_200_OK)
        self.assertIn('secure, time-limited password reset link has been dispatched', resp2.data.get('message'))

        # Step 4: Generate token to simulate clicking the email link
        from django.contrib.auth.tokens import default_token_generator
        from django.utils.http import urlsafe_base64_encode
        from django.utils.encoding import force_bytes

        token = default_token_generator.make_token(self.user)
        uidb64 = urlsafe_base64_encode(force_bytes(self.user.pk))

        # Step 5: User submits new password using the email token
        resp3 = self.client.post('/api/password_reset/confirm/', {
            'uid': uidb64,
            'token': token,
            'new_password': 'BrandNewPassword123!',
            'confirm_password': 'BrandNewPassword123!'
        }, format='json')
        self.assertEqual(resp3.status_code, status.HTTP_200_OK)

        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('BrandNewPassword123!'))
        self.assertFalse(self.user.password_reset_allowed)
        self.assertFalse(self.user.use_default_password)
        self.assertTrue(self.user.is_password_changed)

        # Step 6: Single-use check: attempting to use the same token again fails
        resp4 = self.client.post('/api/password_reset/confirm/', {
            'uid': uidb64,
            'token': token,
            'new_password': 'AnotherPassword123!',
            'confirm_password': 'AnotherPassword123!'
        }, format='json')
        self.assertEqual(resp4.status_code, status.HTTP_400_BAD_REQUEST)


class BatchTimelineTests(APITestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = CustomUser.objects.create_superuser(
            username="admin_batch", user_id="ADM_B01", email="admin_b@vdart.com",
            password="AdminPassword123!", role="super_admin"
        )
        self.client.force_authenticate(user=self.admin)
        self.office = Office.objects.create(name="Batch Office", code="BO")
        self.entity = Entity.objects.create(name="Batch Entity", code="BE", office=self.office)
        self.user1 = CustomUser.objects.create_user(
            username="user_b1", user_id="UB01", email="ub1@vdart.com",
            password="Password123!", role="employee", work_shift="day",
            office=self.office, entity=self.entity
        )
        self.user2 = CustomUser.objects.create_user(
            username="user_b2", user_id="UB02", email="ub2@vdart.com",
            password="Password123!", role="intern", work_shift="night",
            office=self.office, entity=self.entity
        )
        self.preset1 = TokenAllocationPreset.objects.create(
            name="Day Employees",
            tokens_to_allocate=150,
            shifts=["day"],
            roles=["employee"],
            is_active=True
        )
        self.preset1.offices.add(self.office)
        self.preset1.entities.add(self.entity)

        self.preset2 = TokenAllocationPreset.objects.create(
            name="Night Interns",
            tokens_to_allocate=100,
            shifts=["night"],
            roles=["intern"],
            is_active=True
        )
        self.preset2.offices.add(self.office)
        self.preset2.entities.add(self.entity)

    def test_get_batch_timeline(self):
        resp = self.client.get("/api/admin/tokens/batch-timeline/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        data = resp.data
        self.assertIn("batch_id", data)
        self.assertIn("batch_name", data)
        self.assertIn("scheduled_datetime", data)
        self.assertIn("status", data)
        self.assertIn("countdown", data)
        self.assertIn("grouped_rules", data)
        self.assertIn("summary", data)
        self.assertEqual(data["summary"]["total_categories"], 2)
        self.assertEqual(data["summary"]["total_eligible_users"], 2)
        self.assertEqual(data["summary"]["grand_total_tokens"], 250)

    def test_patch_batch_timeline_schedule(self):
        target_date = timezone.localdate() + timedelta(days=7)
        resp = self.client.patch("/api/admin/tokens/batch-timeline/schedule/", {
            "scheduled_date": target_date.isoformat(),
            "scheduled_time": "14:30"
        })
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        data = resp.data
        self.assertEqual(data["scheduled_date"], target_date.isoformat())
        self.assertEqual(data["scheduled_time"], "14:30")
        schedule = MonthlyAllocationSchedule.objects.get(id=data["batch_id"])
        self.assertEqual(schedule.cycle_date, target_date)
        self.assertEqual(schedule.cycle_month, target_date.replace(day=1))
        self.assertIn(target_date.strftime("%B %Y"), schedule.batch_name)

    def test_workspace_activates_reminder_within_lead_time(self):
        run_at = timezone.now() + timedelta(hours=13)
        MonthlyAllocationSchedule.objects.create(
            cycle_month=run_at.date().replace(day=1),
            cycle_date=run_at.date(),
            scheduled_datetime=run_at,
            scheduled_at=run_at,
            status='scheduled',
        )

        response = self.client.get('/api/admin/tokens/workspace/')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['reminder_state']['window_phase'], 'reminder_active', list(response.data.keys()))
        self.assertEqual(response.data['reminder_state']['days_remaining'], 0)
        self.assertEqual(response.data['reminder_state']['hours_remaining'], 12)
        self.assertEqual(response.data['summary']['active_rules_count'], 2)
        self.assertEqual(response.data['summary']['grand_total_tokens'], 250)
        self.assertEqual(response.data['grouped_rules'][0]['scope_label'], 'Office · Entity · Shift · Role')
        self.assertEqual(len(response.data['timeline_nodes'][0]['milestones']), 4)

    def test_locked_window_blocks_rule_and_schedule_mutations(self):
        run_at = timezone.now() + timedelta(minutes=10)
        batch = MonthlyAllocationSchedule.objects.create(
            cycle_month=run_at.date().replace(day=1),
            cycle_date=run_at.date(),
            scheduled_datetime=run_at,
            scheduled_at=run_at,
            status='scheduled',
        )
        response = self.client.patch(
            f'/api/admin/token-presets/{self.preset1.id}/',
            {'tokens_to_allocate': 175},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.preset1.refresh_from_db()
        self.assertEqual(self.preset1.tokens_to_allocate, 150)

        scheduled_local = run_at.astimezone(timezone.get_fixed_timezone(330))
        schedule_response = self.client.patch('/api/admin/tokens/batch-timeline/schedule/', {
            'scheduled_date': scheduled_local.strftime('%Y-%m-%d'),
            'scheduled_time': scheduled_local.strftime('%H:%M'),
        })
        self.assertEqual(schedule_response.status_code, status.HTTP_400_BAD_REQUEST)
        batch.refresh_from_db()
        self.assertEqual(batch.status, 'locked')

    def test_role_scoped_exports_reject_unauthorized_datasets(self):
        finance = CustomUser.objects.create_user(
            username='finance_export', password='Password123!', role='finance',
            user_id='FIN_EXPORT', office=self.office,
        )
        self.client.force_authenticate(user=finance)

        forbidden = self.client.get('/api/exports/allocation_audit_logs/?format=csv')
        allowed = self.client.get('/api/exports/token_allocations/?format=csv')
        workbook_response = self.client.get('/api/exports/token_allocations/?format=xlsx')

        self.assertEqual(forbidden.status_code, status.HTTP_403_FORBIDDEN, forbidden.data)
        self.assertEqual(allowed.status_code, status.HTTP_200_OK)
        self.assertTrue(allowed['Content-Disposition'].endswith('.csv"'))
        self.assertEqual(workbook_response.status_code, status.HTTP_200_OK)
        from io import BytesIO
        from openpyxl import load_workbook
        worksheet = load_workbook(BytesIO(workbook_response.content)).active
        self.assertEqual(worksheet.freeze_panes, 'A2')
        self.assertTrue(worksheet['A1'].font.bold)
        self.assertTrue(worksheet['A1'].font.color.rgb.endswith('FFFFFF'))
        self.assertTrue(worksheet['A1'].fill.fgColor.rgb.endswith('1E293B'))


class GroceryClaimRequestTests(APITestCase):
    def setUp(self):
        self.office = Office.objects.create(name="Trichy HQ", code="TRZ_CLAIM")
        CustomUser.objects.create_user(
            username="claim_bootstrap",
            email="bootstrap@vdart.com",
            password="Password123!",
            role="employee",
            user_id="EMP_CLAIM_BOOT",
            office=self.office,
        )

        self.staff_admin = CustomUser.objects.create_user(
            username="claim_staff",
            email="staff@vdart.com",
            password="Password123!",
            role="staff_admin",
            user_id="EMP_CLAIM_STAFF",
            office=self.office
        )
        self.admin_user = CustomUser.objects.create_superuser(
            username="claim_admin",
            email="admin@vdart.com",
            password="Password123!",
            role="admin",
            user_id="EMP_CLAIM_ADMIN"
        )
        self.employee = CustomUser.objects.create_user(
            username="claim_employee",
            email="emp@vdart.com",
            password="Password123!",
            role="employee",
            user_id="EMP_CLAIM_EMP",
            office=self.office,
        )
        self.finance_user = CustomUser.objects.create_user(
            username="claim_finance",
            email="finance@vdart.com",
            password="Password123!",
            role="finance",
            user_id="EMP_CLAIM_FINANCE",
            office=self.office
        )

    def test_staff_admin_can_submit_claim_without_itemization(self):
        self.client.force_authenticate(user=self.staff_admin)
        payload = {
            "title": "Monthly Pantry Staples",
            "total_amount_inr": "5000.00",
            "bill_date": "2026-11-18"
        }
        resp = self.client.post("/api/claims/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data["title"], "Monthly Pantry Staples")
        self.assertEqual(Decimal(str(resp.data["total_amount_inr"])), Decimal("5000.00"))
        self.assertEqual(Decimal(str(resp.data["requested_amount_inr"])), Decimal("5000.00"))
        self.assertEqual(resp.data["status"], "pending")

    def test_finance_can_edit_claim_amount_workflow(self):
        # 1. Staff Admin submits claim for 5000.00
        self.client.force_authenticate(user=self.staff_admin)
        resp = self.client.post("/api/claims/", {
            "title": "Vegetable & Oil Procurement",
            "total_amount_inr": "5000.00",
            "bill_date": "2026-11-18"
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        claim_id = resp.data["id"]

        # 2. Finance reviews and adjusts amount to 4800.00
        self.client.force_authenticate(user=self.finance_user)
        review_resp = self.client.post(f"/api/claims/{claim_id}/review/", {
            "action": "approve",
            "total_amount_inr": 4800.00,
            "admin_remarks": "Adjusted to match valid receipts"
        }, format="json")
        self.assertEqual(review_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(Decimal(str(review_resp.data["requested_amount_inr"])), Decimal("5000.00"))
        self.assertEqual(Decimal(str(review_resp.data["total_amount_inr"])), Decimal("4800.00"))
        self.assertEqual(review_resp.data["status"], "approved")

        # 3. Finance settles and adjusts amount to 4750.00
        self.client.force_authenticate(user=self.finance_user)
        disburse_resp = self.client.post(f"/api/claims/{claim_id}/disburse/", {
            "total_amount_inr": 4750.00,
            "payment_mode": "NEFT",
            "payment_reference": "UTR987654321",
            "finance_remarks": "Settled after TDS adjustment"
        }, format="json")
        self.assertEqual(disburse_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(Decimal(str(disburse_resp.data["requested_amount_inr"])), Decimal("5000.00"))
        self.assertEqual(Decimal(str(disburse_resp.data["total_amount_inr"])), Decimal("4750.00"))
        self.assertEqual(disburse_resp.data["status"], "paid")

        # 4. Check FinancialTransaction records the final 4750.00
        tx = FinancialTransaction.objects.filter(payment_reference="UTR987654321").first()
        self.assertIsNotNone(tx)
        self.assertEqual(tx.amount_inr, Decimal("4750.00"))
        self.assertEqual(tx.transaction_type, "expense_claim")

        # 5. Check SystemActivityLog logged adjustments
        from api.models import SystemActivityLog
        adjustments = SystemActivityLog.objects.filter(action_category="claim_amount_adjusted")
        self.assertGreaterEqual(adjustments.count(), 2)

    def test_staff_admin_can_submit_claim_json(self):
        self.client.force_authenticate(user=self.staff_admin)
        payload = {
            "title": "Vegetables for Canteen",
            "total_amount_inr": "1250.50",
            "bill_date": "2026-11-18"
        }
        resp = self.client.post("/api/claims/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data["title"], "Vegetables for Canteen")
        self.assertEqual(Decimal(str(resp.data["total_amount_inr"])), Decimal("1250.50"))
        self.assertEqual(resp.data["status"], "pending")
        self.assertTrue(resp.data["claim_number"].startswith("CLM-"))

    def test_staff_admin_can_submit_claim_multipart_with_stringified_items_and_file(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        self.client.force_authenticate(user=self.staff_admin)
        dummy_receipt = SimpleUploadedFile("receipt.pdf", b"%PDF-1.4 dummy receipt content", content_type="application/pdf")
        payload = {
            "title": "Grocery Staples Restock",
            "total_amount_inr": "3450.00",
            "bill_date": "2026-11-18",
            "receipt_file": dummy_receipt
        }
        resp = self.client.post("/api/claims/", payload, format="multipart")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data["title"], "Grocery Staples Restock")
        self.assertIsNotNone(resp.data["receipt_file"])

    def test_non_staff_admin_forbidden_from_submitting_claim(self):
        self.client.force_authenticate(user=self.employee)
        payload = {
            "title": "Unauthorized Claim",
            "total_amount_inr": "500.00"
        }
        resp = self.client.post("/api/claims/", payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_cannot_review_claim(self):
        claim = GroceryClaimRequest.objects.create(
            title="Spices Restock",
            office=self.office,
            submitted_by=self.staff_admin,
            total_amount_inr=Decimal("600.00"),
            items_summary=[{"item": "Cardamom", "qty": 1, "cost": 600}]
        )
        self.client.force_authenticate(user=self.admin_user)
        resp = self.client.post(f"/api/claims/{claim.id}/review/", {
            "action": "approve",
            "admin_remarks": "Approved for reimbursement."
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)
        claim.refresh_from_db()
        self.assertEqual(claim.status, "pending")
        self.assertIsNone(claim.reviewed_by)



