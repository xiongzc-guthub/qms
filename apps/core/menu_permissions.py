"""按有效角色保护业务配置写入，同时允许作业页只读查找。"""

from rest_framework.permissions import SAFE_METHODS, BasePermission


class RequiresConfigWriteMenu(BasePermission):
    message = '没有此配置的维护权限。'

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return True
        code = getattr(view, 'write_menu_code', None)
        if code is None:
            return True
        user = request.user
        if not user.is_authenticated or user.pk is None or not user.account_is_available() or user.must_change_password:
            return False
        return user.is_superuser or user.effective_roles().filter(menus__code=code, menus__menu_type='MENU').exists()
