from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework.test import APITestCase

from .models import Supplier


class MesSupplierDefinitionTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = get_user_model().objects.create(username="test-mes-supplier", is_superuser=True)
        cls.imported = Supplier.objects.create(
            code="MES-SUP-TEST", name="供应商来源测试", mes_source_id="fixture-supplier-0001",
        )

    def setUp(self):
        self.client.force_authenticate(self.admin)
        self.list_url = reverse("supplier-list")
        self.imported_url = reverse("supplier-detail", args=[self.imported.pk])

    def test_manual_creation_and_optional_fields(self):
        response = self.client.post(self.list_url, {"name": "本地供应商"}, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        row = response.data["data"]
        self.assertTrue(row["code"].startswith("SUP-"))
        self.assertEqual(row["created_by"], self.admin.pk)
        self.assertEqual(row["updated_by"], self.admin.pk)
        for key in (
            "payment_terms", "settlement_method", "bank_name", "order_acceptance_method",
            "quotation_enabled", "mes_source_id",
        ):
            self.assertIsNone(row[key])

        edited = self.client.patch(reverse("supplier-detail", args=[row["id"]]), {"code": "SUP-MANUAL-CHANGED"}, format="json")
        self.assertEqual(edited.status_code, 200, edited.data)
        self.assertEqual(edited.data["data"]["code"], "SUP-MANUAL-CHANGED")

    def test_business_fields_roundtrip_and_quotation_three_states(self):
        fields = {
            "payment_terms": "月结 30 天", "settlement_method": "转账", "bank_name": "测试银行",
            "order_acceptance_method": "邮件确认", "quotation_enabled": True,
        }
        edited = self.client.patch(self.imported_url, fields, format="json")
        self.assertEqual(edited.status_code, 200, edited.data)
        listed = self.client.get(self.list_url, {"search": self.imported.code})
        self.assertEqual(listed.status_code, 200, listed.data)
        [item] = listed.data["data"]["records"]
        for key, value in fields.items():
            self.assertEqual(item[key], value)
        self.assertEqual(item["mes_source_id"], self.imported.mes_source_id)
        for key in ("username", "password", "role", "bank_account", "account", "tenant"):
            self.assertNotIn(key, item)
        for value in (False, None):
            updated = self.client.patch(self.imported_url, {"quotation_enabled": value}, format="json")
            self.assertEqual(updated.status_code, 200, updated.data)
            self.assertIs(updated.data["data"]["quotation_enabled"], value)
        cleared = self.client.patch(self.imported_url, {"payment_terms": None}, format="json")
        self.assertEqual(cleared.status_code, 200, cleared.data)
        self.assertIsNone(cleared.data["data"]["payment_terms"])

    def test_mes_source_key_and_imported_supplier_code_are_locked(self):
        for value in ("other-source", None):
            reply = self.client.patch(self.imported_url, {"mes_source_id": value}, format="json")
            self.assertEqual(reply.status_code, 400, reply.data)
            self.assertIn("mes_source_id", reply.data)
        new = self.client.post(self.list_url, {"name": "来源注入", "mes_source_id": "forged"}, format="json")
        self.assertEqual(new.status_code, 400, new.data)
        self.assertIn("mes_source_id", new.data)
        for code in ("SUP-CODE-CHANGED", "", self.imported.code.lower()):
            reply = self.client.patch(self.imported_url, {"code": code}, format="json")
            self.assertEqual(reply.status_code, 400, reply.data)
            self.assertIn("code", reply.data)
        edit = self.client.patch(self.imported_url, {"code": self.imported.code, "is_active": False}, format="json")
        self.assertEqual(edit.status_code, 200, edit.data)
        self.imported.refresh_from_db()
        self.assertEqual(self.imported.code, "MES-SUP-TEST")
        self.assertEqual(self.imported.mes_source_id, "fixture-supplier-0001")
        self.assertFalse(self.imported.is_active)

    def test_personnel_contract_does_not_expose_supplier_fields(self):
        result = self.client.post(reverse("personnel-list"), {"name": "人员档案兼容测试"}, format="json")
        self.assertEqual(result.status_code, 201, result.data)
        row = result.data["data"]
        self.assertTrue(row["code"].startswith("PER-"))
        self.assertNotIn("payment_terms", row)
        self.assertNotIn("quotation_enabled", row)
        self.assertNotIn("mes_source_id", row)
