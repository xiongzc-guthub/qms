from django.db.models.deletion import ProtectedError
from django.test import TestCase

from apps.qc_item.models import QcItemLibrary

from .models import PlanCategory, QcItem, QcPlan
from .serializers import QcPlanDetailSerializer


class PlanItemLibraryTests(TestCase):
    def setUp(self):
        self.library = QcItemLibrary.objects.create(
            code="ITEM-0001", name="外观", standard="无划痕", tool="目视",
        )
        self.plan = QcPlan.objects.create(plan_no="QP-01", name="来料质检")

    def edit_items(self, items, **kwargs):
        serializer = QcPlanDetailSerializer(
            self.plan, data={"items": items, **kwargs}, partial=True,
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)
        serializer.save()
        return serializer.data["items"]

    def test_create_link_and_manual_items(self):
        serializer = QcPlanDetailSerializer(data={
            "plan_no": "QP-02", "name": "过程检验", "items": [
                {"item_library": self.library.pk, "standard": "方案特定标准"},
                {"name": "测量", "standard": "大于 10"},
            ],
        })
        self.assertTrue(serializer.is_valid(), serializer.errors)
        plan = serializer.save()
        linked, manual = plan.items.all()
        self.assertEqual(linked.item_library_id, self.library.pk)
        self.assertEqual((linked.name, linked.standard, linked.tool), ("外观", "方案特定标准", "目视"))
        self.assertIsNone(manual.item_library_id)
        self.assertEqual(manual.standard, "大于 10")
        self.assertEqual(serializer.data["items"][0]["item_library_code"], "ITEM-0001")
        self.assertIsNone(serializer.data["items"][1]["item_library_code"])

    def test_disabled_link_and_manual_row_keep_ids_and_snapshots(self):
        legacy = QcItem.objects.create(plan=self.plan, name="旧手录项", standard="旧标准")
        result = self.edit_items([{"item_library": self.library.pk}, {"id": legacy.pk}])
        linked_id = result[0]["id"]
        self.library.status = "DISABLED"
        self.library.name = "新库名"
        self.library.standard = "新库标准"
        self.library.tool = "新库工具"
        self.library.save()
        self.plan = QcPlan.objects.prefetch_related("items").get(pk=self.plan.pk)
        result = self.edit_items([
            {"id": legacy.pk, "remark": "新增备注"},
            {"id": linked_id, "item_library": self.library.pk},
        ])
        self.assertEqual([row["id"] for row in result], [legacy.pk, linked_id])
        self.assertEqual(result[0]["remark"], "新增备注")
        self.assertEqual(result[0]["standard"], "旧标准")
        self.assertEqual(result[1]["item_library"], self.library.pk)
        self.assertEqual([result[1][key] for key in ("name", "standard", "tool")], ["外观", "无划痕", "目视"])
        with self.assertRaises(ProtectedError):
            self.library.delete()

    def test_disabled_item_cannot_be_added_or_bound_to_manual_row(self):
        self.library.status = "DISABLED"
        self.library.save()
        row = QcItem.objects.create(plan=self.plan, name="手录", standard="标准")
        for payload in ({"item_library": self.library.pk}, {"id": row.pk, "item_library": self.library.pk}):
            with self.subTest(payload=payload):
                serializer = QcPlanDetailSerializer(self.plan, data={"items": [payload]}, partial=True)
                self.assertFalse(serializer.is_valid())
                self.assertIn("item_library", serializer.errors["items"][0])

    def test_omission_preserves_link_and_null_unlinks_without_refresh(self):
        result = self.edit_items([{"item_library": self.library.pk}])
        row_id = result[0]["id"]
        self.assertEqual(self.edit_items([{"id": row_id}])[0]["item_library"], self.library.pk)
        result = self.edit_items([{"id": row_id, "item_library": None}])
        self.assertIsNone(result[0]["item_library"])
        self.assertEqual(result[0]["standard"], "无划痕")

    def test_reject_foreign_row_duplicate_id_and_incomplete_manual_item(self):
        row = QcItem.objects.create(plan=self.plan, name="手录", standard="标准")
        other = QcPlan.objects.create(plan_no="QP-03", name="其他方案")
        foreign = QcItem.objects.create(plan=other, name="其它项目", standard="其它标准")
        for items, error_row, field in (
            ([{"id": foreign.pk}], 0, "id"),
            ([{"id": row.pk}, {"id": row.pk}], 1, "id"),
            ([{"name": "没有标准"}], 0, "standard"),
        ):
            with self.subTest(items=items):
                serializer = QcPlanDetailSerializer(self.plan, data={"items": items}, partial=True)
                self.assertFalse(serializer.is_valid())
                self.assertIn(field, serializer.errors["items"][error_row])

    def test_disabled_category_only_allowed_on_the_plan_already_using_it(self):
        disabled = PlanCategory.objects.create(name="停用分类", is_active=False)
        new = QcPlanDetailSerializer(data={"plan_no": "QP-04", "name": "新方案", "category": disabled.pk})
        self.assertFalse(new.is_valid())
        self.assertIn("category", new.errors)
        rebind = QcPlanDetailSerializer(self.plan, data={"category": disabled.pk}, partial=True)
        self.assertFalse(rebind.is_valid())
        self.assertIn("category", rebind.errors)
        self.plan.category = disabled
        self.plan.save()
        for partial in (True, False):
            saved = QcPlanDetailSerializer(self.plan, data={
                "plan_no": self.plan.plan_no, "name": self.plan.name, "category": disabled.pk,
            }, partial=partial)
            self.assertTrue(saved.is_valid(), saved.errors)
