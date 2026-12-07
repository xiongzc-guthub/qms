"""账号布局保存、重置和用户隔离回归。"""
import json

from django.urls import reverse
from rest_framework.test import APIClient, APITestCase

from .layout_preferences import MAX_JSON_BYTES
from .models import User, UserLayoutPreference


class LayoutPreferenceTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.first = User.objects.create_user(username="layout-user-a")
        cls.second = User.objects.create_user(username="layout-user-b")

    def setUp(self):
        self.url = reverse("auth-layout")
        self.empty = {"code": 0, "data": {"modules": [], "cards": {}}}
        self.layout = {
            "modules": ["qc_plan", "qc_incoming"],
            "cards": {"qc_plan:qc_iqc_config": ["/qc/configuration/iqc/sampling-ratios", "/qc/configuration/iqc/contents"]},
        }

    def test_requires_authentication_for_every_action(self):
        self.assertEqual(self.client.get(self.url).status_code, 401)
        self.assertEqual(self.client.put(self.url, self.layout, format="json").status_code, 401)
        self.assertEqual(self.client.delete(self.url).status_code, 401)

    def test_new_user_default_and_persist_across_clients(self):
        self.client.force_authenticate(self.first)
        self.assertEqual(self.client.get(self.url).data, self.empty)
        self.assertFalse(UserLayoutPreference.objects.exists())
        stored = self.client.put(self.url, self.layout, format="json")
        self.assertEqual(stored.status_code, 200, stored.data)
        self.assertEqual(stored.data, {"code": 0, "data": self.layout})
        fresh_client = APIClient()
        fresh_client.force_authenticate(self.first)
        self.assertEqual(fresh_client.get(self.url).data, stored.data)
        replacement = {"modules": ["qc_incoming"], "cards": {}}
        self.assertEqual(fresh_client.put(self.url, replacement, format="json").data["data"], replacement)
        self.assertEqual(UserLayoutPreference.objects.filter(user=self.first).count(), 1)
        self.assertEqual(self.client.get(self.url).data["data"], replacement)

    def test_other_users_cannot_read_overwrite_or_delete_layout(self):
        self.client.force_authenticate(self.first)
        self.assertEqual(self.client.put(self.url, self.layout, format="json").status_code, 200)
        self.client.force_authenticate(self.second)
        guessed = f"{self.url}?user_id={self.first.pk}"
        self.assertEqual(self.client.get(guessed).data, self.empty)
        extra = {**self.layout, "user_id": self.first.pk}
        self.assertEqual(self.client.put(self.url, extra, format="json").status_code, 400)
        self.assertEqual(self.client.put(guessed, {"modules": ["md"], "cards": {}}, format="json").status_code, 200)
        for _ in range(2):
            self.assertEqual(self.client.delete(guessed).data, self.empty)
        self.assertFalse(UserLayoutPreference.objects.filter(user=self.second).exists())
        self.client.force_authenticate(self.first)
        self.assertEqual(self.client.get(self.url).data["data"], self.layout)
        self.assertEqual(self.client.delete(self.url).data, self.empty)
        self.assertEqual(self.client.get(self.url).data, self.empty)

    def test_invalid_format_duplicate_overlimit_and_unknown_fields_rejected(self):
        self.client.force_authenticate(self.first)
        bad_values = (
            {"modules": []}, {"cards": {}}, {**self.layout, "extra": 1}, [],
            {**self.layout, "modules": [123]}, {**self.layout, "modules": ["qc", "qc"]},
            {**self.layout, "modules": [" qc"]}, {**self.layout, "modules": ["a" * 65]},
            {**self.layout, "modules": [f"m{i}" for i in range(101)]},
            {**self.layout, "cards": []}, {**self.layout, "cards": {"no-separator": []}},
            {**self.layout, "cards": {"a:b:c": []}}, {**self.layout, "cards": {"a:b": ["/one", "/one"]}},
            {**self.layout, "cards": {"a:b": ["//external.test"]}},
            {**self.layout, "cards": {"a:b": ["https://external.test"]}},
            {**self.layout, "cards": {"a:b": ["/test?x=2"]}}, {**self.layout, "cards": {"a:b": ["/test#x"]}},
            {**self.layout, "cards": {"a:b": ["/" + "x" * 128]}},
            {**self.layout, "cards": {"a:b": [f"/{i}" for i in range(101)]}},
            {**self.layout, "cards": {f"a:b{i}": [] for i in range(101)}},
            {**self.layout, "cards": {f"a:b{i}": [f"/{j}" for j in range(100)] for i in range(6)}},
        )
        for payload in bad_values:
            with self.subTest(payload=repr(payload)[:100]):
                self.assertEqual(self.client.put(self.url, payload, format="json").status_code, 400)
        self.assertFalse(UserLayoutPreference.objects.exists())

    def test_rejects_oversized_raw_json(self):
        self.client.force_authenticate(self.first)
        data = json.dumps(self.layout) + " " * MAX_JSON_BYTES
        response = self.client.put(self.url, data, content_type="application/json")
        self.assertEqual(response.status_code, 413, response.data)
        self.assertFalse(UserLayoutPreference.objects.exists())
