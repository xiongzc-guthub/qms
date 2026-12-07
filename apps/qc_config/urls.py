from rest_framework.routers import SimpleRouter

from .views import (
    CheckMethodViewSet,
    InspectionCategoryViewSet,
    ProcessScrapRuleViewSet,
    ProcessStepViewSet,
    ScrapAttributeViewSet,
    ScrapTypeViewSet,
)

router = SimpleRouter()
router.register("categories", InspectionCategoryViewSet, basename="inspection-category")
router.register("check-methods", CheckMethodViewSet, basename="check-method")
router.register("scrap-attributes", ScrapAttributeViewSet, basename="scrap-attribute")
router.register("scrap-types", ScrapTypeViewSet, basename="scrap-type")
router.register("processes", ProcessStepViewSet, basename="process-step")
router.register("process-scrap-rules", ProcessScrapRuleViewSet, basename="process-scrap-rule")

urlpatterns = router.urls
