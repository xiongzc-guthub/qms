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
    personnel = models.OneToOneField(
        "masterdata.Personnel", null=True, blank=True, on_delete=models.PROTECT,
        related_name="login_account", verbose_name="关联人员档案", db_comment="登录账号关联的人员档案编号；旧账号可为空",
    )
    must_change_password = models.BooleanField(
        "须修改密码", default=False, db_comment="使用首次或重置口令时必须先改密",
    )
    credential_version = models.PositiveBigIntegerField(
        "凭证版本", default=0, db_comment="重置或更改密码时递增，用于吊销已签发的令牌",
    )

    history = HistoricalRecords(excluded_fields=["password", "last_login", "credential_version"])

    class Meta:
        verbose_name = "用户"
        verbose_name_plural = "用户"
        ordering = ["id"]
        db_table_comment = "用户表。在 Django 内置用户基础上扩展姓名、部门、角色"

    def __str__(self):
        return self.name or self.username

    def account_is_available(self):
        return self.is_active and (self.personnel_id is None or self.personnel.is_active)

    def effective_roles(self):
        if not self.account_is_available():
            return self.roles.none()
        roles = self.roles.filter(is_active=True).exclude(pk__in=UserRoleDisabled.objects.filter(user=self).values("role_id"))
        return roles if self.is_superuser else roles.exclude(code__iexact="admin")

    def all_menu_codes(self):
        return set(Menu.objects.filter(roles__in=self.effective_roles()).values_list("code", flat=True))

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


class UserRoleDisabled(models.Model):
    """存在该记录时暂停授权，原用户角色关系仍保留。"""

    id = models.BigAutoField("主键", primary_key=True, db_comment="角色停用覆盖记录主键")
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="disabled_role_links",
        verbose_name="登录账号", db_comment="停用角色授权所对应的登录账号编号",
    )
    role = models.ForeignKey(
        Role, on_delete=models.CASCADE, related_name="disabled_user_links",
        verbose_name="角色", db_comment="暂停授权的角色编号；不删除原关联",
    )

    class Meta:
        verbose_name = "用户角色停用覆盖"
        verbose_name_plural = verbose_name
        db_table_comment = "用户角色停用覆盖，存在记录即暂停现有用户角色关联的授权"
        constraints = [models.UniqueConstraint(fields=["user", "role"], name="uq_core_user_disabled_role")]


class TableColumnPreference(models.Model):
    """账号级表格列设置（原名称/显示名称/是否显示）；不参与菜单和业务权限判定。"""

    MAX_COLUMNS = 200

    id = models.BigAutoField("主键", primary_key=True, db_comment="系统生成的表格列设置主键")
    owner = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="table_column_preferences",
        verbose_name="登录账号", db_comment="列设置归属的登录账号编号；账号删除时一并清除",
    )
    page_key = models.CharField(
        "页面标识", max_length=64,
        help_text="前端页面的稳定标识，由字母、数字和短横线组成，如 qc-plan",
        db_comment="前端页面的稳定标识，同一账号在同一页面只保存一份列设置",
    )
    columns = models.JSONField(
        "列设置", default=list, blank=True,
        help_text="按显示顺序保存的列定义列表，每项含 key、label、visible，最多 200 项",
        db_comment="按显示顺序保存的列定义，每项含列标识 key、显示名称 label 和是否显示 visible",
    )
    created_at = models.DateTimeField("创建时间", auto_now_add=True, db_comment="首次保存该页面列设置的时间")
    updated_at = models.DateTimeField("更新时间", auto_now=True, db_comment="最后一次保存该页面列设置的时间")

    class Meta:
        verbose_name = "个人表格列设置"
        verbose_name_plural = verbose_name
        ordering = ["page_key"]
        db_table_comment = "按登录账号和页面保存的表格列设置（原名称、显示名称、是否显示），不参与业务授权"
        constraints = [
            models.UniqueConstraint(fields=["owner", "page_key"], name="uq_core_table_column_owner_page"),
        ]

    def __str__(self):
        return f"{self.owner_id}:{self.page_key}"


class UserLayoutPreference(models.Model):
    """账号级显示顺序；不参与菜单和业务权限判定。"""

    id = models.BigAutoField("主键", primary_key=True, db_comment="系统生成的布局偏好主键")
    user = models.OneToOneField(
        User, on_delete=models.CASCADE, related_name="layout_preference",
        verbose_name="登录账号", db_comment="布局偏好所属的登录账号编号",
    )
    modules = models.JSONField(
        "模块顺序", default=list, blank=True, db_comment="左侧模块的显示顺序，按模块编码记录",
    )
    cards = models.JSONField(
        "功能卡片顺序", default=dict, blank=True,
        db_comment="右侧各功能块的显示顺序，分组保存菜单路径列表",
    )
    updated_at = models.DateTimeField("更新时间", auto_now=True, db_comment="最后一次保存偏好的时间")

    class Meta:
        verbose_name = "个人界面布局"
        verbose_name_plural = verbose_name
        db_table_comment = "按登录账号保存的个人界面布局，不参与业务授权"
