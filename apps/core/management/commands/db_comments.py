"""给数据库表补写中文注释的管理命令。

用法：
    python manage.py db_comments            # 给全部业务表写注释
    python manage.py db_comments --app qc_plan   # 只处理某个 app
    python manage.py db_comments --check    # 只检查，不写入

设计说明：
Django 只会自动生成 COMMENT ON TABLE（来自 Meta.db_table_comment），
不会把 verbose_name 写成 COMMENT ON COLUMN。因此字段注释必须靠这个命令补。

为什么做成命令而不是迁移：
- 命令可重复执行，随时能把注释刷新成模型里最新的中文名
- 迁移只能跑一次，模型改了中文名注释就跟不上
- 新加表时不需要额外写迁移，加进 MODELS 清单或让命令自动发现即可

执行时机：每次 makemigrations + migrate 之后跑一次。
"""
from django.apps import apps
from django.core.management.base import BaseCommand
from django.db import connection

from apps.core.db_comments import column_comment_map, quote_ident, quote_literal

# 需要写注释的 app。第三方表（auth、django_*）不处理
BIZ_APPS = ["core", "qc_plan", "qc_plan", "qc_defect", "qc_scrap",
            "qc_problem", "qc_audit", "qc_warning", "integration", "masterdata"]


class Command(BaseCommand):
    help = "把模型里的中文 verbose_name 写为数据库表注释与字段注释"

    def add_arguments(self, parser):
        parser.add_argument("--app", help="只处理指定 app，如 qc_plan")
        parser.add_argument(
            "--check", action="store_true",
            help="只检查哪些字段缺注释，不写入",
        )

    def handle(self, *args, **options):
        only_app = options.get("app")
        check_only = options.get("check")
        target_apps = [only_app] if only_app else BIZ_APPS

        total_tables = 0
        total_cols = 0
        missing = []

        for app_label in target_apps:
            try:
                app_cfg = apps.get_app_config(app_label)
            except LookupError:
                # app 还没建，跳过，不影响其他
                continue

            for model in app_cfg.get_models():
                meta = model._meta
                table = meta.db_table
                comments = column_comment_map(model)

                if check_only:
                    # 只查缺注释的列
                    with connection.cursor() as cur:
                        cur.execute(
                            "SELECT a.attname FROM pg_attribute a "
                            "JOIN pg_class c ON c.oid=a.attrelid "
                            "JOIN pg_namespace n ON n.oid=c.relnamespace "
                            "WHERE n.nspname='public' AND c.relname=%s "
                            "AND a.attnum>0 AND NOT a.attisdropped "
                            "AND col_description(a.attrelid,a.attnum) IS NULL",
                            [table],
                        )
                        lack = [r[0] for r in cur.fetchall()]
                    if lack:
                        missing.append((table, lack))
                    continue

                table_comment = meta.db_table_comment or meta.verbose_name_plural
                with connection.cursor() as cur:
                    cur.execute(
                        "COMMENT ON TABLE %s IS %s"
                        % (quote_ident(table), quote_literal(table_comment))
                    )
                    for column, label in comments.items():
                        cur.execute(
                            "COMMENT ON COLUMN %s.%s IS %s"
                            % (quote_ident(table), quote_ident(column), quote_literal(label))
                        )
                        total_cols += 1
                total_tables += 1

        if check_only:
            if missing:
                self.stdout.write(self.style.WARNING("以下表存在缺注释的字段："))
                for table, cols in missing:
                    self.stdout.write("  %s: %s" % (table, ", ".join(cols)))
            else:
                self.stdout.write(self.style.SUCCESS("所有业务表的字段都有注释"))
            return

        self.stdout.write(
            self.style.SUCCESS(
                "完成：%d 张表，%d 个字段已写入注释" % (total_tables, total_cols)
            )
        )