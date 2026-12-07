"""初始化演示数据：部门、角色、菜单、管理员账号。

用法：
    python manage.py init_demo

重复执行是安全的，已存在的数据不会重复创建。
"""
from django.core.management.base import BaseCommand
from django.db import transaction

from apps.core.models import Dept, Menu, Role, User

# 菜单清单：code 与前端路由一一对应
MENUS = [
    ("质检管理", "qc_plan", "/qc/plan", "设置", ["质检方案", "检验项目", "方案分类"]),
    ("质检单", "qc_order", "/qc/order", "文档", ["过程检", "完工入库检", "采购入库检"]),
    ("缺陷原因", "qc_defect", "/qc/defect", "警告", ["缺陷原因维护"]),
    ("报废管理", "qc_scrap", "/qc/scrap", "删除", ["报废确认", "废品管理"]),
    ("质量问题", "qc_problem", "/qc/problem", "消息", ["质量问题清单", "不合格品处理单"]),
    ("QA 稽核", "qc_audit", "/qc/audit", "审核", ["QA 模板", "过程稽核", "ECN", "ECR"]),
    ("预警配置", "qc_warning", "/qc/warning", "铃铛", ["预警阈值"]),
    ("系统管理", "sys", "/sys", "工具", ["用户管理", "角色管理", "菜单管理"]),
]


class Command(BaseCommand):
    help = "初始化部门、角色、菜单与管理员账号"

    @transaction.atomic
    def handle(self, *args, **options):
        dept, _ = Dept.objects.get_or_create(name="质量部", defaults={"code": "QC"})
        Dept.objects.get_or_create(name="生产部", defaults={"code": "PROD"})

        role_admin, _ = Role.objects.get_or_create(
            code="admin", defaults={"name": "系统管理员", "remark": "拥有全部菜单"}
        )
        role_inspector, _ = Role.objects.get_or_create(
            code="inspector", defaults={"name": "质检员", "remark": "质检单录入与提交"}
        )

        created_menus = []
        for sort, (name, code, path, icon, children) in enumerate(MENUS, start=1):
            parent, _ = Menu.objects.get_or_create(
                code=code,
                defaults={"name": name, "path": path, "icon": icon, "sort": sort, "menu_type": "MENU"},
            )
            created_menus.append(parent)
            for i, child in enumerate(children, start=1):
                child_code = "%s.%d" % (code, i)
                m, _ = Menu.objects.get_or_create(
                    code=child_code,
                    defaults={
                        "name": child,
                        "path": "%s/%d" % (path, i),
                        "parent": parent,
                        "sort": i,
                        "menu_type": "MENU",
                    },
                )
                created_menus.append(m)

        role_admin.menus.set(created_menus)
        role_inspector.menus.set([m for m in created_menus if m.code.startswith("qc_")])

        user, created = User.objects.get_or_create(
            username="admin",
            defaults={
                "name": "系统管理员",
                "dept": dept,
                "is_staff": True,
                "is_superuser": True,
            },
        )
        if created:
            user.set_password("Admin@123456")
            user.save()
            self.stdout.write(self.style.SUCCESS("已创建管理员 admin / Admin@123456"))
        else:
            self.stdout.write("管理员 admin 已存在，未改密码")

        user.roles.set([role_admin])
        self.stdout.write(self.style.SUCCESS(
            "初始化完成：菜单 %d 个，角色 2 个" % len(created_menus)
        ))
