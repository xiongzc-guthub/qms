"""公共配置 API 回归测试，使用 Django 测试数据库运行。"""
from django.apps import apps
from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework.test import APITestCase

from .models import CheckMethod, InspectionCategory, ProcessScrapRule, ProcessStep, ScrapAttribute, ScrapType


class QcConfigApiTests(APITestCase):
    def setUp(self):
        self.client.force_authenticate(user=get_user_model().objects.create_user(username="qc-config-tester", is_superuser=True))

    def list_url(self, resource):
        return reverse(f"{resource}-list")

    def detail_url(self, resource, pk):
        return reverse(f"{resource}-detail", args=[pk])

    def post(self, resource, data):
        return self.client.post(self.list_url(resource), data, format="json")

    def patch(self, resource, pk, data):
        return self.client.patch(self.detail_url(resource, pk), data, format="json")

    def test_all_lists_require_authentication(self):
        self.client.force_authenticate(user=None)
        for resource in (
            "inspection-category", "check-method", "scrap-attribute", "scrap-type", "process-step", "process-scrap-rule",
        ):
            with self.subTest(resource=resource):
                self.assertEqual(self.client.get(self.list_url(resource)).status_code, 401)

    def test_simple_definitions_generate_code_but_require_name(self):
        for resource, model in (
            ("inspection-category", InspectionCategory), ("check-method", CheckMethod),
            ("scrap-attribute", ScrapAttribute),
        ):
            with self.subTest(resource=resource):
                owner = {"work_type": "PROCESS"} if resource == "inspection-category" else {}
                created = self.post(resource, {**owner, "name": "  示例条目  "})
                self.assertEqual(created.status_code, 201, created.data)
                self.assertEqual(created.data["name"], "示例条目")
                self.assertTrue(created.data["code"])
                self.assertTrue(created.data["is_active"])
                second = self.post(resource, {**owner, "name": "第二条"})
                self.assertEqual(second.status_code, 201, second.data)
                self.assertNotEqual(created.data["code"], second.data["code"])
                self.assertEqual(self.post(resource, {**owner, "name": "  "}).status_code, 400)
                self.assertEqual(self.post(resource, {**owner, "name": "示例条目"}).status_code, 400)
                manual_code = f"MANUAL-{resource.upper()}"
                manual = self.post(resource, {**owner, "name": "有编码", "code": manual_code})
                self.assertEqual(manual.status_code, 201, manual.data)
                self.assertEqual(manual.data["code"], manual_code)
                self.assertEqual(self.post(resource, {**owner, "name": "编码重复", "code": manual_code}).status_code, 400)
                changed = self.patch(resource, created.data["id"], {"is_active": False})
                self.assertEqual(changed.status_code, 200, changed.data)
                self.assertEqual(changed.data["code"], created.data["code"])
                self.assertFalse(changed.data["is_active"])
                detail = self.detail_url(resource, created.data["id"])
                self.assertEqual(self.client.get(detail).data["name"], "示例条目")
                self.assertEqual(self.client.delete(detail).status_code, 204)
                self.assertFalse(model.objects.filter(pk=created.data["id"]).exists())

    def test_code_can_be_changed_but_not_reused_across_config_tables(self):
        category = self.post("inspection-category", {"name": "首检", "code": "SHARED-CODE", "work_type": "PROCESS"})
        self.assertEqual(category.status_code, 201, category.data)
        duplicate = self.post("check-method", {"name": "目视", "code": "SHARED-CODE"})
        self.assertEqual(duplicate.status_code, 400, duplicate.data)
        self.assertIn("code", duplicate.data)
        changed = self.patch("inspection-category", category.data["id"], {"code": "NEW-CODE"})
        self.assertEqual(changed.status_code, 200, changed.data)
        self.assertEqual(changed.data["code"], "NEW-CODE")
        self.assertEqual(InspectionCategory.objects.get(pk=category.data["id"]).code, "NEW-CODE")

    def test_work_type_explicit_separation_and_locked_reference(self):
        from apps.qc_iqc.models import IqcSamplingRatio
        from apps.qc_order.models import ProcessSamplingItem
        from apps.qc_order.process_standards import inspection_categories

        self.assertEqual(self.post('inspection-category', {'name': '缺归属'}).status_code, 400)
        incoming = self.post('inspection-category', {'name': '来料归属', 'work_type': 'INCOMING'}).data
        shipment = self.post('inspection-category', {'name': '发货归属', 'work_type': 'SHIPMENT'}).data
        IqcSamplingRatio.objects.create(category_id=incoming['id'], ratio_percent=20, code='RATIO-CATEGORY-LOCK')
        denied = self.patch('inspection-category', incoming['id'], {'work_type': 'TRANSFER'})
        self.assertEqual(denied.status_code, 400, denied.data)
        self.assertIn('work_type', denied.data)
        url = self.list_url('inspection-category')
        self.assertEqual([r['id'] for r in self.client.get(url, {'scope': 'iqc'}).data['data']['records']], [incoming['id']])
        self.assertEqual([r['id'] for r in self.client.get(url, {'scope': 'pqc'}).data['data']['records']], [shipment['id']])
        shipment_type = ProcessSamplingItem.InspectionType.SHIPMENT
        self.assertTrue(inspection_categories(inspection_type=shipment_type).filter(pk=shipment['id']).exists())
        self.assertFalse(inspection_categories(inspection_type='PROCESS').filter(pk=shipment['id']).exists())

    def test_local_process_pagination_and_search_filter(self):
        generated = self.post("process-step", {"name": "自动编号工序"})
        self.assertEqual(generated.status_code, 201, generated.data)
        self.assertTrue(generated.data["code"])
        active = self.post("process-step", {"code": "CUT-A", "name": "切割甲"})
        self.assertEqual(active.status_code, 201, active.data)
        inactive = ProcessStep.objects.create(code="CUT-B", name="切割乙", is_active=False)
        ProcessStep.objects.create(code="POLISH", name="抛光", is_active=False)
        url = self.list_url("process-step")
        paged = self.client.get(url, {"search": "切割", "pageSize": 1, "page": 2}).data["data"]
        self.assertEqual((paged["total"], paged["pageSize"], paged["current"]), (2, 1, 2))
        self.assertEqual([row["id"] for row in paged["records"]], [inactive.pk])
        filtered = self.client.get(url, {"search": "CUT", "is_active": "false"}).data["data"]
        self.assertEqual([row["id"] for row in filtered["records"]], [inactive.pk])

    def test_scrap_type_without_method_and_rule_derived_attribute(self):
        process = ProcessStep.objects.create(name="切割", code="CUT")
        attr = ScrapAttribute.objects.create(code="ATTR-TRIAL", name="试制报废")
        next_attr = ScrapAttribute.objects.create(code="ATTR-MASS", name="量产报废")
        body = {"name": "换型料", "scrap_attribute": attr.pk}
        scrap_type = self.post("scrap-type", body)
        self.assertEqual(scrap_type.status_code, 201, scrap_type.data)
        self.assertTrue(scrap_type.data["code"])
        self.assertNotIn("scrap_method", scrap_type.data)
        self.assertEqual(ScrapType.objects.get(pk=scrap_type.data["id"]).scrap_method, "")
        self.assertEqual(scrap_type.data["scrap_attribute_name"], attr.name)
        refs = {"process": process.pk, "scrap_type": scrap_type.data["id"]}
        created = self.post("process-scrap-rule", {**refs, "scrap_attribute": next_attr.pk})
        self.assertEqual(created.status_code, 201, created.data)
        self.assertTrue(created.data["code"])
        self.assertEqual(created.data["process_name"], process.name)
        self.assertEqual(created.data["scrap_type_name"], body["name"])
        self.assertEqual(created.data["scrap_attribute"], attr.pk)
        self.assertEqual(self.post("process-scrap-rule", refs).status_code, 400)
        self.assertEqual(self.patch("scrap-type", refs["scrap_type"], {"scrap_attribute": next_attr.pk}).status_code, 200)
        result = self.client.get(self.list_url("process-scrap-rule"), {"search": next_attr.name}).data["data"]
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["records"][0]["scrap_attribute_name"], next_attr.name)

    def test_disable_keeps_old_references_and_rejects_new_ones(self):
        process = ProcessStep.objects.create(name="切割", code="CUT")
        attr = ScrapAttribute.objects.create(code="ATTR-USED", name="报废属性")
        scrap_type = ScrapType.objects.create(code="TYPE-USED", name="工艺报废", scrap_attribute=attr, scrap_method="BATCH")
        rule = ProcessScrapRule.objects.create(code="RULE-USED", process=process, scrap_type=scrap_type)
        for resource, instance in (("process-step", process), ("scrap-attribute", attr), ("scrap-type", scrap_type)):
            with self.subTest(resource=resource):
                deleted = self.client.delete(self.detail_url(resource, instance.pk))
                self.assertEqual(deleted.status_code, 409, deleted.data)
                self.assertIn("请改为停用", deleted.data["msg"])
                self.assertEqual(self.patch(resource, instance.pk, {"is_active": False}).status_code, 200)
        existing = self.patch("process-scrap-rule", rule.pk, {"process": process.pk, "scrap_type": scrap_type.pk})
        self.assertEqual(existing.status_code, 200, existing.data)
        self.assertEqual(existing.data["scrap_attribute_name"], attr.name)
        new_rule = self.post("process-scrap-rule", {"process": process.pk, "scrap_type": scrap_type.pk})
        self.assertEqual(new_rule.status_code, 400, new_rule.data)
        self.assertIn("process", new_rule.data)
        self.assertIn("scrap_type", new_rule.data)
        new_type = self.post("scrap-type", {"name": "新类型", "scrap_attribute": attr.pk, "scrap_method": "SINGLE"})
        self.assertEqual(new_type.status_code, 400, new_type.data)
        self.assertIn("scrap_attribute", new_type.data)

    def test_all_public_tables_and_columns_have_chinese_comments(self):
        for model in apps.get_app_config("qc_config").get_models():
            self.assertRegex(model._meta.db_table_comment, r"[\u4e00-\u9fff]")
            for field in model._meta.concrete_fields:
                with self.subTest(model=model.__name__, field=field.name):
                    self.assertRegex(field.db_comment, r"[\u4e00-\u9fff]")
                    self.assertRegex(str(field.verbose_name), r"[\u4e00-\u9fff]")
