from rest_framework.routers import SimpleRouter

from .views import PqcCategorySettingViewSet, PqcControlPlanViewSet, PqcInspectionContentViewSet

router = SimpleRouter()
router.register("contents", PqcInspectionContentViewSet, basename="pqc-content")
router.register("category-settings", PqcCategorySettingViewSet, basename="pqc-category-setting")
router.register("control-plans", PqcControlPlanViewSet, basename="pqc-control-plan")

urlpatterns = router.urls
