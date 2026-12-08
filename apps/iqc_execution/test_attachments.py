import base64
import hashlib
import zlib
from io import BytesIO
from unittest.mock import patch
from zipfile import ZipFile

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import DatabaseError, connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from PIL import Image
from pypdf import PdfWriter
from rest_framework.test import APIClient

from apps.core.models import Menu, Role
from apps.masterdata.models import Material

from .models import IncomingInspection, InspectionAttachment, InspectionAudit, PurchaseArrival

# xlwt 生成的普通 BIFF8 工作簿，保存为压缩测试夹具，不引入 xlwt 运行依赖。
XLS = zlib.decompress(base64.b64decode(
    'eNq7cF7wwcKNUg8Z0IAdAzPDv/+cDGxIYoxAzAnjCDAA5f//BzFhNAcQ/x8FQwpwcgAjko2VYTfvGXZQHILi+yEDE8MGloNAkoHhERDHMBQw'
    '+OXnpSrQETiB3ZDICHKDLZBkZJgDFOFjkAS7SghMJoNJYTC5HqxyD5h0AIv0gklboNoHjFEM5+39tCygqTiCSQksx8cAMnc7WM8tsIghgyjDCV'
    'Aqrp/ACFHLyuBYlJmYMzgl5Fh4GJYwAOPNPTUvtSgx5wGDCDAClzB8/a/AwPAFllMPKIyK01eckQEo/gNVnB2L+GQmFgaGBob/CeAE3srAw7'
    'CVGSTDwhCSWlzyB5h0GaHFLjCO0zIrSkqLUrlAhTA40wqgZFpecGLmAZIpDPxgtiA4SQsAi+U/Kz9e8k0KsI8HizSAC2qIuaogFzD8Z2gE6Q'
    'Bq5oPLQEgtsA5tMNkENlUazJYCkyLAhAik1QJEoQy3ZrCaFrCsGtAeYzC4bK+OxNYAsltfB+6Qa31srwlkr3N/WCWy7rr9QgYlYPWSAtQPgs'
    '0MOow6jLNmgsBOexjNCM36d8GkJEYxwMEkAHX7f2idxc/wl4ELzBSEVGxMQgzbQEqBxQQCcDGMglEwCkbBKBgFo2AUjIJRMAIAqJEPag0zg7'
    'sdDMB2PKQ7wQ4d1/kLxP9Gh0mGLQhiyAfCEmDH1JUhD0gXMVSSlH7EGFgZYWYxEqkHNl4IAuFA24sYshmSwO7IJjn9AruDjMj+IVqjAPWyEKn2/yPFnTS2HwAVe7nq'
))


def image(fmt):
    contents = BytesIO()
    Image.new('RGB', (4, 4)).save(contents, fmt)
    return contents.getvalue()


def pdf():
    contents = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(10, 10)
    writer.write(contents)
    return contents.getvalue()


def xlsx(*, bad_path=False, macro=False):
    contents = BytesIO()
    with ZipFile(contents, 'w') as archive:
        mime = ('application/vnd.ms-excel.sheet.macroEnabled.main+xml' if macro else
                'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml')
        archive.writestr('[Content_Types].xml', '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                         f'<Override PartName="/xl/workbook.xml" ContentType="{mime}"/></Types>')
        archive.writestr('_rels/.rels', '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                         '<Relationship Id="rId1" Target="xl/workbook.xml" '
                         'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"/>'
                         '</Relationships>')
        archive.writestr('xl/workbook.xml', '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                         'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                         '<sheets><sheet name="Test" sheetId="1" r:id="rId1"/></sheets></workbook>')
        archive.writestr('xl/_rels/workbook.xml.rels', '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                         '<Relationship Id="rId1" Target="worksheets/sheet1.xml" '
                         'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet"/>'
                         '</Relationships>')
        archive.writestr('xl/worksheets/sheet1.xml', '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                         '<sheetData/></worksheet>')
        if bad_path:
            archive.writestr('xl/../../unsafe.txt', 'test fixture')
    return contents.getvalue()


class InspectionAttachmentTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.inspector = users.create_user(username='test-attachment-inspector')
        cls.sampler = users.create_user(username='test-attachment-sampler')
        cls.no_role = users.create_user(username='test-attachment-no-role')
        for user, stage in [(cls.inspector, 'inspection'), (cls.sampler, 'sampling')]:
            role = Role.objects.create(code=f'TEST_ATTACH_{stage.upper()}', name=f'附件测试-{stage}')
            role.menus.add(Menu.objects.get(code=f'qc_iqc_execution.{stage}'))
            user.roles.add(role)
        cls.material = Material.objects.create(name='附件测试物料', code='TEST-ATTACH-MATERIAL', material_type='RAW')
        cls.doc = cls.make_doc('ATTACH-1')
        cls.other_doc = cls.make_doc('ATTACH-2')
        method = cls.doc.methods.create(method_name='主检查方法', sample_count=2, items=[
            {'id': 11, 'name': '项目一', 'value_type': 'SELECT'}, {'id': 12, 'name': '项目二', 'value_type': 'SELECT'},
        ])
        cls.sample = method.samples.create(number=1)
        cls.other_sample = method.samples.create(number=2)
        cls.other_method_sample = cls.doc.methods.create(method_name='另一方法', sample_count=1, items=[{'id': 13}]).samples.create(number=1)
        cls.other_doc_sample = cls.other_doc.methods.create(method_name='异单', sample_count=1, items=[{'id': 11}]).samples.create(number=1)
        cls.png = image('PNG')

    @classmethod
    def make_doc(cls, po):
        arrival = PurchaseArrival.objects.create(po_number=po, material=cls.material, supplier_code='TEST-ATTACH',
                                                received_qty=3, received_at=timezone.now(), created_by=cls.sampler)
        return IncomingInspection.objects.create(arrival=arrival, number=po, sampled_at=timezone.now(), sampled_by=cls.sampler)

    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(self.inspector)
        self.url = self.point()

    def point(self, doc=None, sample=None, item=11):
        return f'/api/v1/qc/incoming/inspections/{(doc or self.doc).pk}/samples/{(sample or self.sample).pk}/items/{item}/attachments/'

    def upload(self, filename='测试照片.PNG', data=None, url=None, **fields):
        file = SimpleUploadedFile(filename, self.png if data is None else data, content_type='text/plain')
        return self.client.post(url or self.url, {'file': file, **fields}, format='multipart')

    def test_upload_download_remove_and_audit(self):
        response = self.upload(reason='PDA 拍照')
        self.assertEqual(response.status_code, 201, response.data)
        row = response.data['data']
        self.assertEqual(row['filename'], '测试照片.PNG')
        self.assertEqual(row['content_type'], 'image/png')  # 不信任客户端声明
        self.assertEqual(row['uploaded_by'], self.inspector.pk)
        self.assertEqual(row['size'], len(self.png))
        self.assertEqual(set(row), {'id', 'filename', 'content_type', 'size', 'uploaded_by', 'uploaded_at'})
        with CaptureQueriesContext(connection) as queries:
            self.assertEqual(self.client.get(self.url).data['data'], [row])
        attachment_queries = [q['sql'] for q in queries if 'iqc_execution_inspectionattachment' in q['sql']]
        self.assertTrue(attachment_queries)
        self.assertTrue(all('"content"' not in sql for sql in attachment_queries))
        download = self.url + f"{row['id']}/"
        acquired = self.client.get(download)
        self.assertEqual(acquired.content, self.png)
        self.assertEqual(acquired['Content-Type'], 'application/octet-stream')
        self.assertTrue(acquired['Content-Disposition'].startswith("attachment; filename*=utf-8''"))
        self.assertEqual(acquired['Cache-Control'], 'private, no-store')
        self.assertEqual(acquired['X-Content-Type-Options'], 'nosniff')
        self.assertEqual(self.client.head(download)['Content-Length'], str(len(self.png)))
        self.assertEqual(self.client.delete(download, {'reason': '   '}, format='json').status_code, 400)
        self.assertEqual(self.client.delete(download, {'reason': '替换模糊照片'}, format='json').status_code, 204)
        self.assertEqual(self.client.get(self.url).data['data'], [])
        self.assertEqual(self.client.get(download).status_code, 404)
        self.assertEqual(self.client.delete(download, {'reason': '重复'}, format='json').status_code, 404)
        model = InspectionAttachment.objects.get()
        self.assertEqual(bytes(model.content), self.png)
        self.assertEqual(model.deleted_by, self.inspector)
        upload, remove = self.doc.audit.order_by('id')
        self.assertEqual((upload.action, upload.actor, upload.reason), ('ATTACHMENT_UPLOAD', self.inspector, 'PDA 拍照'))
        self.assertEqual((remove.action, remove.actor, remove.reason), ('ATTACHMENT_REMOVE', self.inspector, '替换模糊照片'))
        self.assertEqual(upload.before, {})
        self.assertEqual(upload.after, remove.before)
        self.assertEqual(upload.after['sha256'], hashlib.sha256(self.png).hexdigest())
        self.assertEqual(remove.after['deleted_at'], model.deleted_at.isoformat())
        self.assertGreaterEqual(remove.created_at, upload.created_at)

    def test_frozen_item_and_sample_document_binding(self):
        response = self.upload()
        pk = response.data['data']['id']
        for url in (self.point(item=12), self.point(sample=self.other_sample),
                    self.point(doc=self.other_doc, sample=self.other_doc_sample)):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).data['data'], [])
                self.assertEqual(self.client.get(f'{url}{pk}/').status_code, 404)
                self.assertEqual(self.client.delete(f'{url}{pk}/', {'reason': '测试'}, format='json').status_code, 404)
        for url in (self.point(item=13), self.point(sample=self.other_method_sample),
                    self.point(sample=self.other_doc_sample), self.point(item=999999)):
            self.assertEqual(self.client.get(url).status_code, 404)
            self.assertEqual(self.upload(url=url).status_code, 404)
        self.assertEqual(InspectionAttachment.objects.count(), 1)

    def test_stage_authorization_for_every_attachment_action(self):
        attachment_id = self.upload().data['data']['id']
        for user, code in [(None, 401), (self.sampler, 403), (self.no_role, 403)]:
            self.client.force_authenticate(user)
            url = self.url + f'{attachment_id}/'
            self.assertEqual(self.client.get(self.url).status_code, code)
            self.assertEqual(self.upload().status_code, code)
            self.assertEqual(self.client.get(url).status_code, code)
            self.assertEqual(self.client.delete(url, {'reason': '测试'}, format='json').status_code, code)

    def test_record_complete_and_attachment_are_independent(self):
        first = self.upload()
        self.assertEqual(first.status_code, 201, first.data)
        self.sample.refresh_from_db()
        self.assertIsNone(self.sample.recorded_at)
        self.assertEqual(self.sample.results, {})
        doc_url = f'/api/v1/qc/incoming/inspections/{self.doc.pk}/'
        self.assertEqual(self.client.post(doc_url + 'complete/').status_code, 400)
        payload = {'results': {'11': {'result': 'OK'}, '12': {'result': 'OK'}}}
        reply = self.client.put(doc_url + f'samples/{self.sample.pk}/', payload, format='json')
        self.assertEqual(reply.status_code, 200, reply.data)
        self.sample.refresh_from_db()
        recorded_at = self.sample.recorded_at
        self.assertEqual(self.upload().status_code, 201)  # 已录但仍待检，可附文件。
        self.sample.refresh_from_db()
        self.assertEqual(self.sample.recorded_at, recorded_at)
        self.doc.methods.all()[1].samples.update(result='OK')
        self.other_sample.result = 'OK'
        self.other_sample.save(update_fields=['result'])
        self.assertEqual(self.client.post(doc_url + 'complete/').status_code, 200)
        download = self.url + f"{first.data['data']['id']}/"
        self.assertEqual(self.client.get(download).status_code, 200)
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertEqual(self.upload().status_code, 400)
        self.assertEqual(self.client.delete(download, {'reason': '测试'}, format='json').status_code, 400)

    def test_supported_formats_and_malformed_content(self):
        for index, (name, contents) in enumerate([
            ('a.jpg', image('JPEG')), ('a.jpeg', image('JPEG')), ('a.png', self.png), ('a.webp', image('WEBP')),
            ('a.pdf', pdf()), ('a.xls', XLS), ('a.xlsx', xlsx()),
        ]):
            with self.subTest(name=name):
                response = self.upload(name, contents, url=self.point(item=11 + index % 2))
                self.assertEqual(response.status_code, 201, response.data)
        before = InspectionAttachment.objects.count()
        for name, contents in [
            ('fake.jpg', self.png), ('empty.png', b''), ('partial.png', self.png[:-1]), ('append.png', self.png + b'text'),
            ('fake.pdf', b'%PDF-1.5\n%%EOF'), ('fake.xls', bytes.fromhex('D0CF11E0A1B11AE1')), ('fake.xlsx', b'PK\x03\x04'),
            ('path.xlsx', xlsx(bad_path=True)), ('macro.xlsx', xlsx(macro=True)), ('forbidden.svg', b'<svg/>'),
            ('CON.png', self.png), ('bad?.png', self.png),
        ]:
            with self.subTest(name=name):
                self.assertEqual(self.upload(name, contents).status_code, 400)
        self.assertEqual(InspectionAttachment.objects.count(), before)

    def test_size_and_count_limits_include_deleted_bytes_and_records(self):
        bytes_10_mib = 10 * 1024 * 1024
        over_limit = self.upload(data=b'x' * (bytes_10_mib + 1))
        self.assertEqual(over_limit.status_code, 400, over_limit.data)
        self.assertIn('10 MiB', str(over_limit.data))
        duplicate = self.client.post(self.url, {'file': [SimpleUploadedFile('a.png', self.png),
                                                         SimpleUploadedFile('b.png', self.png)]}, format='multipart')
        self.assertEqual(duplicate.status_code, 400, duplicate.data)
        for _ in range(5):
            self.assertEqual(self.upload().status_code, 201)
        self.assertEqual(self.upload().status_code, 400)
        first_pk = InspectionAttachment.objects.first().pk
        self.assertEqual(self.client.delete(f'{self.url}{first_pk}/', {'reason': '测试配额'}, format='json').status_code, 204)
        with patch('apps.iqc_execution.attachments.MAX_INSPECTION_BYTES', 5 * len(self.png)):
            self.assertEqual(self.upload(url=self.point(item=12)).status_code, 400)
        with patch('apps.iqc_execution.attachments.MAX_INSPECTION_FILES', 5):
            self.assertEqual(self.upload(url=self.point(sample=self.other_sample)).status_code, 400)
        self.assertEqual(self.upload().status_code, 201)
        self.assertEqual(InspectionAttachment.objects.count(), 6)

    def test_upload_rolls_back_if_audit_cannot_be_written(self):
        with patch.object(InspectionAudit.objects, 'create', side_effect=DatabaseError('test-only failure')):
            with self.assertRaises(DatabaseError):
                self.upload()
        self.assertEqual(InspectionAttachment.objects.count(), 0)

    def test_completed_during_validation_is_rechecked_before_write(self):
        from .attachment_validation import validate_upload

        def complete_during_validation(file):
            IncomingInspection.objects.filter(pk=self.doc.pk).update(status='OK')
            return validate_upload(file)

        with patch('apps.iqc_execution.attachments.validate_upload', side_effect=complete_during_validation):
            self.assertEqual(self.upload().status_code, 400)
        self.assertFalse(InspectionAttachment.objects.exists())
