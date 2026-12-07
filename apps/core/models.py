"""系统基础模型：部门、角色、菜单、用户。

设计要点：
1. 用户表第一天就自定义（AUTH_USER_MODEL=core.User），避免后期无法替换。
2. 权限走「角色 - 菜单」两级，菜单既是导航也是权限点。
3. 所有模型带中文 verbose_name，方便直接在 admin 与代码里阅读。
"""
from django.contrib.auth.models import AbstractUser
from django.db import models

from simple_history.models import HistoricalRecords


class Dept(models.Model):
    """部门。用于数据权限与责任人归属。"""

    name = models.CharField("部门名称", max_length=64, unique=True)
    code = models.CharField("部门编码", max_length=32, blank=True)
    parent = models.ForeignKey(
        "self", verbose_name="上级部门", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="children",
    )
    is_active = models.BooleanField("是否启用", default=True)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)

    class Meta:
        verbose_name = "部门"
        verbose_name_plural = "部门"
        ordering = ["id"]

    def __str__(self):
        return self.name


class Menu(models.Model):
    """菜单。同时作为权限点，前端据此渲染导航。"""

    TYPE_CHOICES = (("MENU", "菜单"), ("BUTTON", "按钮"))

    name = models.CharField("菜单名称", max_length=64)
    code = models.CharField("权限编码", max_length=64, unique=True)
    path = models.CharField("路由地址", max_length=128, blank=True)
    icon = models.CharField("图标", max_length=64, blank=True)
    parent = models.ForeignKey(
        "self", verbose_name="上级菜单", null=True, blank=True,
        on_delete=models.CASCADE, related_name="children",
    )
    menu_type = models.CharField("类型", max_length=16, choices=TYPE_CHOICES, default="MENU")
    sort = models.IntegerField("排序", default=0)
    is_visible = models.BooleanField("是否显示", default=True)

    class Meta:
        verbose_name = "菜单"
        verbose_name_plural = "菜单"
        ordering = ["sort", "id"]

    def __str__(self):
        return self.name


class Role(models.Model):
    """角色。一个用户可挂多个角色，权限取并集。"""

    name = models.CharField("角色名称", max_length=64, unique=True)
    code = models.CharField("角色编码", max_length=32, unique=True)
    menus = models.ManyToManyField(Menu, verbose_name="可访问菜单", blank=True, related_name="roles")
    remark = models.CharField("备注", max_length=255, blank=True)
    is_active = models.BooleanField("是否启用", default=True)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)

    class Meta:
        verbose_name = "角色"
        verbose_name_plural = "角色"
        ordering = ["id"]

    def __str__(self):
        return self.name

    def menu_codes(self):
        return list(self.menus.values_list("code", flat=True))


class User(AbstractUser):
    """用户。在 Django 内置用户上扩展姓名、部门、角色、手机号。

    username 用登录名，first_name/last_name 不再使用，统一用 name 显示。
    """

    name = models.CharField("姓名", max_length=64, blank=True)
    phone = models.CharField("手机号", max_length=32, blank=True)
    dept = models.ForeignKey(
        Dept, verbose_name="所属部门", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="users",
    )
    roles = models.ManyToManyField(Role, verbose_name="角色", blank=True, related_name="users")

    history = HistoricalRecords(excluded_fields=["password", "last_login"])

    class Meta:
        verbose_name = "用户"
        verbose_name_plural = "用户"
        ordering = ["id"]

    def __str__(self):
        return self.name or self.username

    def all_menu_codes(self):
        codes = set()
        for role in self.roles.all():
            codes.update(role.menu_codes())
        return codes

    def menu_tree(self):
        """返回该用户可见的菜单树，供前端渲染导航。"""
        codes = self.all_menu_codes()
        qs = Menu.objects.filter(code__in=codes, menu_type="MENU", is_visible=True).order_by("sort", "id")
        menus = list(qs)
        menu_ids = {m.id for m in menus}
        nodes = []
        for m in menus:
            if m.parent_id and m.parent_id not in menu_ids:
                continue
            nodes.append({
                "id": m.id,
                "name": m.name,
                "code": m.code,
                "path": m.path,
                "icon": m.icon,
                "sort": m.sort,
                "parent": m.parent_id,
            })
        return nodes
