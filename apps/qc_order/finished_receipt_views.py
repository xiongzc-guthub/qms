"""完工送检登记、取样及检验；不用 MES 单据、任务卡或工序标识。"""
from .finished_receipt_services import register_finished_receipt
from .manual_registration import FINISHED_RECEIPT
from .manual_registration_views import (
    ManualInspectionViewSet, ManualRegistrationViewSet, ManualSamplingViewSet, ManualSourceSerializer,
    manual_search_fields,
)
from .views import CategoryViewSet, ProcessInspectionSerializer


FINISHED = FINISHED_RECEIPT.inspection_type
SEARCH_FIELDS = manual_search_fields(FINISHED)


class FinishedReceiptSourceSerializer(ManualSourceSerializer):
    inspection_type = FINISHED


class FinishedReceiptRegistrationViewSet(ManualRegistrationViewSet):
    menu_code = 'qc_finished_receipt_register'
    inspection_type = FINISHED
    serializer_class = FinishedReceiptSourceSerializer
    search_fields = SEARCH_FIELDS
    register = staticmethod(register_finished_receipt)


class FinishedReceiptSamplingViewSet(ManualSamplingViewSet):
    menu_code = 'qc_finished_receipt_sampling'
    inspection_type = FINISHED
    serializer_class = FinishedReceiptSourceSerializer
    search_fields = SEARCH_FIELDS
    registration_label = FINISHED_RECEIPT.registration_label


class FinishedReceiptInspectionSerializer(ProcessInspectionSerializer):
    source = FinishedReceiptSourceSerializer(read_only=True)


class FinishedReceiptInspectionViewSet(ManualInspectionViewSet):
    menu_code = 'qc_finished_receipt_inspection'
    inspection_type = FINISHED
    serializer_class = FinishedReceiptInspectionSerializer
    search_fields = tuple(f'source__{field}' for field in SEARCH_FIELDS)


class FinishedReceiptCategoryViewSet(CategoryViewSet):
    menu_code = FinishedReceiptSamplingViewSet.menu_code
    inspection_type = FINISHED
