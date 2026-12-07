from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import QcItemLibraryViewSet

router = DefaultRouter()
router.register("", QcItemLibraryViewSet, basename="qc-item-library")

urlpatterns = [path("", include(router.urls))]