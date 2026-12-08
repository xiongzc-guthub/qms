from rest_framework.routers import SimpleRouter

from .sales_return_views import (
    SalesReturnCategoryViewSet, SalesReturnInspectionViewSet, SalesReturnRegistrationViewSet,
    SalesReturnSamplingViewSet,
)

router = SimpleRouter()
router.register('registrations', SalesReturnRegistrationViewSet, basename='qc-sales-return-registration')
router.register('categories', SalesReturnCategoryViewSet, basename='qc-sales-return-category')
router.register('sampling', SalesReturnSamplingViewSet, basename='qc-sales-return-sampling')
router.register('inspections', SalesReturnInspectionViewSet, basename='qc-sales-return-inspection')
urlpatterns = router.urls
