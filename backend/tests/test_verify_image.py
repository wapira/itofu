"""Synthetic image fixtures (not copyrighted score files) for independent image checks."""
from io import BytesIO
import os
import unittest
import xml.etree.ElementTree as ET
from PIL import Image, ImageDraw, ImageFont

from koto.verify_image import (
    CLEFS, SEMITONES, STEPS, ImageCheckError, _font_bytes,
    unavailable, verify_images,
)


class ImageVerificationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fonts = _font_bytes(os.environ.get("ITOFU_TEST_FONT_ARCHIVE"))

    def fixture(self, *, pitches=None, font="Leland", space=16, clef=("G", 2),
                key=0, tie=False, beam=False, accidental=None):
        """Draw staff and symbols directly from known musical positions."""
        pitches = pitches or [("D", 5, 0), ("D", 5, 0), ("F", 5, 0), ("G", 5, 0)]
        image = Image.new("L", (800, 310), 255)
        draw = ImageDraw.Draw(image)
        top, left, right = 90, 40, 760
        bottom = top + 4 * space
        for k in range(5):
            draw.line((left, top + k * space, right, top + k * space),
                      fill=0, width=max(1, round(space * .1)))
        draw.line((right, top, right, bottom), fill=0, width=2)
        music_font = ImageFont.truetype(BytesIO(self.fonts[font]), 4 * space)
        sign, line = clef
        anchor = bottom - (line - 1) * space
        draw.text((left + space, anchor), chr(CLEFS[sign][0]),
                  font=music_font, fill=0, anchor="ls")
        base = CLEFS[sign][1] - 2 * (line - 1)
        if key:
            order = "FCGDAEB" if key > 0 else "BEADGCF"
            # Conventional treble key signature placement.
            octave_for = dict(F=5, C=5, G=5, D=5, A=4, E=5, B=4)
            for k, step in enumerate(order[:abs(key)]):
                rank = octave_for[step] * 7 + STEPS.index(step)
                y = bottom - (rank - base) * space / 2
                draw.text((left + 4.2 * space + k * .8 * space, y),
                          chr(0xE262 if key > 0 else 0xE260),
                          font=music_font, fill=0, anchor="ls")
        centers = []
        for i, (step, octave, alter) in enumerate(pitches):
            x = 235 + i * 130
            rank = octave * 7 + STEPS.index(step)
            y = bottom - (rank - base) * space / 2
            # Ledger lines, if needed.
            yy = bottom + space
            while yy <= y:
                draw.line((x - 4, yy, x + 1.6 * space, yy), fill=0, width=2)
                yy += space
            yy = top - space
            while yy >= y:
                draw.line((x - 4, yy, x + 1.6 * space, yy), fill=0, width=2)
                yy -= space
            draw.text((x, y), chr(0xE0A4), font=music_font, fill=0, anchor="ls")
            if beam:
                draw.line((x + 1.1 * space, y, x + 1.1 * space, y - 3.5 * space),
                          fill=0, width=2)
            centers.append((x + .55 * space, y))
            if accidental and i == 0:
                code = {-1: 0xE260, 0: 0xE261, 1: 0xE262}[accidental]
                draw.text((x - 1.8 * space, y), chr(code),
                          font=music_font, fill=0, anchor="ls")
        if beam:
            draw.line((centers[0][0] + .55 * space, centers[0][1] - 3.5 * space,
                       centers[1][0] + .55 * space, centers[1][1] - 3.5 * space),
                      fill=0, width=max(3, round(.3 * space)))
        if tie:
            xa, ya = centers[0]
            xb, _ = centers[1]
            points = []
            for k in range(121):
                t = k / 120
                points.append((xa + (xb - xa) * t,
                               ya - space * (.65 + .6 * 4 * t * (1 - t))))
            draw.line(points, fill=0, width=max(2, round(.12 * space)))
        xml = ET.Element("score-partwise", version="4.0")
        part = ET.SubElement(xml, "part", id="P1")
        measure = ET.SubElement(part, "measure", number="1")
        attrs = ET.SubElement(measure, "attributes")
        ET.SubElement(attrs, "divisions").text = "1"
        k = ET.SubElement(attrs, "key")
        ET.SubElement(k, "fifths").text = str(key)
        time = ET.SubElement(attrs, "time")
        ET.SubElement(time, "beats").text = "4"
        ET.SubElement(time, "beat-type").text = "4"
        c = ET.SubElement(attrs, "clef")
        ET.SubElement(c, "sign").text = sign
        ET.SubElement(c, "line").text = str(line)
        for step, octave, alter in pitches:
            note = ET.SubElement(measure, "note")
            p = ET.SubElement(note, "pitch")
            for name, value in (("step", step), ("alter", alter), ("octave", octave)):
                ET.SubElement(p, name).text = str(value)
            ET.SubElement(note, "duration").text = "1"
            ET.SubElement(note, "type").text = "quarter"
        result = BytesIO()
        image.save(result, format="PNG")
        return result.getvalue(), ET.tostring(xml)

    def check(self, image, xml):
        return verify_images([image], xml, fonts=self.fonts)

    def test_correct_notes_have_no_warning_for_two_fonts(self):
        for font in self.fonts:
            with self.subTest(font=font):
                image, xml = self.fixture(font=font)
                report = self.check(image, xml)
                self.assertEqual(report["summary"]["imageNotes"], 4)
                self.assertEqual(report["summary"]["checkedPitches"], 4)
                self.assertEqual(report["issues"], [])

    def test_pitch_only_error_is_found_without_changing_rhythm(self):
        image, xml = self.fixture()
        root = ET.fromstring(xml)
        root.find(".//note/pitch/step").text = "C"
        report = self.check(image, ET.tostring(root))
        issues = [i for i in report["issues"] if i["code"] == "pitch_mismatch"]
        self.assertEqual(len(issues), 1)
        self.assertEqual((issues[0]["measure"], issues[0]["noteIndex"]), (0, 0))
        self.assertEqual((issues[0]["expected"], issues[0]["observed"]), (74, 72))

    def test_missing_tie_is_found_from_pixels(self):
        image, xml = self.fixture(tie=True)
        report = self.check(image, xml)
        self.assertEqual(report["summary"]["candidateTies"], 1)
        self.assertEqual([i["code"] for i in report["issues"]], ["missing_tie"])

    def test_existing_tie_is_not_reported_as_missing(self):
        image, xml = self.fixture(tie=True)
        root = ET.fromstring(xml)
        ET.SubElement(root.find(".//note"), "tie", type="start")
        report = self.check(image, ET.tostring(root))
        self.assertEqual(report["summary"]["checkedTies"], 1)
        self.assertEqual(report["issues"], [])

    def test_straight_beams_and_repeated_notes_are_not_ties(self):
        image, xml = self.fixture(beam=True)
        report = self.check(image, xml)
        self.assertEqual(report["summary"]["candidateTies"], 0)

    def test_lower_resolution_and_bass_clef(self):
        for clef, pitches in [
            (("G", 2), [("D", 5, 0)] * 4),
            (("F", 4), [("D", 3, 0)] * 4),
            (("C", 3), [("C", 4, 0)] * 4),
        ]:
            with self.subTest(clef=clef):
                image, xml = self.fixture(clef=clef, pitches=pitches, space=12)
                report = self.check(image, xml)
                self.assertEqual(report["summary"]["checkedPitches"], 4)
                self.assertEqual(report["issues"], [])

    def test_flat_key_signature_is_read_from_pixels(self):
        image, xml = self.fixture(key=-2, pitches=[("B", 4, -1)] * 4)
        report = self.check(image, xml)
        self.assertEqual(report["summary"]["checkedPitches"], 4)
        self.assertEqual(report["issues"], [])

    def test_accidental_pitch_error_is_found(self):
        image, xml = self.fixture(
            pitches=[("C", 5, 1), ("D", 5, 0), ("E", 5, 0), ("F", 5, 0)], accidental=1)
        root = ET.fromstring(xml)
        root.find(".//note/pitch/alter").text = "0"
        report = self.check(image, ET.tostring(root))
        issues = [i for i in report["issues"] if i["code"] == "pitch_mismatch"]
        self.assertEqual(len(issues), 1)
        self.assertEqual((issues[0]["expected"], issues[0]["observed"]), (73, 72))

    def test_missing_note_has_count_warning_not_forced_alignment(self):
        image, xml = self.fixture()
        root = ET.fromstring(xml)
        measure = root.find(".//measure")
        measure.remove(measure.findall("note")[1])
        report = self.check(image, ET.tostring(root))
        self.assertEqual(report["status"], "partial")
        self.assertEqual([i["code"] for i in report["issues"]], ["image_note_count_mismatch"])
        self.assertEqual(report["summary"]["checkedPitches"], 0)

    def test_curve_detection_across_fonts_and_resolutions(self):
        for font in self.fonts:
            for space in (12, 24):
                with self.subTest(font=font, space=space):
                    image, xml = self.fixture(tie=True, font=font, space=space)
                    report = self.check(image, xml)
                    self.assertEqual(report["summary"]["candidateTies"], 1)
                    self.assertEqual([i["code"] for i in report["issues"]], ["missing_tie"])

    def test_xml_tie_without_image_curve_stays_unverified(self):
        image, xml = self.fixture()
        root = ET.fromstring(xml)
        ET.SubElement(root.find(".//note"), "tie", type="start")
        report = self.check(image, ET.tostring(root))
        self.assertEqual([i["code"] for i in report["issues"]], ["tie_unverified"])
        self.assertEqual(report["status"], "partial")

    def test_wrong_key_signature_is_not_silently_accepted(self):
        image, xml = self.fixture(key=-2, pitches=[("B", 4, -1)] * 4)
        root = ET.fromstring(xml)
        root.find(".//fifths").text = "0"
        report = self.check(image, ET.tostring(root))
        self.assertIn("notation_context_mismatch", [i["code"] for i in report["issues"]])

    def test_blank_image_is_not_a_clean_result(self):
        image = BytesIO()
        Image.new("L", (800, 300), 255).save(image, format="PNG")
        _, xml = self.fixture()
        with self.assertRaises(ImageCheckError):
            self.check(image.getvalue(), xml)
        report = unavailable("検査不可", 3)
        self.assertEqual(report["status"], "unavailable")
        self.assertEqual(report["suspiciousMeasures"], [0, 1, 2])


if __name__ == "__main__":
    unittest.main()
