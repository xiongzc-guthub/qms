"""离线导入末件检待取样，不连接 MES。"""
from ...models import ProcessSamplingItem
from .import_process_sampling import SamplingImportCommand


class Command(SamplingImportCommand):
    inspection_type = ProcessSamplingItem.InspectionType.LAST_PIECE
    help = '离线导入末件检待检快照（qualityType: 9）；默认只校验，--apply 才原子新增，不覆盖。'
