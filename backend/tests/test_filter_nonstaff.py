"""A tempo head must be removed only when image and score correspondence agree."""
from io import BytesIO
from pathlib import Path
import os
from tempfile import TemporaryDirectory
import unittest
import xml.etree.ElementTree as ET
from zipfile import ZipFile

from PIL import Image, ImageDraw, ImageFont
import test_verify_image as image_tests
from koto.filter_nonstaff import remove_metronome_note
from koto.verify_image import _font_bytes, _Detector, _pitch, STEPS


class NonstaffNoteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.archive=os.environ.get('ITOFU_TEST_FONT_ARCHIVE')
        cls.fonts=_font_bytes(cls.archive)

    def fixture(self, folder, *, extra=True, tempo=True, ledger=False):
        fixture=image_tests.ImageVerificationTests()
        fixture.fonts=self.fonts
        pitches=[('C',6,0),('D',5,0),('F',5,0),('G',5,0)] if ledger else None
        data,xml=fixture.fixture(pitches=pitches)
        original=Image.open(BytesIO(data)).convert('L')
        image=Image.new('L',(original.width,original.height+180),255)
        image.paste(original,(0,180))
        detector=_Detector(self.fonts);cv,np=detector.cv,detector.np
        ink=(np.array(image)<160).astype('uint8')*255
        staffs,h=detector.staffs(ink,0);staff=staffs[0];detector.detect(ink,staff,h)
        root=ET.fromstring(xml);measure=root.find('./part/measure')
        notes=measure.findall('note')
        for note,head in zip(notes,staff.heads):
            note.set('default-x',str((head.x-40)/(staff.space/10)))
        # Small tempo symbol well above the first staff, outside its musical notes.
        font=ImageFont.truetype(BytesIO(self.fonts['Leland']),40)
        if tempo:
            draw=ImageDraw.Draw(image)
            draw.text((155,155),chr(0xECA5),font=font,fill=0,anchor='ls')
        # Detection box is supplied by the independent metronome detector.
        bounds=font.getbbox(chr(0xECA5),anchor='ls')
        bx,by,bw,bh=155+bounds[0],155+bounds[1],bounds[2]-bounds[0],bounds[3]-bounds[1]
        symbol={'page':0,'bpm':96,'box':{'x':bx/image.width,'y':by/image.height,'width':bw/image.width,'height':bh/image.height}}
        if extra:
            note=ET.Element('note',{'default-x':str((bx-40)/(staff.space/10))})
            p=ET.SubElement(note,'pitch')
            # XML head pitch implied by its actual source-image vertical position.
            rank=round(30+(staff.lines[-1]-(by+bh*.8))/(staff.space/2))
            ET.SubElement(p,'step').text=STEPS[rank%7]
            ET.SubElement(p,'octave').text=str(rank//7)
            ET.SubElement(note,'duration').text='1';ET.SubElement(note,'type').text='quarter'
            measure.insert(list(measure).index(notes[0]),note)
        omr=folder/'score.omr'
        with ZipFile(omr,'w') as z:
            out=BytesIO();image.save(out,format='PNG')
            z.writestr('sheet#1/BINARY.png',out.getvalue())
            z.writestr('sheet#1/sheet#1.xml','<sheet><skew slope="0"/></sheet>')
        return ET.tostring(root),omr,[symbol] if tempo else []

    def test_extra_tempo_note_is_removed_before_score_parsing(self):
        with TemporaryDirectory() as td:
            xml,omr,symbols=self.fixture(Path(td))
            result,corrections=remove_metronome_note(xml,omr,symbols,font_archive=self.archive)
        notes=ET.fromstring(result).findall('./part/measure/note')
        self.assertEqual(len(notes),4)
        self.assertEqual(_pitch(notes[0])[2],74)
        self.assertEqual(len(corrections),1)

    def test_real_ledger_note_is_preserved(self):
        with TemporaryDirectory() as td:
            xml,omr,symbols=self.fixture(Path(td),extra=False,ledger=True)
            result,corrections=remove_metronome_note(xml,omr,symbols,font_archive=self.archive)
        self.assertEqual(result,xml)
        self.assertEqual(corrections,[])
        self.assertEqual(_pitch(ET.fromstring(result).find('./part/measure/note'))[2],84)

    def test_no_confirmed_tempo_keeps_every_note(self):
        with TemporaryDirectory() as td:
            xml,omr,symbols=self.fixture(Path(td),tempo=False)
            result,corrections=remove_metronome_note(xml,omr,symbols,font_archive=self.archive)
        self.assertEqual(result,xml)
        self.assertEqual(corrections,[])

    def test_uncertain_remaining_pitches_are_not_auto_deleted(self):
        with TemporaryDirectory() as td:
            xml,omr,symbols=self.fixture(Path(td))
            root=ET.fromstring(xml);root.findall('./part/measure/note')[1].find('pitch/step').text='C'
            xml=ET.tostring(root)
            result,corrections=remove_metronome_note(xml,omr,symbols,font_archive=self.archive)
        self.assertEqual(result,xml)
        self.assertEqual(corrections,[])


if __name__=='__main__':unittest.main()
