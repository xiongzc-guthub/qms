from rest_framework.routers import SimpleRouter

from .views import Arrivals, Inspections

router = SimpleRouter()
router.register('arrivals', Arrivals, basename='incoming-arrivals')
router.register('inspections', Inspections, basename='incoming-inspections')
urlpatterns = router.urls
