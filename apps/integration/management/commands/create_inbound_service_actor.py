"""一次性建立采购到货登记人，不启用登录，不生成或读取服务凭证。"""
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.integration.inbound_service import ACTOR_NAME, ACTOR_USERNAME, is_inbound_actor


class Command(BaseCommand):
    help = "建立不可登录的 MES 采购到货审计身份；不会生成、显示或更改服务凭证。"

    @transaction.atomic
    def handle(self, *args, **options):
        users = get_user_model().objects
        actor = users.filter(username=ACTOR_USERNAME).first()
        if actor is None:
            actor = users.create_user(username=ACTOR_USERNAME, name=ACTOR_NAME, is_active=False)
            self.stdout.write(self.style.SUCCESS("MES 采购到货审计身份已创建（不可登录）。"))
        elif is_inbound_actor(actor):
            self.stdout.write("MES 采购到货审计身份已存在（不可登录）。")
        else:
            raise CommandError("保留的审计账号名已被现有登录或授权账号占用；未进行覆盖。")
