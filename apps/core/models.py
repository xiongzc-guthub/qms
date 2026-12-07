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

    name = models.CharField(
        "部门名称", max_length=64, unique=True,
        help_text="部门显示名，不可重复",
    )
    code = models.CharField(
        "部门编码", max_length=32, blank=True,
        help_text="可与 ERP 部门编码对应，便于将来同步",
    )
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
        db_table_comment = "部门表。质量责任人归属与数据权限划分的依据"

    def __str__(self):
        return self.name


class Menu(models.Model):
    """菜单。同时作为权限点，前端据此渲染导航。"""

    TYPE_CHOICES = (("MENU", "菜单"), ("BUTTON", "按钮"))

    name = models.CharField("菜单名称", max_length=64, help_text="左侧导航显示的文字")
    code = models.CharField(
        "权限编码", max_length=64, unique=True,
        help_text="权限判断用的唯一编码，如 qc:plan:list",
    )
    path = models.CharField(
        "路由地址", max_length=128, blank=True,
        help_text="前端路由，如 /qc/plan",
    )
    icon = models.CharField("图标", max_length=64, blank=True, help_text="图标名称")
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
        db_table_comment = "菜单表。既是左侧导航项，也是权限点"

    def __str__(self):
        return self.name


class Role(models.Model):
    """角色。一个用户可挂多个角色，权限取并集。"""

    name = models.CharField("角色名称", max_length=64, unique=True, help_text="角色显示名")
    code = models.CharField(
        "角色编码", max_length=32, unique=True,
        help_text="程序内识别角色用的编码，如 QC_INSPECTOR",
    )
    menus = models.ManyToManyField(
        Menu, verbose_name="可访问菜单", blank=True, related_name="roles",
        help_text="该角色能看到的菜单与能触发的按钮",
    )
    remark = models.CharField("备注", max_length=255, blank=True, help_text="补充说明")
    is_active = models.BooleanField("是否启用", default=True)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)

    class Meta:
        verbose_name = "角色"
        verbose_name_plural = "角色"
        ordering = ["id"]
        db_table_comment = "角色表。用户与菜单之间的权限中转层"

    def __str__(self):
        return self.name

    def menu_codes(self):
        return list(self.menus.values_list("code", flat=True))


class User(AbstractUser):
    """用户。在 Django 内置用户上扩展姓名、部门、角色、手机号。

    username 用登录名，first_name/last_name 不再使用，统一用 name 显示。
    """

    name = models.CharField(
        "姓名", max_length=64, blank=True,
        help_text="显示用真实姓名，为空时回退显示登录名",
    )
    phone = models.CharField("手机号", max_length=32, blank=True, help_text="用于通知与紧急联系")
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
        db_table_comment = "用户表。在 Django 内置用户基础上扩展姓名、部门、角色"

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
