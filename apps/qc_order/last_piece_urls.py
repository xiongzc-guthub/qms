from rest_framework.routers import SimpleRouter

from .views import LastPieceCategoryViewSet, LastPieceInspectionViewSet, LastPieceSamplingViewSet

router = SimpleRouter()
router.register('categories', LastPieceCategoryViewSet, basename='qc-last-piece-category')
router.register('sampling', LastPieceSamplingViewSet, basename='qc-last-piece-sampling')
router.register('inspections', LastPieceInspectionViewSet, basename='qc-last-piece-inspection')
urlpatterns = router.urls
