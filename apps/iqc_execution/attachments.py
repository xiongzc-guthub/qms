"""来料检验附件操作：只接收归属正确的样本与冻结项目。"""
import hashlib

from django.db import transaction
from django.db.models import Count, Sum
from django.http import Http404
from django.utils import timezone
from rest_framework.generics import get_object_or_404

from .attachment_validation import validate_upload
from .models import IncomingInspection, InspectionAttachment, InspectionAudit, InspectionSample
from .services import failure

MAX_ITEM_FILES = 5
MAX_INSPECTION_BYTES = 50 * 1024 * 1024
MAX_INSPECTION_FILES = 100


def point_attachments(inspection_id, sample_id, item_id):
    sample = get_object_or_404(InspectionSample.objects.select_related('method'), pk=sample_id,
                               method__inspection_id=inspection_id)
    item_id = int(item_id)
    if not any(item['id'] == item_id for item in sample.method.items):
        raise Http404('样本所属方法没有该冻结项目。')
    return InspectionAttachment.objects.filter(sample=sample, item_id=item_id, deleted_at__isnull=True)


def _pending_inspection(inspection_id):
    # 与录入和结单服务锁定同一行：状态确认、配额、写入与审计在同一事务。
    doc = get_object_or_404(IncomingInspection.objects.select_for_update(), pk=inspection_id)
    if doc.status != IncomingInspection.Status.PENDING:
        failure('质检单已完成，不可上传或移除附件。')
    return doc


def _audit_state(attachment):
    return {
        'attachment': attachment.pk, 'sample': attachment.sample_id, 'item': attachment.item_id,
        'filename': attachment.filename, 'content_type': attachment.content_type, 'size': attachment.size,
        'sha256': attachment.sha256, 'uploaded_by': attachment.uploaded_by_id,
        'uploaded_at': attachment.uploaded_at.isoformat(), 'deleted_by': attachment.deleted_by_id,
        'deleted_at': attachment.deleted_at.isoformat() if attachment.deleted_at else None,
    }


def upload_attachment(inspection_id, sample_id, item_id, *, actor, file, reason):
    # 先查绑定与状态，使无效单据不触发额外解析；提交时再加锁重新验证。
    point_attachments(inspection_id, sample_id, item_id)
    if not IncomingInspection.objects.filter(pk=inspection_id, status=IncomingInspection.Status.PENDING).exists():
        failure('质检单已完成，不可上传或移除附件。')
    filename, content_type, content = validate_upload(file)
    digest = hashlib.sha256(content).hexdigest()
    with transaction.atomic():
        doc = _pending_inspection(inspection_id)
        active = point_attachments(inspection_id, sample_id, item_id)
        if active.count() >= MAX_ITEM_FILES:
            failure(f'每个样本的每个检验项目最多保留 {MAX_ITEM_FILES} 个附件。')
        total = InspectionAttachment.objects.filter(sample__method__inspection=doc).aggregate(
            total_bytes=Sum('size', default=0), total_files=Count('pk'),
        )
        # 软移除仍保留文件字节，计入单据的累计上限，防止反复上传/移除无限占用。
        if total['total_files'] >= MAX_INSPECTION_FILES or total['total_bytes'] + len(content) > MAX_INSPECTION_BYTES:
            failure('同一质检单累计附件最多 100 个且不超 50 MiB（含已移除的附件）。')
        attachment = InspectionAttachment.objects.create(
            sample_id=int(sample_id), item_id=int(item_id), filename=filename, content_type=content_type,
            content=content, size=len(content), sha256=digest, uploaded_by=actor,
        )
        InspectionAudit.objects.create(inspection=doc, actor=actor, action='ATTACHMENT_UPLOAD', before={},
                                       after=_audit_state(attachment), reason=reason or '上传检验证据附件')
    return attachment


@transaction.atomic
def remove_attachment(inspection_id, sample_id, item_id, attachment_id, *, actor, reason):
    doc = _pending_inspection(inspection_id)
    attachment = get_object_or_404(point_attachments(inspection_id, sample_id, item_id).defer('content'), pk=attachment_id)
    before = _audit_state(attachment)
    attachment.deleted_at, attachment.deleted_by = timezone.now(), actor
    attachment.save(update_fields=['deleted_at', 'deleted_by'])
    InspectionAudit.objects.create(inspection=doc, actor=actor, action='ATTACHMENT_REMOVE', before=before,
                                   after=_audit_state(attachment), reason=reason)
