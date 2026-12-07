from rest_framework.routers import SimpleRouter

from .views import IqcContentGroupViewSet, IqcContentViewSet, IqcMaterialAttributeViewSet, IqcSamplingRatioViewSet

router = SimpleRouter()
router.register("content-groups", IqcContentGroupViewSet, basename="iqc-content-group")
router.register("contents", IqcContentViewSet, basename="iqc-content")
router.register("sampling-ratios", IqcSamplingRatioViewSet, basename="iqc-sampling-ratio")
router.register("material-attributes", IqcMaterialAttributeViewSet, basename="iqc-material-attribute")

urlpatterns = router.urls
