from django.urls import path

from .inbound_credential_views import StandardInboundAuthConfigView, StandardInboundTokenView

urlpatterns = [
    path('auth-config/', StandardInboundAuthConfigView.as_view(), name='inbound-auth-config'),
    path('token/', StandardInboundTokenView.as_view(), name='inbound-token'),
]
