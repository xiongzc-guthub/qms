from django.db import migrations, models
from django.db.models import OuterRef, Subquery
import django.db.models.deletion


SNAPSHOT_FIELDS = {
    "item_code": "code", "item_name": "name", "value_type": "value_type", "tool": "tool", "standard": "standard",
    "upper_limit": "upper_limit", "lower_limit": "lower_limit", "unit": "unit", "is_key": "is_key",
}


def remember_sqlite_triggers(apps, schema_editor):
    if schema_editor.connection.vendor == "sqlite":
        table = apps.get_model("qc_iqc", "IqcContent")._meta.db_table
        with schema_editor.connection.cursor() as cursor:
            cursor.execute("SELECT name, sql FROM sqlite_master WHERE type = 'trigger' AND tbl_name = %s", [table])
            schema_editor._iqc_snapshot_triggers = cursor.fetchall()


def restore_sqlite_triggers(apps, schema_editor):
    if schema_editor.connection.vendor == "sqlite":
        # SQLite may rebuild the table to relax item_id nullability; retain registry triggers.
        for name, statement in schema_editor._iqc_snapshot_triggers:
            with schema_editor.connection.cursor() as cursor:
                cursor.execute("SELECT 1 FROM sqlite_master WHERE type = 'trigger' AND name = %s", [name])
                if cursor.fetchone():
                    continue
            schema_editor.execute(statement)


def snapshot_existing_contents(apps, schema_editor):
    alias = schema_editor.connection.alias
    content = apps.get_model("qc_iqc", "IqcContent")
    item = apps.get_model("qc_item", "QcItemLibrary").objects.using(alias).filter(pk=OuterRef("item_id"))
    content.objects.using(alias).filter(item__isnull=False).update(**{
        field: Subquery(item.values(source)[:1]) for field, source in SNAPSHOT_FIELDS.items()
    })


class Migration(migrations.Migration):
    dependencies = [("qc_iqc", "0003_content_groups"), ("business_codes", "0002_enforce_encoding")]

    operations = [
        migrations.RunPython(remember_sqlite_triggers, migrations.RunPython.noop),
        migrations.AddField("iqccontent", "item_code", models.CharField(
            "来源项目编码", max_length=32, blank=True, null=True, db_comment="引用时的项目库编码快照，本地定义时为空",
        )),
        migrations.AddField("iqccontent", "item_name", models.CharField(
            "点检项目", max_length=128, default="", db_comment="本配置独立维护的点检项目名称",
        ), preserve_default=False),
        migrations.AddField("iqccontent", "value_type", models.CharField(
            "判定方式", max_length=16, choices=[("NUMERIC", "数值"), ("TEXT", "文本"), ("SELECT", "选项")],
            default="NUMERIC", db_comment="本配置的结果判定数据类型",
        )),
        migrations.AddField("iqccontent", "tool", models.CharField(
            "检验工具", max_length=64, blank=True, db_comment="本配置的检查工具",
        )),
        migrations.AddField("iqccontent", "standard", models.CharField(
            "判定标准", max_length=255, blank=True, db_comment="本配置的点检判定标准",
        )),
        migrations.AddField("iqccontent", "upper_limit", models.DecimalField(
            "上限", max_digits=18, decimal_places=6, blank=True, null=True, db_comment="数值判定的上限，可留空",
        )),
        migrations.AddField("iqccontent", "lower_limit", models.DecimalField(
            "下限", max_digits=18, decimal_places=6, blank=True, null=True, db_comment="数值判定的下限，可留空",
        )),
        migrations.AddField("iqccontent", "unit", models.CharField(
            "单位", max_length=16, blank=True, db_comment="本配置点检结果的计量单位",
        )),
        migrations.AddField("iqccontent", "is_key", models.BooleanField(
            "是否关键项", default=False, db_comment="此点检项目是否为关键项",
        )),
        migrations.AlterField("iqccontent", "item", models.ForeignKey(
            "qc_item.QcItemLibrary", on_delete=django.db.models.deletion.PROTECT, null=True, blank=True,
            verbose_name="检验项目", db_comment="原检验项目库标识，仅为兼容和追溯历史来源；本地定义时为空",
        )),
        migrations.AlterField("iqccontent", "inspection_requirement", models.TextField(
            "检验要求覆写", blank=True,
            help_text="可填写该物料的特殊要求，留空则使用本配置的判定标准。",
            db_comment="当前物料检验要求的覆写文本，空值表示使用本配置判定标准",
        )),
        migrations.RunPython(restore_sqlite_triggers, migrations.RunPython.noop),
        # 本地记录没有项目库外键，无法无损反迁移。
        migrations.RunPython(snapshot_existing_contents),
    ]
