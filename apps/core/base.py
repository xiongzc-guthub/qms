"""业务模型基类。

所有业务表都继承这里的基类，目的是保证表注释、字段注释、审计字段风格统一，
新加模型时不用每次重新想一遍。

用法：

    class Foo(CommentedModel):
        name = models.CharField("名称", max_length=64)

        class Meta(CommentedModel.Meta):
            verbose_name = "某业务"
            db_table_comment = "某业务表，说明这张表干什么用"

继承后：表注释自动取 db_table_comment，字段注释由迁移里的 comment_table() 写入。
"""
from django.db import models


class CommentedModel(models.Model):
    """带表注释的抽象基类。

    db_table_comment 是 Django 4.2 起支持的能力，会直接生成 COMMENT ON TABLE。
    字段注释 Django 不自动生成，需要迁移文件里调用 apps.core.db_comments.comment_table。
    """

    class Meta:
        abstract = True
        db_table_comment = ""


class AuditModel(CommentedModel):
    """带创建与更新时间的抽象基类。"""

    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta(CommentedModel.Meta):
        abstract = True