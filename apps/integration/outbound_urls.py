"""在 /api/v1/integration/ 下挂载的接口清单、执行明细、出站配置与旧版集成监控。"""
from django.urls import path

from .interface_views import InterfaceExecutionView, InterfaceListView
from .outbound_views import MonitorView, OutboundConfigViewSet, OutboundOptionsView


urlpatterns = [
    path('interfaces/', InterfaceListView.as_view(), name='integration-interfaces'),
    path('interfaces/<key>/executions/', InterfaceExecutionView.as_view(), name='integration-interface-executions'),
    path('outbound-configs/', OutboundConfigViewSet.as_view({'get': 'list', 'post': 'create'}),
         name='integration-outbound-configs'),
    path('outbound-configs/<int:pk>/', OutboundConfigViewSet.as_view({'patch': 'partial_update'}),
         name='integration-outbound-config-detail'),
    path('outbound-options/', OutboundOptionsView.as_view(), name='integration-outbound-options'),
    # 旧版双向日志总表，保留给既有客户端；新页面改用 interfaces 与 executions。
    path('monitor/', MonitorView.as_view(), name='integration-monitor'),
]
