"""仅登记和检验生产退料单明细批次，不收料入库、不操作库存或 MES。"""
from functools import partial

from rest_framework import serializers

from .manual_registration import PRODUCTION_RETURN, register_manual
from .manual_registration_views import (
    ManualInspectionViewSet, ManualRegistrationInput, ManualRegistrationViewSet, ManualSamplingViewSet,
    ManualSourceSerializer, manual_search_fields,
)
from .views import CategoryViewSet, ProcessInspectionSerializer


PRODUCTION_RETURN_TYPE = PRODUCTION_RETURN.inspection_type
SEARCH_FIELDS = (*manual_search_fields(PRODUCTION_RETURN_TYPE), 'production_return__shop_task_no')


class ProductionReturnSourceSerializer(ManualSourceSerializer):
    inspection_type = PRODUCTION_RETURN_TYPE
    # 共享来源也有同名字段，但生产退料只从独立明细表取快照。
    shop_task_no = serializers.CharField(source='production_return.shop_task_no', read_only=True)

    class Meta(ManualSourceSerializer.Meta):
        fields = read_only_fields = (*ManualSourceSerializer.Meta.fields, 'shop_task_no')


class ShopTaskNoInput(serializers.CharField):
    def to_internal_value(self, data):
        # 车间任务号必须以文本传入，避免数字转换丢失前导零。
        if not isinstance(data, str):
            self.fail('invalid')
        return super().to_internal_value(data)


class ProductionReturnRegistrationInput(ManualRegistrationInput):
    shop_task_no = ShopTaskNoInput(max_length=128)


class ProductionReturnRegistrationViewSet(ManualRegistrationViewSet):
    menu_code = 'qc_production_return_register'
    inspection_type = PRODUCTION_RETURN_TYPE
    serializer_class = ProductionReturnSourceSerializer
    input_serializer_class = ProductionReturnRegistrationInput
    search_fields = SEARCH_FIELDS
    register = staticmethod(partial(register_manual, kind=PRODUCTION_RETURN))


class ProductionReturnSamplingViewSet(ManualSamplingViewSet):
    menu_code = 'qc_production_return_sampling'
    inspection_type = PRODUCTION_RETURN_TYPE
    serializer_class = ProductionReturnSourceSerializer
    search_fields = SEARCH_FIELDS
    registration_label = PRODUCTION_RETURN.registration_label


class ProductionReturnInspectionSerializer(ProcessInspectionSerializer):
    source = ProductionReturnSourceSerializer(read_only=True)


class ProductionReturnInspectionViewSet(ManualInspectionViewSet):
    menu_code = 'qc_production_return_inspection'
    inspection_type = PRODUCTION_RETURN_TYPE
    serializer_class = ProductionReturnInspectionSerializer
    search_fields = tuple(f'source__{field}' for field in SEARCH_FIELDS)


class ProductionReturnCategoryViewSet(CategoryViewSet):
    menu_code = ProductionReturnSamplingViewSet.menu_code
    inspection_type = PRODUCTION_RETURN_TYPE
