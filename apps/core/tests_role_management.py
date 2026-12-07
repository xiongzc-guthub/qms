"""系统角色维护、菜单授权及登录账号绑定回归测试。"""
from django.urls import reverse
from rest_framework.test import APITestCase

from .models import Menu, Role, User


class RoleManagementTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.operator = User.objects.create_superuser(username="roles-operator")
        cls.other_admin = User.objects.create_superuser(username="roles-other-superuser")
        cls.member = User.objects.create_user(username="inspector-wang", name="王质检")
        cls.replacement = User.objects.create_user(username="inspector-chen", name="陈质检")
        cls.inactive = User.objects.create_user(username="inspector-inactive", is_active=False)
        cls.admin, _ = Role.objects.get_or_create(code="admin", defaults={"name": "系统管理员"})
        cls.own = Role.objects.create(code="OWN", name="本人角色")
        cls.operator.roles.add(cls.admin, cls.own)
        cls.group = Menu.objects.create(code="testroles.business", name="业务目录")
        cls.link = Menu.objects.create(code="testroles.list", name="业务模块", path="/qa/test", parent=cls.group)
        cls.button = Menu.objects.create(code="testroles.write", name="保存", menu_type="BUTTON", parent=cls.link)
        cls.hidden = Menu.objects.create(code="testroles.hidden", name="隐藏", path="/qa/hidden", is_visible=False)
        cls.hidden_child = Menu.objects.create(code="testroles.hidden.child", name="不可见分支", path="/qa/child", parent=cls.hidden)
        cls.system = Menu.objects.create(code="sys:testroles", name="系统管理", path="/sys/testroles")
        cls.system_child = Menu.objects.create(code="testroles.unsafe", name="系统子功能", path="/qa/system-child", parent=cls.system)
        cls.empty_group = Menu.objects.create(code="testroles.empty", name="空目录")

    def setUp(self):
        self.client.force_authenticate(self.operator)
        self.role_list = reverse("role-list")

    def role(self, obj):
        return reverse("role-detail", args=[obj.pk])

    def users(self, obj):
        return reverse("role-users", args=[obj.pk])

    def test_permissions_management_requires_superuser_login_me_is_unaffected(self):
        self.member.is_staff = True
        self.member.roles.add(self.admin)
        self.client.force_authenticate(self.member)
        for url in (self.role_list, self.role(self.admin), reverse("role-menu-tree"), self.users(self.own), reverse("menu-list")):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(self.role_list, {"name": "越权", "code": "BAD"}, format="json").status_code, 403)
        self.assertEqual(self.client.get(reverse("me")).status_code, 200)

    def test_role_crud_filter_and_automatic_ancestor_grant(self):
        response = self.client.post(self.role_list, {"name": "来料操作", "code": "QUALITY-QA", "menu_ids": [self.button.pk]}, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertCountEqual(response.data["menu_ids"], [self.group.pk, self.link.pk, self.button.pk])
        self.assertEqual(set(response.data["menu_codes"]), {self.group.code, self.link.code, self.button.code})
        role = Role.objects.get(pk=response.data["id"])
        self.assertFalse(response.data["is_system"])
        self.assertEqual(response.data["user_count"], 0)
        response = self.client.patch(self.role(role), {"is_active": False, "remark": "已停用"}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertCountEqual(response.data["menu_ids"], [self.group.pk, self.link.pk, self.button.pk])
        for term in ("来料", "quality-qa"):
            response = self.client.get(self.role_list, {"search": term, "is_active": "false", "pageSize": 1})
            self.assertEqual(response.data["data"]["total"], 1)
            self.assertEqual(response.data["data"]["records"][0]["id"], role.pk)
        response = self.client.patch(self.role(role), {"is_active": True, "menu_ids": []}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(response.data["is_active"])
        self.assertEqual(response.data["menu_ids"], [])
        self.assertEqual(self.client.delete(self.role(role)).status_code, 204)

    def test_tree_excludes_system_hidden_empty_and_cyclic_branches(self):
        cycle = Menu.objects.create(code="testroles.cycle", name="循环甲", path="/qa/cyclic")
        member = Menu.objects.create(code="testroles.cycle.member", name="循环乙", path="/qa/cyclic-member", parent=cycle)
        Menu.objects.filter(pk=cycle.pk).update(parent=member)
        response = self.client.get(reverse("role-menu-tree"))
        self.assertEqual(response.status_code, 200, response.data)
        roots = {node["id"]: node for node in response.data["data"]}
        branch = roots[self.group.pk]
        self.assertEqual(branch["children"][0]["id"], self.link.pk)
        self.assertEqual(branch["children"][0]["children"][0]["id"], self.button.pk)
        for menu in (self.hidden, self.hidden_child, self.system, self.system_child, self.empty_group, cycle, member):
            self.assertNotIn(menu.pk, roots)
            response = self.client.post(self.role_list, {"name": "无效", "code": "INVALID", "menu_ids": [menu.pk]}, format="json")
            self.assertEqual(response.status_code, 400, response.data)
            self.assertIn("menu_ids", response.data)

    def test_admin_and_current_user_roles_cannot_change_permissions_or_status(self):
        for role in (self.admin, self.own):
            for data in ({"is_active": False}, {"code": "TEMP"}, {"menu_ids": [self.link.pk]}):
                response = self.client.patch(self.role(role), data, format="json")
                self.assertEqual(response.status_code, 400, response.data)
            response = self.client.patch(self.role(role), {"remark": "允许维护备注"}, format="json")
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual(self.client.delete(self.role(role)).status_code, 409)
        reserved = self.client.post(self.role_list, {"name": "仿冒", "code": "ADMIN"}, format="json")
        self.assertEqual(reserved.status_code, 400, reserved.data)
        self.assertIn("code", reserved.data)

    def test_role_account_view_is_read_only_and_preserves_existing_links(self):
        role = Role.objects.create(code="IQC-ROLE", name="来料执行")
        role.menus.set([self.group, self.link])
        role.users.set([self.member, self.other_admin, self.inactive])
        response = self.client.get(self.users(role), {"search": "陈质检", "pageSize": 1})
        self.assertEqual(response.status_code, 200, response.data)
        page = response.data["data"]
        self.assertCountEqual(page["user_ids"], [self.member.pk, self.other_admin.pk, self.inactive.pk])
        self.assertCountEqual(page["locked_user_ids"], [self.other_admin.pk, self.inactive.pk])
        self.assertEqual([row["id"] for row in page["records"]], [self.replacement.pk])
        response = self.client.put(self.users(role), {"user_ids": [self.replacement.pk]}, format="json")
        self.assertEqual(response.status_code, 405, response.data)
        self.assertCountEqual(role.users.values_list("id", flat=True), [self.member.pk, self.other_admin.pk, self.inactive.pk])
        self.assertEqual(self.client.delete(self.role(role)).status_code, 409)
        self.assertEqual(self.client.put(self.users(self.admin), {"user_ids": [self.replacement.pk]}, format="json").status_code, 405)

    def test_menu_definition_cannot_rewrite_already_granted_permissions(self):
        self.own.menus.add(self.link)
        url = reverse("menu-detail", args=[self.link.pk])
        changed = self.client.patch(url, {"name": "新显示名"}, format="json")
        self.assertEqual(changed.status_code, 200, changed.data)
        changed = self.client.patch(url, {"code": "testroles.elevated"}, format="json")
        self.assertEqual(changed.status_code, 400, changed.data)
        self.assertIn("code", changed.data)
        ancestor = reverse("menu-detail", args=[self.group.pk])
        self.assertEqual(self.client.patch(ancestor, {"is_visible": False}, format="json").status_code, 400)
        self.assertEqual(self.client.delete(ancestor).status_code, 409)
        self.assertEqual(self.client.patch(ancestor, {"parent": self.link.pk}, format="json").status_code, 400)

    def test_legacy_out_of_scope_menu_not_spread_to_new_accounts(self):
        role = Role.objects.create(code="LEGACY-ROLE", name="旧权限")
        role.menus.add(self.system)
        response = self.client.patch(self.role(role), {"menu_ids": [self.link.pk]}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIn(self.system.code, response.data["menu_codes"])
        self.assertNotIn(self.system.pk, response.data["menu_ids"])
        response = self.client.put(self.users(role), {"user_ids": [self.member.pk]}, format="json")
        self.assertEqual(response.status_code, 405, response.data)
        self.assertFalse(role.users.exists())
