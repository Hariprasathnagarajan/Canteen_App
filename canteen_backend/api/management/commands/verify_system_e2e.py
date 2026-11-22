import json
from decimal import Decimal
from datetime import timedelta
from zoneinfo import ZoneInfo
from django.core.management.base import BaseCommand
from django.core.management import call_command
from django.utils import timezone
from rest_framework.test import APIClient
from api.models import (
    Office, Entity, CustomUser, CafeteriaDiner, MenuItem, Order, OrderItem,
    TokenAllocationPreset, MonthlyAllocationSchedule, CanteenSetting,
    GroceryClaimRequest, FinancialTransaction
)


class Command(BaseCommand):
    help = "Seeds realistic multi-office test data and runs end-to-end verification tests against the database."

    def handle(self, *args, **options):
        self.stdout.write(self.style.MIGRATE_HEADING("=" * 80))
        self.stdout.write(self.style.MIGRATE_HEADING("CANTEEN SYSTEM E2E VERIFICATION & MULTI-OFFICE TEST SUITE"))
        self.stdout.write(self.style.MIGRATE_HEADING("=" * 80))

        client = APIClient()

        # ---------------------------------------------------------------------
        # 1. Seed Isolated Offices & Entities
        # ---------------------------------------------------------------------
        self.stdout.write("\n[STEP 1] Seeding Multi-Office Topologies & Entities...")
        office_try, _ = Office.objects.get_or_create(
            code="TRY",
            defaults={"name": "Trichy Campus", "location": "Trichy IT Park", "is_active": True}
        )
        office_try.name = "Trichy Campus"
        office_try.is_active = True
        office_try.save()

        office_chn, _ = Office.objects.get_or_create(
            code="CHN",
            defaults={"name": "Chennai Campus", "location": "Chennai OMR", "is_active": True}
        )
        office_chn.name = "Chennai Campus"
        office_chn.is_active = True
        office_chn.save()

        entity_digital, _ = Entity.objects.get_or_create(
            name="VDart Digital",
            defaults={"code": "DIGITAL", "office": office_try, "is_active": True}
        )
        entity_digital.office = office_try
        entity_digital.is_active = True
        entity_digital.save()

        entity_academy, _ = Entity.objects.get_or_create(
            name="VDart Academy",
            defaults={"code": "ACADEMY", "office": office_try, "is_active": True}
        )
        entity_academy.office = office_try
        entity_academy.is_active = True
        entity_academy.save()

        entity_inc, _ = Entity.objects.get_or_create(
            name="VDart Inc",
            defaults={"code": "INC", "office": office_chn, "is_active": True}
        )
        entity_inc.office = office_chn
        entity_inc.is_active = True
        entity_inc.save()

        self.stdout.write(self.style.SUCCESS(f"  + Office 1: {office_try.name} ({office_try.code}) with {entity_digital.name}, {entity_academy.name}"))
        self.stdout.write(self.style.SUCCESS(f"  + Office 2: {office_chn.name} ({office_chn.code}) with {entity_inc.name}"))

        # ---------------------------------------------------------------------
        # 2. Seed Role Accounts & Diners
        # ---------------------------------------------------------------------
        self.stdout.write("\n[STEP 2] Seeding Role Accounts & Cafeteria Diners...")
        default_pwd = "Password@123"

        def get_or_create_user(username, role, office=None, entity=None, shift="day", user_id=None):
            user = CustomUser.objects.filter(username=username).first()
            if not user:
                user = CustomUser(
                    username=username,
                    email=f"{username}@vdart.com",
                    user_id=user_id or username,
                    role=role,
                    office=office,
                    is_active=True,
                )
                if role in CustomUser.DINER_ROLES:
                    user.entity = entity
                    user.work_shift = shift
                if role == "super_admin":
                    user.is_staff = True
                    user.is_superuser = True
                elif role in ["admin", "staff_admin", "staff"]:
                    user.is_staff = True
                user.set_password(default_pwd)
                user.save()
            else:
                user.office = office
                user.role = role
                if role in CustomUser.DINER_ROLES:
                    user.entity = entity
                    user.work_shift = shift
                user.is_active = True
                user.is_deleted = False
                user.set_password(default_pwd)
                user.save()

            if role in CustomUser.DINER_ROLES:
                diner = CafeteriaDiner.objects.filter(auth_user=user).first()
                if not diner:
                    diner = CafeteriaDiner.objects.create(
                        auth_user=user,
                        diner_type=role,
                        badge_id=user_id or username,
                        office=office,
                        entity=entity,
                        work_shift=shift,
                        monthly_tokens=0,
                        is_active=True
                    )
                else:
                    diner.office = office
                    diner.entity = entity
                    diner.work_shift = shift
                    diner.monthly_tokens = 0
                    diner.is_active = True
                    diner.save()
            return user

        superadmin = get_or_create_user("superadmin", "super_admin", office=None, user_id="SA-001")
        trichy_admin = get_or_create_user("trichy_admin", "admin", office=office_try, user_id="TRY-ADM-001")
        trichy_staff_admin = get_or_create_user("trichy_staff_admin", "staff_admin", office=office_try, user_id="TRY-STA-001")
        trichy_staff = get_or_create_user("trichy_staff", "staff", office=office_try, user_id="TRY-STF-001")
        trichy_finance = get_or_create_user("trichy_finance", "finance", office=office_try, user_id="TRY-FIN-001")
        chennai_admin = get_or_create_user("chennai_admin", "admin", office=office_chn, user_id="CHN-ADM-001")

        emp_try_1 = get_or_create_user("emp_try_1", "employee", office=office_try, entity=entity_digital, shift="day", user_id="TRY-EMP-001")
        int_try_1 = get_or_create_user("int_try_1", "intern", office=office_try, entity=entity_academy, shift="day", user_id="TRY-INT-001")
        gst_try_1 = get_or_create_user("gst_try_1", "guest", office=office_try, entity=entity_digital, shift="day", user_id="TRY-GST-001")
        emp_chn_1 = get_or_create_user("emp_chn_1", "employee", office=office_chn, entity=entity_inc, shift="night", user_id="CHN-EMP-001")

        self.stdout.write(self.style.SUCCESS(f"  + Seeded superadmin, trichy_admin, trichy_staff_admin, trichy_staff, trichy_finance, chennai_admin"))
        self.stdout.write(self.style.SUCCESS(f"  + Seeded Trichy Diners: emp_try_1 (150tk), int_try_1 (100tk), gst_try_1 (60tk)"))
        self.stdout.write(self.style.SUCCESS(f"  + Seeded Chennai Diner: emp_chn_1 (night shift, untouched)"))

        # ---------------------------------------------------------------------
        # 3. Seed Office-Scoped Menus
        # ---------------------------------------------------------------------
        self.stdout.write("\n[STEP 3] Seeding Office-Scoped Menus...")
        dosa, _ = MenuItem.objects.get_or_create(
            name="Masala Dosa",
            office=office_try,
            defaults={
                "price": 30,
                "price_inr": Decimal("30.00"),
                "category": "Breakfast",
                "food_type": "veg",
                "is_veg": True,
                "is_available": True,
                "is_deleted": False,
            }
        )
        dosa.price = 30
        dosa.is_available = True
        dosa.is_deleted = False
        dosa.save()

        biryani, _ = MenuItem.objects.get_or_create(
            name="Chicken Biryani",
            office=office_try,
            defaults={
                "price": 80,
                "price_inr": Decimal("80.00"),
                "category": "Lunch",
                "food_type": "non_veg",
                "is_veg": False,
                "is_available": True,
                "is_deleted": False,
            }
        )
        biryani.price = 80
        biryani.is_available = True
        biryani.is_deleted = False
        biryani.save()

        idli, _ = MenuItem.objects.get_or_create(
            name="Idli Sambar",
            office=office_chn,
            defaults={
                "price": 25,
                "price_inr": Decimal("25.00"),
                "category": "Breakfast",
                "food_type": "veg",
                "is_veg": True,
                "is_available": True,
                "is_deleted": False,
            }
        )
        idli.price = 25
        idli.is_available = True
        idli.is_deleted = False
        idli.save()

        self.stdout.write(self.style.SUCCESS(f"  + Trichy Menu: {dosa.name} ({dosa.price} tk), {biryani.name} ({biryani.price} tk)"))
        self.stdout.write(self.style.SUCCESS(f"  + Chennai Menu: {idli.name} ({idli.price} tk)"))

        test_results = {}

        # ---------------------------------------------------------------------
        # TEST 1: Office Isolation Enforcement
        # ---------------------------------------------------------------------
        self.stdout.write("\n" + "-" * 70)
        self.stdout.write("RUNNING TEST 1: Office Isolation Enforcement")
        self.stdout.write("-" * 70)
        try:
            # Seed an order in Chennai so we can assert order isolation too
            Order.objects.filter(office=office_chn).delete()
            chn_order = Order.objects.create(
                user=emp_chn_1,
                diner=emp_chn_1.diner_profile,
                office=office_chn,
                total_tokens=25,
                total_amount_inr=Decimal("25.00"),
                status="completed"
            )
            OrderItem.objects.create(
                order=chn_order,
                menu_item=idli,
                quantity=1,
                tokens_per_item=25,
                price_inr_per_item=Decimal("25.00"),
                status="fulfilled"
            )

            client.force_authenticate(user=trichy_admin)

            # 1. Users check: passing ?office_id=<chennai_id> must be strictly ignored
            res_users = client.get(f"/api/admin/users/?office_id={office_chn.id}")
            assert res_users.status_code == 200, f"HTTP {res_users.status_code}: {res_users.data}"
            raw_users = res_users.data.get('results', res_users.data) if isinstance(res_users.data, dict) else res_users.data
            usernames = [u['username'] for u in raw_users]
            self.stdout.write(f"  [Users query with ?office_id={office_chn.id}] returned: {usernames}")
            assert "trichy_admin" in usernames or "emp_try_1" in usernames, "Expected Trichy users to be returned"
            assert "chennai_admin" not in usernames, "Chennai admin leaked across office boundaries!"
            assert "emp_chn_1" not in usernames, "Chennai diner leaked across office boundaries!"

            # 2. Menu items check: passing ?office_id=<chennai_id> must be strictly ignored
            res_menu = client.get(f"/api/admin/menu/?office_id={office_chn.id}")
            assert res_menu.status_code == 200, f"HTTP {res_menu.status_code}: {res_menu.data}"
            raw_menu = res_menu.data.get('results', res_menu.data) if isinstance(res_menu.data, dict) else res_menu.data
            menu_names = [m['name'] for m in raw_menu]
            self.stdout.write(f"  [Menu query with ?office_id={office_chn.id}] returned: {menu_names}")
            assert "Masala Dosa" in menu_names and "Chicken Biryani" in menu_names, "Trichy menu items missing"
            assert "Idli Sambar" not in menu_names, "Chennai menu item leaked across office boundaries!"

            # 3. Orders check: passing ?office_id=<chennai_id> must be strictly ignored
            res_orders = client.get(f"/api/admin/orders/?office_id={office_chn.id}")
            assert res_orders.status_code == 200, f"HTTP {res_orders.status_code}: {res_orders.data}"
            raw_orders = res_orders.data.get('results', res_orders.data) if isinstance(res_orders.data, dict) else res_orders.data
            order_ids = [o['id'] for o in raw_orders]
            self.stdout.write(f"  [Orders query with ?office_id={office_chn.id}] returned order IDs: {order_ids}")
            assert chn_order.id not in order_ids, f"Chennai order #{chn_order.id} leaked to Trichy admin!"

            test_results["Test 1 (Office Isolation)"] = "PASS"
            self.stdout.write(self.style.SUCCESS("  >>> TEST 1 RESULT: PASS"))
        except Exception as e:
            test_results["Test 1 (Office Isolation)"] = f"FAIL ({str(e)})"
            self.stdout.write(self.style.ERROR(f"  >>> TEST 1 RESULT: FAIL - {str(e)}"))

        # ---------------------------------------------------------------------
        # TEST 2: Scheduled Token Batch Distribution
        # ---------------------------------------------------------------------
        self.stdout.write("\n" + "-" * 70)
        self.stdout.write("RUNNING TEST 2: Scheduled Token Batch Distribution")
        self.stdout.write("-" * 70)
        try:
            # Reset diner tokens to 0 before testing
            for diner_user in [emp_try_1, int_try_1, gst_try_1, emp_chn_1]:
                d = diner_user.diner_profile
                d.monthly_tokens = 0
                d.save()

            rule1, _ = TokenAllocationPreset.objects.get_or_create(
                name="E2E Trichy Digital Day Employee",
                defaults={
                    "shifts": ["day"],
                    "roles": ["employee"],
                    "tokens_to_allocate": 150,
                    "priority": 10,
                    "is_active": True,
                    "created_by": trichy_admin
                }
            )
            rule1.tokens_to_allocate = 150
            rule1.shifts = ["day"]
            rule1.roles = ["employee"]
            rule1.is_active = True
            rule1.save()
            rule1.offices.set([office_try])
            rule1.entities.set([entity_digital])

            rule2, _ = TokenAllocationPreset.objects.get_or_create(
                name="E2E Trichy All Entities Day Intern",
                defaults={
                    "shifts": ["day"],
                    "roles": ["intern"],
                    "tokens_to_allocate": 100,
                    "priority": 9,
                    "is_active": True,
                    "created_by": trichy_admin
                }
            )
            rule2.tokens_to_allocate = 100
            rule2.shifts = ["day"]
            rule2.roles = ["intern"]
            rule2.is_active = True
            rule2.save()
            rule2.offices.set([office_try])
            rule2.entities.clear()  # All entities

            rule3, _ = TokenAllocationPreset.objects.get_or_create(
                name="E2E Trichy All Entities All Shifts Guest",
                defaults={
                    "shifts": [],
                    "roles": ["guest"],
                    "tokens_to_allocate": 60,
                    "priority": 8,
                    "is_active": True,
                    "created_by": trichy_admin
                }
            )
            rule3.tokens_to_allocate = 60
            rule3.shifts = []  # All shifts
            rule3.roles = ["guest"]
            rule3.is_active = True
            rule3.save()
            rule3.offices.set([office_try])
            rule3.entities.clear()  # All entities

            now_dt = timezone.now()
            schedule, _ = MonthlyAllocationSchedule.objects.get_or_create(
                batch_name="E2E Multi-Office Allocation Batch",
                office=office_try,
                defaults={
                    "cycle_date": now_dt.date(),
                    "cycle_month": now_dt.date().replace(day=1),
                    "scheduled_datetime": now_dt - timedelta(minutes=1),
                    "status": "scheduled",
                }
            )
            schedule.status = "scheduled"
            schedule.scheduled_datetime = now_dt - timedelta(minutes=1)
            schedule.office = office_try
            schedule.save()
            schedule.group_rules.set([rule1, rule2, rule3])

            self.stdout.write("  Calling 'execute_monthly_token_allocation' with heartbeat=True...")
            call_command("execute_monthly_token_allocation", heartbeat=True)

            emp_try_1.diner_profile.refresh_from_db()
            int_try_1.diner_profile.refresh_from_db()
            gst_try_1.diner_profile.refresh_from_db()
            emp_chn_1.diner_profile.refresh_from_db()

            self.stdout.write(f"  emp_try_1 tokens: {emp_try_1.diner_profile.monthly_tokens} (Expected: 150)")
            self.stdout.write(f"  int_try_1 tokens: {int_try_1.diner_profile.monthly_tokens} (Expected: 100)")
            self.stdout.write(f"  gst_try_1 tokens: {gst_try_1.diner_profile.monthly_tokens} (Expected: 60)")
            self.stdout.write(f"  emp_chn_1 tokens: {emp_chn_1.diner_profile.monthly_tokens} (Expected: 0)")

            assert emp_try_1.diner_profile.monthly_tokens == 150, f"emp_try_1 expected 150, got {emp_try_1.diner_profile.monthly_tokens}"
            assert int_try_1.diner_profile.monthly_tokens == 100, f"int_try_1 expected 100, got {int_try_1.diner_profile.monthly_tokens}"
            assert gst_try_1.diner_profile.monthly_tokens == 60, f"gst_try_1 expected 60, got {gst_try_1.diner_profile.monthly_tokens}"
            assert emp_chn_1.diner_profile.monthly_tokens == 0, f"emp_chn_1 in Chennai was unexpectedly modified: {emp_chn_1.diner_profile.monthly_tokens}"

            test_results["Test 2 (Scheduled Token Batch Distribution)"] = "PASS"
            self.stdout.write(self.style.SUCCESS("  >>> TEST 2 RESULT: PASS"))
        except Exception as e:
            test_results["Test 2 (Scheduled Token Batch Distribution)"] = f"FAIL ({str(e)})"
            self.stdout.write(self.style.ERROR(f"  >>> TEST 2 RESULT: FAIL - {str(e)}"))

        # ---------------------------------------------------------------------
        # TEST 3: Per-Day Spend Limit & Order Flow
        # ---------------------------------------------------------------------
        self.stdout.write("\n" + "-" * 70)
        self.stdout.write("RUNNING TEST 3: Per-Day Limit & Order Flow")
        self.stdout.write("-" * 70)
        try:
            # Configure 50 tk daily limit for day shift
            setting = CanteenSetting.get_settings()
            setting.day_shift_daily_limit = 50
            setting.max_orders_per_user_per_day = 10
            setting.max_pending_orders_per_user = 10
            setting.save()

            # Ensure emp_try_1 has 150 tokens and clean order slate for today
            emp_try_1.diner_profile.monthly_tokens = 150
            emp_try_1.diner_profile.save()
            Order.objects.filter(diner=emp_try_1.diner_profile).delete()

            client.force_authenticate(user=emp_try_1)

            # Order 1: 30 tk order (Masala Dosa) -> Should succeed (30 <= 50)
            res_order1 = client.post("/api/employee/order/", {
                "items": [{"menu_item_id": dosa.id, "quantity": 1}]
            }, format="json")
            self.stdout.write(f"  Order 1 (30 tk Masala Dosa) Response: {res_order1.status_code}")
            assert res_order1.status_code == 201, f"Expected 201, got {res_order1.status_code}: {res_order1.data}"

            emp_try_1.diner_profile.refresh_from_db()
            self.stdout.write(f"  emp_try_1 balance after Order 1: {emp_try_1.diner_profile.monthly_tokens} (Expected: 120)")
            assert emp_try_1.diner_profile.monthly_tokens == 120, f"Expected 120 tokens, got {emp_try_1.diner_profile.monthly_tokens}"

            # Order 2: Attempt second 30 tk order today -> Total would be 60 > 50 daily limit -> HTTP 400
            res_order2 = client.post("/api/employee/order/", {
                "items": [{"menu_item_id": dosa.id, "quantity": 1}]
            }, format="json")
            self.stdout.write(f"  Order 2 (Second 30 tk order) Response: {res_order2.status_code} - {res_order2.data}")
            assert res_order2.status_code == 400, f"Expected 400 Bad Request, got {res_order2.status_code}"
            assert "Daily limit" in str(res_order2.data) or "daily limit" in str(res_order2.data).lower(), "Expected daily limit error message"

            emp_try_1.diner_profile.refresh_from_db()
            assert emp_try_1.diner_profile.monthly_tokens == 120, f"Tokens should remain 120, got {emp_try_1.diner_profile.monthly_tokens}"

            test_results["Test 3 (Per-Day Limit & Order Flow)"] = "PASS"
            self.stdout.write(self.style.SUCCESS("  >>> TEST 3 RESULT: PASS"))
        except Exception as e:
            test_results["Test 3 (Per-Day Limit & Order Flow)"] = f"FAIL ({str(e)})"
            self.stdout.write(self.style.ERROR(f"  >>> TEST 3 RESULT: FAIL - {str(e)}"))

        # ---------------------------------------------------------------------
        # TEST 4: Ad-Hoc Top-Up & Claims Flow
        # ---------------------------------------------------------------------
        self.stdout.write("\n" + "-" * 70)
        self.stdout.write("RUNNING TEST 4: Ad-Hoc Top-Up & Claims Flow")
        self.stdout.write("-" * 70)
        try:
            # 1. Top up emp_try_1 by +50 tokens as trichy_admin
            client.force_authenticate(user=trichy_admin)
            res_topup = client.post(
                f"/api/admin/tokens/users/{emp_try_1.id}/top-up/",
                {"amount": 50, "notes": "E2E Automated Top-Up"},
                format="json"
            )
            self.stdout.write(f"  Ad-Hoc Top-Up Response: {res_topup.status_code}")
            assert res_topup.status_code in [200, 201], f"Expected 200/201, got {res_topup.status_code}: {res_topup.data}"

            emp_try_1.diner_profile.refresh_from_db()
            self.stdout.write(f"  emp_try_1 balance after +50 Top-Up: {emp_try_1.diner_profile.monthly_tokens} (Expected: 170)")
            assert emp_try_1.diner_profile.monthly_tokens == 170, f"Expected 170 tokens, got {emp_try_1.diner_profile.monthly_tokens}"

            # 2. Submit Claim under Trichy Campus as trichy_staff_admin
            client.force_authenticate(user=trichy_staff_admin)
            claim_payload = {
                "title": "Fresh Produce & Coffee Beans",
                "category": "Groceries",
                "total_amount_inr": "750.00",
                "bill_date": str(timezone.now().date()),
                "items_summary": json.dumps([{"category": "Groceries", "description": "Coffee Beans 1kg, Milk 10L"}]),
                "notes": "Weekly pantry restocking for Trichy Campus"
            }
            res_claim_sub = client.post("/api/claims/", claim_payload, format="json")
            self.stdout.write(f"  Submit Claim Response (staff_admin): {res_claim_sub.status_code}")
            assert res_claim_sub.status_code == 201, f"Expected 201, got {res_claim_sub.status_code}: {res_claim_sub.data}"
            claim_id = res_claim_sub.data["id"]

            claim_obj = GroceryClaimRequest.objects.get(pk=claim_id)
            assert claim_obj.office_id == office_try.id, f"Expected Trichy office ({office_try.id}), got {claim_obj.office_id}"
            assert claim_obj.status in ["pending", "pending_admin"], f"Expected pending status, got {claim_obj.status}"

            # 3. Assert Non-Finance Role (trichy_admin) CANNOT approve/reject claim (HTTP 403)
            client.force_authenticate(user=trichy_admin)
            res_admin_review = client.patch(f"/api/claims/{claim_id}/review/", {
                "action": "approve",
                "admin_remarks": "Attempted admin approval"
            }, format="json")
            self.stdout.write(f"  trichy_admin review attempt (Forbidden Check): {res_admin_review.status_code}")
            assert res_admin_review.status_code == 403, f"Expected 403 Forbidden for admin review, got {res_admin_review.status_code}"

            # 4. Assert Super Admin CANNOT approve claim (Finance-only workflow rule)
            client.force_authenticate(user=superadmin)
            res_super_review = client.patch(f"/api/claims/{claim_id}/review/", {
                "action": "approve",
            }, format="json")
            self.stdout.write(f"  superadmin review attempt (Forbidden Check): {res_super_review.status_code}")
            assert res_super_review.status_code == 403, f"Expected 403 Forbidden for superadmin review, got {res_super_review.status_code}"

            # 5. Finance role (trichy_finance) approves the claim
            client.force_authenticate(user=trichy_finance)
            res_fin_review = client.patch(f"/api/claims/{claim_id}/review/", {
                "action": "approve",
                "approved_amount": "750.00",
                "finance_remarks": "Approved by Trichy Campus Finance Manager"
            }, format="json")
            self.stdout.write(f"  trichy_finance Approve Claim Response: {res_fin_review.status_code}")
            assert res_fin_review.status_code == 200, f"Expected 200, got {res_fin_review.status_code}: {res_fin_review.data}"

            claim_obj.refresh_from_db()
            assert claim_obj.status == "approved", f"Expected approved status, got {claim_obj.status}"

            # 6. Assert Non-Finance Role (trichy_admin) CANNOT mark claim as paid (HTTP 403)
            client.force_authenticate(user=trichy_admin)
            res_admin_pay = client.patch(f"/api/claims/{claim_id}/mark-paid/", {
                "payment_reference": "NEFT-ILLEGAL",
                "payment_mode": "Corporate NEFT"
            }, format="json")
            self.stdout.write(f"  trichy_admin mark-paid attempt (Forbidden Check): {res_admin_pay.status_code}")
            assert res_admin_pay.status_code == 403, f"Expected 403 Forbidden for admin payout, got {res_admin_pay.status_code}"

            # 7. Finance role (trichy_finance) marks claim as paid with UTR reference
            client.force_authenticate(user=trichy_finance)
            res_fin_pay = client.patch(f"/api/claims/{claim_id}/mark-paid/", {
                "payment_reference": "NEFT-TRY-882201",
                "payment_mode": "Corporate NEFT",
                "finance_remarks": "Processed in corporate batch payout"
            }, format="json")
            self.stdout.write(f"  trichy_finance Mark Paid Response: {res_fin_pay.status_code}")
            assert res_fin_pay.status_code == 200, f"Expected 200, got {res_fin_pay.status_code}: {res_fin_pay.data}"

            claim_obj.refresh_from_db()
            assert claim_obj.status == "paid"
            assert claim_obj.payment_reference == "NEFT-TRY-882201"
            assert FinancialTransaction.objects.filter(payment_reference="NEFT-TRY-882201", transaction_type="expense_claim").exists()
            self.stdout.write(f"  Claim #{claim_obj.claim_number} is PAID by Finance (Ref: {claim_obj.payment_reference})")

            test_results["Test 4 (Ad-Hoc Top-Up & Claims Flow)"] = "PASS"
            self.stdout.write(self.style.SUCCESS("  >>> TEST 4 RESULT: PASS"))
        except Exception as e:
            test_results["Test 4 (Ad-Hoc Top-Up & Claims Flow)"] = f"FAIL ({str(e)})"
            self.stdout.write(self.style.ERROR(f"  >>> TEST 4 RESULT: FAIL - {str(e)}"))

        # ---------------------------------------------------------------------
        # Final Summary Report
        # ---------------------------------------------------------------------
        self.stdout.write("\n" + "=" * 80)
        self.stdout.write(self.style.MIGRATE_HEADING("E2E VERIFICATION SUITE FINAL RESULTS"))
        self.stdout.write("=" * 80)
        all_passed = True
        for name, outcome in test_results.items():
            status_style = self.style.SUCCESS if outcome == "PASS" else self.style.ERROR
            self.stdout.write(f"  {name.ljust(50)}: {status_style(outcome)}")
            if outcome != "PASS":
                all_passed = False

        self.stdout.write("\n" + "-" * 80)
        self.stdout.write(self.style.MIGRATE_HEADING("SEEDED TEST LOGIN CREDENTIALS"))
        self.stdout.write("-" * 80)
        credentials = [
            ("superadmin", "super_admin", "Global (All Campuses)", default_pwd),
            ("trichy_admin", "admin", "Trichy Campus (TRY)", default_pwd),
            ("trichy_staff_admin", "staff_admin", "Trichy Campus (TRY)", default_pwd),
            ("trichy_staff", "staff", "Trichy Campus (TRY)", default_pwd),
            ("trichy_finance", "finance", "Trichy Campus (TRY)", default_pwd),
            ("chennai_admin", "admin", "Chennai Campus (CHN)", default_pwd),
            ("emp_try_1", "employee", "Trichy Campus (TRY) - VDart Digital", default_pwd),
            ("int_try_1", "intern", "Trichy Campus (TRY) - VDart Academy", default_pwd),
            ("gst_try_1", "guest", "Trichy Campus (TRY) - VDart Digital", default_pwd),
            ("emp_chn_1", "employee", "Chennai Campus (CHN) - VDart Inc", default_pwd),
        ]
        self.stdout.write(f"  {'Username':<16} | {'Role':<14} | {'Office / Entity Scope':<38} | {'Password'}")
        self.stdout.write(f"  {'-'*16}-+-{'-'*14}-+-{'-'*38}-+-{'-'*12}")
        for u, r, o, p in credentials:
            self.stdout.write(f"  {u:<16} | {r:<14} | {o:<38} | {p}")

        self.stdout.write("=" * 80 + "\n")
        if not all_passed:
            raise SystemExit(1)
