from django.urls import path

from drf_spectacular.utils import extend_schema, extend_schema_view

from .inbound_credential_views import PurchaseArrivalConfigView, StandardInboundTokenView
from .inbound_views import MesPurchaseArrivalView

@extend_schema_view(post=extend_schema(deprecated=True))
class MesTokenAliasView(StandardInboundTokenView):
    """Compatible legacy path; exchanges for the same standard inbound token."""


urlpatterns = [
    path("purchase-arrival-config/", PurchaseArrivalConfigView.as_view(), name="mes-purchase-arrival-config"),
    path("token/", MesTokenAliasView.as_view(), name="mes-token"),
    path("purchase-arrivals/", MesPurchaseArrivalView.as_view(), name="mes-purchase-arrival"),
]
