import io
import unittest
import zipfile
import struct
import zlib
from unittest.mock import patch

from app.pdf_worker import DOCX_MIME, WordRejected, extract_word
from app.pdf_extract import extract_pdf
from app.bedrock import GenerationError


def word_document(body=None, extra=None):
    if body is None:
        body = ('<w:p><w:r><w:t>Synthetic note</w:t></w:r></w:p>'
                '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Pulse</w:t></w:r></w:p></w:tc>'
                '<w:tc><w:p><w:r><w:t>72</w:t></w:r></w:p></w:tc></w:tr></w:tbl>')
    parts = {
        '[Content_Types].xml': '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            f'<Override PartName="/word/document.xml" ContentType="{DOCX_MIME}.main+xml"/></Types>',
        '_rels/.rels': '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"'
            ' Target="word/document.xml"/></Relationships>',
        'word/document.xml': '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f'<w:body>{body}</w:body></w:document>',
    }
    parts.update(extra or {})
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, value in parts.items():
            archive.writestr(name, value)
    return buf.getvalue()


def forged_member(name='word/settings.xml'):
    # Both headers and the CRC describe only the prefix. The real stream
    # contains another 12 MB and used to be silently truncated by ZipExtFile.
    prefix = b'<settings/>'
    data = bytearray(word_document(extra={name:prefix + b' ' * 12_000_000}))
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        local = archive.getinfo(name).header_offset
        offset = archive.start_dir
        while data[offset:offset+4] == b'PK\x01\x02':
            n, e, c = struct.unpack_from('<3H', data, offset + 28)
            if data[offset+46:offset+46+n] == name.encode():
                break
            offset += 46+n+e+c
        else:
            raise AssertionError('Missing fixture member')
    for index in (local+14, offset+16):
        struct.pack_into('<I',data,index,zlib.crc32(prefix))
    for index in (local+22, offset+24):
        struct.pack_into('<I',data,index,len(prefix))
    return bytes(data)


class WordTests(unittest.TestCase):
    def test_false_size_is_rejected_even_for_thumbnail(self):
        for part in ('word/settings.xml','docProps/thumbnail.jpeg'):
            with self.subTest(part=part), self.assertRaises(WordRejected):
                extract_word(forged_member(part))

    def test_concealed_direct_inherited_and_default_formatting(self):
        w='http://schemas.openxmlformats.org/wordprocessingml/2006/main'
        white='<w:rPr><w:color w:val="FFFFFF"/></w:rPr>'
        marked='<w:p><w:pPr><w:pStyle w:val="Child"/></w:pPr><w:r><w:t>Test</w:t></w:r></w:p>'
        styles=f'<w:styles xmlns:w="{w}"><w:style w:styleId="Base">{white}</w:style><w:style w:styleId="Child"><w:basedOn w:val="Base"/></w:style></w:styles>'
        defaults=f'<w:styles xmlns:w="{w}"><w:docDefaults><w:rPrDefault>{white}</w:rPrDefault></w:docDefaults></w:styles>'
        cases=[(f'<w:p><w:r>{white}<w:t>White text</w:t></w:r></w:p>',{}),
               ('<w:p><w:r><w:rPr><w:sz w:val="1"/></w:rPr><w:t>Tiny</w:t></w:r></w:p>',{}),
               ('<w:p><w:pPr><w:shd w:fill="000000"/></w:pPr><w:r><w:t>Black</w:t></w:r></w:p>',{}),
               (marked,{'word/styles.xml':styles}), (None,{'word/stylesWithEffects.xml':defaults})]
        for body,extra in cases:
            with self.subTest(body=body), self.assertRaises(WordRejected) as caught:
                extract_word(word_document(body,extra))
            self.assertEqual(caught.exception.code,'DOCX_HIDDEN')

    def test_unused_light_style_and_plain_visible_formatting(self):
        w='http://schemas.openxmlformats.org/wordprocessingml/2006/main'
        styles=f'<w:styles xmlns:w="{w}"><w:style w:styleId="Unused"><w:rPr><w:color w:val="FFFFFF"/></w:rPr></w:style></w:styles>'
        body='<w:p><w:r><w:rPr><w:b/><w:sz w:val="22"/><w:color w:val="000000"/></w:rPr><w:t>Test</w:t></w:r></w:p>'
        self.assertEqual(extract_word(word_document(body,{'word/styles.xml':styles}))['text'],'Test')
    def test_text_and_table_extracted_in_order(self):
        self.assertEqual(extract_word(word_document()), {'text':'Synthetic note\nPulse\n72','pages':None})

    def test_sensitive_or_unsupported_features(self):
        for xml, code in [('<w:ins/>','DOCX_REVISIONS'),('<w:del/>','DOCX_REVISIONS'),
                          ('<w:vanish/>','DOCX_HIDDEN'),('<w:commentRangeStart/>','DOCX_COMMENTS'),
                          ('<w:instrText/>','DOCX_REJECTED'),('<w:object/>','DOCX_REJECTED')]:
            with self.subTest(xml=xml), self.assertRaises(WordRejected) as error:
                extract_word(word_document(xml))
            self.assertEqual(error.exception.code, code)

    def test_external_links_and_hostile_archives(self):
        for parts in [{'word/vbaProject.bin':'fake'}, {'word/embeddings/test.bin':'fake'},
                      {'../escape':'x'}, {'word/settings.xml':'<!DOCTYPE s [<!ENTITY a "secret">]><s/>'},
                      {'word/settings.xml':'x'*4500000}, {f'part{i}':'x' for i in range(65)},
                      {'word/_rels/document.xml.rels':'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship TargetMode="External" Target="https://example.test"/></Relationships>'}]:
            with self.subTest(names=list(parts)[:1]), self.assertRaises(WordRejected):
                extract_word(word_document(extra=parts))

    def test_mime_mismatch_fails_before_parsing(self):
        with patch('app.pdf_extract.sandbox_endpoint',return_value='socket'), patch('app.pdf_extract.run_sandbox') as worker:
            for data, mime in [(word_document(),'application/pdf'),(b'%PDF-1.7',DOCX_MIME)]:
                with self.assertRaises(GenerationError):
                    extract_pdf(data, lambda:'reserved', mime)
            worker.assert_not_called()
