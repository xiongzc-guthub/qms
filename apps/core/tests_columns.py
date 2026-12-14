"""账号级表格列设置的保存、覆盖、隔离、校验与注释回归。"""
from django.db import IntegrityError, connection, models, transaction
from django.urls import reverse
from rest_framework.test import APIClient, APITestCase

from .models import TableColumnPreference, User

COLUMNS = [
    {"key": "material_code", "label": "物料编码", "visible": True},
    {"key": "material_name", "label": "物料名称", "visible": False},
]


class TableColumnPreferenceTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.first = User.objects.create_user(username="column-user-a", password="qms-test-pass-1")
        cls.second = User.objects.create_user(username="column-user-b", password="qms-test-pass-1")
        cls.other = APIClient()

    def setUp(self):
        self.url = reverse("prefs-columns")
        self.other.force_authenticate(self.second)
        self.client.force_authenticate(self.first)

    def put(self, payload, client=None):
        return (client or self.client).put(self.url, payload, format="json")

    def stored_columns(self, owner, page_key):
        return TableColumnPreference.objects.get(owner=owner, page_key=page_key).columns

    def test_requires_authentication_for_every_action(self):
        anonymous = APIClient()
        self.assertEqual(anonymous.get(self.url).status_code, 401)
        self.assertEqual(self.put({"page_key": "qc-plan", "columns": COLUMNS}, client=anonymous).status_code, 401)
        self.assertEqual(anonymous.delete(f"{self.url}?page_key=qc-plan").status_code, 401)
        anonymous.credentials(HTTP_AUTHORIZATION="Bearer not-a-jwt")
        self.assertEqual(anonymous.get(self.url).status_code, 401)
        self.assertFalse(TableColumnPreference.objects.exists())

    def test_create_read_and_update_single_page(self):
        self.assertEqual(self.client.get(self.url).data, {"code": 0, "data": {"items": []}})
        created = self.put({"page_key": "qc-plan", "columns": COLUMNS})
        self.assertEqual(created.status_code, 200, created.data)
        self.assertEqual(created.data["code"], 0)
        self.assertEqual(created.data["data"]["page_key"], "qc-plan")
        self.assertEqual(created.data["data"]["columns"], COLUMNS)
        self.assertEqual(sorted(created.data["data"]), ["columns", "page_key", "updated_at"])
        self.assertRegex(created.data["data"]["updated_at"], r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
        self.assertEqual(TableColumnPreference.objects.filter(owner=self.first).count(), 1)

        fetched = self.client.get(f"{self.url}?page_key=qc-plan").data["data"]
        self.assertEqual(fetched["columns"], COLUMNS)
        fresh = APIClient()
        fresh.force_authenticate(self.first)
        self.assertEqual(fresh.get(f"{self.url}?page_key=qc-plan").data["data"], fetched)

        updated_columns = [
            {"key": "material_code", "label": "物料编号", "visible": True},
            {"key": "spec", "label": "规格", "visible": True},
        ]
        updated = self.put({"page_key": "qc-plan", "columns": updated_columns})
        self.assertEqual(updated.status_code, 200, updated.data)
        self.assertEqual(updated.data["data"]["columns"], updated_columns)
        self.assertEqual(TableColumnPreference.objects.filter(owner=self.first).count(), 1)
        record = TableColumnPreference.objects.get(owner=self.first, page_key="qc-plan")
        self.assertEqual(record.columns, updated_columns)
        self.assertGreaterEqual(record.updated_at, record.created_at)
        self.assertEqual(fresh.get(f"{self.url}?page_key=qc-plan").data["data"]["columns"], updated_columns)

    def test_missing_page_returns_empty_placeholder(self):
        self.assertEqual(self.client.get(f"{self.url}?page_key=qc-plan").data, {"code": 0, "data": None})

    def test_accounts_are_isolated_and_owner_is_never_accepted(self):
        self.assertEqual(self.put({"page_key": "qc-plan", "columns": COLUMNS}).status_code, 200)
        self.assertEqual(self.other.get(self.url).data, {"code": 0, "data": {"items": []}})
        self.assertEqual(self.other.get(f"{self.url}?page_key=qc-plan").data, {"code": 0, "data": None})
        self.assertEqual(self.other.get(f"{self.url}?owner={self.first.pk}").data, {"code": 0, "data": {"items": []}})
        for payload in (
            {"page_key": "qc-plan", "columns": COLUMNS, "owner": self.second.pk},
            {"page_key": "qc-plan", "columns": COLUMNS, "user": self.second.pk},
            {"owner": self.second.pk, "columns": COLUMNS},
        ):
            with self.subTest(payload=sorted(payload)):
                response = self.put(payload, client=self.other)
                self.assertEqual(response.status_code, 400, response.data)
                self.assertIn("只允许提交 page_key 和 columns", response.data["non_field_errors"][0])
        self.assertEqual(self.put({"page_key": "qc-plan", "columns": COLUMNS}, client=self.other).status_code, 200)
        self.assertEqual(TableColumnPreference.objects.filter(page_key="qc-plan").count(), 2)

        # 删除只作用于当前账号，另一个账号的设置不受影响。
        self.assertEqual(self.other.delete(f"{self.url}?page_key=qc-plan&owner={self.first.pk}").status_code, 200)
        self.assertTrue(TableColumnPreference.objects.filter(owner=self.first, page_key="qc-plan").exists())
        self.assertFalse(TableColumnPreference.objects.filter(owner=self.second).exists())

    def test_list_returns_all_pages_of_current_account_only(self):
        for page_key in ("qc-plan", "md-materials", "qc-incoming-sampling"):
            self.assertEqual(self.put({"page_key": page_key, "columns": COLUMNS}).status_code, 200)
        self.assertEqual(self.put({"page_key": "qc-pqc", "columns": COLUMNS}, client=self.other).status_code, 200)
        items = self.client.get(self.url).data["data"]["items"]
        self.assertEqual(
            [item["page_key"] for item in items],
            ["md-materials", "qc-incoming-sampling", "qc-plan"],
        )
        for item in items:
            self.assertEqual(sorted(item), ["columns", "page_key", "updated_at"])
            self.assertEqual(item["columns"], COLUMNS)

    def test_delete_removes_single_page_only(self):
        for page_key in ("qc-plan", "md-materials"):
            self.put({"page_key": page_key, "columns": COLUMNS})
        removed = self.client.delete(f"{self.url}?page_key=qc-plan")
        self.assertEqual(removed.status_code, 200)
        self.assertEqual(removed.data, {"code": 0, "data": {"page_key": "qc-plan"}})
        self.assertEqual(
            [item["page_key"] for item in self.client.get(self.url).data["data"]["items"]],
            ["md-materials"],
        )
        again = self.client.delete(f"{self.url}?page_key=qc-plan")
        self.assertEqual(again.status_code, 404)
        self.assertEqual(again.data["code"], 404)
        self.assertIn("不存在", again.data["detail"])
        self.assertEqual(self.client.delete(self.url).status_code, 400)
        self.assertEqual(self.client.delete(f"{self.url}?page_key=Qc Plan").status_code, 400)

    def test_rejects_invalid_payload(self):
        bad_payloads = (
            {"columns": COLUMNS},
            {"page_key": "qc-plan"},
            {"page_key": "qc-plan", "columns": []},
            {"page_key": "qc-plan", "columns": COLUMNS, "extra": 1},
            [],
            {"page_key": 1, "columns": COLUMNS},
            {"page_key": "", "columns": COLUMNS},
            {"page_key": "-qc-plan", "columns": COLUMNS},
            {"page_key": "Qc-Plan", "columns": COLUMNS},
            {"page_key": "qc_plan", "columns": COLUMNS},
            {"page_key": "qc-plan/", "columns": COLUMNS},
            {"page_key": "a" * 65, "columns": COLUMNS},
            {"page_key": "qc-plan", "columns": {}},
            {"page_key": "qc-plan", "columns": ["material_code"]},
            {"page_key": "qc-plan", "columns": [{"key": "a", "label": "A"}]},
            {"page_key": "qc-plan", "columns": [{"key": "a", "label": "A", "visible": "yes"}]},
            {"page_key": "qc-plan", "columns": [{"key": "a", "label": "A", "visible": 1}]},
            {"page_key": "qc-plan", "columns": [{"key": "a", "label": "A", "visible": None}]},
            {"page_key": "qc-plan", "columns": [{"key": "a", "label": "A", "visible": True, "width": 120}]},
            {"page_key": "qc-plan", "columns": [{"key": "a-b", "label": "A", "visible": True}]},
            {"page_key": "qc-plan", "columns": [{"key": "a b", "label": "A", "visible": True}]},
            {"page_key": "qc-plan", "columns": [{"key": "物料", "label": "A", "visible": True}]},
            {"page_key": "qc-plan", "columns": [{"key": "a" * 65, "label": "A", "visible": True}]},
            {"page_key": "qc-plan", "columns": [{"key": 1, "label": "A", "visible": True}]},
            {"page_key": "qc-plan", "columns": [{"key": "a", "label": "", "visible": True}]},
            {"page_key": "qc-plan", "columns": [{"key": "a", "label": "   ", "visible": True}]},
            {"page_key": "qc-plan", "columns": [{"key": "a", "label": "名" * 65, "visible": True}]},
            {"page_key": "qc-plan", "columns": [{"key": "a", "label": 5, "visible": True}]},
        )
        for payload in bad_payloads:
            with self.subTest(payload=repr(payload)[:110]):
                response = self.put(payload)
                self.assertEqual(response.status_code, 400)
                self.assertIsInstance(response.data, dict)
                self.assertTrue(response.data)
        self.assertFalse(TableColumnPreference.objects.exists())

    def test_rejects_duplicate_keys_and_all_hidden_columns(self):
        duplicates = {"page_key": "qc-plan", "columns": [
            {"key": "material_code", "label": "物料编码", "visible": True},
            {"key": "material_code", "label": "物料编号", "visible": True},
        ]}
        response = self.put(duplicates)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["columns"], ["列原名称不能重复。"])

        hidden = {"page_key": "qc-plan", "columns": [{"key": "material_code", "label": "物料编码", "visible": False}]}
        response = self.put(hidden)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["columns"], ["至少保留一列显示。"])
        self.assertFalse(TableColumnPreference.objects.exists())

    def test_error_shapes_are_chinese_and_actionable(self):
        for payload in ({"page_key": "qc-plan"}, [], {"page_key": "Bad", "columns": COLUMNS}):
            with self.subTest(payload=repr(payload)):
                response = self.put(payload)
                self.assertEqual(response.status_code, 400)
                self.assertRegex(str(response.data), r"[\u4e00-\u9fff]")
        self.assertEqual(self.client.get(f"{self.url}?page_key=Bad").status_code, 400)
        self.assertEqual(self.client.delete(f"{self.url}?page_key=Bad").status_code, 400)
        malformed = self.client.generic("PUT", self.url, "{bad", content_type="application/json")
        self.assertEqual(malformed.status_code, 400)
        self.assertIn("detail", malformed.data)
        self.assertEqual(self.client.post(self.url, {}, format="json").status_code, 405)
        self.assertEqual(self.client.get(f"{self.url}?page_key=bad/../x").status_code, 400)

    def test_accepts_boundary_page_key_and_column_count(self):
        self.assertEqual(self.put({"page_key": "0", "columns": COLUMNS}).status_code, 200)
        self.assertEqual(self.put({"page_key": "a" * 64, "columns": COLUMNS}).status_code, 200)
        self.assertEqual(self.put({"page_key": "qc-plan", "columns": COLUMNS + [
            {"key": "a.b_C9", "label": "带点和下划线", "visible": False},
        ]}).status_code, 200)
        columns = [
            {"key": f"col{i:03d}", "label": f"列{i}", "visible": i != 1}
            for i in range(TableColumnPreference.MAX_COLUMNS)
        ]
        self.assertEqual(self.put({"page_key": "md-materials", "columns": columns}).status_code, 200)
        self.assertEqual(self.stored_columns(self.first, "md-materials"), columns)
        over = columns + [{"key": "col_extra", "label": "超限列", "visible": False}]
        self.assertEqual(self.put({"page_key": "qc-pqc", "columns": over}).status_code, 400)
        self.assertEqual(TableColumnPreference.objects.filter(owner=self.first).count(), 4)

    def test_unique_constraint_rejects_duplicate_account_page(self):
        TableColumnPreference.objects.create(owner=self.first, page_key="qc-plan", columns=COLUMNS)
        with self.assertRaises(IntegrityError), transaction.atomic():
            TableColumnPreference.objects.create(owner=self.first, page_key="qc-plan", columns=COLUMNS)
        # 重复提交走覆盖而不是新增；数据库唯一约束是最后一道防线。
        replacement = [{"key": "material_code", "label": "物料编号", "visible": True}]
        self.assertEqual(self.put({"page_key": "qc-plan", "columns": replacement}).status_code, 200)
        self.assertEqual(TableColumnPreference.objects.filter(owner=self.first, page_key="qc-plan").count(), 1)
        self.assertEqual(self.stored_columns(self.first, "qc-plan"), replacement)
        self.assertEqual(self.put({"page_key": "qc-plan", "columns": COLUMNS}, client=self.other).status_code, 200)
        self.assertEqual(TableColumnPreference.objects.filter(page_key="qc-plan").count(), 2)

    def test_deleting_account_cascades_preferences(self):
        self.put({"page_key": "qc-plan", "columns": COLUMNS})
        self.assertTrue(TableColumnPreference.objects.filter(owner=self.first, page_key="qc-plan").exists())
        self.first.delete()
        self.assertFalse(TableColumnPreference.objects.filter(page_key="qc-plan").exists())

    def test_model_metadata_and_comments_are_populated(self):
        model = TableColumnPreference
        self.assertEqual(model._meta.verbose_name, "个人表格列设置")
        self.assertEqual(model._meta.verbose_name_plural, "个人表格列设置")
        self.assertRegex(model._meta.db_table_comment, r"[\u4e00-\u9fff]")
        for field in model._meta.concrete_fields:
            with self.subTest(field=field.name):
                self.assertRegex(str(field.verbose_name), r"[\u4e00-\u9fff]")
                self.assertTrue(field.db_comment, f"{field.name} 缺少 db_comment")
                self.assertRegex(str(field.db_comment), r"[\u4e00-\u9fff]")
        self.assertEqual(
            {field.name for field in model._meta.concrete_fields},
            {"id", "owner", "page_key", "columns", "created_at", "updated_at"},
        )
        self.assertEqual(model._meta.get_field("page_key").max_length, 64)
        self.assertEqual(model._meta.get_field("page_key").help_text, "前端页面的稳定标识，由字母、数字和短横线组成，如 qc-plan")
        self.assertTrue(model._meta.get_field("created_at").auto_now_add)
        self.assertTrue(model._meta.get_field("updated_at").auto_now)
        self.assertEqual(model._meta.get_field("owner").remote_field.model, User)
        constraints = [item for item in model._meta.constraints if isinstance(item, models.UniqueConstraint)]
        self.assertEqual([tuple(item.fields) for item in constraints], [("owner", "page_key")])
        self.assertEqual(constraints[0].name, "uq_core_table_column_owner_page")
        if connection.vendor != "postgresql":
            self.skipTest("数据库注释须在 PostgreSQL 验证")
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT obj_description(%s::regclass), "
                "COUNT(*) FILTER (WHERE NULLIF(col_description(attrelid, attnum), '') IS NULL) "
                "FROM pg_attribute WHERE attrelid = %s::regclass AND attnum > 0 AND NOT attisdropped",
                [model._meta.db_table, model._meta.db_table],
            )
            table_comment, missing = cursor.fetchone()
        self.assertEqual(table_comment, model._meta.db_table_comment)
        self.assertEqual(missing, 0)

    def test_migration_is_applied_and_columns_exist(self):
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name = %s",
                [TableColumnPreference._meta.db_table],
            )
            self.assertEqual(
                {row[0] for row in cursor.fetchall()},
                {"id", "owner_id", "page_key", "columns", "created_at", "updated_at"},
            )
            cursor.execute(
                "SELECT COUNT(*) FROM django_migrations WHERE app = %s AND name = %s",
                ["core", "0021_table_column_preference"],
            )
            self.assertEqual(cursor.fetchone()[0], 1)