"""完工送检登记只写 QMS，登记和待取样来源原子提交。"""
from uuid import uuid4

from .manual_registration import FINISHED_RECEIPT, register_manual


def register_finished_receipt(*, document_no, line_no, lot_no, material_id, submitted_quantity, unit, actor):
    return register_manual(kind=FINISHED_RECEIPT, document_no=document_no, line_no=line_no, lot_no=lot_no,
                           material_id=material_id, submitted_quantity=submitted_quantity, unit=unit,
                           actor=actor, new_key=uuid4)
