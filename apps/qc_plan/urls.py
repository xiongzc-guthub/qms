from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import PlanCategoryViewSet, QcPlanViewSet

router = DefaultRouter()
router.register("plan-categories", PlanCategoryViewSet, basename="plan-category")
router.register("plans", QcPlanViewSet, basename="qc-plan")

urlpatterns = [path("", include(router.urls))]
