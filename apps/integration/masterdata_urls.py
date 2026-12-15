from django.urls import path

from .masterdata_views import (InboundFieldConfigView, MasterDataConfigListView, MasterDataConfigView,
                               MasterDataManifestView, receiver)
from .models import MasterDataInterface

ROUTES = {
    MasterDataInterface.PRODUCT: 'products',
    MasterDataInterface.SUPPLIER: 'suppliers',
    MasterDataInterface.PERSONNEL: 'personnel',
    MasterDataInterface.PROCESS: 'processes',
}

urlpatterns = [
    path('master-data/manifest/', MasterDataManifestView.as_view(), name='inbound-masterdata-manifest'),
    path('master-data/config/', MasterDataConfigListView.as_view(), name='inbound-masterdata-configs'),
    path('master-data/config/<slug:interface>/', MasterDataConfigView.as_view(), name='inbound-masterdata-config'),
    path('master-data/field-config/', InboundFieldConfigView.as_view(), name='inbound-masterdata-field-configs'),
    path('master-data/field-config/<slug:interface>/', InboundFieldConfigView.as_view(),
         name='inbound-masterdata-field-config'),
    *[path(f'master-data/{segment}/', receiver(interface), name=f'inbound-masterdata-{interface.value}')
      for interface, segment in ROUTES.items()],
]
