from django.db import migrations, models
import django.db.models.deletion


def group_existing_contents(apps, schema_editor):
    group_model = apps.get_model("qc_iqc", "IqcContentGroup")
    content_model = apps.get_model("qc_iqc", "IqcContent")
    alias = schema_editor.connection.alias
    contents = content_model.objects.using(alias)
    groups = group_model.objects.using(alias)
    combinations = contents.order_by().values("material_id", "category_id", "check_method_id").annotate(
        active_count=models.Count("pk", filter=models.Q(is_active=True)),
    )
    for row in combinations.iterator(chunk_size=1000):
        is_active = row.pop("active_count") > 0
        group = groups.create(**row, is_active=is_active)
        contents.filter(**row).update(group_id=group.pk)
    if schema_editor.connection.vendor == "postgresql":
        # Flush deferred FK checks before subsequent ALTER TABLE operations.
        schema_editor.execute("SET CONSTRAINTS ALL IMMEDIATE")


class Migration(migrations.Migration):
    dependencies = [("qc_iqc", "0002_configuration_codes")]

    operations = [
        migrations.CreateModel(
            name="IqcContentGroup",
            fields=[
                ("id", models.BigAutoField(db_comment="记录唯一标识", primary_key=True, serialize=False, verbose_name="主键")),
                ("code", models.CharField(blank=True, db_comment="来料检验配置业务编码", default="", max_length=64, verbose_name="编码")),
                ("is_active", models.BooleanField(db_comment="是否启用此来料检验配置", default=True, verbose_name="是否启用")),
                ("created_at", models.DateTimeField(auto_now_add=True, db_comment="记录创建时间", verbose_name="创建时间")),
                ("updated_at", models.DateTimeField(auto_now=True, db_comment="记录最后修改时间", verbose_name="更新时间")),
                ("material", models.ForeignKey(blank=True, db_comment="来料检验内容配置适用物料，为空表示通用配置", null=True, on_delete=django.db.models.deletion.PROTECT, to="masterdata.material", verbose_name="物料")),
                ("category", models.ForeignKey(db_comment="检验类别定义标识", on_delete=django.db.models.deletion.PROTECT, to="qc_config.inspectioncategory", verbose_name="检验类别")),
                ("check_method", models.ForeignKey(db_comment="检查方法定义标识", on_delete=django.db.models.deletion.PROTECT, to="qc_config.checkmethod", verbose_name="检查方法")),
                ("remark", models.TextField(blank=True, db_comment="来料检验配置的补充说明", verbose_name="备注")),
                ("is_required", models.BooleanField(db_comment="该配置是否要求必须检验", default=True, verbose_name="是否必检")),
            ],
            options={
                "verbose_name": "来料检验内容配置",
                "verbose_name_plural": "来料检验内容配置",
                "db_table_comment": "来料检验配置主表，按物料、检验类别及检查方法维护；物料为空表示通用",
                "ordering": ["-id"],
                "constraints": [
                    models.UniqueConstraint(fields=("material", "category", "check_method"), name="uq_iqc_group_selection"),
                    models.UniqueConstraint(fields=("category", "check_method"), condition=models.Q(material__isnull=True), name="uq_iqc_group_general"),
                ],
            },
        ),
        migrations.AddField(
            model_name="iqccontent",
            name="group",
            field=models.ForeignKey(db_comment="所属来料检验内容配置主表标识", null=True, on_delete=django.db.models.deletion.PROTECT, related_name="contents", to="qc_iqc.iqccontentgroup", verbose_name="来料检验内容配置"),
        ),
        migrations.AddField(
            model_name="iqccontent",
            name="enabled_at",
            field=models.DateTimeField(blank=True, db_comment="点检项目启用时间记录，为空表示未指定，不改变启用状态", help_text="留空表示未指定；此字段仅作记录，不自动改动启用状态。", null=True, verbose_name="启用时间"),
        ),
        # 新结构支持通用组和空组，旧三列无法完整表达，故不自动反迁移。
        migrations.RunPython(group_existing_contents),
        migrations.AlterField(
            model_name="iqccontent",
            name="group",
            field=models.ForeignKey(db_comment="所属来料检验内容配置主表标识", on_delete=django.db.models.deletion.PROTECT, related_name="contents", to="qc_iqc.iqccontentgroup", verbose_name="来料检验内容配置"),
        ),
        migrations.RemoveConstraint(model_name="iqccontent", name="uq_iqc_content_selection"),
        migrations.RemoveField(model_name="iqccontent", name="material"),
        migrations.RemoveField(model_name="iqccontent", name="category"),
        migrations.RemoveField(model_name="iqccontent", name="check_method"),
        migrations.AddConstraint(
            model_name="iqccontent",
            constraint=models.UniqueConstraint(fields=("group", "item"), name="uq_iqc_content_group_item"),
        ),
        migrations.AlterModelTableComment(
            name="iqccontent", table_comment="来料检验内容明细，按配置组维护点检项目和检验要求",
        ),
    ]
