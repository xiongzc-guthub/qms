from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework.test import APITestCase

from apps.core.models import Dept, Menu, Role

from .models import Personnel, Supplier


class DirectoryApiTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        user = get_user_model()
        cls.admin = user.objects.create(username="directory-admin", is_superuser=True)
        cls.operator = user.objects.create(username="directory-operator", name="档案维护员")
        cls.other_user = user.objects.create(username="directory-other")
        cls.personnel_menu, _ = Menu.objects.get_or_create(code="md:personnel:list", defaults={"name": "人员主数据"})
        cls.supplier_menu, _ = Menu.objects.get_or_create(code="md:supplier:list", defaults={"name": "供应商主数据"})
        cls.personnel_role = Role.objects.create(name="人员维护角色测试", code="DIRECTORY_PERSONNEL")
        cls.supplier_role = Role.objects.create(name="供应商角色测试", code="DIRECTORY_SUPPLIER", is_active=False)
        cls.personnel_role.menus.add(cls.personnel_menu)
        cls.supplier_role.menus.add(cls.supplier_menu)
        cls.operator.roles.add(cls.personnel_role, cls.supplier_role)
        cls.dept = Dept.objects.create(name="目录质量部", code="DIRQA")
        cls.disabled_dept = Dept.objects.create(name="已停用目录部门", is_active=False)
        cls.orphan_dept = Dept.objects.create(name="待归属目录部门", parent=cls.disabled_dept)

    def test_access_requires_resource_specific_active_role_or_superuser(self):
        personnel, suppliers, departments = map(reverse, ("personnel-list", "supplier-list", "personnel-departments"))
        self.assertEqual(self.client.get(personnel).status_code, 401)
        self.client.force_authenticate(self.other_user)
        self.assertEqual(self.client.get(personnel).status_code, 403)
        self.assertEqual(self.client.get(departments).status_code, 403)
        self.client.force_authenticate(self.operator)
        self.assertEqual(self.client.get(personnel).status_code, 200)
        self.assertEqual(self.client.get(suppliers).status_code, 403)
        self.supplier_role.is_active = True
        self.supplier_role.save(update_fields=["is_active"])
        self.assertEqual(self.client.get(suppliers).status_code, 200)
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.get(suppliers).status_code, 200)

    def test_personnel_maintenance_does_not_create_login(self):
        self.client.force_authenticate(self.operator)
        url = reverse("personnel-list")
        user_count = get_user_model().objects.count()
        payload = {"name": "  检验人员甲  ", "dept": self.dept.pk, "position": "检验员", "email": "qa@example.org"}
        created = self.client.post(url, payload, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        row = created.data["data"]
        self.assertTrue(row["code"].startswith("PER-"))
        self.assertEqual(row["name"], "检验人员甲")
        self.assertEqual(row["dept_name"], self.dept.name)
        self.assertEqual(row["created_by"], self.operator.pk)
        self.assertEqual(row["created_by_name"], self.operator.name)
        self.assertEqual(get_user_model().objects.count(), user_count)
        self.assertEqual(self.client.post(url, {**payload, "dept": self.disabled_dept.pk}, format="json").status_code, 400)

        detail = reverse("personnel-detail", args=[row["id"]])
        self.client.force_authenticate(self.admin)
        updated = self.client.patch(detail, {"is_active": False, "created_by": self.admin.pk}, format="json")
        self.assertEqual(updated.status_code, 200, updated.data)
        self.assertEqual(updated.data["data"]["created_by"], self.operator.pk)
        self.assertEqual(updated.data["data"]["updated_by"], self.admin.pk)
        matches = self.client.get(url, {"is_active": "false", "dept": self.dept.pk, "search": "检验员"}).data["data"]
        self.assertEqual([record["id"] for record in matches["records"]], [row["id"]])
        self.assertEqual(self.client.delete(detail).status_code, 405)
        self.assertTrue(Personnel.objects.filter(pk=row["id"], code=row["code"], is_active=False).exists())

    def test_active_departments_no_dangling_parent(self):
        self.client.force_authenticate(self.operator)
        child = Dept.objects.create(name="目录下级部门", parent=self.dept)
        response = self.client.get(reverse("personnel-departments"))
        self.assertEqual(response.status_code, 200, response.data)
        records = {entry["id"]: entry for entry in response.data["data"]}
        self.assertEqual(records[child.pk]["parent"], self.dept.pk)
        self.assertIsNone(records[self.orphan_dept.pk]["parent"])
        self.assertNotIn(self.disabled_dept.pk, records)

    def test_supplier_validation_global_code_and_filters(self):
        self.client.force_authenticate(self.admin)
        url = reverse("supplier-list")
        personnel = Personnel.objects.create(code="PER-CONFLICT", name="编码验证人员")
        conflict = self.client.post(url, {"name": "冲突供应商", "code": personnel.code.lower()}, format="json")
        self.assertEqual(conflict.status_code, 400, conflict.data)
        self.assertIn("code", conflict.data)
        for bad in ("-0.01", "100.01", "12.345"):
            invalid = self.client.post(url, {"name": "税率无效", "tax_rate": bad}, format="json")
            self.assertEqual(invalid.status_code, 400, invalid.data)
            self.assertIn("tax_rate", invalid.data)
        created = self.client.post(url, {"name": "镜片供应商", "address": "上海浦东", "supplier_type": "材料", "tax_rate": "13.00"}, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        row = created.data["data"]
        self.assertTrue(row["code"].startswith("SUP-"))
        self.assertEqual(row["tax_rate"], "13.00")
        detail = reverse("supplier-detail", args=[row["id"]])
        none = self.client.patch(detail, {"tax_rate": None}, format="json")
        self.assertEqual(none.status_code, 200, none.data)
        self.assertIsNone(none.data["data"]["tax_rate"])
        matched = self.client.get(url, {"supplier_type": "材料", "search": "浦东", "pageSize": 1}).data["data"]
        self.assertEqual(matched["total"], 1)
        self.assertEqual(matched["records"][0]["id"], row["id"])
        self.assertEqual(self.client.patch(detail, {"is_active": False}, format="json").status_code, 200)
        self.assertEqual(self.client.delete(detail).status_code, 405)
        self.assertTrue(Supplier.objects.filter(pk=row["id"], code=row["code"], is_active=False).exists())
