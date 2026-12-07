from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .directory import PersonnelViewSet, SupplierViewSet
from .views import MaterialCategoryViewSet, MaterialViewSet

router = DefaultRouter()
router.register("categories", MaterialCategoryViewSet, basename="material-category")
router.register("materials", MaterialViewSet, basename="material")
router.register("personnel", PersonnelViewSet, basename="personnel")
router.register("suppliers", SupplierViewSet, basename="supplier")

urlpatterns = [path("", include(router.urls))]
