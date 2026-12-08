from rest_framework.routers import SimpleRouter

from .finished_receipt_views import (
    FinishedReceiptCategoryViewSet, FinishedReceiptInspectionViewSet,
    FinishedReceiptRegistrationViewSet, FinishedReceiptSamplingViewSet,
)

router = SimpleRouter()
router.register('registrations', FinishedReceiptRegistrationViewSet, basename='qc-finished-receipt-registration')
router.register('categories', FinishedReceiptCategoryViewSet, basename='qc-finished-receipt-category')
router.register('sampling', FinishedReceiptSamplingViewSet, basename='qc-finished-receipt-sampling')
router.register('inspections', FinishedReceiptInspectionViewSet, basename='qc-finished-receipt-inspection')
urlpatterns = router.urls
