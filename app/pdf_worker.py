"""Standalone parser entry point. Production invokes ONLY inside the systemd sandbox.

No application imports, environment secrets, filenames, URLs, rendering or OCR.
Input/output use anonymous pipes. Tests call extract() with synthetic bytes only.
"""
import io
import json
import logging
import sys

MAX_BYTES = 2 * 1024 * 1024
MAX_PAGES = 20
MAX_TEXT = 18000
MAX_OBJECTS = 10000
DOCX_MIME = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
FORBIDDEN = {'/JS', '/JavaScript', '/OpenAction', '/AA', '/Launch', '/EmbeddedFiles',
             '/EmbeddedFile', '/RichMedia', '/XFA', '/AcroForm', '/Annots', '/URI',
             '/GoToR', '/GoToE', '/SubmitForm', '/ImportData', '/Filespec', '/EF',
             '/Sound', '/Movie', '/Rendition', '/Collection'}


def verify_pdf_stream(stream, resources, reader, seen, depth=0):
    from pypdf.generic import ContentStream
    if depth > 32:
        raise ValueError('nested forms')
    identity = (id(stream), id(resources))
    if identity in seen:
        return
    seen.add(identity)
    for operands, operator in ContentStream(stream, reader).operations:
        if operator == b'Tr':
            if len(operands) != 1 or operands[0] not in (0, 1, 2):
                raise ValueError('unpainted or clipping text')
        elif operator == b'Do':
            if len(operands) != 1:
                raise ValueError('invalid drawing operation')
            form = resources['/XObject'][operands[0]]
            if form.get('/Subtype') == '/Form':
                nested = form['/Resources'] if '/Resources' in form else resources
                verify_pdf_stream(form, nested, reader, seen, depth + 1)
            elif form.get('/Subtype') != '/Image':
                raise ValueError('unsupported drawing object')


def extract(data):
    from pypdf import PdfReader
    from pypdf.generic import IndirectObject, DictionaryObject, ArrayObject, NameObject
    if not data.startswith(b'%PDF-') or len(data) > MAX_BYTES:
        raise ValueError('unsupported')
    reader = PdfReader(io.BytesIO(data), strict=True)
    if reader.is_encrypted:
        raise ValueError('encrypted')
    # Walk all reachable objects, including compressed object references, with
    # cycle/depth/object bounds. Names are decoded by the parser (not byte regex).
    seen, visits = set(), 0
    def inspect(obj, depth=0):
        nonlocal visits
        visits += 1
        if visits > MAX_OBJECTS or depth > 64:
            raise ValueError('complex')
        if isinstance(obj, IndirectObject):
            key = (obj.idnum, obj.generation)
            if key in seen:
                return
            seen.add(key)
            return inspect(obj.get_object(), depth + 1)
        if isinstance(obj, DictionaryObject):
            if any(str(key) in FORBIDDEN for key in obj):
                raise ValueError('active')
            # External stream references are not supported.
            if '/F' in obj and ('/Length' in obj or '/Filter' in obj):
                raise ValueError('active')
            for value in obj.values():
                inspect(value, depth + 1)
        elif isinstance(obj, ArrayObject):
            for value in obj:
                inspect(value, depth + 1)
        elif isinstance(obj, NameObject) and str(obj) in FORBIDDEN:
            raise ValueError('active')
    inspect(reader.trailer)
    if not 1 <= len(reader.pages) <= MAX_PAGES:
        raise ValueError('pages')
    parts, total = [], 0
    for page in reader.pages:
        if '/Contents' in page:
            resources = page['/Resources'] if '/Resources' in page else {}
            verify_pdf_stream(page['/Contents'], resources, reader, set())
        text = page.extract_text()
        # Reject scans or mixed scanned/text documents instead of silently
        # passing incomplete OCR-free content through the privacy pipeline.
        if not text.strip():
            raise ValueError('no_text')
        total += len(text) + (2 if parts else 0)
        if total > MAX_TEXT:
            raise ValueError('text_limit')
        parts.append(text)
    return {'text': '\n\n'.join(parts), 'pages': len(parts)}


class WordRejected(ValueError):
    def __init__(self, code='DOCX_REJECTED'):
        self.code = code


WORD_PART_LIMIT = 4 * 1024**2
WORD_PACKAGE_LIMIT = 8 * 1024**2


def parse_word_xml(xml, remaining):
    from xml.etree import ElementTree as ET
    # Check before TreeBuilder allocates each element. Share the returned
    # balance across parts, so splitting a tree into files gives no extra budget.
    class BoundedTree(ET.TreeBuilder):
        depth = 0
        def start(self, tag, attrs):
            nonlocal remaining
            if remaining <= 0 or self.depth >= 64:
                raise WordRejected()
            remaining -= 1
            self.depth += 1
            return super().start(tag, attrs)

        def end(self, tag):
            self.depth -= 1
            return super().end(tag)

    parser = ET.XMLParser(target=BoundedTree())
    for offset in range(0, len(xml), 16384):
        parser.feed(xml[offset:offset + 16384])
    return parser.close(), remaining


def verify_word_spacing(node, w):
    # Automatic line spacing is in 240ths of a line. Before/after are
    # measured in twips or hundredths of a line, depending on the attribute.
    ranges = {'line': (240, 720), 'before': (0, 1440), 'after': (0, 1440),
              'beforeLines': (0, 300), 'afterLines': (0, 300)}
    for key, value in node.attrib.items():
        name = key.removeprefix(w)
        if name == 'lineRule' and value == 'auto':
            continue
        if name in ('beforeAutospacing', 'afterAutospacing') and value in ('0','1','true','false','on','off'):
            continue
        if name not in ranges or not value.isascii() or not value.isdecimal() or len(value) > 5:
            raise WordRejected('DOCX_HIDDEN')
        low, high = ranges[name]
        if not low <= int(value) <= high:
            raise WordRejected('DOCX_HIDDEN')


def read_word_part(data, archive, info, remaining):
    """ZipExtFile truncates at the declared size. Verify the real deflate end."""
    import struct
    import zipfile
    import zlib

    limit = min(WORD_PART_LIMIT, remaining, info.file_size)
    if info.file_size > limit:
        raise WordRejected()
    # Let zipfile verify the local header/name and overlapping payload ranges.
    # Never call its unbounded read on attacker-controlled compressed streams.
    with archive.open(info):
        pass
    name_len, extra_len = struct.unpack_from('<HH', data, info.header_offset + 26)
    start = info.header_offset + 30 + name_len + extra_len
    compressed = memoryview(data)[start:start + info.compress_size]
    if len(compressed) != info.compress_size:
        raise WordRejected()
    if info.compress_type == zipfile.ZIP_STORED:
        if len(compressed) != info.file_size:
            raise WordRejected()
        content = bytes(compressed)
    else:
        inflater = zlib.decompressobj(-zlib.MAX_WBITS)
        content = inflater.decompress(compressed, limit + 1)
        if len(content) > limit or not inflater.eof or inflater.unused_data or inflater.unconsumed_tail:
            raise WordRejected()
    if len(content) != info.file_size or zlib.crc32(content) != info.CRC:
        raise WordRejected()
    return content


def verify_word_formatting(trees, document, w):
    """Check document defaults and styles reachable from displayed text."""
    hidden = 'DOCX_HIDDEN'
    refs = {w + name for name in ('pStyle', 'rStyle', 'tblStyle', 'basedOn', 'link')}
    readable_fonts = {'arial', 'calibri', 'calibri light', 'cambria', 'aptos', 'aptos display',
                      'times new roman', 'courier new', 'verdana', 'tahoma'}
    drawing = '{http://schemas.openxmlformats.org/drawingml/2006/main}'
    def check_font(prop):
        for attr, value in prop.attrib.items():
            name = attr.removeprefix(w)
            if name in ('ascii', 'hAnsi', 'eastAsia', 'cs') and value.casefold() in readable_fonts:
                continue
            if name == 'hint' and value in ('default', 'eastAsia', 'cs'):
                continue
            if name in ('asciiTheme', 'hAnsiTheme', 'eastAsiaTheme', 'cstheme', 'csTheme'):
                for prefix in ('major', 'minor'):
                    if value in {prefix + suffix for suffix in ('Ascii','HAnsi','EastAsia','Bidi')}:
                        theme = trees.get('word/theme/theme1.xml')
                        path = './' + '/'.join(drawing + part for part in
                                              ('themeElements','fontScheme',prefix + 'Font','latin'))
                        latin = None if theme is None else theme.find(path)
                        if latin is not None and latin.get('typeface','').casefold() in readable_fonts:
                            break
                else:
                    raise WordRejected(hidden)
                continue
            raise WordRejected(hidden)
    def check(root):
        styles = set()
        # Unsupported layout properties can clip, overprint or move text off
        # the page. Only allow simple body/table layouts in this demo.
        layout = {
            'pPr': {'pStyle','rPr','jc','spacing','keepNext','keepLines','widowControl',
                    'contextualSpacing','pageBreakBefore','outlineLvl'},
            'trPr': {'tblHeader','cantSplit','cnfStyle'},
            'tcPr': {'tcW','vAlign','gridSpan','cnfStyle','tcBorders'},
            'tblPr': {'tblStyle','tblW','tblLook','tblInd','tblCellMar','tblBorders','jc'},
            'sectPr': {'pgSz','pgMar','cols','docGrid','type','titlePg'},
        }
        for node in root.iter():
            tag = node.tag.removeprefix(w)
            if tag in layout and any(child.tag.removeprefix(w) not in layout[tag] for child in node):
                raise WordRejected(hidden)
            if node.tag in refs:
                styles.add(node.get(w + 'val', ''))
            if tag in {'background', 'shd', 'highlight', 'framePr', 'trHeight', 'fitText',
                       'numPr', 'suppressOverlap', 'tblpPr', 'textDirection'}:
                raise WordRejected(hidden)
            if tag == 'spacing':
                verify_word_spacing(node, w)
            if tag == 'rPr':
                for prop in node:
                    name = prop.tag.removeprefix(w)
                    val = prop.get(w + 'val', '')
                    if name == 'color':
                        if set(prop.attrib) != {w + 'val'} or val.lower() not in ('auto','000000'):
                            raise WordRejected(hidden)
                    elif name in ('sz','szCs'):
                        if not val.isascii() or not val.isdecimal() or not 16 <= int(val) <= 144:
                            raise WordRejected(hidden)
                    elif name == 'rFonts':
                        check_font(prop)
                    elif name not in {'b','bCs','i','iCs','u','rStyle','lang','noProof',
                                      'caps','smallCaps','strike','dstrike'}:
                        raise WordRejected(hidden)
        return styles

    requested = check(document)
    had_styles = False
    for path in ('word/styles.xml', 'word/stylesWithEffects.xml'):
        if path not in trees:
            continue
        had_styles = True
        sheet = trees[path]
        if any(n.tag.endswith('}AlternateContent') for n in sheet.iter()):
            raise WordRejected(hidden)
        pending = set(requested)
        definitions = {}
        for style in sheet.findall(w + 'style'):
            key = style.get(w + 'styleId')
            if not key or key in definitions:
                raise WordRejected(hidden)
            definitions[key] = style
            if style.get(w + 'default', '0').lower() in ('1', 'true', 'on'):
                pending.add(key)
        for defaults in sheet.findall(w + 'docDefaults'):
            pending.update(check(defaults))
        checked = set()
        while pending:
            key = pending.pop()
            if key not in definitions:
                raise WordRejected(hidden)
            checked.add(key)
            pending.update(check(definitions[key]) - checked)
    if requested and not had_styles:
        raise WordRejected(hidden)


def extract_word(data):
    import zipfile
    import posixpath
    from pathlib import PurePosixPath

    if len(data) > MAX_BYTES or not data.startswith(b'PK\x03\x04'):
        raise WordRejected()
    word = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
    types = '{http://schemas.openxmlformats.org/package/2006/content-types}'
    rels = '{http://schemas.openxmlformats.org/package/2006/relationships}'
    office = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
    parts = {'[Content_Types].xml', '_rels/.rels', 'word/document.xml',
             'word/_rels/document.xml.rels', 'word/styles.xml', 'word/stylesWithEffects.xml',
             'word/settings.xml', 'word/numbering.xml', 'word/fontTable.xml', 'word/webSettings.xml',
             'word/theme/theme1.xml', 'docProps/core.xml', 'docProps/app.xml', 'docProps/custom.xml',
             'docProps/thumbnail.jpeg', 'customXml/item1.xml', 'customXml/itemProps1.xml',
             'customXml/_rels/item1.xml.rels'}
    forbidden = {
        'DOCX_REVISIONS': {'ins', 'del', 'delText', 'moveFrom', 'moveTo', 'trackRevisions',
                           'cellIns', 'cellDel', 'cellMerge'},
        'DOCX_HIDDEN': {'vanish', 'webHidden', 'specVanish'},
        'DOCX_COMMENTS': {'commentReference', 'commentRangeStart', 'commentRangeEnd'},
        'DOCX_REJECTED': {'object', 'drawing', 'pict', 'altChunk', 'fldSimple', 'fldChar',
                          'instrText', 'sdt', 'txbxContent', 'subDoc', 'hyperlink'},
    }
    trees = {}
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entries = archive.infolist()
        if len(entries) > 64 or sum(i.file_size for i in entries) > WORD_PACKAGE_LIMIT:
            raise WordRejected()
        seen = set()
        remaining = WORD_PACKAGE_LIMIT
        remaining_nodes = 60000
        for info in entries:
            name = info.filename
            if 'comments' in name.casefold():
                raise WordRejected('DOCX_COMMENTS')
            if (name not in parts or name in seen or name != info.orig_filename
                    or info.flag_bits & 1 or info.file_size > WORD_PART_LIMIT
                    or info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)):
                raise WordRejected()
            seen.add(name)
            raw = read_word_part(data, archive, info, remaining)
            remaining -= len(raw)
            if name == 'docProps/thumbnail.jpeg':
                continue  # Verify its byte budget, but never interpret the image.
            xml = raw.decode('utf-8-sig')
            # Restrict to UTF-8 XML without DTDs or entity declarations.
            if '<!' in xml or '\x00' in xml:
                raise WordRejected()
            tree, remaining_nodes = parse_word_xml(xml, remaining_nodes)
            trees[name] = tree
            # Common Word templates include an empty bibliography. Never accept
            # populated custom data or return document properties as note text.
            if name == 'customXml/item1.xml' and (
                    tree.tag != '{http://schemas.openxmlformats.org/officeDocument/2006/bibliography}Sources'
                    or len(tree) or (tree.text or '').strip()):
                raise WordRejected()
            for node in tree.iter():
                tag = node.tag.removeprefix(word)
                for code, names in forbidden.items():
                    if tag in names:
                        raise WordRejected(code)
                if tag.endswith('Change') or tag.startswith(('moveFromRange', 'moveToRange')):
                    raise WordRejected('DOCX_REVISIONS')
                if node.tag == rels + 'Relationship':
                    target = node.get('Target', '')
                    if (node.get('TargetMode', 'Internal') != 'Internal' or ':' in target
                            or '\\' in target or target.startswith('//')):
                        raise WordRejected('DOCX_EXTERNAL')
                    base_dir = str(PurePosixPath(name).parent.parent)
                    resolved = posixpath.normpath(posixpath.join(base_dir, target)).lstrip('/')
                    if resolved not in parts or resolved not in archive.NameToInfo:
                        raise WordRejected()
                    style_parts = {office+'styles':'word/styles.xml', office+'theme':'word/theme/theme1.xml',
                                   'http://schemas.microsoft.com/office/2007/relationships/stylesWithEffects':
                                   'word/stylesWithEffects.xml'}
                    expected = style_parts.get(node.get('Type'))
                    if expected and resolved != expected:
                        raise WordRejected('DOCX_HIDDEN')
    manifest = trees['[Content_Types].xml']
    if (manifest.tag != types + 'Types' or not any(el.get('PartName') == '/word/document.xml'
            and el.get('ContentType') == DOCX_MIME + '.main+xml'
            for el in manifest.findall(types + 'Override'))):
        raise WordRejected()
    root_links = trees['_rels/.rels']
    if not any(el.get('Type') == office + 'officeDocument' and el.get('Target', '').lstrip('/') == 'word/document.xml'
               for el in root_links.findall(rels + 'Relationship')):
        raise WordRejected()
    document = trees['word/document.xml']
    body = document.find(word + 'body')
    if document.tag != word + 'document' or body is None:
        raise WordRejected()
    verify_word_formatting(trees, document, word)
    # Traverse only supported visible paragraph/table structure, ignoring layout properties.
    blocks = []
    length = 0
    def visit(node, depth):
        nonlocal length
        if depth > 32 or not node.tag.startswith(word):
            raise WordRejected()
        tag = node.tag[len(word):]
        if tag in ('pPr', 'rPr', 'tblPr', 'tblGrid', 'trPr', 'tcPr', 'sectPr'):
            return
        if tag in ('p', 'body', 'tbl', 'tr', 'tc', 'r'):
            if tag == 'p' and blocks:
                blocks.append('\n')
                length += 1
            for child in node:
                visit(child, depth + 1)
        elif tag in ('t', 'tab', 'br', 'cr'):
            value = (node.text or '') if tag == 't' else ('\t' if tag == 'tab' else '\n')
            blocks.append(value)
            length += len(value)
        elif tag not in ('bookmarkStart', 'bookmarkEnd', 'proofErr', 'lastRenderedPageBreak'):
            raise WordRejected()
        if length > MAX_TEXT:
            raise WordRejected()
    visit(body, 0)
    text = ''.join(blocks)
    if not text.strip():
        raise WordRejected()
    return {'text': text, 'pages': None}


def main():
    import resource
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    resource.setrlimit(resource.RLIMIT_CPU, (5, 5))
    resource.setrlimit(resource.RLIMIT_AS, (512 * 1024 * 1024,) * 2)
    resource.setrlimit(resource.RLIMIT_NOFILE, (32, 32))
    resource.setrlimit(resource.RLIMIT_NPROC, (0, 0))
    # Only the read-only parser package is mounted here, not gateway code/secrets.
    sys.path.insert(0, '/parser')
    logging.disable(logging.CRITICAL)
    try:
        data = sys.stdin.buffer.read(MAX_BYTES + 1)
        result = extract_word(data) if data.startswith(b'PK\x03\x04') else extract(data)
    except WordRejected as exc:
        result = {'error': exc.code}
    except Exception:
        result = {'error': 'PDF_REJECTED'}
    sys.stdout.write(json.dumps(result, ensure_ascii=True))


if __name__ == '__main__':
    main()
