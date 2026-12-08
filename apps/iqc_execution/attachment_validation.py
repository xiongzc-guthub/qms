"""校验私有证据附件。校验的是文件格式，不等同于查杀恶意内容。"""
import re
import struct
import unicodedata
import warnings
import zlib
from io import BytesIO
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile
from xml.etree.ElementTree import ParseError as XmlParseError

import olefile
from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException
from django.core.files.uploadhandler import FileUploadHandler
from PIL import Image
from pypdf import PdfReader
from pypdf.errors import PyPdfError
from rest_framework.exceptions import ParseError

from .services import failure

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_IMAGE_PIXELS = 30_000_000
MAX_ZIP_EXPANDED_BYTES = 64 * 1024 * 1024
MAX_XML_MANIFEST_BYTES = 512 * 1024
MAX_ZIP_MEMBERS = 2_048
MIME_TYPES = {
    'jpg': 'image/jpeg', 'jpeg': 'image/jpeg', 'png': 'image/png', 'webp': 'image/webp',
    'pdf': 'application/pdf', 'xls': 'application/vnd.ms-excel',
    'xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
}
IMAGE_FORMATS = {'jpg': 'JPEG', 'jpeg': 'JPEG', 'png': 'PNG', 'webp': 'WEBP'}


class BoundedAttachmentUpload(FileUploadHandler):
    """在 Django 累积上传内容前中止超限请求，每次仅允许一个附件。"""
    def __init__(self, request):
        super().__init__(request)
        self.seen_file = False

    def handle_raw_input(self, input_data, META, content_length, boundary, encoding=None):
        # 保留普通 multipart 边界和原因文本所需的空间，同时拒绝超大的整体请求。
        if content_length > MAX_FILE_BYTES + 64 * 1024:
            raise ParseError('附件不能超过 10 MiB。')
        return None

    def new_file(self, *args, **kwargs):
        super().new_file(*args, **kwargs)
        if self.seen_file or self.field_name != 'file':
            raise ParseError('每次只允许上传一个附件。')
        self.seen_file = True

    def receive_data_chunk(self, raw_data, start):
        if start + len(raw_data) > MAX_FILE_BYTES:
            # 当前临时文件尚未加入 request.FILES，主动关闭并清理。
            for handler in self.request.upload_handlers:
                file = getattr(handler, 'file', None)
                if file is not None:
                    file.close()
            raise ParseError('附件不能超过 10 MiB。')
        return raw_data

    def file_complete(self, file_size):
        return None


def safe_filename(name):
    name = unicodedata.normalize('NFC', name).strip()
    if (not name or len(name) > 255 or len(name.encode('utf-8', errors='replace')) > 255 or name.startswith('.') or
            any(c in '<>:"/\\|?*' or unicodedata.category(c)[0] == 'C' for c in name)):
        failure('附件文件名包含不允许的字符，或文件名过长。')
    stem, dot, extension = name.rpartition('.')
    extension = extension.lower()
    if not (stem.strip() and dot and extension in MIME_TYPES):
        failure('附件只支持 JPG、JPEG、PNG、WEBP、PDF、XLS、XLSX。')
    if re.fullmatch(r'(?i)CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³]', stem.split('.')[0].rstrip()):
        failure('附件文件名不允许使用系统保留名称。')
    return name, extension


def _check_image(data, extension):
    fmt = IMAGE_FORMATS[extension]
    with warnings.catch_warnings():
        warnings.simplefilter('error', Image.DecompressionBombWarning)
        with Image.open(BytesIO(data), formats=[fmt]) as img:
            if img.format != fmt or img.width * img.height > MAX_IMAGE_PIXELS or getattr(img, 'is_animated', False):
                raise ValueError('unsupported image dimensions or animation')
            img.verify()
        # verify() 对部分格式不解码，重新打开并校验完整像素数据。
        with Image.open(BytesIO(data), formats=[fmt]) as img:
            img.load()
    if (fmt == 'JPEG' and not data.endswith(b'\xff\xd9') or
            fmt == 'PNG' and not data.endswith(b'\x00\x00\x00\x00IEND\xaeB`\x82') or
            fmt == 'WEBP' and int.from_bytes(data[4:8], 'little') != len(data) - 8):
        raise ValueError('invalid image ending')


def _check_pdf(data):
    if not (re.match(rb'%PDF-(?:1\.[0-7]|2\.0)(?:\r|\n)', data) and data.rstrip().endswith(b'%%EOF')):
        raise ValueError('invalid PDF envelope')
    # 只校验 PDF 结构；不渲染、不解压页面内容，也不执行 PDF 动作。
    with PdfReader(BytesIO(data), strict=True, xref_stream_maximum_entries=100_000,
                   xref_rebuild_maximum_entries=100_000) as pdf:
        if pdf.is_encrypted:
            raise ValueError('encrypted PDF')
        pages = pdf.root_object['/Pages']
        if (pages.get('/Type') != '/Pages' or not isinstance(pages.get('/Count'), int) or
                not 1 <= pages['/Count'] <= 10_000 or not pages.get('/Kids')):
            raise ValueError('missing or excessive PDF pages')


def _check_xls(data):
    if not data.startswith(bytes.fromhex('D0CF11E0A1B11AE1')):
        raise ValueError('not an OLE Excel workbook')
    with olefile.OleFileIO(BytesIO(data), raise_defects=olefile.DEFECT_INCORRECT) as ole:
        names = {tuple(part.lower() for part in path) for path in ole.listdir()}
        if len(names) > MAX_ZIP_MEMBERS:
            raise ValueError('too many OLE streams')
        workbook = next((name for name in ('Workbook', 'Book') if (name.lower(),) in names), None)
        if not workbook or ole.get_size(workbook) > len(data):
            raise ValueError('missing OLE workbook stream')
        with ole.openstream(workbook) as stream:
            header = stream.read(8)
            record, length, version, kind = struct.unpack('<4H', header)
            if record != 0x0809 or length < 4 or version not in (0x0500, 0x0600) or kind != 0x0005:
                raise ValueError('not a BIFF workbook globals record')
            stream.seek(length - 4, 1)
            sheet_offsets = set()
            while chunk := stream.read(4):
                record, length = struct.unpack('<2H', chunk)
                body = stream.read(length)
                if record == 0x002F or len(body) != length:  # FILEPASS 或截断
                    raise ValueError('encrypted or truncated XLS workbook')
                if record == 0x0085:  # BOUNDSHEET 指向独立工作表子流。
                    if length < 7 or len(sheet_offsets) >= MAX_ZIP_MEMBERS:
                        raise ValueError('invalid BIFF sheet entry')
                    sheet_offsets.add(int.from_bytes(body[:4], 'little'))
                if record == 0x000A and length == 0:
                    globals_end = stream.tell()
                    break
            else:
                raise ValueError('missing BIFF workbook globals EOF')
            if not sheet_offsets:
                raise ValueError('missing BIFF sheets')
            for offset in sheet_offsets:
                if offset < globals_end or offset + 8 > ole.get_size(workbook):
                    raise ValueError('invalid BIFF sheet offset')
                stream.seek(offset)
                record, length = struct.unpack('<2H', stream.read(4))
                if record != 0x0809 or length < 4 or offset + 4 + length > ole.get_size(workbook):
                    raise ValueError('invalid BIFF sheet substream')


def _check_xlsx(data):
    ns_content = '{http://schemas.openxmlformats.org/package/2006/content-types}'
    ns_rel = '{http://schemas.openxmlformats.org/package/2006/relationships}'
    workbook_namespaces = {
        '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}',
        '{http://purl.oclc.org/ooxml/spreadsheetml/main}',
    }
    office_relationships = {
        'http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument',
        'http://purl.oclc.org/ooxml/officeDocument/relationships/officeDocument',
    }
    if not data.startswith(b'PK\x03\x04'):
        raise ValueError('not an OOXML ZIP')
    with ZipFile(BytesIO(data)) as archive:
        members = archive.infolist()
        if len(members) > MAX_ZIP_MEMBERS or sum(i.file_size for i in members) > MAX_ZIP_EXPANDED_BYTES:
            raise ValueError('OOXML archive exceeds limits')
        seen = set()
        for info in members:
            name = info.filename
            lowered = name.casefold()
            if (lowered in seen or info.flag_bits & 1 or '\\' in name or ':' in name or name.startswith('/') or
                    any(part in ('..', '.', '') for part in name.rstrip('/').split('/')) or
                    lowered.endswith('/vbaproject.bin') or info.compress_type not in (ZIP_STORED, ZIP_DEFLATED)):
                raise ValueError('unsafe or unsupported OOXML archive entry')
            seen.add(lowered)

        def manifest(name):
            if archive.getinfo(name).file_size > MAX_XML_MANIFEST_BYTES:
                raise ValueError('OOXML manifest exceeds limits')
            with archive.open(name) as entry:
                contents = entry.read(MAX_XML_MANIFEST_BYTES + 1)
            if len(contents) > MAX_XML_MANIFEST_BYTES:
                raise ValueError('OOXML manifest exceeds limits')
            return ElementTree.fromstring(contents, forbid_dtd=True)

        types = manifest('[Content_Types].xml')
        root_rel = manifest('_rels/.rels')
        workbook = manifest('xl/workbook.xml')
        if (types.tag != ns_content + 'Types' or not any(
                node.get('PartName') == '/xl/workbook.xml' and node.get('ContentType') ==
                'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml'
                for node in types.findall(ns_content + 'Override'))):
            raise ValueError('not a non-macro Excel workbook content type')
        if (root_rel.tag != ns_rel + 'Relationships' or not any(
                node.get('Type') in office_relationships and node.get('Target') in ('xl/workbook.xml', '/xl/workbook.xml')
                and node.get('TargetMode', 'Internal') == 'Internal'
                for node in root_rel.findall(ns_rel + 'Relationship'))):
            raise ValueError('missing Excel workbook relationship')
        namespace = next((ns for ns in workbook_namespaces if workbook.tag == ns + 'workbook'), None)
        sheets = workbook.findall(f'{namespace}sheets/{namespace}sheet') if namespace else []
        if not sheets:
            raise ValueError('missing Excel workbook sheets')
        sheet_rel = manifest('xl/_rels/workbook.xml.rels')
        if sheet_rel.tag != ns_rel + 'Relationships':
            raise ValueError('invalid Excel workbook relationships')
        relation_ns = tuple('{' + relation.rsplit('/', 1)[0] + '}id' for relation in office_relationships)
        allowed_sheet_types = {rel.rsplit('/', 1)[0] + '/' + sheet_type
                               for rel in office_relationships for sheet_type in ('worksheet', 'chartsheet', 'dialogsheet')}
        targets = {}
        for node in sheet_rel.findall(ns_rel + 'Relationship'):
            if node.get('Type') in allowed_sheet_types and node.get('TargetMode', 'Internal') == 'Internal':
                target = node.get('Target', '')
                name = target.lstrip('/') if target.startswith('/') else 'xl/' + target
                if name.startswith('xl/') and name in archive.namelist() and not archive.getinfo(name).is_dir():
                    targets[node.get('Id')] = name
        if any(not any(sheet.get(ns) and sheet.get(ns) in targets for ns in relation_ns) for sheet in sheets):
            raise ValueError('missing Excel worksheet parts')
        # 逐条按上限流式核验 ZIP 内容和 CRC，不解包到磁盘。
        for info in members:
            if info.is_dir():
                continue
            with archive.open(info) as entry:
                while entry.read(64 * 1024):
                    pass


def validate_upload(file):
    filename, extension = safe_filename(file.name)
    if not 0 < file.size <= MAX_FILE_BYTES:
        failure('附件不能为空且不能超过 10 MiB。')
    data = file.read(MAX_FILE_BYTES + 1)
    if not data or len(data) > MAX_FILE_BYTES or len(data) != file.size:
        failure('附件长度无效或超过 10 MiB。')
    try:
        if extension in IMAGE_FORMATS:
            _check_image(data, extension)
        else:
            {'pdf': _check_pdf, 'xls': _check_xls, 'xlsx': _check_xlsx}[extension](data)
    except (ValueError, OSError, KeyError, TypeError, IndexError, EOFError, OverflowError, NotImplementedError,
            struct.error, zlib.error, BadZipFile, DefusedXmlException, XmlParseError, PyPdfError, RecursionError,
            Image.DecompressionBombError, Image.DecompressionBombWarning):
        failure('附件内容与扩展名不符、文件已损坏，或其内部结构超过安全限制。')
    return filename, MIME_TYPES[extension], data
