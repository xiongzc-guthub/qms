"""缺陷原因库路由。

主控只需在 config/urls.py 里加一行挂载（本文件不在可写范围内，故由主控添加）：

    path("api/v1/qc/defect/", include("apps.qc_defect.urls")),

注意挂载前缀必须是 /api/v1/qc/defect/，与 qc_plan 的 /api/v1/qc/ 前缀区分开，
这样缺陷原因库的地址不会和质检方案的 plans/ 混在一起。
"""
from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import DefectCategoryViewSet, DefectReasonViewSet

router = DefaultRouter()
router.register("categories", DefectCategoryViewSet, basename="defect-category")
router.register("reasons", DefectReasonViewSet, basename="defect-reason")

urlpatterns = [path("", include(router.urls))]