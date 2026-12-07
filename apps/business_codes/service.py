import re

from .catalog import KINDS
from .models import BusinessCode

MATERIAL_PREFIXES = {'RAW': 'MAT', 'SEMI': 'SEMI', 'FINISHED': 'FG', 'AUX': 'AUX', 'PACKING': 'PKG'}


def next_code(kind, attrs=None):
    _, _, prefix = KINDS[kind]
    if kind == 'masterdata.materials':
        prefix = MATERIAL_PREFIXES.get((attrs or {}).get('material_type'), prefix)
    pattern = re.compile(rf'{re.escape(prefix.lower())}-(\d{{1,12}})$')
    highest = 0
    for key in BusinessCode.objects.filter(pk__startswith=prefix.lower() + '-').values_list('pk', flat=True).iterator():
        match = pattern.fullmatch(key)
        if match:
            highest = max(highest, int(match.group(1)))
    return f'{prefix}-{highest + 1:06d}'
