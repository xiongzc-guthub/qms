"""手动触发 outbox 补发。W7 实现。"""
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "补发 outbox 中待发送的记录（W1 占位）"

    def handle(self, *args, **options):
        self.stdout.write(self.style.WARNING("推送逻辑将在 W7 联调周实现"))
