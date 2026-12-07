"""全局路由。接口统一前缀 /api/v1/。"""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from apps.business_codes.views import BusinessCodeSuggestion

urlpatterns = [
    path("api/v1/business-codes/next/", BusinessCodeSuggestion.as_view(), name="business-code-next"),
    path("admin/", admin.site.urls),
    path("api/v1/", include("apps.core.urls")),
    path("api/v1/qc/", include("apps.qc_plan.urls")),
    path("api/v1/md/", include("apps.masterdata.urls")),
    path("api/v1/qc/defect/", include("apps.qc_defect.urls")),
    path("api/v1/qc/item-library/", include("apps.qc_item.urls")),
    path("api/v1/qc/config/", include("apps.qc_config.urls")),
    path("api/v1/qc/iqc/", include("apps.qc_iqc.urls")),
    path("api/v1/qc/incoming/", include("apps.iqc_execution.urls")),
    path("api/v1/qc/pqc/", include("apps.qc_pqc.urls")),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
