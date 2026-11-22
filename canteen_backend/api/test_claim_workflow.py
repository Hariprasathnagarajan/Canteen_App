from rest_framework import status
from rest_framework.test import APITestCase

from api.models import CustomUser, GroceryClaimRequest, Office, SystemActivityLog


class GroceryClaimWorkflowAPITests(APITestCase):
    def setUp(self):
        self.office = Office.objects.create(name="Claim Office", code="CLAIM")
        self.other_office = Office.objects.create(name="Other Claim Office", code="OTHER_CLAIM")
        self.super_admin = CustomUser.objects.create_user(
            username="claim_super_admin",
            password="test-password",
            role="super_admin",
            user_id="CLAIM_SUPER_ADMIN",
        )
        self.staff_admin = CustomUser.objects.create_user(
            username="claim_staff_admin",
            password="test-password",
            role="staff_admin",
            user_id="CLAIM_STAFF_ADMIN",
            office=self.office,
        )
        self.finance_user = CustomUser.objects.create_user(
            username="claim_finance",
            password="test-password",
            role="finance",
            user_id="CLAIM_FINANCE",
            office=self.office,
        )

    def test_staff_admin_minimal_claim_is_scoped_to_assigned_office(self):
        self.client.force_authenticate(user=self.staff_admin)
        response = self.client.post("/api/claims/", {
            "title": "Emergency repairs",
            "total_amount_inr": "725.00",
            "bill_date": "2026-11-18",
            "office_id": self.other_office.id,
        }, format="json")

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        claim = GroceryClaimRequest.objects.get(pk=response.data["id"])
        self.assertEqual(claim.office, self.office)
        self.assertEqual(claim.category, "General")
        self.assertEqual(claim.items_summary, [])
        self.assertEqual(claim.notes, "")

    def test_super_admin_must_select_an_office_and_can_approve_staff_claim(self):
        self.client.force_authenticate(user=self.super_admin)
        missing_office = self.client.post("/api/claims/", {
            "title": "No office selected",
            "total_amount_inr": "200.00",
            "bill_date": "2026-11-18",
        }, format="json")
        self.assertEqual(missing_office.status_code, status.HTTP_400_BAD_REQUEST)

        created = self.client.post("/api/claims/", {
            "title": "Super Admin Office Claim",
            "total_amount_inr": "200.00",
            "bill_date": "2026-11-18",
            "office_id": self.other_office.id,
        }, format="json")
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        self.assertEqual(created.data["office_id"], self.other_office.id)

        self.client.force_authenticate(user=self.staff_admin)
        staff_claim = self.client.post("/api/claims/", {
            "title": "Staff Admin Claim",
            "total_amount_inr": "300.00",
            "bill_date": "2026-11-18",
        }, format="json")
        self.assertEqual(staff_claim.status_code, status.HTTP_201_CREATED, staff_claim.data)

        self.client.force_authenticate(user=self.super_admin)
        approved = self.client.post(f"/api/claims/{staff_claim.data['id']}/review/", {
            "action": "approve",
        }, format="json")
        self.assertEqual(approved.status_code, status.HTTP_200_OK)
        self.assertEqual(approved.data["status"], "approved")

        claim = GroceryClaimRequest.objects.get(pk=staff_claim.data["id"])
        self.assertEqual(claim.reviewed_by, self.super_admin)
        self.assertIsNotNone(claim.reviewed_at)
        self.assertTrue(SystemActivityLog.objects.filter(
            actor=self.super_admin,
            action_category="claim_reviewed",
            metadata__claim_id=claim.id,
        ).exists())

    def test_finance_can_approve_and_super_admin_can_mark_paid(self):
        self.client.force_authenticate(user=self.staff_admin)
        submitted = self.client.post("/api/claims/", {
            "title": "Staff Admin Claim",
            "total_amount_inr": "300.00",
            "bill_date": "2026-11-18",
        }, format="json")
        self.assertEqual(submitted.status_code, status.HTTP_201_CREATED)

        self.client.force_authenticate(user=self.finance_user)
        approved = self.client.post(f"/api/claims/{submitted.data['id']}/review/", {
            "action": "approve",
        }, format="json")
        self.assertEqual(approved.status_code, status.HTTP_200_OK)
        self.assertEqual(approved.data["status"], "approved")

        self.client.force_authenticate(user=self.super_admin)
        paid = self.client.post(f"/api/claims/{submitted.data['id']}/mark-paid/", {
            "payment_reference": "CLAIM-TEST-UTR",
            "payment_mode": "bank_transfer",
        }, format="json")
        self.assertEqual(paid.status_code, status.HTTP_200_OK)
        self.assertEqual(paid.data["status"], "paid")

        claim = GroceryClaimRequest.objects.get(pk=submitted.data["id"])
        self.assertEqual(claim.reviewed_by, self.super_admin)
        self.assertIsNotNone(claim.reviewed_at)
        self.assertTrue(SystemActivityLog.objects.filter(
            actor=self.super_admin,
            action_category="claim_paid",
            metadata__claim_id=claim.id,
        ).exists())
