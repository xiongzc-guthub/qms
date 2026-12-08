from rest_framework.routers import SimpleRouter

from .shipment_views import (
    ShipmentCategoryViewSet, ShipmentInspectionViewSet, ShipmentRegistrationViewSet, ShipmentSamplingViewSet,
)

router = SimpleRouter()
router.register('registrations', ShipmentRegistrationViewSet, basename='qc-shipment-registration')
router.register('categories', ShipmentCategoryViewSet, basename='qc-shipment-category')
router.register('sampling', ShipmentSamplingViewSet, basename='qc-shipment-sampling')
router.register('inspections', ShipmentInspectionViewSet, basename='qc-shipment-inspection')
urlpatterns = router.urls
