from django.urls import include, path
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenRefreshView

from .authentication import QmsTokenRefreshSerializer
from .column_preferences import ColumnPreferenceView
from .layout_preferences import LayoutPreferenceView
from .user_management import ChangePasswordView, UserManagementViewSet
from .views import LoginView, LogoutView, MeView, MenuViewSet, RoleViewSet, VersionView

router = DefaultRouter()
router.register("roles", RoleViewSet, basename="role")
router.register("menus", MenuViewSet, basename="menu")
router.register("users", UserManagementViewSet, basename="managed-user")

urlpatterns = [
    path("auth/login", LoginView.as_view(), name="login"),
    path("auth/refresh", TokenRefreshView.as_view(serializer_class=QmsTokenRefreshSerializer), name="token-refresh"),
    path("auth/change-password", ChangePasswordView.as_view(), name="change-password"),
    path("auth/me", MeView.as_view(), name="me"),
    path("auth/version", VersionView.as_view(), name="app-version"),
    path("auth/logout", LogoutView.as_view(), name="logout"),
    path("auth/layout/", LayoutPreferenceView.as_view(), name="auth-layout"),
    path("prefs/columns/", ColumnPreferenceView.as_view(), name="prefs-columns"),
    path("", include(router.urls)),
]
