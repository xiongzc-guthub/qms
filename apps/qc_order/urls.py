from rest_framework.routers import SimpleRouter

from .views import ProcessCategoryViewSet, ProcessInspectionViewSet, ProcessSamplingViewSet

router = SimpleRouter()
router.register("categories", ProcessCategoryViewSet, basename="qc-process-category")
router.register("sampling", ProcessSamplingViewSet, basename="qc-process-sampling")
router.register("inspections", ProcessInspectionViewSet, basename="qc-process-inspection")
urlpatterns = router.urls
