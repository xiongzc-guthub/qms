"""IQC 配置 API、唯一性与引用保护回归测试。"""
from datetime import datetime

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.urls import reverse
from rest_framework.test import APITestCase

from apps.masterdata.models import Material
from apps.qc_config.models import CheckMethod, InspectionCategory
from apps.qc_item.models import QcItemLibrary

from .models import IqcContent, IqcContentGroup, IqcMaterialAttribute, IqcSamplingRatio


class IqcDefinitionApiTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.material = Material.objects.create(code="MAT-LENS", name="蓝宝石晶片")
        cls.other_material = Material.objects.create(code="MAT-GLUE", name="测试胶水")
        cls.category = InspectionCategory.objects.create(code="IQC-CATEGORY-FIXTURE", name="来料检验")
        cls.method = CheckMethod.objects.create(code="IQC-METHOD-FIXTURE", name="目视检查")
        cls.item = QcItemLibrary.objects.create(code="IQC-VISUAL", name="外观", standard="无划痕")

    def setUp(self):
        self.client.force_authenticate(user=get_user_model()(username="iqc-tester"))
        self.contents_url = reverse("iqc-content-list")
        self.groups_url = reverse("iqc-content-group-list")
        self.ratios_url = reverse("iqc-sampling-ratio-list")
        self.attributes_url = reverse("iqc-material-attribute-list")

    def content_payload(self):
        return {
            "material": self.material.pk, "category": self.category.pk,
            "check_method": self.method.pk, "item": self.item.pk,
        }

    def test_shipment_only_category_cannot_be_added_to_iqc(self):
        from apps.qc_order.models import ShipmentCategory

        ShipmentCategory.objects.create(inspection_category=self.category)
        common = self.content_payload()
        for url, data in ((self.groups_url, {k: v for k, v in common.items() if k != 'item'}),
                          (self.contents_url, common),
                          (self.ratios_url, {'category': self.category.pk, 'ratio_percent': '20'})):
            response = self.client.post(url, data, format='json')
            self.assertEqual(response.status_code, 400, response.data)
            self.assertIn('category', response.data)
        self.assertFalse(IqcContentGroup.objects.exists())
        self.assertFalse(IqcSamplingRatio.objects.exists())
        category_url = reverse('inspection-category-list')
        general = self.client.get(category_url).json()['data']['records']
        scoped = self.client.get(category_url, {'scope': 'iqc'}).json()['data']['records']
        self.assertIn(self.category.pk, [row['id'] for row in general])
        self.assertNotIn(self.category.pk, [row['id'] for row in scoped])

    def test_transfer_category_cannot_be_bound_or_selected_in_iqc(self):
        from apps.qc_order.models import TransferCategory

        TransferCategory.objects.create(inspection_category=self.category)
        common = self.content_payload()
        for url, data in ((self.groups_url, {k: v for k, v in common.items() if k != 'item'}),
                          (self.contents_url, common),
                          (self.ratios_url, {'category': self.category.pk, 'ratio_percent': '20'})):
            response = self.client.post(url, data, format='json')
            self.assertEqual(response.status_code, 400, response.data)
            self.assertIn('category', response.data)
        scoped = self.client.get(reverse('inspection-category-list'), {'scope': 'iqc'}).json()['data']['records']
        self.assertNotIn(self.category.pk, [row['id'] for row in scoped])

    def test_sales_return_category_is_excluded_from_iqc_definitions(self):
        from apps.qc_order.models import SalesReturnCategory

        SalesReturnCategory.objects.create(inspection_category=self.category)
        common = self.content_payload()
        for url, data in ((self.groups_url, {k: v for k, v in common.items() if k != 'item'}),
                          (self.contents_url, common),
                          (self.ratios_url, {'category': self.category.pk, 'ratio_percent': '20'})):
            response = self.client.post(url, data, format='json')
            self.assertEqual(response.status_code, 400, response.data)
            self.assertIn('category', response.data)
        scoped = self.client.get(reverse('inspection-category-list'), {'scope': 'iqc'}).json()['data']['records']
        self.assertNotIn(self.category.pk, [row['id'] for row in scoped])

    def test_content_requirements_and_combination(self):
        created = self.client.post(self.contents_url, self.content_payload(), format="json")
        self.assertEqual(created.status_code, 201, created.data)
        data = created.data["data"]
        self.assertTrue(data["code"])
        self.assertEqual(data["material_code"], "MAT-LENS")
        self.assertEqual(data["material_name"], "蓝宝石晶片")
        self.assertEqual(data["category_name"], "来料检验")
        self.assertEqual(data["check_method_name"], "目视检查")
        self.assertEqual(data["item_name"], "外观")
        self.assertEqual(data["inspection_requirement"], "")
        self.assertEqual(data["effective_inspection_requirement"], "无划痕")
        detail = reverse("iqc-content-detail", args=[data["id"]])
        patch = self.client.patch(detail, {"inspection_requirement": "按图纸目检"}, format="json")
        self.assertEqual(patch.status_code, 200, patch.data)
        self.assertEqual(patch.data["data"]["effective_inspection_requirement"], "按图纸目检")
        self.assertEqual(self.client.get(detail).data["data"]["inspection_requirement"], "按图纸目检")
        self.assertEqual(self.client.post(self.contents_url, self.content_payload(), format="json").status_code, 400)
        second_item = QcItemLibrary.objects.create(code="IQC-SIZE", name="尺寸", standard="符合图纸")
        created_again = self.client.post(self.contents_url, {**self.content_payload(), "item": second_item.pk}, format="json")
        self.assertEqual(created_again.status_code, 201, created_again.data)
        self.assertEqual(created_again.data["data"]["group"], data["group"])
        self.assertEqual(IqcContentGroup.objects.count(), 1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            IqcContent.objects.create(code="IQC-CONTENT-DUPLICATE", group_id=data["group"], item=self.item)

    def test_disabled_references_rejected_on_new_binding_but_preserved(self):
        payload = self.content_payload()
        result = self.client.post(self.contents_url, payload, format="json")
        detail = reverse("iqc-content-detail", args=[result.data["data"]["id"]])
        self.material.status = "DISABLED"
        self.material.save(update_fields=["status"])
        self.other_material.status = "DRAFT"
        self.other_material.save(update_fields=["status"])
        self.category.is_active = False
        self.category.save(update_fields=["is_active"])
        self.method.is_active = False
        self.method.save(update_fields=["is_active"])
        self.item.status = "DISABLED"
        self.item.save(update_fields=["status"])

        response = self.client.post(self.contents_url, payload, format="json")
        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(set(response.data), {"material", "category", "check_method", "item"})
        response = self.client.patch(detail, {"material": self.other_material.pk}, format="json")
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn("material", response.data)
        response = self.client.put(detail, {**payload, "inspection_requirement": "保留引用"}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["data"]["item"], self.item.pk)
        response = self.client.post(self.ratios_url, {"category": self.category.pk, "ratio_percent": "20"}, format="json")
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn("category", response.data)
        response = self.client.post(self.attributes_url, {"material": self.material.pk, "name": "颜色"}, format="json")
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn("material", response.data)

    def test_sampling_rules_validation_resolution_and_filters(self):
        base = {"category": self.category.pk, "ratio_percent": "100.00", "aql_mark": "仅标记 1.0"}
        general = self.client.post(self.ratios_url, base, format="json")
        self.assertEqual(general.status_code, 201, general.data)
        self.assertTrue(general.data["data"]["code"])
        self.assertIsNone(general.data["data"]["material"])
        self.assertIsNone(general.data["data"]["material_name"])
        self.assertIsNone(general.data["data"]["material_code"])
        self.assertEqual(general.data["data"]["ratio_percent"], "100.00")
        general_id = general.data["data"]["id"]
        special_payload = {**base, "material": self.material.pk, "ratio_percent": "0.01"}
        special = self.client.post(self.ratios_url, special_payload, format="json")
        self.assertEqual(special.status_code, 201, special.data)
        special_id = special.data["data"]["id"]
        detail = reverse("iqc-sampling-ratio-detail", args=[special_id])
        for duplicate in ({**base, "material": None, "is_active": False}, special_payload):
            self.assertEqual(self.client.post(self.ratios_url, duplicate, format="json").status_code, 400)
        self.assertEqual(self.client.patch(detail, {"material": None}, format="json").status_code, 400)
        for invalid in ("0", "-0.01", "100.01", "0.001"):
            response = self.client.patch(detail, {"ratio_percent": invalid}, format="json")
            self.assertEqual(response.status_code, 400, response.data)
            self.assertIn("ratio_percent", response.data)

        match = {"material_id": self.material.pk, "category_id": self.category.pk}
        self.assertEqual(IqcSamplingRatio.resolve_for(**match).pk, special_id)
        inactive = self.client.patch(detail, {"is_active": False}, format="json")
        self.assertEqual(inactive.status_code, 200, inactive.data)
        self.assertEqual(IqcSamplingRatio.resolve_for(**match).pk, general_id)
        for params in ({"material": "null"}, {"material_isnull": "true"}):
            data = self.client.get(self.ratios_url, params).data["data"]
            self.assertEqual([record["id"] for record in data["records"]], [general_id])
        data = self.client.get(self.ratios_url, {"material": self.material.pk, "is_active": "false"}).data["data"]
        self.assertEqual([record["id"] for record in data["records"]], [special_id])

        for values in ({"ratio_percent": 30}, {"ratio_percent": 0, "material": self.other_material}):
            with self.assertRaises(IntegrityError), transaction.atomic():
                IqcSamplingRatio.objects.create(code="IQC-SAMPLING-INVALID", category=self.category, **values)

    def test_attribute_search_filter_pagination_and_crud(self):
        data = {"material": self.material.pk, "name": "  表面状态  ", "remark": "洁净室验收"}
        created = self.client.post(self.attributes_url, data, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        self.assertTrue(created.data["data"]["code"])
        self.assertEqual(created.data["data"]["name"], "表面状态")
        first_id = created.data["data"]["id"]
        self.assertEqual(self.client.post(self.attributes_url, data, format="json").status_code, 400)
        IqcMaterialAttribute.objects.create(code="IQC-ATTR-COLOR", material=self.material, name="外观颜色", remark="洁净室验收")
        IqcMaterialAttribute.objects.create(code="IQC-ATTR-OTHER", material=self.material, name="另一条", remark="洁净室验收", is_active=False)
        IqcMaterialAttribute.objects.create(code="IQC-ATTR-SURFACE", material=self.other_material, name="表面状态", remark="洁净室验收")
        results = self.client.get(self.attributes_url, {
            "material": self.material.pk, "is_active": "true", "search": "洁净室", "page": 2, "pageSize": 1,
        }).data["data"]
        self.assertEqual(results["total"], 2)
        self.assertEqual(results["current"], 2)
        self.assertEqual(results["pageSize"], 1)
        self.assertEqual([record["id"] for record in results["records"]], [first_id])
        detail = reverse("iqc-material-attribute-detail", args=[first_id])
        self.assertEqual(self.client.patch(detail, {"name": "外观颜色"}, format="json").status_code, 400)
        self.assertEqual(self.client.delete(detail).status_code, 200)
        self.assertEqual(self.client.get(detail).status_code, 404)

    def test_general_group_and_child_api(self):
        payload = {"material": None, "category": self.category.pk, "check_method": self.method.pk, "remark": "通用目检", "is_required": False}
        result = self.client.post(self.groups_url, payload, format="json")
        self.assertEqual(result.status_code, 201, result.data)
        group = result.data["data"]
        self.assertIsNone(group["material"])
        self.assertTrue(group["code"])
        self.assertFalse(group["is_required"])
        self.assertEqual(self.client.post(self.groups_url, payload, format="json").status_code, 400)
        result = self.client.get(self.groups_url, {"material_isnull": "true", "search": "通用"})
        self.assertEqual([x["id"] for x in result.data["data"]["records"]], [group["id"]])

        self.item.tool = "放大镜"
        self.item.upper_limit = 3
        self.item.is_key = True
        self.item.save(update_fields=["tool", "upper_limit", "is_key"])
        start = "2026-12-07T09:00:00+08:00"
        detail_payload = {"group": group["id"], "item": self.item.pk, "enabled_at": start}
        result = self.client.post(self.contents_url, detail_payload, format="json")
        self.assertEqual(result.status_code, 201, result.data)
        child = result.data["data"]
        self.assertIsNone(child["material"])
        self.assertEqual(child["item_code"], self.item.code)
        self.assertEqual(child["value_type"], self.item.value_type)
        self.assertEqual(child["tool"], "放大镜")
        self.assertEqual(child["standard"], self.item.standard)
        self.assertEqual(child["upper_limit"], "3.000000")
        self.assertIsNone(child["lower_limit"])
        self.assertTrue(child["is_key"])
        self.assertEqual(datetime.fromisoformat(child["enabled_at"]), datetime.fromisoformat(start))
        result = self.client.get(self.contents_url, {"group": group["id"], "material_isnull": "true"})
        self.assertEqual([x["id"] for x in result.data["data"]["records"]], [child["id"]])
        bad = self.client.post(self.contents_url, {**detail_payload, "material": self.material.pk}, format="json")
        self.assertEqual(bad.status_code, 400, bad.data)
        self.assertIn("material", bad.data)
        group_detail = reverse("iqc-content-group-detail", args=[group["id"]])
        self.assertEqual(self.client.delete(group_detail).status_code, 409)
        self.assertEqual(self.client.patch(group_detail, {"is_active": False}, format="json").status_code, 200)
        self.assertEqual(self.client.post(self.contents_url, detail_payload, format="json").status_code, 400)
        item_detail = reverse("iqc-content-detail", args=[child["id"]])
        saved = self.client.patch(item_detail, {"group": group["id"], "enabled_at": None}, format="json")
        self.assertEqual(saved.status_code, 200, saved.data)
        self.assertIsNone(saved.data["data"]["enabled_at"])

    def test_group_rebinding_updates_legacy_display_and_filter(self):
        result = self.client.post(self.contents_url, self.content_payload(), format="json")
        self.assertEqual(result.status_code, 201, result.data)
        child = result.data["data"]
        group_url = reverse("iqc-content-group-detail", args=[child["group"]])
        self.assertEqual(self.client.patch(group_url, {"material": self.other_material.pk}, format="json").status_code, 200)
        result = self.client.get(self.contents_url, {"material": self.other_material.pk, "category": self.category.pk})
        records = result.data["data"]["records"]
        self.assertEqual([record["id"] for record in records], [child["id"]])
        self.assertEqual(records[0]["material_code"], self.other_material.code)

    def test_direct_content_without_library(self):
        group = IqcContentGroup.objects.create(code="IQC-GROUP-DIRECT", category=self.category, check_method=self.method)
        initial_items = QcItemLibrary.objects.count()
        payload = {
            "group": group.pk, "item_name": "  胶层厚度  ", "tool": "测厚仪", "standard": "按图纸",
            "lower_limit": "0.15", "upper_limit": "0.20", "unit": "mm", "is_key": True,
        }
        created = self.client.post(self.contents_url, payload, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        row = created.data["data"]
        self.assertIsNone(row["item"])
        self.assertIsNone(row["item_code"])
        self.assertEqual(row["item_name"], "胶层厚度")
        self.assertEqual(row["value_type"], "NUMERIC")
        self.assertEqual(row["effective_inspection_requirement"], "按图纸")
        self.assertEqual(QcItemLibrary.objects.count(), initial_items)
        self.assertEqual(self.client.post(self.contents_url, {**payload, "item_name": "外层厚度"}, format="json").status_code, 201)
        self.assertEqual(self.client.post(self.contents_url, payload, format="json").status_code, 201)
        missing = self.client.post(self.contents_url, {"group": group.pk, "item": None}, format="json")
        self.assertEqual(missing.status_code, 400, missing.data)
        self.assertIn("item_name", missing.data)
        url = reverse("iqc-content-detail", args=[row["id"]])
        invalid = self.client.patch(url, {"lower_limit": "0.25"}, format="json")
        self.assertEqual(invalid.status_code, 400, invalid.data)
        self.assertIn("upper_limit", invalid.data)
        changed = self.client.patch(url, {"item_name": "直接修改", "value_type": "SELECT", "upper_limit": None, "lower_limit": None}, format="json")
        self.assertEqual(changed.status_code, 200, changed.data)
        self.assertEqual(changed.data["data"]["value_type_label"], "选项")
        matches = self.client.get(self.contents_url, {"group": group.pk, "search": "直接修改"}).data["data"]
        self.assertEqual([match["id"] for match in matches["records"]], [row["id"]])

    def test_linked_content_is_independent_after_snapshot(self):
        create = self.client.post(self.contents_url, {**self.content_payload(), "tool": "本地目视"}, format="json")
        self.assertEqual(create.status_code, 201, create.data)
        content = create.data["data"]
        url = reverse("iqc-content-detail", args=[content["id"]])
        self.item.code = "IQC-VISUAL-NEW"
        self.item.name = "库新名称"
        self.item.standard = "库新标准"
        self.item.status = "DISABLED"
        self.item.save(update_fields=["code", "name", "standard", "status"])
        refreshed = self.client.get(url).data["data"]
        self.assertEqual((refreshed["item_code"], refreshed["item_name"], refreshed["standard"]), ("IQC-VISUAL", "外观", "无划痕"))
        changed = self.client.patch(url, {"item": self.item.pk, "item_name": "本地外观", "standard": "本地标准"}, format="json")
        self.assertEqual(changed.status_code, 200, changed.data)
        self.assertEqual(changed.data["data"]["effective_inspection_requirement"], "本地标准")
        self.assertEqual(changed.data["data"]["tool"], "本地目视")
        self.item.refresh_from_db()
        self.assertEqual(self.item.standard, "库新标准")
        self.assertEqual(self.item.name, "库新名称")

    def test_referenced_master_data_cannot_be_deleted(self):
        group = IqcContentGroup.objects.create(code="IQC-GROUP-USED", material=self.material, category=self.category, check_method=self.method)
        IqcContent.objects.create(code="IQC-CONTENT-USED", group=group, item=self.item)
        for obj in (self.material, self.category, self.method, self.item, group):
            with self.subTest(model=type(obj).__name__), self.assertRaises(ProtectedError):
                obj.delete()
