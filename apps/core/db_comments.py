"""把中文 verbose_name 自动写成数据库注释。

为什么需要这个模块：
Django 的 verbose_name 只存在于代码层，不会写进 PostgreSQL 的 COMMENT。
在 DBeaver、VSCode Database Client、psql 里看到的字段全是英文名、没有说明，
读库的人无法知道 plan_no 到底是「方案编号」还是「计划号」。

做法：
1. 所有业务模型继承 CommentedModel（见 apps/core/base.py）
2. 该类在 Meta 里声明 db_table_comment，Django 会生成 COMMENT ON TABLE
3. 字段注释由迁移文件里的 RunPython 调用 comment_table() 一次性写入
4. 后续新表同样走这套流程，不留漏洞

注意：Django 原生不支持「自动把 verbose_name 写成字段注释」，
所以字段注释必须显式生成。这里用辅助函数生成 COMMENT ON COLUMN 语句，
保证最终落到数据库里的注释与模型里的中文名一致，不会两处不同步。
"""
from django.db import connection


def quote_ident(name):
    """按 PostgreSQL 规则给标识符加双引号。"""
    return '"%s"' % name.replace('"', '""')


def quote_literal(text):
    """转义 SQL 字符串字面量中的单引号。"""
    return "'%s'" % str(text).replace("'", "''")


def column_comment_map(model):
    """收集模型里每个数据库列对应的中文说明。

    规则：
    - 外键列 xxx -> 「字段名（关联表）」，例如 created_by_id -> 创建人
    - 普通字段 -> verbose_name，有 help_text 时追加到后面
    """
    result = {}
    for field in model._meta.concrete_fields:
        label = field.verbose_name or ""
        if field.is_relation and field.related_model is not None:
            related = field.related_model._meta.verbose_name
            label = "%s（关联：%s）" % (label or field.name, related)
        if field.help_text:
            label = "%s。%s" % (label, field.help_text)
        result[field.column] = label
    return result


def comment_table(model, table_comment=None):
    """给一张表写表注释与全部字段注释。

    参数 model：Django 模型类
    参数 table_comment：表注释，不传则用 Meta.verbose_name
    """
    meta = model._meta
    table = meta.db_table
    tcomment = table_comment or meta.db_table_comment or meta.verbose_name_plural

    with connection.cursor() as cur:
        cur.execute(
            "COMMENT ON TABLE %s IS %s" % (quote_ident(table), quote_literal(tcomment))
        )
        for column, label in column_comment_map(model).items():
            cur.execute(
                "COMMENT ON COLUMN %s.%s IS %s"
                % (quote_ident(table), quote_ident(column), quote_literal(label))
            )
    return table


def uncomment_table(model):
    """清空一张表的注释，用于迁移回滚。"""
    meta = model._meta
    table = meta.db_table
    with connection.cursor() as cur:
        cur.execute("COMMENT ON TABLE %s IS NULL" % quote_ident(table))
        for field in meta.concrete_fields:
            cur.execute(
                "COMMENT ON COLUMN %s.%s IS NULL"
                % (quote_ident(table), quote_ident(field.column))
            )
    return table