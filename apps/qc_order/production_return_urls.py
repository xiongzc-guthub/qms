from rest_framework.routers import SimpleRouter

from .production_return_views import (
    ProductionReturnCategoryViewSet, ProductionReturnInspectionViewSet, ProductionReturnRegistrationViewSet,
    ProductionReturnSamplingViewSet,
)

router = SimpleRouter()
router.register('registrations', ProductionReturnRegistrationViewSet, basename='qc-production-return-registration')
router.register('categories', ProductionReturnCategoryViewSet, basename='qc-production-return-category')
router.register('sampling', ProductionReturnSamplingViewSet, basename='qc-production-return-sampling')
router.register('inspections', ProductionReturnInspectionViewSet, basename='qc-production-return-inspection')
urlpatterns = router.urls
