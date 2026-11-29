"""Metadata fallback tests with synthetic, non-copyrighted scores."""
from io import BytesIO
from pathlib import Path
import os
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

from PIL import Image, ImageDraw, ImageFont
from koto.metadata import (TextLine, header_candidates, tempo_text, pdf_lines,
                           ocr_lines, extract_metadata)
from koto.verify_image import _font_bytes


EMPTY = {'title':'','composer':'','tempo':None}


class MetadataParsingTests(unittest.TestCase):
    def test_explicit_tempo_units(self):
        for text,expected in [('♩ = 120',120),('♪ = 120',60),('𝅗𝅥 = 80',160),
                              ('♩. = 80',120),('𝅘𝅥𝅮· = 120',90),('BPM: 92',92),
                              ('96 BPM',96),('四分音符＝１００',100),('\ueca7 = 100',50)]:
            with self.subTest(text=text): self.assertEqual(tempo_text(text),expected)

    def test_no_bpm_is_invented_from_words_or_numbers(self):
        for text in ('Allegro','120','2026','4/4','= 120','♩=120–132','BPM 120-132','♩ = 120.5','♩=1200'):
            with self.subTest(text=text): self.assertIsNone(tempo_text(text))

    def test_layout_and_explicit_composer(self):
        lines=[TextLine('Test Song',(.35,.04,.3,.03)),
               TextLine('Music by Alice',(.6,.12,.3,.015)),
               TextLine('Arranged by Bob',(.6,.15,.3,.015)),
               TextLine('words under staff',(.3,.4,.4,.02))]
        candidates=header_candidates(lines,.2)
        self.assertEqual(candidates['title'][0],'Test Song')
        self.assertEqual(candidates['composer'][0],'Alice')
        self.assertFalse(candidates['composer'][2])

    def test_ambiguous_title_or_composer_is_not_chosen(self):
        lines=[TextLine('One',(.3,.04,.4,.03)),TextLine('Two',(.3,.08,.4,.03)),
               TextLine('Alice',(.7,.12,.2,.015)),TextLine('Bob',(.7,.15,.2,.015))]
        self.assertEqual(header_candidates(lines,.2),{})

    def test_low_confidence_and_music_symbols_are_not_names(self):
        lines=[TextLine('Wrong',(.3,.04,.4,.03),20),
               TextLine('\ue0a4garbage',(.3,.08,.4,.03)),
               TextLine('4/4',(.7,.12,.2,.015))]
        self.assertEqual(header_candidates(lines,.2),{})

    def test_pdf_text_normalizes_kangxi_radicals(self):
        xml=b'<html><page width="600" height="800"><line><word xMin="280" yMin="30" xMax="320" yMax="60">&#12151;</word></line></page></html>'
        self.assertEqual(pdf_lines(xml)[0].text,'糸')

    def test_ocr_japanese_tokens_join_and_boxes_remain_page_relative(self):
        tsv='level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n'
        for i,text in enumerate(('中','島','みゆき')):
            tsv+=f'5\t1\t1\t1\t1\t{i+1}\t{600+i*20}\t100\t20\t20\t95\t{text}\n'
        line=ocr_lines(tsv,1000,2000)[0]
        self.assertEqual(line.text,'中島みゆき')
        self.assertEqual(line.box[1],.05)

    def test_existing_metadata_is_preserved_without_running_ocr(self):
        existing={'title':'Already','composer':'Composer','tempo':88}
        with patch('subprocess.run',side_effect=AssertionError('must not OCR')):
            values,report=extract_metadata('/not/needed.pdf',existing)
        self.assertEqual(values,existing)
        self.assertTrue(all(v['source']=='musicxml' for v in report['fields'].values()))

    def test_missing_tools_leave_missing_values_and_visible_warning(self):
        with TemporaryDirectory() as td:
            p=Path(td)/'empty.png';Image.new('RGB',(800,1000),'white').save(p)
            with patch('koto.metadata.shutil.which',return_value=None):
                values,report=extract_metadata(p,EMPTY)
        self.assertEqual(values,EMPTY)
        self.assertTrue(report['warnings'])


class MetadataIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fonts=_font_bytes(os.environ.get('ITOFU_TEST_FONT_ARCHIVE'))
        text_font=next((p for p in ('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
                                   '/System/Library/Fonts/Supplemental/Arial.ttf') if Path(p).exists()),None)
        if not text_font or not shutil.which('tesseract'):
            raise unittest.SkipTest('Tesseract and text font are required')
        cls.text_font=text_font
        cls.archive=os.environ.get('ITOFU_TEST_FONT_ARCHIVE')

    def fixture(self,path,code=None,dotted=False):
        im=Image.new('RGB',(1400,1800),'white');d=ImageDraw.Draw(im)
        t=ImageFont.truetype(self.text_font,35)
        d.text((540,60),'Test Song',font=t,fill='black')
        d.text((1000,180),'Music by Alice',font=t,fill='black')
        if code:
            f=ImageFont.truetype(BytesIO(self.fonts['Leland']),95)
            d.text((150,400),chr(code),font=f,fill='black',anchor='ls')
            if dotted: d.ellipse((197,391,203,397),fill='black')
            d.text((230,365),'= 120',font=t,fill='black')
        for i in range(5):d.line((100,500+i*18,1300,500+i*18),fill='black',width=2)
        im.save(path)

    def test_image_metadata_and_metronome_units(self):
        for code,expected in ((0xECA5,120),(0xECA7,60),(0xECA3,240)):
            with self.subTest(code=code), TemporaryDirectory() as td:
                p=Path(td)/'score.png';self.fixture(p,code)
                values,report=extract_metadata(p,EMPTY,font_archive=self.archive)
                self.assertEqual(values,{'title':'Test Song','composer':'Alice','tempo':expected})
                self.assertEqual(report['fields']['tempo']['source'],'metronome_image')
                symbol=report['metronome_symbols'][0]
                self.assertGreater(symbol['mark_box']['width'],symbol['box']['width'])
                self.assertLess(symbol['mark_box']['y']+symbol['mark_box']['height'],500/1800)

    def test_image_dotted_quarter(self):
        with TemporaryDirectory() as td:
            p=Path(td)/'score.png';self.fixture(p,0xECA5,True)
            values,_=extract_metadata(p,EMPTY,font_archive=self.archive)
            self.assertEqual(values['tempo'],180)

    def test_no_tempo_in_image_stays_missing(self):
        with TemporaryDirectory() as td:
            p=Path(td)/'score.png';self.fixture(p)
            values,report=extract_metadata(p,EMPTY,font_archive=self.archive)
            self.assertEqual(values['title'],'Test Song')
            self.assertEqual(values['composer'],'Alice')
            self.assertIsNone(values['tempo'])
            self.assertNotIn('tempo',report['fields'])

    def test_fallback_updates_score_and_returned_musicxml(self):
        from koto.omr import extract_png, _metadata
        original_run=subprocess.run
        xml=b'''<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>Piano</part-name></score-part></part-list><part id="P1"><measure number="1"><attributes><divisions>1</divisions><key><fifths>0</fifths></key><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes><note><pitch><step>C</step><octave>4</octave></pitch><duration>4</duration><type>whole</type></note></measure></part></score-partwise>'''
        def transcribe(command,*args,**kwargs):
            if '-transcribe' in command:
                folder=Path(command[command.index('-output')+1]);(folder/'score.musicxml').write_bytes(xml)
                return subprocess.CompletedProcess(command,0,'','')
            return original_run(command,*args,**kwargs)
        values={'title':'Test Song','composer':'Alice','tempo':96.}
        report={'fields':{key:{'source':'header_ocr'} for key in values},'warnings':[]}
        with TemporaryDirectory() as td:
            p=Path(td)/'score.png';self.fixture(p)
            with patch('koto.omr.shutil.which',return_value='/test/audiveris'),patch('koto.omr.subprocess.run',side_effect=transcribe),patch('koto.metadata.extract_metadata',return_value=(values,report)):
                result=extract_png(p)
        self.assertEqual((result.score.title,result.score.composer,result.score.tempo),('Test Song','Alice',96))
        self.assertEqual(result.missing_fields,[])
        self.assertEqual(_metadata(ET.fromstring(result.musicxml)),('Test Song','Alice',96))

    def test_pdf_embedded_text_precedes_ocr_and_ignores_document_title(self):
        if not shutil.which('pdftotext') or not shutil.which('pdftoppm'):
            self.skipTest('Poppler required')
        # A tiny synthetic PDF with selectable header text and a five-line staff.
        content=b'BT /F1 24 Tf 220 760 Td (Test Song) Tj ET\nBT /F1 12 Tf 400 710 Td (Music by Alice) Tj ET\nBT /F1 12 Tf 80 660 Td (BPM 96) Tj ET\n'
        for y in (600,590,580,570,560): content+=f'50 {y} m 550 {y} l S\n'.encode()
        objs=[b'<< /Type /Catalog /Pages 2 0 R >>',b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
              b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
              b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
              b'<< /Length '+str(len(content)).encode()+b' >>\nstream\n'+content+b'endstream']
        pdf=b'%PDF-1.4\n';offsets=[0]
        for i,obj in enumerate(objs,1):
            offsets.append(len(pdf));pdf+=f'{i} 0 obj\n'.encode()+obj+b'\nendobj\n'
        offset=len(pdf);pdf+=b'xref\n0 6\n0000000000 65535 f \n'
        for x in offsets[1:]: pdf+=f'{x:010} 00000 n \n'.encode()
        pdf+=b'trailer << /Size 6 /Root 1 0 R >>\nstartxref\n'+str(offset).encode()+b'\n%%EOF'
        with TemporaryDirectory() as td:
            p=Path(td)/'score.pdf';p.write_bytes(pdf)
            values,report=extract_metadata(p,EMPTY,font_archive=self.archive)
        self.assertEqual(values,{'title':'Test Song','composer':'Alice','tempo':96})
        self.assertTrue(all(v['source']=='pdf_text' for v in report['fields'].values()))


if __name__=='__main__': unittest.main()
