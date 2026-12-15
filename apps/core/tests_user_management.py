"""账号管理、实际角色权限及 JWT 生命周期回归。"""
from django.test import override_settings
from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.masterdata.models import Personnel

from .models import Dept, Menu, Role, User, UserRoleDisabled


@override_settings(QMS_ACCOUNT_INITIAL_PASSWORD="Regression-Temp-45!")
class UserManagementTests(APITestCase):
    users = "/api/v1/users/"
    auth = "/api/v1/auth/"
    secret = "Regression-Temp-45!"
    chosen = "New-test-pass-80!"

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(username="accounts-admin")
        cls.other_admin = User.objects.create_superuser(username="another-admin")
        cls.parent = Dept.objects.create(name="质量")
        cls.dept = Dept.objects.create(name="来料组", parent=cls.parent)
        cls.person = Personnel.objects.create(code="PER-ACCOUNTS-TEST", name="来料测试员", dept=cls.dept)
        cls.inactive_person = Personnel.objects.create(code="PER-ACCOUNTS-STOP", name="停用档案", is_active=False)
        cls.role = Role.objects.create(name="来料操作员", code="TEST_ACCOUNT_ROLE")
        cls.role.menus.add(Menu.objects.get(code="qc_iqc_execution.sampling"))
        cls.other_role = Role.objects.create(name="档案读取", code="TEST_ACCOUNT_DIRECTORY")
        cls.other_role.menus.add(Menu.objects.get(path="/md/personnel"))
        cls.system_role = Role.objects.get(code="admin")
        cls.inactive_role = Role.objects.create(name="停用角色", code="TEST_ACCOUNT_INACTIVE", is_active=False)

    def admin_client(self):
        client = APIClient()
        client.force_authenticate(self.admin)
        return client

    def create_account(self, client):
        response = client.post(self.users, {"username": "incoming-person", "personnel": self.person.pk}, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertNotIn("password", response.data)
        self.assertTrue(response.data["must_change_password"])
        return User.objects.get(pk=response.data["id"])

    def login(self, username, password):
        response = self.client.post(self.auth + "login", {"username": username, "password": password}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        return response.data

    def bearer_client(self, token):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        return client

    def test_create_update_search_and_protected_fields(self):
        admin = self.admin_client()
        response = admin.get(self.users + "personnel-options/", {"dept": self.parent.pk})
        self.assertEqual([row["id"] for row in response.data["data"]["records"]], [self.person.pk])
        for data in ({"personnel": self.inactive_person.pk, "username": "invalid"}, {"personnel": self.person.pk, "username": "invalid", "is_superuser": True}):
            self.assertEqual(admin.post(self.users, data, format="json").status_code, 400)
        account = self.create_account(admin)
        self.assertTrue(account.check_password(self.secret))
        self.assertFalse(account.is_superuser or account.is_staff)
        self.assertEqual(admin.post(self.users, {"personnel": self.person.pk, "username": "duplicate"}, format="json").status_code, 400)
        detail = f"{self.users}{account.pk}/"
        self.assertEqual(admin.patch(detail, {"username": "revised-user"}, format="json").data["username"], "revised-user")
        for query in ("来料测试", "revised"):
            result = admin.get(self.users, {"dept": self.parent.pk, "search": query})
            self.assertEqual([row["id"] for row in result.data["data"]["records"]], [account.pk])
        for protected in (self.admin, self.other_admin):
            url = f"{self.users}{protected.pk}/"
            self.assertEqual(admin.patch(url, {"is_active": False}, format="json").status_code, 403)
            self.assertEqual(admin.post(url + "reset-password/", {}, format="json").status_code, 403)
            self.assertEqual(admin.post(url + "roles/", {"role": self.role.pk}, format="json").status_code, 403)
        ordinary = APIClient()
        ordinary.force_authenticate(account)
        self.assertEqual(ordinary.get(self.users).status_code, 403)

    def test_role_toggle_immediately_applies_to_menus_and_backend_guards(self):
        admin = self.admin_client()
        account = self.create_account(admin)
        account.must_change_password = False
        account.save(update_fields=["must_change_password"])
        detail = f"{self.users}{account.pk}/"
        for forbidden in (self.system_role, self.inactive_role):
            self.assertEqual(admin.post(detail + "roles/", {"role": forbidden.pk}, format="json").status_code, 400)
        for role in (self.role, self.other_role):
            bound = admin.post(detail + "roles/", {"role": role.pk}, format="json")
            self.assertEqual(bound.status_code, 201, bound.data)
            self.assertTrue(bound.data["enabled"])
        self.assertEqual(admin.put(f"/api/v1/roles/{self.role.pk}/users/", {"user_ids": []}, format="json").status_code, 405)
        user = self.bearer_client(self.login(account.username, self.secret)["access"])
        for role, endpoint in ((self.role, "/api/v1/qc/incoming/arrivals/"), (self.other_role, "/api/v1/md/personnel/")):
            link = f"{detail}roles/{role.pk}/"
            self.assertEqual(admin.get(link + "permission-tree/").status_code, 200)
            self.assertEqual(user.get(endpoint).status_code, 200)
            self.assertEqual(admin.patch(link, {"enabled": False}, format="json").status_code, 200)
            self.assertTrue(account.roles.filter(pk=role.pk).exists())
            self.assertTrue(UserRoleDisabled.objects.filter(user=account, role=role).exists())
            self.assertEqual(user.get(endpoint).status_code, 403)
            self.assertTrue(admin.patch(link, {"enabled": True}, format="json").data["effective"])
            self.assertEqual(user.get(endpoint).status_code, 200)
        self.person.is_active = False
        self.person.save(update_fields=["is_active"])
        self.assertEqual(user.get(self.auth + "me").status_code, 401)
        self.assertEqual(admin.patch(detail + f"roles/{self.role.pk}/", {"enabled": True}, format="json").status_code, 400)

    def test_forced_change_and_password_reset_revoke_access_and_refresh(self):
        admin = self.admin_client()
        account = self.create_account(admin)
        temporary = self.login(account.username, self.secret)
        self.assertEqual(temporary["menus"], [])
        user = self.bearer_client(temporary["access"])
        self.assertEqual(user.get(self.auth + "layout/").status_code, 403)
        self.assertTrue(user.get(self.auth + "me").data["data"]["user"]["must_change_password"])
        change = self.auth + "change-password"
        self.assertEqual(user.post(change, {"old_password": self.secret, "new_password": self.secret}, format="json").status_code, 400)
        self.assertEqual(user.post(change, {"old_password": self.secret, "new_password": self.chosen}, format="json").status_code, 200)
        self.assertEqual(user.get(self.auth + "me").status_code, 401)
        self.assertEqual(self.client.post(self.auth + "refresh", {"refresh": temporary["refresh"]}, format="json").status_code, 401)
        regular = self.login(account.username, self.chosen)
        self.assertEqual(self.bearer_client(regular["access"]).get(self.auth + "layout/").status_code, 200)
        reset = admin.post(f"{self.users}{account.pk}/reset-password/", {}, format="json")
        self.assertEqual(reset.status_code, 200, reset.data)
        self.assertEqual(reset.data["data"], {"must_change_password": True})
        self.assertEqual(self.bearer_client(regular["access"]).get(self.auth + "me").status_code, 401)
        self.assertEqual(self.client.post(self.auth + "refresh", {"refresh": regular["refresh"]}, format="json").status_code, 401)
        self.assertTrue(self.login(account.username, self.secret)["user"]["must_change_password"])

    @override_settings(QMS_PRODUCTION=True, QMS_ACCOUNT_INITIAL_PASSWORD=None)
    def test_production_disallows_missing_or_demo_initial_password(self):
        admin = self.admin_client()
        payload = {"username": "incoming-person", "personnel": self.person.pk}
        self.assertEqual(admin.post(self.users, payload, format="json").status_code, 503)
        with override_settings(QMS_ACCOUNT_INITIAL_PASSWORD="qms123456"):
            self.assertEqual(admin.post(self.users, payload, format="json").status_code, 503)
        self.assertFalse(User.objects.filter(personnel=self.person).exists())

    def test_version_endpoint_requires_login_and_reports_build(self):
        """顶栏「版本号」：登录后返回版本与环境，未登录不可读。"""
        self.assertEqual(APIClient().get(self.auth + "version").status_code, 401)
        admin = self.admin_client()
        response = admin.get(self.auth + "version")
        self.assertEqual(response.status_code, 200)
        data = response.data["data"]
        self.assertEqual(set(data), {"version", "environment", "django", "frontend"})
        self.assertTrue(data["version"] and data["frontend"])
        self.assertIn(data["environment"], {"开发", "生产"})

    @override_settings(QMS_ENVIRONMENT="测试")
    def test_version_endpoint_honours_explicit_environment(self):
        """显式设置 QMS_ENVIRONMENT 时，版本接口按它显示，而不是按 DEBUG 推断。"""
        response = self.admin_client().get(self.auth + "version")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["data"]["environment"], "测试")

    def test_pre_migration_tokens_only_work_until_credentials_change(self):
        admin = self.admin_client()
        account = self.create_account(admin)
        old = RefreshToken.for_user(account)
        self.assertEqual(self.bearer_client(str(old.access_token)).get(self.auth + "me").status_code, 200)
        self.assertEqual(self.client.post(self.auth + "refresh", {"refresh": str(old)}, format="json").status_code, 200)
        self.assertEqual(admin.post(f"{self.users}{account.pk}/reset-password/", {}, format="json").status_code, 200)
        self.assertEqual(self.bearer_client(str(old.access_token)).get(self.auth + "me").status_code, 401)
        self.assertEqual(self.client.post(self.auth + "refresh", {"refresh": str(old)}, format="json").status_code, 401)
