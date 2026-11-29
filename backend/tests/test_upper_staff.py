"""Grand staff selection and pixel verification, independent synthetic sources."""
from copy import deepcopy
from io import BytesIO
import os
from pathlib import Path
import unittest
import xml.etree.ElementTree as ET
from PIL import Image
import test_verify_image as image_tests
from koto.upper_staff import select_upper_staff
from koto.parse import parse_score
from koto.verify_image import verify_images, _font_bytes, ImageCheckError


def grand_xml(*, lower_first=False, top_gap=False, cross_staff=False):
    root=ET.Element('score-partwise',version='4.0')
    listing=ET.SubElement(root,'part-list');sp=ET.SubElement(listing,'score-part',id='P1')
    ET.SubElement(sp,'part-name').text='Piano'
    part=ET.SubElement(root,'part',id='P1')
    measure=ET.SubElement(part,'measure',number='1')
    a=ET.SubElement(measure,'attributes');ET.SubElement(a,'divisions').text='4'
    ET.SubElement(ET.SubElement(a,'key'),'fifths').text='0'
    t=ET.SubElement(a,'time');ET.SubElement(t,'beats').text='4';ET.SubElement(t,'beat-type').text='4'
    ET.SubElement(a,'staves').text='2'
    for number,sign,line in ((1,'G',2),(2,'F',4)):
        c=ET.SubElement(a,'clef',number=str(number));ET.SubElement(c,'sign').text=sign;ET.SubElement(c,'line').text=str(line)
    def notes(staff,voice,pitches):
        for i,(step,octave) in enumerate(pitches):
            n=ET.SubElement(measure,'note')
            p=ET.SubElement(n,'pitch');ET.SubElement(p,'step').text=step;ET.SubElement(p,'octave').text=str(octave)
            ET.SubElement(n,'duration').text='4';ET.SubElement(n,'voice').text=str(voice)
            ET.SubElement(n,'type').text='quarter';ET.SubElement(n,'staff').text=str(2 if cross_staff and staff==1 and i==1 else staff)
    top=[('D',5),('D',5),('F',5),('G',5)]
    bottom=[('D',3),('D',3),('F',3),('G',3)]
    order=[(2,1,bottom),(1,5,top)] if lower_first else [(1,1,top),(2,2,bottom)]
    for i,(staff,voice,pitches) in enumerate(order):
        if i:ET.SubElement(ET.SubElement(measure,'backup'),'duration').text='16'
        if top_gap and staff==1:
            ET.SubElement(ET.SubElement(measure,'forward'),'duration').text='4';pitches=pitches[1:]
        notes(staff,voice,pitches)
    return ET.tostring(root)


class UpperStaffTests(unittest.TestCase):
    def test_upper_selected_even_when_bass_is_first_in_xml(self):
        for lower_first in (False,True):
            with self.subTest(lower_first=lower_first):
                xml,selection=select_upper_staff(grand_xml(lower_first=lower_first))
                score=parse_score(xml)
                self.assertEqual([n.midi for n in score.notes],[74,74,77,79])
                self.assertEqual(selection['sourceStaffCount'],2)
                self.assertEqual(selection['discardedNotes'],4)
                self.assertEqual(selection['voice'],'5' if lower_first else '1')
                self.assertEqual([n.offset for n in score.notes],[0,1,2,3])
                self.assertEqual(ET.fromstring(xml).findtext('.//staves'),'1')

    def test_forward_and_lower_notes_do_not_compress_upper_rhythm(self):
        score=parse_score(grand_xml(top_gap=True))
        self.assertTrue(score.notes[0].rest)
        self.assertEqual(score.notes[0].beats,1)
        self.assertEqual([n.offset for n in score.notes],[0,1,2,3])
        self.assertEqual([n.midi for n in score.notes[1:]],[74,77,79])

    def test_cross_staff_note_is_omitted_but_its_time_is_retained(self):
        score=parse_score(grand_xml(cross_staff=True))
        self.assertEqual([n.midi for n in score.notes],[74,None,77,79])
        self.assertEqual([n.offset for n in score.notes],[0,1,2,3])

    def test_normalized_xml_is_idempotent(self):
        selected,_=select_upper_staff(grand_xml())
        again,report=select_upper_staff(selected)
        self.assertEqual(selected,again)
        self.assertFalse(report['applied'])

    def test_lower_sound_does_not_turn_upper_rests_into_bass_notes(self):
        root=ET.fromstring(grand_xml())
        for n in root.findall('.//note'):
            if n.findtext('staff')=='1':
                n.remove(n.find('pitch'));n.insert(0,ET.Element('rest'))
        score=parse_score(ET.tostring(root))
        self.assertTrue(all(n.rest for n in score.notes))

    def test_ties_and_highest_chord_policy_survive_staff_selection(self):
        root=ET.fromstring(grand_xml());measure=root.find('.//measure')
        top=measure.findall('note')[:4]
        for n,kind in ((top[0],'start'),(top[1],'stop')):ET.SubElement(n,'tie',type=kind)
        extra=deepcopy(top[2]);extra.insert(0,ET.Element('chord'));extra.find('pitch/step').text='A'
        measure.insert(list(measure).index(top[2])+1,extra)
        score=parse_score(ET.tostring(root))
        self.assertEqual([(n.midi,n.offset,n.beats) for n in score.notes],[(74,0,2),(81,2,1),(79,3,1)])

    def test_sakura_single_staff_does_not_change(self):
        xml=Path(__file__).resolve().parents[1]/'samples/sakura.musicxml'
        data=xml.read_bytes();selected,selection=select_upper_staff(data)
        self.assertEqual(data,selected)
        self.assertFalse(selection['applied'])
        self.assertTrue(parse_score(data).notes)


class GrandStaffImageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fonts=_font_bytes(os.environ.get('ITOFU_TEST_FONT_ARCHIVE'))

    def image(self,rows=1):
        fixture=image_tests.ImageVerificationTests();fixture.fonts=self.fonts
        upper,_=fixture.fixture()
        lower,_=fixture.fixture(clef=('F',4),pitches=[('D',3,0),('D',3,0),('F',3,0),('G',3,0)])
        image=Image.new('L',(800,rows*620),255)
        for row in range(rows):
            image.paste(Image.open(BytesIO(upper)),(0,row*620))
            image.paste(Image.open(BytesIO(lower)),(0,row*620+310))
        b=BytesIO();image.save(b,format='PNG');return b.getvalue()

    def test_checks_upper_not_lower_and_uses_one_measure_per_pair(self):
        for rows in (1,2):
            root=ET.fromstring(grand_xml())
            if rows==2:
                m=deepcopy(root.find('./part/measure'));m.set('number','2');root.find('part').append(m)
            report=verify_images([self.image(rows)],ET.tostring(root),fonts=self.fonts)
            self.assertEqual(report['issues'],[])
            self.assertEqual(report['summary']['imageNotes'],4*rows)
            self.assertEqual(report['summary']['checkedPitches'],4*rows)

    def test_upper_pitch_error_is_reported_and_lower_changes_are_ignored(self):
        root=ET.fromstring(grand_xml())
        root.find('.//note/pitch/step').text='C'
        for n in root.findall('.//note'):
            if n.findtext('staff')=='2':n.find('pitch/step').text='A'
        report=verify_images([self.image()],ET.tostring(root),fonts=self.fonts)
        mismatches=[i for i in report['issues'] if i['code']=='pitch_mismatch']
        self.assertEqual(len(mismatches),1)
        self.assertEqual((mismatches[0]['expected'],mismatches[0]['observed']),(74,72))

    def test_already_selected_xml_still_uses_source_pair_count(self):
        selected,_=select_upper_staff(grand_xml())
        report=verify_images([self.image()],selected,fonts=self.fonts,source_staff_count=2)
        self.assertEqual(report['issues'],[])

    def test_separate_upper_and_lower_parts_are_also_selected(self):
        root=ET.fromstring(grand_xml())
        part=root.find('part');lower=deepcopy(part);lower.set('id','P2')
        for p,staff in ((part,'1'),(lower,'2')):
            m=p.find('measure')
            for n in list(m):
                if n.tag=='backup' or (n.tag=='note' and n.findtext('staff')!=staff):m.remove(n)
            attrs=m.find('attributes');attrs.find('staves').text='1'
            for clef in list(attrs.findall('clef')):
                if clef.get('number')!=staff:attrs.remove(clef)
                else:clef.attrib.pop('number',None)
            for n in m.findall('note'):n.find('staff').text='1'
        root.append(lower)
        sp=ET.SubElement(root.find('part-list'),'score-part',id='P2');ET.SubElement(sp,'part-name').text='Bass'
        data=ET.tostring(root)
        report=verify_images([self.image()],data,fonts=self.fonts)
        self.assertEqual(report['issues'],[])
        self.assertEqual([n.midi for n in parse_score(data).notes],[74,74,77,79])

    def test_missing_lower_staff_is_not_silently_treated_as_checked(self):
        fixture=image_tests.ImageVerificationTests();fixture.fonts=self.fonts
        image,_=fixture.fixture()
        with self.assertRaises(ImageCheckError):verify_images([image],grand_xml(),fonts=self.fonts)


if __name__=='__main__':unittest.main()
