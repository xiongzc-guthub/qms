"""方案分类接口回归测试；请使用 Django 测试库运行。"""
from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework.test import APITestCase

from .models import PlanCategory, QcPlan


class PlanCategoryApiTests(APITestCase):
    def setUp(self):
        self.client.force_authenticate(user=get_user_model()(username="plan-category-tester"))
        self.url = reverse("plan-category-list")

    def detail_url(self, category_id):
        return reverse("plan-category-detail", args=[category_id])

    def test_maintenance_crud_and_validation(self):
        created = self.client.post(self.url, {"name": "  过程检  ", "code": "PROC", "sort": 7}, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        self.assertEqual(created.data["name"], "过程检")
        self.assertEqual(created.data["plan_count"], 0)
        self.assertTrue(created.data["is_active"])
        self.assertEqual(self.client.post(self.url, {"name": "过程检"}, format="json").status_code, 400)
        self.assertEqual(self.client.post(self.url, {"name": "  "}, format="json").status_code, 400)
        detail = self.detail_url(created.data["id"])
        self.assertEqual(self.client.get(detail).data["code"], "PROC")
        changed = self.client.patch(detail, {"name": "过程巡检", "is_active": False}, format="json")
        self.assertEqual(changed.status_code, 200, changed.data)
        self.assertEqual(changed.data["name"], "过程巡检")
        self.assertFalse(changed.data["is_active"])
        self.assertEqual(self.client.delete(detail).status_code, 204)
        self.assertEqual(self.client.get(detail).status_code, 404)

    def test_list_keeps_option_contract_and_filters(self):
        high = PlanCategory.objects.create(name="原料检", code="IN", sort=10)
        low = PlanCategory.objects.create(name="出货检", code="OUT", sort=1, is_active=False)
        results = self.client.get(self.url, {"pageSize": 200}).data["data"]
        self.assertEqual([record["id"] for record in results["records"]], [low.pk, high.pk])
        self.assertEqual(results["total"], 2)
        self.assertEqual(results["pageSize"], 200)
        results = self.client.get(self.url, {"is_active": "false", "search": "OUT"}).data["data"]
        self.assertEqual([record["id"] for record in results["records"]], [low.pk])

    def test_referenced_category_can_be_disabled_but_not_deleted(self):
        category = PlanCategory.objects.create(name="过程检")
        plan = QcPlan.objects.create(plan_no="QP-USED", name="在用方案", category=category)
        detail = self.detail_url(category.pk)
        changed = self.client.patch(detail, {"is_active": False}, format="json")
        self.assertEqual(changed.status_code, 200, changed.data)
        self.assertEqual(changed.data["plan_count"], 1)
        deleted = self.client.delete(detail)
        self.assertEqual(deleted.status_code, 409, deleted.data)
        self.assertIn("不能删除", deleted.data["msg"])
        plan.refresh_from_db()
        self.assertEqual(plan.category_id, category.pk)
