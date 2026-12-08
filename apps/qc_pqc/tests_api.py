from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from rest_framework.test import APITestCase

from apps.business_codes.models import BusinessCode
from apps.masterdata.models import Material
from apps.qc_config.models import CheckMethod, InspectionCategory, ProcessStep
from apps.qc_item.models import QcItemLibrary

from .models import PqcCategorySetting, PqcControlPlan, PqcInspectionContent, PqcInspectionContentGroup


class PqcApiTests(APITestCase):
    base_url = "/api/v1/qc/pqc/"

    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="pqc-tester", is_superuser=True)
        cls.material = Material.objects.create(code="MAT-PQC", name="光波导镜片", material_type="FINISHED")
        cls.process = ProcessStep.objects.create(code="STEP-POLISH", name="抛光")
        cls.category = InspectionCategory.objects.create(code="FIRST", name="首件检验", work_type="PROCESS")
        cls.method = CheckMethod.objects.create(code="VISUAL", name="目视检查")
        cls.item = QcItemLibrary.objects.create(code="ITEM-PQC", name="外观", standard="无划痕", value_type="TEXT")

    def setUp(self):
        self.client.force_authenticate(self.user)

    def url(self, resource, pk=None):
        base = f"{self.base_url}{resource}/"
        return f"{base}{pk}/" if pk is not None else base

    def api_create(self, resource, payload):
        response = self.client.post(self.url(resource), payload, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["code"], 0)
        self.assertTrue(response.data["data"]["code"])
        return response.data["data"]

    def scope(self, material):
        return dict(material=material, process_step=self.process.pk, inspection_category=self.category.pk)

    def content_payload(self, material, **extra):
        return dict(**self.scope(material), item_library=self.item.pk, check_method=self.method.pk, **extra)

    def linked_configuration(self, material):
        setting = self.api_create("category-settings", self.scope(material))
        content = self.api_create("contents", self.content_payload(material))
        return setting, content, dict(
            category_setting=setting["id"], content=content["id"], frequency_type="per_batch", sample_size=3,
        )

    def test_shipment_category_accepts_new_contents_but_does_not_move_standards(self):
        from apps.qc_order.models import ShipmentCategory

        category = InspectionCategory.objects.create(code='SHIP-ONLY-STANDARD', name='发货专用', work_type='SHIPMENT')
        ShipmentCategory.objects.create(inspection_category=category)
        original = self.api_create('contents', self.content_payload(None))
        dedicated = self.api_create('contents', {**self.content_payload(None), 'inspection_category': category.pk})
        for current, target in ((original, category.pk), (dedicated, self.category.pk)):
            denied = self.client.patch(self.url('contents', current['id']), {'inspection_category': target}, format='json')
            self.assertEqual(denied.status_code, 400, denied.data)
            self.assertEqual(PqcInspectionContent.objects.get(pk=current['id']).inspection_category_id,
                             current['inspection_category'])
        no_setting = self.client.post(self.url('category-settings'),
                                      {**self.scope(None), 'inspection_category': category.pk}, format='json')
        self.assertEqual(no_setting.status_code, 400, no_setting.data)

    def test_transfer_standard_stays_in_its_own_category_domain(self):
        from apps.qc_order.models import ShipmentCategory, TransferCategory

        transfer = InspectionCategory.objects.create(code='TRANSFER-ONLY-STANDARD', name='移库专用', work_type='TRANSFER')
        shipment = InspectionCategory.objects.create(code='SHIP-FOR-TRANSFER-TEST', name='发货专用', work_type='SHIPMENT')
        TransferCategory.objects.create(inspection_category=transfer)
        ShipmentCategory.objects.create(inspection_category=shipment)
        contents = [self.api_create('contents', {**self.content_payload(None), 'inspection_category': category.pk})
                    for category in (transfer, shipment, self.category)]
        for source_index, target in ((0, shipment), (0, self.category), (1, transfer), (2, transfer)):
            current = contents[source_index]
            denied = self.client.patch(self.url('contents', current['id']), {'inspection_category': target.pk}, format='json')
            self.assertEqual(denied.status_code, 400, denied.data)
            self.assertEqual(PqcInspectionContent.objects.get(pk=current['id']).inspection_category_id,
                             current['inspection_category'])
        denied = self.client.post(self.url('category-settings'), {**self.scope(None), 'inspection_category': transfer.pk},
                                  format='json')
        self.assertEqual(denied.status_code, 400, denied.data)

    def test_sales_return_standard_cannot_replace_another_type_standard(self):
        from apps.qc_order.models import SalesReturnCategory, TransferCategory

        sales = InspectionCategory.objects.create(code='SALES-RETURN-STANDARD', name='销售退货专用', work_type='SALES_RETURN')
        transfer = InspectionCategory.objects.create(code='TRANSFER-FOR-RETURN-TEST', name='移库专用', work_type='TRANSFER')
        SalesReturnCategory.objects.create(inspection_category=sales)
        TransferCategory.objects.create(inspection_category=transfer)
        contents = [self.api_create('contents', {**self.content_payload(None), 'inspection_category': cat.pk})
                    for cat in (sales, transfer, self.category)]
        for index, target in ((0, transfer), (0, self.category), (1, sales), (2, sales)):
            current = contents[index]
            denied = self.client.patch(self.url('contents', current['id']), {'inspection_category': target.pk}, format='json')
            self.assertEqual(denied.status_code, 400, denied.data)
            self.assertEqual(PqcInspectionContent.objects.get(pk=current['id']).inspection_category_id,
                             current['inspection_category'])
        denied = self.client.post(self.url('category-settings'), {**self.scope(None), 'inspection_category': sales.pk},
                                  format='json')
        self.assertEqual(denied.status_code, 400, denied.data)

    def test_group_crud_inheritance_and_legacy_flat_write(self):
        payload = {**self.scope(None), "check_method": self.method.pk}
        response = self.client.post(self.url("content-groups"), payload, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        group = response.data["data"]
        self.assertNotIn("is_active", group)
        self.assertEqual(group["item_count"], 0)
        self.assertEqual(self.client.post(self.url("content-groups"), payload, format="json").status_code, 400)
        detail = self.url("content-groups", group["id"])
        self.assertEqual(self.client.patch(detail, {"material": self.material.pk}, format="json").status_code, 200)
        child = self.api_create("contents", {"group": group["id"], "item_library": self.item.pk})
        self.assertEqual((child["material"], child["process_step"], child["inspection_category"], child["check_method"]),
                         (self.material.pk, self.process.pk, self.category.pk, self.method.pk))
        self.assertEqual(self.client.get(detail).data["data"]["item_count"], 1)
        self.assertEqual(self.client.get(self.url("contents"), {"group": group["id"]}).data["data"]["total"], 1)
        self.assertEqual(self.client.get(self.url("content-groups"), {"material": self.material.pk})
                         .data["data"]["records"][0]["id"], group["id"])
        mismatch = self.client.patch(self.url("contents", child["id"]),
                                     {"group": group["id"], "material": None}, format="json")
        self.assertEqual(mismatch.status_code, 400, mismatch.data)
        self.assertIn("material", mismatch.data)
        self.assertEqual(self.client.patch(detail, {"material": None}, format="json").status_code, 400)
        self.assertEqual(self.client.delete(detail).status_code, 409)
        legacy = self.api_create("contents", self.content_payload(self.material.pk, item_name="新项目"))
        self.assertEqual(legacy["group"], group["id"])
        moved = self.client.patch(self.url("contents", legacy["id"]), {"material": None}, format="json")
        self.assertEqual(moved.status_code, 200, moved.data)
        self.assertNotEqual(moved.data["data"]["group"], group["id"])
        self.assertEqual(self.client.delete(self.url("contents", child["id"])).status_code, 200)
        self.assertEqual(self.client.delete(detail).status_code, 200)

    def test_only_process_category_requires_step_for_group_and_flat_content(self):
        owners = InspectionCategory.WorkType
        for owner in owners.values:
            if owner in (owners.INCOMING, owners.PROCESS):
                continue
            with self.subTest(owner=owner):
                category = InspectionCategory.objects.create(code=f"NO-STEP-{owner}", name=owner, work_type=owner)
                scope = {"inspection_category": category.pk, "check_method": self.method.pk}
                created = self.client.post(self.url("content-groups"), scope, format="json")
                self.assertEqual(created.status_code, 201, created.data)
                group = created.data["data"]
                self.assertEqual(group["inspection_category_work_type"], owner)
                for field in ("process_step", "process_step_name"):
                    self.assertIsNone(group[field])
                self.assertEqual(self.client.post(self.url("content-groups"), scope | {"process_step": None},
                                                  format="json").status_code, 400)
                child = self.api_create("contents", {**scope, "item_library": self.item.pk})
                self.assertEqual(child["group"], group["id"])
                self.assertIsNone(child["process_step"])
                self.assertIsNone(child["process_step_name"])
                self.assertTrue(child["is_effective"])
                with_step = self.api_create("contents", {**scope, "process_step": self.process.pk,
                                                         "item_library": self.item.pk})
                for resource, expected in (("content-groups", group), ("contents", child)):
                    records = self.client.get(self.url(resource), {"inspection_category": category.pk,
                                                                   "process_step_isnull": "true"}).data["data"]["records"]
                    self.assertEqual([row["id"] for row in records], [expected["id"]])
                self.assertNotEqual(with_step["group"], group["id"])
                mismatch = self.client.post(self.url("contents"), {"group": group["id"], "process_step": self.process.pk,
                                                                    "item_library": self.item.pk}, format="json")
                self.assertIn("process_step", mismatch.data)
                active = self.client.get(self.url("contents"), {"inspection_category": category.pk,
                                                               "is_effective": "true"}).data["data"]["records"]
                self.assertEqual({row["id"] for row in active}, {child["id"], with_step["id"]})
        for resource in ("content-groups", "contents", "category-settings"):
            for step in ({}, {"process_step": None}):
                payload = {"inspection_category": self.category.pk, **step}
                if resource != "category-settings":
                    payload["check_method"] = self.method.pk
                if resource == "contents":
                    payload["item_library"] = self.item.pk
                denied = self.client.post(self.url(resource), payload, format="json")
                self.assertEqual(denied.status_code, 400, denied.data)
                self.assertIn("process_step", denied.data)

    def test_no_step_database_uniqueness_for_common_and_product(self):
        category = InspectionCategory.objects.create(code="NO-STEP-DB", name="发货检", work_type="SHIPMENT")
        for index, material in enumerate((None, self.material)):
            scope = dict(material=material, inspection_category=category, check_method=self.method)
            group = PqcInspectionContentGroup.objects.create(**scope)
            with self.assertRaises(IntegrityError), transaction.atomic():
                PqcInspectionContentGroup.objects.create(**scope)
            item = dict(group=group, value_type="TEXT", standard="无裂痕")
            PqcInspectionContent.objects.create(**item, item_name=" Surface ", code=f"NO-STEP-DB-{index}")
            with self.assertRaises(IntegrityError), transaction.atomic():
                PqcInspectionContent.objects.create(**item, item_name="surface", code=f"NO-STEP-DB-DUP-{index}")

    def test_group_and_child_require_nonincoming_ownership_but_legacy_edit_works(self):
        for owner in ("", "INCOMING"):
            category = InspectionCategory.objects.create(code=f"TEST-{owner or 'EMPTY'}", name=owner or "未归属", work_type=owner)
            payload = {**self.scope(None), "check_method": self.method.pk, "inspection_category": category.pk}
            self.assertEqual(self.client.post(self.url("content-groups"), payload, format="json").status_code, 400)
            child = PqcInspectionContent.objects.create(
                code=f"PQC-LEGACY-{owner or 'EMPTY'}", process_step=self.process, check_method=self.method,
                inspection_category=category, item_name="已有项目", value_type="TEXT", standard="原标准",
            )
            changed = self.client.patch(self.url("contents", child.pk), {"remark": "历史仍可更正"}, format="json")
            self.assertEqual(changed.status_code, 200, changed.data)
            blocked = self.client.post(self.url("contents"), {"group": child.group_id, "item_library": self.item.pk}, format="json")
            self.assertEqual(blocked.status_code, 400, blocked.data)
            self.assertEqual(PqcInspectionContentGroup.objects.filter(inspection_category=category).count(), 1)

    def test_contents_override_display_and_standard_pagination(self):
        common = self.api_create("contents", self.content_payload(None))
        product = self.api_create("contents", self.content_payload(self.material.pk, standard_override="A级面无划痕"))
        self.assertIsNone(common["material_name"])
        self.assertEqual(common["effective_standard"], "无划痕")
        self.assertEqual(product["effective_standard"], "A级面无划痕")
        self.assertEqual(product["material_name"], self.material.name)
        self.assertEqual(product["process_step_name"], self.process.name)
        self.assertEqual(product["inspection_category_name"], self.category.name)
        self.assertEqual(product["item_library_name"], self.item.name)
        self.assertEqual(product["check_method_name"], self.method.name)
        self.assertEqual(common["display_name"], "通用 / 抛光 / 首件检验 / ITEM-PQC 外观")
        self.assertEqual(product["display_name"], "MAT-PQC / 抛光 / 首件检验 / ITEM-PQC 外观")
        self.assertTrue(product["is_effective"])
        self.item.refresh_from_db()
        self.assertEqual(self.item.standard, "无划痕")
        for params, expected in [
            ({"material": "null"}, common), ({"material_isnull": "true"}, common),
            ({"material": self.material.pk, "search": "光波导"}, product),
        ]:
            response = self.client.get(self.url("contents"), {"pageSize": 1, **params})
            self.assertEqual(response.status_code, 200, response.data)
            page = response.data["data"]
            self.assertEqual((page["total"], page["current"], page["pageSize"]), (1, 1, 1))
            self.assertEqual(page["records"][0]["id"], expected["id"])
        self.assertEqual(self.client.get(self.url("contents"), {"material": "x"}).status_code, 400)
        self.assertEqual(self.client.get(self.url("contents"), {"is_active": "false"}).data["data"]["total"], 0)

    def test_plan_can_only_bind_same_material_process_and_category(self):
        common_setting, _, common = self.linked_configuration(None)
        _, product_content, _ = self.linked_configuration(self.material.pk)
        other_process = ProcessStep.objects.create(code="STEP-PACK", name="包装")
        other_category = InspectionCategory.objects.create(code="PATROL", name="巡检", work_type="PROCESS")
        wrong_process = self.api_create("contents", {**self.content_payload(None), "process_step": other_process.pk})
        wrong_category = self.api_create("contents", {**self.content_payload(None), "inspection_category": other_category.pk})
        for content in (product_content, wrong_process, wrong_category):
            response = self.client.post(self.url("control-plans"), {**common, "content": content["id"]}, format="json")
            self.assertEqual(response.status_code, 400, response.data)
            self.assertIn("content", response.data)
        plan = self.api_create("control-plans", common)
        self.assertEqual(plan["category_setting_name"], self.category.name)
        self.assertEqual(plan["content_name"], self.item.name)
        self.assertEqual(plan["category_setting"], common_setting["id"])
        self.assertEqual(common_setting["display_name"], "通用 / 抛光 / 首件检验")
        self.assertIsNone(plan["material"])
        self.assertEqual(plan["frequency_interval"], 1)
        self.assertTrue(plan["is_effective"])
        response = self.client.get(self.url("control-plans"), {"material": "null", "search": self.item.code})
        self.assertEqual(response.data["data"]["total"], 1)

    def test_control_plan_frequency_and_uniqueness(self):
        _, _, payload = self.linked_configuration(self.material.pk)
        for values, error_field in (
            ({"sample_size": 0}, "sample_size"),
            ({"frequency_interval": 0}, "frequency_interval"),
            ({"frequency_interval": 2}, "frequency_interval"),
            ({"frequency_type": "per_units", "frequency_interval": 2}, "sample_size"),
            ({"frequency_type": "invalid"}, "frequency_type"),
        ):
            with self.subTest(values=values):
                response = self.client.post(self.url("control-plans"), {**payload, **values}, format="json")
                self.assertEqual(response.status_code, 400, response.data)
                self.assertIn(error_field, response.data)
        plan = self.api_create("control-plans", {**payload, "frequency_type": "per_units", "frequency_interval": 5})
        response = self.client.patch(self.url("control-plans", plan["id"]), {"sample_size": 6}, format="json")
        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(self.client.get(self.url("control-plans"), {"material": self.material.pk}).data["data"]["total"], 1)
        self.assertEqual(self.client.get(self.url("control-plans"), {"material_isnull": "true"}).data["data"]["total"], 0)
        self.api_create("control-plans", payload)
        self.assertEqual(self.client.post(self.url("control-plans"), payload, format="json").status_code, 400)
        with self.assertRaises(IntegrityError), transaction.atomic():
            PqcControlPlan.objects.filter(pk=plan["id"]).update(sample_size=0)

    def test_disabled_references_are_preserved_but_not_available_for_new_binding(self):
        setting, content, payload = self.linked_configuration(None)
        plan = self.api_create("control-plans", payload)
        self.method.is_active = False
        self.method.save(update_fields=["is_active"])
        result = self.client.get(self.url("contents", content["id"])).data["data"]
        self.assertEqual(result["check_method_name"], self.method.name)
        self.assertTrue(result["is_active"])
        self.assertFalse(result["is_effective"])
        for resource in ("contents", "control-plans"):
            self.assertEqual(self.client.get(self.url(resource), {"is_effective": "true"}).data["data"]["total"], 0)
            self.assertEqual(self.client.get(self.url(resource), {"is_effective": "false"}).data["data"]["total"], 1)
        response = self.client.post(self.url("contents"), self.content_payload(self.material.pk), format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("check_method", response.data)
        response = self.client.post(self.url("control-plans"), {**payload, "frequency_type": "per_shift"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("content", response.data)
        response = self.client.patch(self.url("category-settings", setting["id"]), {"is_active": False}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        response = self.client.patch(self.url("control-plans", plan["id"]), {"is_active": False}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertFalse(response.data["data"]["is_effective"])
        response = self.client.patch(self.url("control-plans", plan["id"]), {"is_active": True}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("category_setting", response.data)
        self.assertIn("content", response.data)

    def test_protect_and_prevent_range_change_for_linked_history(self):
        setting, content, payload = self.linked_configuration(None)
        plan = self.api_create("control-plans", payload)
        self.client.patch(self.url("control-plans", plan["id"]), {"is_active": False}, format="json")
        for resource, obj in (("category-settings", setting), ("contents", content)):
            response = self.client.patch(self.url(resource, obj["id"]), {"material": self.material.pk}, format="json")
            self.assertEqual(response.status_code, 400, response.data)
            response = self.client.delete(self.url(resource, obj["id"]))
            self.assertEqual(response.status_code, 409, response.data)
        for model in (self.process, self.category, self.method, self.item):
            with self.assertRaises(ProtectedError):
                model.delete()

    def test_common_uniqueness_and_disabled_filters(self):
        setting, content, _ = self.linked_configuration(None)
        for resource, record, payload in (
            ("category-settings", setting, self.scope(None)),
            ("contents", content, self.content_payload(None)),
        ):
            self.client.patch(self.url(resource, record["id"]), {"is_active": False}, format="json")
            response = self.client.post(self.url(resource), payload, format="json")
            self.assertEqual(response.status_code, 400, response.data)
            self.assertEqual(self.client.get(self.url(resource), {"is_active": "false"}).data["data"]["total"], 1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            PqcCategorySetting.objects.create(
                code="PQC-SETTING-DUPLICATE", process_step=self.process, inspection_category=self.category,
            )
        with self.assertRaises(IntegrityError), transaction.atomic():
            PqcInspectionContent.objects.create(
                code="PQC-CONTENT-DUPLICATE", process_step=self.process, inspection_category=self.category,
                item_name=self.item.name, value_type="TEXT", standard="无划痕", check_method=self.method,
            )

    def test_direct_content_creates_no_library_and_is_allowed_in_plans(self):
        initial_count = QcItemLibrary.objects.count()
        setting = self.api_create("category-settings", self.scope(None))
        payload = {
            **self.scope(None), "check_method": self.method.pk, "item_name": "   Film THICKNESS  ",
            "value_type": "NUMERIC", "tool": "千分尺", "standard": "厚度 2–4 μm", "unit": "μm",
            "lower_limit": "2.000000", "upper_limit": "4.000000", "is_key": True,
        }
        content = self.api_create("contents", payload)
        self.assertIsNone(content["item_library"])
        self.assertIsNone(content["item_library_code"])
        self.assertEqual(content["display_name"], "通用 / 抛光 / 首件检验 / Film THICKNESS")
        self.assertEqual(content["effective_standard"], "厚度 2–4 μm")
        self.assertTrue(content["is_key"])
        self.assertTrue(BusinessCode.objects.filter(pk=content["code"].lower(), owner_id=content["id"]).exists())
        self.assertEqual(QcItemLibrary.objects.count(), initial_count)
        duplicate = self.client.post(self.url("contents"), {**payload, "item_name": "film thickness"}, format="json")
        self.assertEqual(duplicate.status_code, 400, duplicate.data)
        self.assertIn("item_name", duplicate.data)
        bad_limits = self.client.patch(self.url("contents", content["id"]), {"upper_limit": "1"}, format="json")
        self.assertEqual(bad_limits.status_code, 400, bad_limits.data)
        plan = self.api_create("control-plans", {
            "category_setting": setting["id"], "content": content["id"], "frequency_type": "per_batch", "sample_size": 1,
        })
        self.assertEqual(plan["content_name"], "Film THICKNESS")
        self.assertTrue(plan["is_effective"])

    def test_existing_link_has_independent_snapshot(self):
        _, content, payload = self.linked_configuration(None)
        plan = self.api_create("control-plans", payload)
        self.item.name = "新库名称"
        self.item.code = "ITEM-PQC-NEW"
        self.item.standard = "新库标准"
        self.item.status = "DISABLED"
        self.item.save(update_fields=["name", "code", "standard", "status"])
        response = self.client.patch(self.url("contents", content["id"]), {"remark": "历史备注"}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        updated = response.data["data"]
        self.assertEqual(updated["item_name"], "外观")
        self.assertEqual(updated["item_library_name"], "外观")
        self.assertEqual(updated["item_library_code"], "ITEM-PQC")
        self.assertEqual(updated["standard"], "无划痕")
        response = self.client.get(self.url("control-plans", plan["id"]))
        self.assertEqual(response.data["data"]["content_name"], "外观")
        self.assertTrue(response.data["data"]["is_effective"])
        plans = self.client.get(self.url("control-plans"), {"is_effective": "true", "search": "ITEM-PQC"})
        self.assertEqual(plans.data["data"]["total"], 1)
        self.api_create("control-plans", {**payload, "frequency_type": "per_shift"})
        response = self.client.post(self.url("contents"), self.content_payload(self.material.pk), format="json")
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn("item_library", response.data)

    def test_historical_name_collision_does_not_block_remarks_or_toggle(self):
        _, first, _ = self.linked_configuration(None)
        legacy = PqcInspectionContent.objects.create(
            code="PQC-OLD-COLLISION", item_name="外观", standard="原特殊要求", value_type="TEXT", legacy_name_conflict=True,
            process_step=self.process, inspection_category=self.category, check_method=self.method,
        )
        for pk in (first["id"], legacy.pk):
            response = self.client.patch(self.url("contents", pk), {"item_name": "外观", "is_active": False, "remark": "保留"}, format="json")
            self.assertEqual(response.status_code, 200, response.data)
        response = self.client.patch(self.url("contents", legacy.pk), {"item_name": "外观（特殊）"}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        legacy.refresh_from_db()
        self.assertFalse(legacy.legacy_name_conflict)
