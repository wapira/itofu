"""画像の五線・音符・曲線を、MusicXMLとは別の画像処理で照合する。

AudiverisのBINARY.pngは原譜の二値画像としてだけ使う。認識した音符の座標、
pitch、grade、slurは検出の入力に使わない。形状テンプレートは同梱の楽譜フォント。
警告の候補を返す機能であり、音高・タイを自動修正／正解保証はしない。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
import os
import re
import xml.etree.ElementTree as ET
from zipfile import ZipFile, BadZipFile

MAX_PIXELS = 40_000_000
MAX_TOTAL_PIXELS = 80_000_000
MAX_PAGES = 8
MAX_ZIP_MEMBER = 40 * 1024 * 1024
HEAD_THRESHOLD = 0.75
SYMBOL_THRESHOLD = 0.72
CURVE_THRESHOLD = 0.70
STEPS = "CDEFGAB"
SEMITONES = (0, 2, 4, 5, 7, 9, 11)
CLEFS = {"G": (0xE050, 4 * 7 + 4), "F": (0xE062, 3 * 7 + 3), "C": (0xE05C, 4 * 7)}
ACCIDENTALS = {-1: 0xE260, 0: 0xE261, 1: 0xE262}


class ImageCheckError(ValueError):
    """画像・譜面構成を、この検査では確実に対応付けられない。"""


@dataclass
class Mark:
    score: float
    x: float
    y: float  # SMuFL glyph origin: note position / clef reference / accidental position
    box: tuple[float, float, float, float]
    kind: str
    measure: int | None = None
    note_index: int | None = None
    rank: int | None = None
    midi: int | None = None
    page: int = 0
    staff_index: int = 0


@dataclass
class Staff:
    lines: list[float]
    left: int
    right: int
    thickness: int
    page: int = 0
    index: int = 0
    heads: list[Mark] = field(default_factory=list)
    boundaries: list[float] = field(default_factory=list)
    clef: str | None = None
    clef_line: int | None = None
    fifths: int | None = None
    clip_top: int = 0
    clip_bottom: int | None = None

    @property
    def space(self):
        return sum(b - a for a, b in zip(self.lines, self.lines[1:])) / 4


def _xml(musicxml):
    root = ET.fromstring(musicxml)
    for element in root.iter():
        element.tag = element.tag.split("}")[-1]
    if root.tag != "score-partwise":
        raise ImageCheckError("score-partwise形式だけを照合できます。")
    return root


def _measure_notes(measure):
    """Printed-note indices follow the confirm adapter: first voice, top chord tone."""
    output = []
    voice = None
    for note in measure.findall("note"):
        if note.find("grace") is not None or note.find("cue") is not None:
            continue
        current = note.findtext("voice", "1")
        if voice is None:
            voice = current
        if current != voice:
            continue
        if note.find("chord") is not None:
            if output and _pitch(note) is not None:
                previous = _pitch(output[-1])
                if previous is not None and _pitch(note)[2] > previous[2]:
                    output[-1] = note
            continue
        output.append(note)
    return output


def _pitch(note):
    p = note.find("pitch")
    if p is None:
        return None
    step = p.findtext("step")
    if step not in STEPS:
        raise ImageCheckError("音名を照合できません。")
    octave = int(p.findtext("octave"))
    alter = float(p.findtext("alter", "0"))
    if alter not in (-1, 0, 1):
        raise ImageCheckError("重嬰・重変・微分音の独立画像照合は未対応です。")
    rank = octave * 7 + STEPS.index(step)
    midi = 12 * (octave + 1) + SEMITONES[STEPS.index(step)] + int(alter)
    return rank, int(alter), midi


def _starts_tie(note):
    return any(t.get("type") in ("start", "continue")
               for t in note.findall("tie") + note.findall("notations/tied"))


def unavailable(message, count=0):
    return {
        "status": "unavailable",
        "method": "image_geometry_v1",
        "issues": [{"code": "image_check_unavailable", "severity": "info",
                    "page": None, "measure": None, "noteIndex": None, "message": message}],
        "suspiciousMeasures": list(range(count)),
        "summary": {"imageNotes": 0, "checkedPitches": 0, "candidateTies": 0,
                    "checkedTies": 0, "issueCount": 1},
        "pages": [],
        "limits": ["この結果は正しさの保証や自動確定には使いません。"],
    }


def _font_bytes(archive=None):
    candidates = [Path(archive)] if archive else []
    candidates += [Path(os.environ.get("AUDIVERIS_JAR", "/opt/audiveris/app/audiveris.jar"))]
    for path in candidates:
        if not path.is_file():
            continue
        with ZipFile(path) as z:
            fonts = {}
            for name in ("Leland", "Bravura"):
                member = "res/" + name + ".otf"
                if member in z.namelist() and z.getinfo(member).file_size <= 2_000_000:
                    fonts[name] = z.read(member)
            if fonts:
                return fonts
    raise ImageCheckError("照合用の音楽フォントが見つかりません。Dockerを再ビルドしてください。")


def verify_omr(path, musicxml, *, font_archive=None, source_staff_count=None, excluded_voice_measures=None, ignore_regions=None):
    """Read only bounded binary rasters from Audiveris .omr, not recognized symbols."""
    try:
        with ZipFile(path) as z:
            names = sorted((n for n in z.namelist()
                            if re.fullmatch(r"sheet#\d+/BINARY\.png", n)),
                           key=lambda n: int(re.search(r"\d+", n)[0]))
            if names and [int(re.search(r"\d+", n)[0]) for n in names] != list(range(1, len(names) + 1)):
                raise ImageCheckError("原本の一部ページの画像がなく、ページ番号を対応付けられません。")
            if not names:
                raise ImageCheckError("原本の二値画像が保存されていません。")
            if len(names) > MAX_PAGES:
                raise ImageCheckError(f"画像照合は{MAX_PAGES}ページまでです。")
            images = []
            for name in names:
                if z.getinfo(name).file_size > MAX_ZIP_MEMBER:
                    raise ImageCheckError("照合用のページ画像が大きすぎます。")
                images.append(z.read(name))
            if ignore_regions:
                # Original-page coordinates are usable only without substantial deskew.
                allowed_pages = set()
                for page in {region.get("page", 0) for region in ignore_regions}:
                    try:
                        info = z.getinfo(f"sheet#{page+1}/sheet#{page+1}.xml")
                        if info.file_size > MAX_ZIP_MEMBER: continue
                        sheet = ET.fromstring(z.read(info))
                        skew = sheet.find("skew")
                        if skew is None or abs(float(skew.get("slope", "0"))) <= .005:
                            allowed_pages.add(page)
                    except (KeyError, ValueError, ET.ParseError):
                        continue
                ignore_regions = [r for r in ignore_regions if r.get("page",0) in allowed_pages]
        return verify_images(images, musicxml, fonts=_font_bytes(font_archive),
                             source_staff_count=source_staff_count, excluded_voice_measures=excluded_voice_measures, ignore_regions=ignore_regions)
    except (BadZipFile, KeyError, OSError) as error:
        raise ImageCheckError("原本画像の中間ファイルを読み込めません。") from error


class _Detector:
    def __init__(self, fonts):
        import cv2
        import numpy as np
        from PIL import ImageFont
        self.cv = cv2
        self.np = np
        self.ImageFont = ImageFont
        self.fonts = fonts
        self.templates = {}

    def template(self, code, size, font):
        from PIL import Image, ImageDraw
        key = code, size, font
        if key not in self.templates:
            f = self.ImageFont.truetype(BytesIO(self.fonts[font]), size)
            bounds = f.getbbox(chr(code), anchor="ls")
            pad = max(2, round(size / 25))
            w, h = bounds[2] - bounds[0] + 2 * pad, bounds[3] - bounds[1] + 2 * pad
            canvas = Image.new("L", (w, h), 0)
            ImageDraw.Draw(canvas).text((pad - bounds[0], pad - bounds[1]),
                                       chr(code), font=f, fill=255, anchor="ls")
            self.templates[key] = (self.np.array(canvas), pad - bounds[1])
        return self.templates[key]

    def staffs(self, ink, page):
        cv, np = self.cv, self.np
        horizontal = cv.morphologyEx(
            ink, cv.MORPH_OPEN, np.ones((1, max(50, ink.shape[1] // 15)), np.uint8))
        sums = (horizontal > 0).sum(axis=1)
        if sums.max() == 0:
            raise ImageCheckError("五線を独立検出できませんでした。")
        # A final system may occupy only a small fraction of the page width.
        # Still require five evenly spaced, thin lines below; don't silently
        # ignore a short system also missed by the OMR engine.
        ys = np.flatnonzero(sums > max(80, sums.max() * .15))
        runs = [r for r in np.split(ys, np.where(np.diff(ys) > 1)[0] + 1) if len(r)]
        rows = [float(np.mean(r)) for r in runs]
        result, i = [], 0
        while i + 4 < len(rows):
            group = rows[i:i + 5]
            diff = np.diff(group)
            if min(diff) >= 7 and max(diff) / min(diff) < 1.2:
                thickness = round(float(np.median([len(r) for r in runs[i:i + 5]])))
                if thickness > min(diff) * .35:
                    raise ImageCheckError("五線の傾き・太さが大きく、位置を確定できません。")
                cols = np.flatnonzero(horizontal[round(group[2])] > 0)
                result.append(Staff(group, int(cols.min()), int(cols.max()), thickness,
                                    page=page, index=len(result)))
                i += 5
            else:
                i += 1
        if not result or len(result) > 64:
            raise ImageCheckError("五線のまとまりを照合できませんでした。")
        # Bound each staff by its neighbours BEFORE selecting only upper staves.
        # Otherwise high bass notes can enter the treble template search window.
        for i, staff in enumerate(result):
            staff.clip_top = round((result[i-1].lines[-1] + staff.lines[0]) / 2) if i else 0
            staff.clip_bottom = round((staff.lines[-1] + result[i+1].lines[0]) / 2) if i+1 < len(result) else ink.shape[0]
        return result, horizontal

    def symbols(self, ink, staff, code, kind, threshold=SYMBOL_THRESHOLD, x_range=None):
        cv, np, s = self.cv, self.np, staff.space
        left, right = x_range or (staff.left, staff.right)
        left, right = max(0, int(left)), min(ink.shape[1], int(right))
        top = max(staff.clip_top, round(staff.lines[0] - 4 * s))
        bottom = min(staff.clip_bottom if staff.clip_bottom is not None else ink.shape[0], round(staff.lines[-1] + 4 * s))
        area = ink[top:bottom, left:right]
        hits = []
        for font in self.fonts:
            for scale in (.95, 1, 1.05):
                t, anchor_y = self.template(code, max(8, round(s * 4 * scale)), font)
                h, w = t.shape
                if h >= area.shape[0] or w >= area.shape[1]:
                    continue
                scores = cv.matchTemplate(area, t, cv.TM_CCOEFF_NORMED)
                peak = cv.dilate(scores, np.ones((max(3, round(s * .4)),
                                                 max(3, round(s * .6))), np.uint8))
                yy, xx = np.where((scores == peak) & (scores >= threshold))
                if len(xx) > 2000:
                    raise ImageCheckError("画像の記号候補が多すぎて対応付けられません。")
                for y, x in zip(yy, xx):
                    hits.append(Mark(float(scores[y, x]), left + x + w / 2,
                                     top + y + anchor_y,
                                     (float(left + x), float(top + y), float(w), float(h)),
                                     kind, page=staff.page, staff_index=staff.index))
        return self.nms(hits, s)

    @staticmethod
    def nms(hits, space):
        result = []
        for h in sorted(hits, key=lambda a: a.score, reverse=True):
            if all(abs(h.x - a.x) > space * .65 or abs(h.y - a.y) > space * .5
                   for a in result):
                result.append(h)
        return result

    def detect(self, ink, staff, horizontal):
        cv, np, s = self.cv, self.np, staff.space
        no_lines = cv.subtract(ink, horizontal)
        repaired = cv.morphologyEx(
            no_lines, cv.MORPH_CLOSE, np.ones((2 * staff.thickness + 1, 1), np.uint8))
        clefs = []
        for sign, (code, _) in CLEFS.items():
            clefs += self.symbols(repaired, staff, code, sign, .70,
                                  (staff.left, staff.left + 6 * s))
        clefs.sort(key=lambda a: a.score, reverse=True)
        if not clefs:
            raise ImageCheckError("音部記号を画像から確定できませんでした。")
        clef = clefs[0]
        if len(clefs) > 1 and clefs[1].kind != clef.kind and clefs[1].score > clef.score - .08:
            raise ImageCheckError("音部記号の画像判定が曖昧です。")
        line = round((staff.lines[-1] - clef.y) / s) + 1
        if not 1 <= line <= 5:
            raise ImageCheckError("音部記号の位置を確定できませんでした。")
        staff.clef, staff.clef_line = clef.kind, line
        prefix_end = clef.box[0] + clef.box[2]
        heads = []
        for kind, code in (("black", 0xE0A4), ("half", 0xE0A3), ("whole", 0xE0A2)):
            heads += self.symbols(repaired, staff, code, kind, HEAD_THRESHOLD)
        staff.heads = sorted((h for h in self.nms(heads, s)
                              if h.x > prefix_end + .3 * s), key=lambda a: a.x)
        if len(staff.heads) > 2000:
            raise ImageCheckError("音符候補が多すぎます。")
        # Highest head in simultaneous chords; the app handles a monophonic top line.
        # Unknown geometry/counts is reported below instead of forced alignment.
        top, bottom = round(staff.lines[0]), round(staff.lines[-1])
        cols = np.flatnonzero((ink[top:bottom + 1, staff.left:staff.right + 1] > 0)
                              .mean(axis=0) > .95) + staff.left
        cols = [int(x) for x in cols
                if all(abs(x - h.x) > .85 * s for h in staff.heads)]
        clusters = []
        for x in cols:
            if clusters and x - clusters[-1][-1] <= s:
                clusters[-1].append(x)
            else:
                clusters.append([x])
        bars = [float(max(c)) for c in clusters]
        bars = [b for b in bars if b > max(staff.left + s, prefix_end + .3 * s)
                and b < staff.right - s]
        staff.boundaries = [float(staff.left), *bars, float(staff.right)]
        if len(staff.boundaries) > 100:
            raise ImageCheckError("小節線を画像から確定できませんでした。")

        accidentals = []
        for alter, code in ACCIDENTALS.items():
            accidentals += self.symbols(repaired, staff, code, str(alter), SYMBOL_THRESHOLD)
        accidentals = self.nms(accidentals, s)
        first_x = staff.heads[0].x if staff.heads else staff.left + 10 * s
        base = CLEFS[staff.clef][1] - 2 * (staff.clef_line - 1)
        # Key signatures form a compact sequence after the clef, in a fixed
        # order of letters. A first note's local accidental is not a key change.
        possible = sorted((a for a in accidentals
                           if prefix_end < a.x < first_x - .9 * s), key=lambda a: a.x)
        signature = []
        for a in possible:
            if int(a.kind) not in (-1, 1):
                break
            if a.x - (signature[-1].x if signature else prefix_end) > 1.8 * s:
                break
            if signature and a.kind != signature[0].kind:
                break
            order = "FCGDAEB" if a.kind == "1" else "BEADGCF"
            rank = base + round((staff.lines[-1] - a.y) * 2 / s)
            if len(signature) >= 7 or STEPS[rank % 7] != order[len(signature)]:
                break
            signature.append(a)
        signs = {int(a.kind) for a in signature}
        if signs <= {-1} and len(signature) <= 7:
            staff.fifths = -len(signature)
        elif signs <= {1} and len(signature) <= 7:
            staff.fifths = len(signature)
        elif not signature:
            staff.fifths = 0
        else:
            staff.fifths = None

        base = CLEFS[staff.clef][1] - 2 * (staff.clef_line - 1)
        carried = {}
        previous_measure = None
        for h in staff.heads:
            local_measure = max(0, min(len(staff.boundaries) - 2,
                int(np.searchsorted(staff.boundaries, h.x, side="right")) - 1))
            h.measure = local_measure
            if local_measure != previous_measure:
                carried = {}
                previous_measure = local_measure
            distance = (staff.lines[-1] - h.y) * 2 / s
            position = round(distance)
            if abs(distance - position) > .40:
                continue
            h.rank = base + position
            step = STEPS[h.rank % 7]
            octave = h.rank // 7
            nearby = [a for a in accidentals if a not in signature
                      and .45 * s < h.x - a.x < 3 * s
                      and abs(h.y - a.y) < .3 * s]
            nearby.sort(key=lambda a: a.score, reverse=True)
            if nearby:
                if len(nearby) > 1 and nearby[0].kind != nearby[1].kind:
                    continue
                carried[(step, octave)] = int(nearby[0].kind)
            if staff.fifths is None:
                continue
            key_alter = _key_alter(step, staff.fifths)
            alter = carried.get((step, octave), key_alter)
            h.midi = (octave + 1) * 12 + SEMITONES[STEPS.index(step)] + alter
        return no_lines

    def curve(self, ink, a, b, space):
        """Fit thin upward/downward arcs with white borders; reject straight beams."""
        np, s = self.np, space
        if not .9 * s < b.x - a.x < 24 * s:
            return 0., None
        best, details = 0., None
        cy = (a.y + b.y) / 2
        border = max(2, round(.19 * s))
        tolerance = max(1, round(.05 * s))
        for left in (.1, .4, .7):
            for right in (-.3, 0, .2):
                xa, xb = a.x + left * s, b.x + right * s
                if xb - xa < .5 * s:
                    continue
                xx = np.linspace(xa, xb, max(15, round(xb - xa)))
                t = (xx - xa) / (xb - xa)
                xi = np.round(xx).astype(int)
                if xi.min() < 0 or xi.max() >= ink.shape[1]:
                    continue
                for sign in (-1, 1):
                    for offset in (.35, .5, .65, .8, 1.):
                        for rise in (.3, .45, .6, .8, 1.05):
                            yy = cy + sign * s * (offset + rise * 4 * t * (1 - t))
                            yi = np.round(yy).astype(int)
                            if yi.min() < border or yi.max() + border >= ink.shape[0]:
                                continue
                            on = np.maximum.reduce(
                                [ink[yi + dy, xi] for dy in range(-tolerance, tolerance + 1)]) > 0
                            off = ((ink[yi - border, xi] > 0).astype(float)
                                   + (ink[yi + border, xi] > 0).astype(float)) / 2
                            value = float(on.mean() - .55 * off.mean())
                            if value > best:
                                best = value
                                details = (float(xa), float(yy.min()), float(xb - xa),
                                           float(yy.max() - yy.min() + 1), sign)
        return best, details


def _key_alter(step, fifths):
    order = "FCGDAEB" if fifths > 0 else "BEADGCF"
    return (1 if fifths > 0 else -1) if step in order[:abs(fifths)] else 0


def verify_images(images, musicxml, *, fonts, source_staff_count=None, excluded_voice_measures=None, ignore_regions=None):
    """Return JSON-ready issues indexed by raw printed MusicXML notes (not merged Score)."""
    from PIL import Image, UnidentifiedImageError
    detector = _Detector(fonts)
    cv, np = detector.cv, detector.np
    from .upper_staff import select_upper_staff
    musicxml, selection = select_upper_staff(musicxml)
    excluded_voice_measures = set(selection["excludedVoiceMeasures"] if excluded_voice_measures is None else excluded_voice_measures)
    source_staff_count = source_staff_count or selection["sourceSystemStaffCount"]
    if source_staff_count not in (1, 2):
        raise ImageCheckError("画像照合は1段または上下2段の大譜表が対象です。")
    root = _xml(musicxml)
    parts = root.findall("part")
    if len(parts) != 1:
        raise ImageCheckError("独立画像照合は1パートの単旋律だけに対応しています。")
    measures = parts[0].findall("measure")
    if not measures or len(measures) > 2000:
        raise ImageCheckError("照合する小節数を確認してください。")
    xml_notes = [_measure_notes(m) for m in measures]
    contexts = []
    clef, fifths = ("G", 2), 0
    for m in measures:
        attrs = m.find("attributes")
        if attrs is not None:
            if int(attrs.findtext("staves", "1")) != 1:
                raise ImageCheckError("大譜表の独立画像照合は未対応です。")
            c = attrs.find("clef")
            if c is not None:
                clef = c.findtext("sign", "G"), int(c.findtext("line", "2"))
            k = attrs.find("key")
            if k is not None:
                fifths = int(k.findtext("fifths", "0"))
        contexts.append((clef, fifths))
    if len(set(contexts)) != 1:
        raise ImageCheckError("途中で音部記号・調号が変わる譜面の独立照合は未対応です。")
    if not images or len(images) > MAX_PAGES:
        raise ImageCheckError("画像照合のページ数を確認してください。")

    pages, systems, total_pixels = [], [], 0
    for page, data in enumerate(images):
        try:
            with Image.open(BytesIO(data)) as im:
                if im.width * im.height > MAX_PIXELS:
                    raise ImageCheckError("ページ画像が4000万画素を超えています。")
                total_pixels += im.width * im.height
                if total_pixels > MAX_TOTAL_PIXELS:
                    raise ImageCheckError("画像照合の合計画素数が上限を超えています。")
                gray = np.array(im.convert("L"))
        except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
            raise ImageCheckError("照合用の画像を読めません。") from error
        _, ink = cv.threshold(gray, 0, 255, cv.THRESH_BINARY_INV | cv.THRESH_OTSU)
        staffs, horizontal = detector.staffs(ink, page)
        pages.append({"page": page, "width": int(ink.shape[1]), "height": int(ink.shape[0])})
        if source_staff_count == 2:
            if len(staffs) % 2:
                raise ImageCheckError("上下の五線を対にできません。省略された段がないか確認してください。")
            for upper, lower in zip(staffs[::2], staffs[1::2]):
                tolerance = max(upper.space, lower.space) * 3
                if (abs(upper.left-lower.left) > tolerance or abs(upper.right-lower.right) > tolerance
                        or lower.lines[0] <= upper.lines[-1]):
                    raise ImageCheckError("大譜表の上下段を画像上で対応付けられません。")
            staffs = staffs[::2]
        for staff in staffs:
            no_lines = detector.detect(ink, staff, horizontal)
            systems.append((staff, no_lines))

    count = sum(len(staff.boundaries) - 1 for staff, _ in systems)
    if count != len(measures):
        raise ImageCheckError(
            f"画像の小節数（{count}）と認識結果（{len(measures)}）を対応付けられません。")

    issues, mapping, all_heads, curves = [], {}, [], []
    checked_pitches = checked_ties = 0
    partial = False
    def issue(code, message, *, head=None, measure=None, note=None, box=None,
              expected=None, observed=None, other=None, evidence_score=None):
        page = head.page if head else None
        measure = head.measure if head is not None and measure is None else measure
        note = head.note_index if head is not None and note is None else note
        shape = box or (head.box if head else None)
        unverified = code in {"image_note_count_mismatch", "pitch_unverified", "tie_endpoint_unverified",
                              "tie_unverified", "cross_system_tie_unverified", "voice_check_unavailable", "notation_context_unverified"}
        item = {"code": code, "severity": "info" if unverified else "warning", "page": page,
                "measure": measure, "noteIndex": note, "message": message}
        if shape and page is not None:
            dims = pages[page]
            x, y, w, h = shape
            item["box"] = {"x": max(0., x / dims["width"]), "y": max(0., y / dims["height"]),
                           "width": min(1., w / dims["width"]), "height": min(1., h / dims["height"])}
        if expected is not None:
            item["expected"] = expected
        if observed is not None:
            item["observed"] = observed
        if other is not None:
            item["relatedMeasure"] = other
        if evidence_score is not None:
            item["evidenceScore"] = evidence_score
        issues.append(item)

    offset = 0
    for staff, no_lines in systems:
        local_count = len(staff.boundaries) - 1
        # Chord policy is highest tone on BOTH sides; never select an image
        # head by matching the XML pitch (that would hide real pitch errors).
        filtered_heads = []
        for head in staff.heads:
            excluded = False
            for region in ignore_regions or []:
                if region.get("page", 0) != head.page: continue
                box = region.get("box", {})
                if not all(key in box for key in ("x","y","width","height")): continue
                page = pages[head.page]
                x, y = box["x"]*page["width"], box["y"]*page["height"]
                w, h = box["width"]*page["width"], box["height"]*page["height"]
                # A tempo mark may be excluded only wholly above this staff.
                if y+h >= staff.lines[0]-staff.space*.25: continue
                margin = staff.space*.2
                if x-margin <= head.x <= x+w+margin and y-margin <= head.y <= y+h+margin:
                    excluded = True
                    break
            if not excluded: filtered_heads.append(head)
        groups = []
        for head in filtered_heads:
            if groups and head.measure == groups[-1][0].measure and head.x-groups[-1][0].x < staff.space*.45:
                groups[-1].append(head)
            else:
                groups.append([head])
        staff.heads = [min(group, key=lambda h:h.y) for group in groups]
        for h in staff.heads:
            h.measure += offset
            all_heads.append(h)
        if (staff.clef, staff.clef_line) != contexts[offset][0] or staff.fifths != contexts[offset][1]:
            partial = partial or staff.fifths is None
            issue("notation_context_unverified" if staff.fifths is None else "notation_context_mismatch",
                  (f"{offset + 1}小節目の段：画像から調号を確定できず、音高は未検証です。" if staff.fifths is None
                   else f"{offset + 1}小節目の段：画像側の音部記号・調号の推定と認識結果に差があります。"),
                  measure=offset, expected={"clef": contexts[offset][0], "fifths": contexts[offset][1]},
                  observed={"clef": [staff.clef, staff.clef_line], "fifths": staff.fifths})
        for m in range(offset, offset + local_count):
            heads = [h for h in staff.heads if h.measure == m]
            pitched = [(i, n) for i, n in enumerate(xml_notes[m]) if _pitch(n) is not None]
            if m in excluded_voice_measures:
                partial = True
                issue("voice_check_unavailable",
                      f"{m + 1}小節目：上段に複数の声部があるため、選択した声部だけを画像で区別できません。未検証です。",
                      head=heads[0] if heads else None, measure=m)
                continue
            if len(heads) != len(pitched):
                partial = True
                issue("image_note_count_mismatch",
                      f"{m + 1}小節目：画像の音符（{len(heads)}個）と選択した音符（{len(pitched)}個）を対応付けられず、未検証です。",
                      head=heads[0] if heads else None, measure=m,
                      expected=len(heads), observed=len(pitched))
                continue
            for head, (i, n) in zip(heads, pitched):
                head.note_index = i
                mapping[(m, i)] = head
                pitch = _pitch(n)
                if head.rank is None or head.midi is None:
                    partial = True
                    issue("pitch_unverified", f"{m + 1}小節目の{i + 1}番目：画像から音高を確定できません。",
                          head=head)
                else:
                    checked_pitches += 1
                    if head.midi != pitch[2]:
                        issue("pitch_mismatch",
                              f"{m + 1}小節目の{i + 1}番目：画像側の推定音高と認識結果に差があります。原本で確認してください。",
                              head=head, expected=head.midi, observed=pitch[2])
        for a, b in zip(staff.heads, staff.heads[1:]):
            if a.measure in excluded_voice_measures or b.measure in excluded_voice_measures:
                continue
            if a.rank is None or a.rank != b.rank:
                continue
            if a.midi is not None and b.midi is not None and a.midi != b.midi:
                continue
            score, detail = detector.curve(no_lines, a, b, staff.space)
            if score < CURVE_THRESHOLD:
                continue
            curves.append((a, b, score))
            if a.note_index is None or b.note_index is None:
                issue("tie_endpoint_unverified",
                      f"{a.measure + 1}小節目付近：曲線はありますが、タイの両端の音を対応付けられません。",
                      head=a, box=detail[:4], other=b.measure, evidence_score=round(score, 3))
            elif not _starts_tie(xml_notes[a.measure][a.note_index]):
                issue("missing_tie",
                      f"{a.measure + 1}小節目の{a.note_index + 1}番目：画像にタイ候補がありますが、認識結果にありません。",
                      head=a, box=detail[:4], evidence_score=round(score, 3), other=b.measure)
            else:
                checked_ties += 1
        offset += local_count

    curved_pairs = {(a.measure, a.note_index, b.measure, b.note_index) for a, b, _ in curves}
    flat = [(m, i, n) for m, notes in enumerate(xml_notes) for i, n in enumerate(notes)]
    for k, (m, i, n) in enumerate(flat):
        if m in excluded_voice_measures or not _starts_tie(n) or _pitch(n) is None:
            continue
        nxt = flat[k + 1] if k + 1 < len(flat) else None
        a = mapping.get((m, i))
        b = mapping.get(nxt[:2]) if nxt else None
        if not nxt or _pitch(nxt[2]) is None or _pitch(nxt[2])[2] != _pitch(n)[2]:
            issue("invalid_tie", f"{m + 1}小節目の{i + 1}番目：タイの次の音が同じ高さではありません。",
                  head=a, measure=m, note=i)
        elif not a or not b:
            partial = True
            issue("tie_unverified", f"{m + 1}小節目の{i + 1}番目：タイの両端を画像で確認できません。",
                  head=a, measure=m, note=i, other=nxt[0])
        elif a.page != b.page or a.staff_index != b.staff_index:
            partial = True
            issue("cross_system_tie_unverified",
                  f"{m + 1}小節目の{i + 1}番目：段・ページをまたぐタイは画像での確認が必要です。",
                  head=a, other=nxt[0])
        elif (m, i, nxt[0], nxt[1]) not in curved_pairs:
            partial = True
            issue("tie_unverified", f"{m + 1}小節目の{i + 1}番目：認識したタイを画像で確認できません。",
                  head=a, other=nxt[0])

    suspicious = set()
    for item in issues:
        if item["measure"] is not None:
            suspicious.add(item["measure"])
        if item.get("relatedMeasure") is not None:
            suspicious.add(item["relatedMeasure"])
    return {
        "status": "partial" if partial else "checked",
        "method": "image_geometry_v1",
        "issues": issues,
        "suspiciousMeasures": sorted(suspicious),
        "summary": {"imageNotes": len(all_heads), "checkedPitches": checked_pitches,
                    "candidateTies": len(curves), "checkedTies": checked_ties,
                    "issueCount": len(issues)},
        "pages": pages,
        "limits": [
            "一致は正しさの保証ではありません。自動修正・自動確定はしません。",
            "印刷譜・1段または大譜表の上段・単旋律・一定の音部記号と調号が対象です。",
            "強い傾き・湾曲・低解像度・重嬰重変は未対応です。",
            "段・ページをまたいで欠落したタイの検出は対象外です。",
        ],
    }
