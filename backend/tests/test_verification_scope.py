"""The two sides must select the same staff/chord/voice; unknown != wrong."""
from copy import deepcopy
from io import BytesIO
import os
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET
from PIL import Image, ImageDraw, ImageFont
import test_verify_image as fixtures
from test_upper_staff import grand_xml
from koto.verify_image import verify_images, _font_bytes, _Detector, ImageCheckError
from koto.upper_staff import select_upper_staff


class VerificationScopeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fonts=_font_bytes(os.environ.get('ITOFU_TEST_FONT_ARCHIVE'))

    def fixture(self):
        f=fixtures.ImageVerificationTests();f.fonts=self.fonts
        return f

    def test_chord_uses_highest_image_head_as_well_as_highest_xml_pitch(self):
        data,xml=self.fixture().fixture()
        image=Image.open(BytesIO(data)).convert('L')
        draw=ImageDraw.Draw(image);font=ImageFont.truetype(BytesIO(self.fonts['Leland']),64)
        draw.text((235,122),chr(0xE0A4),font=font,fill=0,anchor='ls') # B4 below first D5
        root=ET.fromstring(xml);measure=root.find('./part/measure')
        first=measure.find('note');extra=deepcopy(first)
        extra.insert(0,ET.Element('chord'));extra.find('pitch/step').text='B';extra.find('pitch/octave').text='4'
        measure.insert(list(measure).index(first)+1,extra)
        buf=BytesIO();image.save(buf,format='PNG')
        report=verify_images([buf.getvalue()],ET.tostring(root),fonts=self.fonts)
        self.assertEqual(report['issues'],[])
        self.assertEqual(report['summary']['checkedPitches'],4)
        # A true error in the selected highest note must still be found.
        first.find('pitch/step').text='C'
        report=verify_images([buf.getvalue()],ET.tostring(root),fonts=self.fonts)
        self.assertEqual(sum(i['code']=='pitch_mismatch' for i in report['issues']),1)

    def test_nearby_high_bass_note_does_not_enter_upper_staff_search(self):
        upper,_=self.fixture().fixture()
        lower,_=self.fixture().fixture(clef=('F',4),pitches=[('C',4,0),('D',3,0),('F',3,0),('G',3,0)])
        image=Image.new('L',(800,500),255)
        image.paste(Image.open(BytesIO(upper)),(0,0))
        lower=Image.open(BytesIO(lower));image.paste(lower,(0,126),lower.point(lambda p:255-p))
        d=ImageDraw.Draw(image)
        d.rectangle((224,186,273,214),fill=255)
        font=ImageFont.truetype(BytesIO(self.fonts['Leland']),64)
        d.line((276,208,309,208),fill=0,width=2)
        d.text((280,200),chr(0xE0A4),font=font,fill=0,anchor='ls')
        b=BytesIO();image.save(b,format='PNG')
        report=verify_images([b.getvalue()],grand_xml(),fonts=self.fonts)
        self.assertEqual(report['issues'],[])
        self.assertEqual(report['summary']['checkedPitches'],4)
        original_staffs = _Detector.staffs
        def unbounded(detector, ink, page):
            staffs,horizontal=original_staffs(detector,ink,page)
            for staff in staffs:
                staff.clip_top=0;staff.clip_bottom=ink.shape[0]
            return staffs,horizontal
        with patch.object(_Detector,'staffs',unbounded):
            before=verify_images([b.getvalue()],grand_xml(),fonts=self.fonts)
        self.assertTrue(any(i['code']=='image_note_count_mismatch' for i in before['issues']))

    def test_excluded_upper_voice_is_unverified_not_a_pitch_mismatch(self):
        image,xml=self.fixture().fixture()
        root=ET.fromstring(xml);m=root.find('./part/measure')
        for n in m.findall('note'):ET.SubElement(n,'voice').text='1'
        ET.SubElement(ET.SubElement(m,'backup'),'duration').text='4'
        extra=deepcopy(m.find('note'));extra.find('voice').text='2';extra.find('pitch/step').text='C'
        m.append(extra)
        report=verify_images([image],ET.tostring(root),fonts=self.fonts)
        self.assertEqual(report['status'],'partial')
        self.assertEqual([i['code'] for i in report['issues']],['voice_check_unavailable'])
        self.assertEqual(report['issues'][0]['severity'],'info')
        self.assertEqual(report['summary']['checkedPitches'],0)
        _,selection=select_upper_staff(ET.tostring(root))
        self.assertEqual(selection['excludedVoiceMeasures'],[0])

    def test_original_voice_exclusions_survive_upper_selection(self):
        root=ET.fromstring(grand_xml());m=root.find('./part/measure')
        ET.SubElement(ET.SubElement(m,'backup'),'duration').text='4'
        extra=deepcopy(m.find('note'));extra.find('voice').text='3';m.append(extra)
        selected,selection=select_upper_staff(ET.tostring(root))
        upper,_=self.fixture().fixture()
        lower,_=self.fixture().fixture(clef=('F',4),pitches=[('D',3,0),('D',3,0),('F',3,0),('G',3,0)])
        image=Image.new('L',(800,620),255);image.paste(Image.open(BytesIO(upper)),(0,0));image.paste(Image.open(BytesIO(lower)),(0,310))
        b=BytesIO();image.save(b,format='PNG')
        report=verify_images([b.getvalue()],selected,fonts=self.fonts,source_staff_count=2,excluded_voice_measures=selection['excludedVoiceMeasures'])
        self.assertEqual([i['code'] for i in report['issues']],['voice_check_unavailable'])

    def test_short_final_staff_cannot_disappear_with_the_omr_output(self):
        data,xml=self.fixture().fixture()
        original=Image.open(BytesIO(data)).convert('L')
        image=Image.new('L',(800,620),255)
        image.paste(original,(0,0))
        image.paste(original.crop((0,0,290,310)),(0,310))
        b=BytesIO();image.save(b,format='PNG')
        # Only the first measure is in XML. The cropped/short final staff must
        # be seen independently and prevent a falsely "checked" result.
        with self.assertRaisesRegex(ImageCheckError,'小節数'):
            verify_images([b.getvalue()],xml,fonts=self.fonts)

    def test_tempo_head_and_numeric_zero_are_excluded_together(self):
        data,xml=self.fixture().fixture()
        image=Image.open(BytesIO(data)).convert('L');draw=ImageDraw.Draw(image)
        font=ImageFont.truetype(BytesIO(self.fonts['Leland']),64)
        draw.text((310,60),chr(0xE0A4),font=font,fill=0,anchor='ls')
        draw.text((360,60),chr(0xE0A2),font=font,fill=0,anchor='ls')
        b=BytesIO();image.save(b,format='PNG');data=b.getvalue()
        region={'page':0,'box':{'x':300/800,'y':40/310,'width':100/800,'height':40/310}}
        report=verify_images([data],xml,fonts=self.fonts,ignore_regions=[region])
        self.assertEqual(report['issues'],[])
        self.assertEqual(report['summary']['checkedPitches'],4)
        self.assertTrue(verify_images([data],xml,fonts=self.fonts)['issues'])

    def test_exclusion_that_crosses_staff_cannot_hide_played_notes(self):
        image,xml=self.fixture().fixture()
        region={'page':0,'box':{'x':0,'y':0,'width':1,'height':1}}
        report=verify_images([image],xml,fonts=self.fonts,ignore_regions=[region])
        self.assertEqual(report['issues'],[])
        self.assertEqual(report['summary']['checkedPitches'],4)

    def test_unknown_image_key_is_unverified_instead_of_a_context_mismatch(self):
        image,xml=self.fixture().fixture()
        original=_Detector.detect
        def unknown_key(detector,ink,staff,horizontal):
            result=original(detector,ink,staff,horizontal)
            staff.fifths=None
            for head in staff.heads:head.midi=None
            return result
        with patch.object(_Detector,'detect',unknown_key):
            report=verify_images([image],xml,fonts=self.fonts)
        self.assertEqual(report['status'],'partial')
        self.assertTrue(any(i['code']=='notation_context_unverified' for i in report['issues']))
        self.assertTrue(all(i['severity']=='info' for i in report['issues']))

    def test_note_count_failure_is_informational_not_a_wrong_note_verdict(self):
        image,xml=self.fixture().fixture();root=ET.fromstring(xml);m=root.find('./part/measure');m.remove(m.find('note'))
        report=verify_images([image],ET.tostring(root),fonts=self.fonts)
        self.assertEqual(report['issues'][0]['code'],'image_note_count_mismatch')
        self.assertEqual(report['issues'][0]['severity'],'info')
        self.assertIn('未検証',report['issues'][0]['message'])
        self.assertEqual(report['summary']['checkedPitches'],0)


if __name__=='__main__':unittest.main()
