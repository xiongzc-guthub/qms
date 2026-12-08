"""允许非过程检标准省略工序；原有记录和历史执行单不作数据迁移。"""
from importlib import import_module

import django.db.models.deletion
import django.db.models.functions.text
from django.db import migrations, models


restore_sqlite_code_triggers = import_module(
    'apps.qc_pqc.migrations.0003_local_item_definition'
).restore_sqlite_code_triggers


class Migration(migrations.Migration):

    dependencies = [
        ('masterdata', '0003_mes_definitions'),
        ('qc_config', '0004_category_work_type'),
        ('qc_item', '0001_initial'),
        ('qc_pqc', '0004_inspection_content_groups'),
    ]

    operations = [
        migrations.RunPython(migrations.RunPython.noop, restore_sqlite_code_triggers),
        migrations.AlterField(
            model_name='pqcinspectioncontent',
            name='process_step',
            field=models.ForeignKey(blank=True, db_comment='适用的工序；仅过程检类别必填，其他类别为空匹配无工序范围', null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to='qc_config.processstep', verbose_name='工序'),
        ),
        migrations.AlterField(
            model_name='pqcinspectioncontentgroup',
            name='process_step',
            field=models.ForeignKey(blank=True, db_comment='适用的工序；仅过程检类别必填，其他类别为空匹配无工序范围', null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to='qc_config.processstep', verbose_name='工序'),
        ),
        migrations.AddConstraint(
            model_name='pqcinspectioncontent',
            constraint=models.UniqueConstraint(django.db.models.functions.text.Lower(django.db.models.functions.text.Trim('item_name')), models.F('material'), models.F('inspection_category'), condition=models.Q(('legacy_name_conflict', False), ('material__isnull', False), ('process_step__isnull', True)), name='pqc_content_unique_name_material_no_step'),
        ),
        migrations.AddConstraint(
            model_name='pqcinspectioncontent',
            constraint=models.UniqueConstraint(django.db.models.functions.text.Lower(django.db.models.functions.text.Trim('item_name')), models.F('inspection_category'), condition=models.Q(('legacy_name_conflict', False), ('material__isnull', True), ('process_step__isnull', True)), name='pqc_content_unique_name_common_no_step'),
        ),
        migrations.AddConstraint(
            model_name='pqcinspectioncontentgroup',
            constraint=models.UniqueConstraint(condition=models.Q(('material__isnull', False), ('process_step__isnull', True)), fields=('material', 'inspection_category', 'check_method'), name='pqc_group_unique_material_no_step'),
        ),
        migrations.AddConstraint(
            model_name='pqcinspectioncontentgroup',
            constraint=models.UniqueConstraint(condition=models.Q(('material__isnull', True), ('process_step__isnull', True)), fields=('inspection_category', 'check_method'), name='pqc_group_unique_common_no_step'),
        ),
        migrations.RunPython(restore_sqlite_code_triggers, migrations.RunPython.noop),
    ]
