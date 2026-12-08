"""离线导入过程检待取样；复用已核实的白名单映射，不连接 MES。"""
import json
from dataclasses import asdict
from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, transaction

from apps.integration.mes_worklist import map_pending_worklist_item

from ...models import ProcessSamplingItem


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("JSON 对象键有重复")
        result[key] = value
    return result


def _read_records(source):
    # 只接受本地文件路径，不接受 URL 或 Windows UNC 网络共享。
    path = str(source).replace("\\", "/")
    if "://" in path or path.startswith("//"):
        raise CommandError("来源必须是本地 JSON 文件")
    try:
        path = Path(source).resolve(strict=True)
        if str(path).startswith(("//", "\\\\")) or not path.is_file():
            raise ValueError("不是本地文件")
        payload = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=_unique_object)
    except (OSError, ValueError, RecursionError):
        raise CommandError("无法读取本地 JSON 文件，或 JSON 格式不正确") from None
    if not isinstance(payload, dict) or not isinstance(payload.get("records"), list):
        raise CommandError("JSON 顶层必须包含 records 数组")
    return payload["records"]


def _validated_rows(records, *, inspection_type):
    items = {}
    for index, record in enumerate(records, start=1):
        if not isinstance(record, dict):
            raise CommandError(f"records 第 {index} 条必须是对象；没有写入")
        try:
            item = map_pending_worklist_item(record, expected_type=inspection_type)
        except ValueError as exc:
            # 适配器只返回通用校验原因，禁止输出原始记录或它的字段值。
            raise CommandError(f"records 第 {index} 条：{exc}；没有写入") from None
        try:
            ProcessSamplingItem(**asdict(item)).clean_fields(exclude=["id", "imported_at"])
        except ValidationError:
            raise CommandError(f"records 第 {index} 条字段不符合表约束；没有写入") from None
        if item.source_key in items and items[item.source_key] != item:
            raise CommandError(f"records 第 {index} 条与同一来源键的记录内容冲突；没有写入")
        items[item.source_key] = item
    return items


class SamplingImportCommand(BaseCommand):

    def add_arguments(self, parser):
        parser.add_argument("source", help="本地 UTF-8 JSON 文件，顶层 records 为 MES 待检行数组")
        parser.add_argument("--apply", action="store_true", help="原子写入尚不存在的来源记录")

    def handle(self, source, apply, **options):
        records = _read_records(source)
        items = _validated_rows(records, inspection_type=self.inspection_type)
        self.stdout.write(f"有效来源 {len(items)} 条，文件内相同记录折叠 {len(records) - len(items)} 条。")
        if not apply:
            self.stdout.write("仅预检：已校验本地文件，未读写数据库。")
            return

        inserted = 0
        try:
            with transaction.atomic():
                for (inspection_type, source_row_id), item in sorted(items.items()):
                    defaults = asdict(item)
                    del defaults["inspection_type"], defaults["source_row_id"]
                    _, created = ProcessSamplingItem.objects.get_or_create(
                        inspection_type=inspection_type, source_row_id=source_row_id, defaults=defaults,
                    )
                    inserted += created
        except DatabaseError:
            raise CommandError("待取样导入写入失败；本次写入已回滚") from None
        self.stdout.write(self.style.SUCCESS(f"导入已提交：新增 {inserted} 条，已有 {len(items) - inserted} 条未覆盖。"))


class Command(SamplingImportCommand):
    inspection_type = ProcessSamplingItem.InspectionType.PROCESS
    help = "离线导入本地 JSON 的过程检待检快照；默认只校验，显式 --apply 才原子新增，不覆盖既有记录。"
