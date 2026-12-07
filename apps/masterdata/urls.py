from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import MaterialCategoryViewSet, MaterialViewSet

router = DefaultRouter()
router.register("categories", MaterialCategoryViewSet, basename="material-category")
router.register("materials", MaterialViewSet, basename="material")

urlpatterns = [path("", include(router.urls))]
