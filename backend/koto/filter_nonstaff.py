"""Remove a proven stray metronome head, never all notes outside five staff lines."""
from io import BytesIO
import statistics
import xml.etree.ElementTree as ET
from zipfile import ZipFile, BadZipFile


def remove_metronome_note(musicxml, omr, symbols, *, font_archive=None):
    """Conservative correction of a single extra leading note in the first bar.

Requires a separately detected metronome, an extra XML note, matching remaining
image pitches/coordinates, and the extra head's position inside that metronome.
If correspondence is uncertain, retain every note and let verification flag it.
"""
    if not symbols or omr is None:
        return musicxml, []
    from PIL import Image
    from .verify_image import (_xml, _measure_notes, _pitch, _font_bytes, _Detector,
                               ImageCheckError, MAX_ZIP_MEMBER, MAX_PIXELS)
    try:
        root=_xml(musicxml)
        parts=root.findall('part')
        if len(parts)!=1: return musicxml,[]
        measure=parts[0].find('measure')
        if measure is None or measure.find('backup') is not None or measure.find('forward') is not None:
            return musicxml,[]
        notes=_measure_notes(measure)
        pitched=[n for n in notes if _pitch(n) is not None]
        if len(pitched)<4 or len(notes)!=len(pitched): return musicxml,[]
        with ZipFile(omr) as z:
            info=z.getinfo('sheet#1/BINARY.png')
            if info.file_size>MAX_ZIP_MEMBER: return musicxml,[]
            # Deskew transforms invalidate original-image boxes; don't guess them.
            sheet=z.getinfo('sheet#1/sheet#1.xml')
            if sheet.file_size>MAX_ZIP_MEMBER: return musicxml,[]
            tree=ET.fromstring(z.read(sheet))
            skew=tree.find('skew')
            if skew is not None and abs(float(skew.get('slope','0')))>.005:
                return musicxml,[]
            with Image.open(BytesIO(z.read(info))) as im:
                if im.width*im.height>MAX_PIXELS: return musicxml,[]
                gray=im.convert('L')
        detector=_Detector(_font_bytes(font_archive))
        cv,np=detector.cv,detector.np
        ink=(np.array(gray)<160).astype('uint8')*255
        staffs,horizontal=detector.staffs(ink,0)
        staff=staffs[0];detector.detect(ink,staff,horizontal)
        heads=[h for h in staff.heads if h.measure==0]
        if len(pitched)!=len(heads)+1: return musicxml,[]
        # A following rest/chord/tie/polyphonic structure needs a different mapping.
        if any(n.find('chord') is not None or n.find('tie') is not None for n in pitched):
            return musicxml,[]
        first=pitched[0]
        if notes[0] is not first or len({n.findtext('voice','1') for n in measure.findall('note')})!=1:
            return musicxml,[]
        if any(h.midi is None or _pitch(n)[2]!=h.midi for n,h in zip(pitched[1:],heads)):
            return musicxml,[]
        scale=staff.space/10
        offsets=[h.x-float(n.get('default-x'))*scale for n,h in zip(pitched[1:],heads)]
        offset=statistics.median(offsets)
        if max(abs(v-offset) for v in offsets)>staff.space*.5: return musicxml,[]
        x=offset+float(first.get('default-x'))*scale
        base={'G':32,'F':24,'C':28}.get(staff.clef)
        if base is None: return musicxml,[]
        base-=2*(staff.clef_line-1)
        y=staff.lines[-1]-(_pitch(first)[0]-base)*staff.space/2
        for symbol in symbols:
            if symbol.get('page')!=0: continue
            b=symbol['box'];bx=b['x']*gray.width;by=b['y']*gray.height
            bw=b['width']*gray.width;bh=b['height']*gray.height
            margin=staff.space*.7
            if by+bh >= staff.lines[0]-staff.space*.5: continue
            if bx-margin<=x<=bx+bw+margin and by-margin<=y<=by+bh+margin:
                measure.remove(first)
                return ET.tostring(root,encoding='utf-8',xml_declaration=True),[{
                    'code':'metronome_note_removed','measure':0,'noteIndex':0,
                    'message':'冒頭のテンポ表示に属する音符1個を、演奏する音符から除外しました。',
                    'box':b,'page':0,
                }]
    except (ImageCheckError, ImportError, BadZipFile, OSError, KeyError, ValueError, TypeError, ET.ParseError):
        pass
    return musicxml,[]
