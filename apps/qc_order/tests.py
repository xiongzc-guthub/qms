import json
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.core.models import Menu, Role, User, UserRoleDisabled

from .models import ProcessSamplingItem


COMMAND = "import_process_sampling"


def mes_row(**changes):
    return dict(
        id=901, cardTaskId=100, woId=610, processId=62, qualityType=2, isQuality=0,
        cardNumber="TASK-01", shopTaskNo="SHOP-01", productCode="P-01", productName="  验收产品  ",
        productSpec="10 mm", processCode="OP-01", processName="工序一", createdDate="2026-12-01 09:00:00",
    ) | changes


class ProcessSamplingImportTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.source = Path(directory.name, "records.json")

    def run_import(self, payload, *, apply=False):
        self.source.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        out = StringIO()
        call_command(COMMAND, str(self.source), apply=apply, stdout=out)
        return out.getvalue()

    def test_default_dry_run_validates_without_database_queries(self):
        self.source.write_text(json.dumps({"records": [mes_row()]}), encoding="utf-8")
        out = StringIO()
        with self.assertNumQueries(0):
            call_command(COMMAND, str(self.source), stdout=out)
        self.assertIn("未读写数据库", out.getvalue())

    def test_apply_saves_only_whitelisted_fields_and_uses_row_id(self):
        first = mes_row(amount=3, basicUnit="件", batchNo="UNKNOWN", operator={"internal": "SECRET"})
        data = {"records": [first, first, mes_row(id=902)]}
        self.assertIn("新增 2 条", self.run_import(data, apply=True))
        entry = ProcessSamplingItem.objects.get(source_row_id="901")
        self.assertEqual(entry.inspection_type, "PROCESS")
        self.assertEqual(entry.product_name, "验收产品")
        self.assertEqual(entry.source_created_at, "2026-12-01 09:00:00")
        self.assertEqual(entry.task_card_id, ProcessSamplingItem.objects.get(source_row_id="902").task_card_id)
        fields = {field.name for field in entry._meta.concrete_fields}
        self.assertEqual(fields, {
            "id", "inspection_type", "source_row_id", "task_card_id", "work_order_id", "process_id", "task_card_no",
            "shop_task_no", "product_code", "product_name", "product_spec", "process_code", "process_name",
            "source_created_at", "imported_at",
        })
        self.assertTrue(entry._meta.db_table_comment)
        self.assertTrue(all(field.db_comment for field in entry._meta.concrete_fields))

    def test_again_does_not_overwrite_existing_record(self):
        self.run_import({"records": [mes_row()]}, apply=True)
        imported_at = ProcessSamplingItem.objects.get().imported_at
        output = self.run_import({"records": [mes_row(productName="更改名称")]}, apply=True)
        self.assertIn("已有 1 条未覆盖", output)
        entry = ProcessSamplingItem.objects.get()
        self.assertEqual(entry.product_name, "验收产品")
        self.assertEqual(entry.imported_at, imported_at)

    def test_invalid_or_conflicting_later_row_prevents_all_writes(self):
        for invalid in (mes_row(qualityType=9), mes_row(isQuality=1), mes_row(id="1"),
                        mes_row(productName="x" * 256), mes_row(productName="conflicts"), []):
            with self.subTest(invalid=invalid):
                with self.assertRaisesMessage(CommandError, "第 2 条"):
                    self.run_import({"records": [mes_row(), invalid]}, apply=True)
                self.assertFalse(ProcessSamplingItem.objects.exists())

    def test_invalid_document_or_remote_path_is_rejected(self):
        with self.assertRaisesMessage(CommandError, "records 数组"):
            self.run_import({"records": {}}, apply=True)
        self.source.write_text('{"records": [], "records": []}', encoding="utf-8")
        with self.assertRaisesMessage(CommandError, "JSON 格式不正确"):
            call_command(COMMAND, str(self.source), apply=True)
        for path in ("https://invalid.example/data.json", r"\\server\share\records.json"):
            with self.subTest(path=path), self.assertRaisesMessage(CommandError, "本地 JSON"):
                call_command(COMMAND, path, apply=True)

    def test_database_error_rolls_back_earlier_inserts(self):
        original = ProcessSamplingItem.objects.get_or_create

        def fail_on_second(**kwargs):
            if kwargs["source_row_id"] == "902":
                raise IntegrityError("测试写入失败")
            return original(**kwargs)

        with patch.object(ProcessSamplingItem.objects, "get_or_create", side_effect=fail_on_second):
            with self.assertRaisesMessage(CommandError, "已回滚"):
                self.run_import({"records": [mes_row(), mes_row(id=902)]}, apply=True)
        self.assertFalse(ProcessSamplingItem.objects.exists())

    def test_database_rejects_duplicate_key_and_unsupported_type(self):
        self.run_import({"records": [mes_row()]}, apply=True)
        fields = dict(source_row_id="901", task_card_id="100", work_order_id="610", process_id="62")
        for inspection_type in ("PROCESS", "INCOMING"):
            with self.subTest(inspection_type=inspection_type), self.assertRaises(IntegrityError), transaction.atomic():
                ProcessSamplingItem.objects.create(inspection_type=inspection_type, **fields)


@override_settings(ROOT_URLCONF="apps.qc_order.urls")
class ProcessSamplingViewSetTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="sampling-user")
        cls.owner = User.objects.create_user(username="sampling-admin", is_superuser=True)
        cls.role = Role.objects.create(name="过程检", code="PROCESS_QC")
        cls.menu, _ = Menu.objects.get_or_create(code="qc_process_sampling", defaults={"name": "待取样"})
        cls.entry = ProcessSamplingItem.objects.create(
            inspection_type="PROCESS", source_row_id="901", task_card_id="100", work_order_id="610",
            process_id="62", product_code="CODE-ABC", product_name="第一条", process_name="检测",
        )
        ProcessSamplingItem.objects.create(
            inspection_type="PROCESS", source_row_id="902", task_card_id="100", work_order_id="611",
            process_id="62", product_code="CODE-DEF", product_name="第二条",
        )

    def setUp(self):
        self.client = APIClient()
        self.list_url = reverse("qc-process-sampling-list")
        self.detail_url = reverse("qc-process-sampling-detail", args=[self.entry.pk])

    def authenticate(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")

    def grant(self):
        self.user.roles.add(self.role)
        self.role.menus.add(self.menu)

    def test_unauthenticated_and_without_menu_cannot_read(self):
        self.assertEqual(self.client.get(self.list_url).status_code, 401)
        self.authenticate(self.user)
        for url in (self.list_url, self.detail_url):
            self.assertEqual(self.client.get(url).status_code, 403)

    def test_effective_role_and_menu_type_are_required(self):
        self.grant()
        self.authenticate(self.user)
        self.assertEqual(self.client.get(self.list_url).status_code, 200)
        self.menu.menu_type = "BUTTON"
        self.menu.save(update_fields=["menu_type"])
        self.assertEqual(self.client.get(self.list_url).status_code, 403)
        self.menu.menu_type = "MENU"
        self.menu.save(update_fields=["menu_type"])
        self.role.is_active = False
        self.role.save(update_fields=["is_active"])
        self.assertEqual(self.client.get(self.list_url).status_code, 403)
        self.role.is_active = True
        self.role.save(update_fields=["is_active"])
        UserRoleDisabled.objects.create(user=self.user, role=self.role)
        self.assertEqual(self.client.get(self.list_url).status_code, 403)

    def test_list_search_pagination_and_detail_are_read_only(self):
        self.grant()
        self.authenticate(self.user)
        page = self.client.get(self.list_url, {"page": 2, "pageSize": 1}).data["data"]
        self.assertEqual((page["total"], page["current"], page["pageSize"]), (2, 2, 1))
        self.assertEqual(page["records"][0]["source_row_id"], "901")
        found = self.client.get(self.list_url, {"search": "检测"}).data["data"]
        self.assertEqual(found["total"], 1)
        self.assertEqual(found["records"][0]["product_code"], "CODE-ABC")
        payload = self.client.get(self.detail_url, {"search": "does not match"}).data
        self.assertEqual(payload["code"], 0)
        self.assertEqual(payload["data"]["id"], self.entry.pk)
        for name in ("quantity", "unit", "batch_no", "raw_payload"):
            self.assertNotIn(name, payload["data"])
        for method, url in (("post", self.list_url), ("put", self.detail_url), ("patch", self.detail_url),
                            ("delete", self.detail_url)):
            self.assertEqual(getattr(self.client, method)(url).status_code, 405)

    def test_superuser_can_read_but_not_write(self):
        self.authenticate(self.owner)
        self.assertEqual(self.client.get(self.list_url).status_code, 200)
        self.assertEqual(self.client.post(self.list_url).status_code, 405)
