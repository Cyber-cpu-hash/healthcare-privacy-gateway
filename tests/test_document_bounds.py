import io
import unittest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from app.pdf_worker import extract, extract_word, WordRejected
from test_pdf import synthetic_pdf
from test_word import word_document


def rendering_fixture(mode, nested=False):
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(synthetic_pdf())))
    page = writer.pages[0]
    stream = DecodedStreamObject()
    stream.set_data(f'BT /F1 12 Tf {mode} Tr (Synthetic content) Tj ET'.encode())
    if nested:
        stream[NameObject('/Subtype')] = NameObject('/Form')
        page['/Resources'][NameObject('/XObject')] = DictionaryObject({
            NameObject('/Nested'):writer._add_object(stream)})
        stream = DecodedStreamObject()
        stream.set_data(b'/Nested Do')
    page[NameObject('/Contents')] = writer._add_object(stream)
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


class DocumentBoundsTests(unittest.TestCase):
    def test_unpainted_text_on_page_and_in_form(self):
        for nested in (False, True):
            for mode in (3, 7):
                with self.subTest(nested=nested, mode=mode), self.assertRaises(ValueError):
                    extract(rendering_fixture(mode, nested))
        self.assertIn('Synthetic content',extract(rendering_fixture(0))['text'])

    def test_xml_depth_and_shared_element_limit(self):
        for extra in [{'word/settings.xml':'<s>' * 65 + '</s>' * 65},
                      {'word/settings.xml':'<s>'+'<x/>'*32000+'</s>',
                       'docProps/custom.xml':'<s>'+'<x/>'*32000+'</s>'}]:
            with self.assertRaises(WordRejected):
                extract_word(word_document(extra=extra))

    def test_spacing_limits(self):
        def doc(attrs):
            return word_document(f'<w:p><w:pPr><w:spacing {attrs}/></w:pPr><w:r><w:t>Test</w:t></w:r></w:p>')
        for attrs in ['w:line="1" w:lineRule="auto"', 'w:before="60000"', 'w:lineRule="exact"']:
            with self.assertRaises(WordRejected):
                extract_word(doc(attrs))
        self.assertEqual(extract_word(doc('w:line="276" w:lineRule="auto" w:after="200"'))['text'],'Test')
