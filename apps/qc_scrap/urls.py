from rest_framework.routers import SimpleRouter

from .views import ScrapConfirmationViewSet

router = SimpleRouter()
router.register("confirmations", ScrapConfirmationViewSet, basename="scrap-confirmation")
urlpatterns = router.urls
