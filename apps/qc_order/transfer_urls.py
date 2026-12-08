from rest_framework.routers import SimpleRouter

from .transfer_views import (
    TransferCategoryViewSet, TransferInspectionViewSet, TransferRegistrationViewSet, TransferSamplingViewSet,
)

router = SimpleRouter()
router.register('registrations', TransferRegistrationViewSet, basename='qc-transfer-registration')
router.register('categories', TransferCategoryViewSet, basename='qc-transfer-category')
router.register('sampling', TransferSamplingViewSet, basename='qc-transfer-sampling')
router.register('inspections', TransferInspectionViewSet, basename='qc-transfer-inspection')
urlpatterns = router.urls
