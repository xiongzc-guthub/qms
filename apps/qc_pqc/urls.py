from rest_framework.routers import SimpleRouter

from .views import (
    PqcCategorySettingViewSet, PqcControlPlanViewSet, PqcInspectionContentGroupViewSet, PqcInspectionContentViewSet,
)

router = SimpleRouter()
router.register("content-groups", PqcInspectionContentGroupViewSet, basename="pqc-content-group")
router.register("contents", PqcInspectionContentViewSet, basename="pqc-content")
router.register("category-settings", PqcCategorySettingViewSet, basename="pqc-category-setting")
router.register("control-plans", PqcControlPlanViewSet, basename="pqc-control-plan")

urlpatterns = router.urls
