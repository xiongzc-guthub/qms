from django.core.exceptions import ValidationError
from django.test import SimpleTestCase

from .mes_product import MES_INDEX_FIELDS, validate_mes_definition
from .models import Material
from .serializers import MaterialDetailSerializer, MaterialListSerializer
from .views import MaterialViewSet


class MesProductDefinitionTests(SimpleTestCase):
    def test_whitelist_keeps_supported_scalars_including_false_and_zero(self):
        validate_mes_definition({
            "basic": {"status": "启用", "stock_unit": "个", "has_drawing": False},
            "physical": {"weight": "3.125", "weight_unit": "g", "length": 0},
            "inventory": {"expiry_reminder": None},
            "quality": {"incoming_check": True},
        })

    def test_whitelist_rejects_extra_keys_containers_and_nonfinite_numbers(self):
        for invalid in (
            [], {"financial": {"price": 100}}, {"basic": []}, {"basic": {"price": 100}},
            {"basic": {"supplier": {"name": "甲"}}}, {"basic": {"customer": ["甲"]}},
            {"physical": {"weight": float("inf")}}, {"basic": {"drawing_reference": "x" * 1025}},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValidationError):
                validate_mes_definition(invalid)

    def test_api_exposes_source_details_read_only(self):
        definition = {"quality": {"incoming_check": True}}
        product = Material(code="MES-01", name="产品", mes_source_id="04", mes_definition=definition)
        serializer = MaterialDetailSerializer(product)
        for key in (*MES_INDEX_FIELDS, "mes_definition"):
            self.assertTrue(serializer.fields[key].read_only)
            self.assertEqual(serializer.data[key], getattr(product, key))
        data = MaterialListSerializer(product).data
        self.assertEqual(data["mes_source_id"], "04")
        self.assertNotIn("mes_definition", data)

    def test_edit_rejects_new_code_but_keeps_qms_quality_editable(self):
        product = Material(code="MES-01", name="产品", mes_source_id="04")
        change_code = MaterialDetailSerializer(product, data={"code": "MES-02"}, partial=True)
        self.assertFalse(change_code.is_valid())
        self.assertIn("code", change_code.errors)
        quality_edit = MaterialDetailSerializer(product, partial=True, data={
            "code": "MES-01", "is_free_pass": True, "mes_source_id": "override",
            "mes_definition": {"quality": {"incoming_check": False}},
        })
        self.assertTrue(quality_edit.is_valid(), quality_edit.errors)
        self.assertEqual(quality_edit.validated_data, {"code": "MES-01", "is_free_pass": True})
        product.mes_source_id = None
        self.assertTrue(MaterialDetailSerializer(product, data={"code": "LOCAL-02"}, partial=True).is_valid())

    def test_mapped_material_cannot_be_deleted(self):
        view = MaterialViewSet()
        view.get_object = lambda: Material(code="MES-01", name="产品", mes_source_id="04")
        response = view.destroy(None)
        self.assertEqual(response.status_code, 409)
