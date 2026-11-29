"""Local first-page metadata fallback: PDF text, header OCR, metronome geometry.

Only fill absent MusicXML values. Never infer a BPM from a song name or an
Italian tempo word. OCR/layout results are candidates requiring confirmation.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
from io import BytesIO, StringIO
import math
from pathlib import Path
import re
import shutil
import subprocess
import time
import unicodedata
import xml.etree.ElementTree as ET


@dataclass
class TextLine:
    text: str
    box: tuple[float, float, float, float]  # x, y, width, height, normalized to page
    confidence: float = 100.


def _clean(text):
    text = unicodedata.normalize('NFKC', text).strip()
    # Tesseract inserts spaces between Japanese characters; keep Latin word spaces.
    text = re.sub(r'(?<=[\u3000-\u9fff])\s+(?=[\u3000-\u9fff])', '', text)
    return re.sub(r'\s+', ' ', text)


def _box(items):
    x = min(b[0] for b in items)
    y = min(b[1] for b in items)
    return (x, y, max(b[0]+b[2] for b in items)-x,
            max(b[1]+b[3] for b in items)-y)


class _Commands:
    def __init__(self, seconds):
        self.deadline = time.monotonic() + seconds

    def run(self, command):
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError('文字情報の補助認識が時間上限に達しました。')
        return subprocess.run(command, check=True, capture_output=True,
                              timeout=min(12, remaining)).stdout


def pdf_lines(xml):
    """Read Poppler bbox-layout, not PDF document properties such as Author."""
    root = ET.fromstring(xml)
    for e in root.iter():
        e.tag = e.tag.rsplit('}', 1)[-1]
    page = root.find('.//page')
    if page is None:
        return []
    width, height = float(page.get('width')), float(page.get('height'))
    if width <= 0 or height <= 0:
        return []
    lines = []
    for line in page.findall('.//line'):
        words, boxes = [], []
        for word in line.findall('word'):
            text = ''.join(word.itertext())
            x, y, right, bottom = (float(word.get(k)) for k in ('xMin','yMin','xMax','yMax'))
            if not all(math.isfinite(v) for v in (x,y,right,bottom)):
                continue
            words.append(text)
            boxes.append((x/width, y/height, (right-x)/width, (bottom-y)/height))
        if words:
            lines.append(TextLine(_clean(' '.join(words)), _box(boxes)))
    return lines


def ocr_lines(tsv, width, height):
    groups = {}
    for row in csv.DictReader(StringIO(tsv), delimiter='\t'):
        if row.get('level') != '5' or not (row.get('text') or '').strip():
            continue
        try:
            conf = float(row['conf'])
            x,y,w,h = (int(row[k]) for k in ('left','top','width','height'))
        except (KeyError, ValueError):
            continue
        if not math.isfinite(conf) or conf < 0:
            continue
        key = tuple(row.get(k) for k in ('page_num','block_num','par_num','line_num'))
        groups.setdefault(key, []).append((row['text'], (x/width,y/height,w/width,h/height),conf))
    return [TextLine(_clean(' '.join(w[0] for w in words)),
                     _box([w[1] for w in words]),
                     sum(w[2] for w in words)/len(words)) for words in groups.values()]


def _textual(text):
    # Music-font PUA glyphs, notes, page numbers and punctuation aren't titles.
    return (bool(re.search(r'[A-Za-z\u3040-\u30ff\u3400-\u9fff]', text))
            and not any(unicodedata.category(c) == 'Co' for c in text)
            and len(text) <= 200)


COMPOSER = re.compile(r'(?:作曲者?|composed\s+by|music\s+by|composer)\s*[:：]?\s*(.+)', re.I)
EXCLUDED = re.compile(r'作詞|編曲|lyric|arrang|copyright|©|all rights|https?://', re.I)
TEMPO_WORD = re.compile(r'^(?:allegro|andante|adagio|moderato|largo|presto|tempo|bpm)\b', re.I)


def header_candidates(lines, header_bottom):
    lines = [l for l in lines if l.confidence >= 65 and l.box[1] >= 0
             and l.box[1]+l.box[3] <= header_bottom and _textual(l.text)]
    result = {}
    composers = []
    for line in lines:
        match = COMPOSER.search(line.text)
        if match:
            name = _clean(match.group(1))
            if _textual(name) and not EXCLUDED.search(name):
                composers.append((0, line, name, False))
        elif not EXCLUDED.search(line.text) and not TEMPO_WORD.search(line.text):
            x,y,w,h = line.box
            if x >= .55 and x+w >= .72 and len(line.text) <= 100:
                composers.append((1, line, line.text, True))
    composers.sort(key=lambda c:(c[0], c[1].box[1]))
    if composers and (len(composers)==1 or composers[0][0] < composers[1][0]):
        _,line,name,inferred = composers[0]
        result['composer'] = (name, line, inferred)
    titles = []
    for line in lines:
        if COMPOSER.search(line.text) or EXCLUDED.search(line.text) or TEMPO_WORD.search(line.text) or tempo_text(line.text) is not None:
            continue
        x,y,w,h = line.box
        if .25 <= x+w/2 <= .75 and y < min(header_bottom, .25):
            titles.append(line)
    titles.sort(key=lambda l:l.box[3], reverse=True)
    if titles and (len(titles)==1 or titles[0].box[3] > titles[1].box[3]*1.15):
        result['title'] = (titles[0].text, titles[0], True)
    return result


UNITS = {'♩':1., '𝅘𝅥':1., '\ueca5':1., '\ueca6':1., '\ue1d5':1., '\ue1d6':1.,
         '♪':.5, '𝅘𝅥𝅮':.5, '\ueca7':.5, '\ueca8':.5, '\ue1d7':.5, '\ue1d8':.5,
         '𝅗𝅥':2., '\ueca3':2., '\ueca4':2., '\ue1d3':2., '\ue1d4':2.,
         '𝅝':4., '\ueca2':4., '\ue1d2':4.}


def tempo_text(text):
    """Return quarter BPM only for explicit unit=number or BPM; reject ranges."""
    # NFKC decomposes musical Unicode notes; translate them before normalization.
    text = _clean(text.translate(str.maketrans({'𝅝':'\ueca2','𝅗𝅥':'\ueca3','𝅘𝅥':'\ueca5','𝅘𝅥𝅮':'\ueca7'})))
    if re.search(r'\d\s*[-–〜~]\s*\d', text):
        return None
    unit_pattern = '['+''.join(UNITS)+']'
    match = re.search('('+unit_pattern+r'|quarter(?:\s+note)?|四分音符|4分音符|eighth(?:\s+note)?|八分音符|8分音符|half(?:\s+note)?|二分音符|2分音符)\s*([.·・]?)[ \t]*[=＝:]\s*(\d{1,3})(?![\d.])', text, re.I)
    if match:
        name,dot,number = match.groups()
        unit = UNITS.get(name)
        if unit is None:
            unit = .5 if re.match(r'eighth|八|8',name,re.I) else 2. if re.match(r'half|二|2',name,re.I) else 1.
        bpm = int(number)*unit*(1.5 if dot else 1)
        return bpm if 1 <= bpm <= 600 else None
    match = re.search(r'\bBPM\s*[:=]?\s*(\d{1,3})(?![\d.])|(?<![\d.])(\d{1,3})\s*BPM\b',text,re.I)
    if match:
        bpm = int(match.group(1) or match.group(2))
        return float(bpm) if 1 <= bpm <= 600 else None
    return None


def _header(image):
    """Find first five staff lines; OCR only the area above them."""
    import cv2 as cv
    import numpy as np
    ink = (np.array(image.convert('L')) < 160).astype('uint8')*255
    horiz = cv.morphologyEx(ink,cv.MORPH_OPEN,np.ones((1,max(50, image.width//8)),np.uint8))
    sums=(horiz>0).sum(axis=1)
    rows=np.flatnonzero(sums > max(image.width*.2,float(sums.max())*.5))
    runs=[r for r in np.split(rows,np.where(np.diff(rows)>1)[0]+1) if len(r)]
    ys=[float(np.mean(r)) for r in runs]
    for i in range(len(ys)-4):
        diffs=np.diff(ys[i:i+5])
        if min(diffs)>=5 and max(diffs)/min(diffs)<1.25:
            return max(1,round(ys[i]-max(3,min(diffs)*.4)))
    # No staff found: don't mistake lyrics in the rest of the page for metadata.
    return round(image.height*.22)


def _unit_from_image(crop, fonts):
    """Compare a complete connected note symbol, so eighth isn't read as quarter."""
    import cv2 as cv
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont
    ink=(np.array(crop.convert('L'))<160).astype('uint8')*255
    n,_,stats,_=cv.connectedComponentsWithStats(ink)
    components=[]
    for x,y,w,h,area in stats[1:]:
        if h>=8 and h<=crop.height*.98 and w>=3 and area>=15:
            components.append((x,y,w,h,ink[y:y+h,x:x+w]))
    if not components:
        return None
    # Rightmost substantial symbol left of '='. Other header text is not a note.
    x,y,w,h,component=max(components,key=lambda c:c[0]+c[2])
    scores=[]
    for unit,codes in ((1.,(0xECA5,0xECA6,0xE1D5,0xE1D6)),
                       (.5,(0xECA7,0xECA8,0xE1D7,0xE1D8)),
                       (2.,(0xECA3,0xECA4,0xE1D3,0xE1D4))):
        best=0.
        for data in fonts.values():
            font=ImageFont.truetype(BytesIO(data),128)
            for code in codes:
                bounds=font.getbbox(chr(code))
                if bounds[2]<=bounds[0] or bounds[3]<=bounds[1]: continue
                canvas=Image.new('L',(bounds[2]-bounds[0]+4,bounds[3]-bounds[1]+4),0)
                ImageDraw.Draw(canvas).text((2-bounds[0],2-bounds[1]),chr(code),font=font,fill=255)
                box=canvas.getbbox()
                if not box: continue
                template=np.array(canvas.crop(box))
                if abs(template.shape[1]/template.shape[0]-w/h)>.18: continue
                a=cv.resize(component,(48,96),interpolation=cv.INTER_AREA).astype(float)/255
                b=cv.resize(template,(48,96),interpolation=cv.INTER_AREA).astype(float)/255
                score=float(np.minimum(a,b).sum()/max(np.maximum(a,b).sum(),1))
                best=max(best,score)
        scores.append((best,unit))
    scores.sort(reverse=True)
    if scores[0][0]<.65 or scores[0][0]-scores[1][0]<.06:
        return None
    # Augmentation dot is a small isolated component beside the note.
    dots=[s for s in stats[1:] if s[0]>x+w and s[0]<x+w+h*.65 and s[3]<h*.25
          and s[2]<h*.25 and s[4]>=2 and y+h*.35<s[1]<y+h*1.1]
    if len(dots)>1: return None
    return scores[0][1]*(1.5 if dots else 1),scores[0][0],(int(x),int(y),int(w),int(h))


def _image_tempo(image, commands, languages, work, fonts):
    """Find '=' from pixels, then read its right side and classify left note."""
    import cv2 as cv
    import numpy as np
    if not fonts: return []
    ink=(np.array(image.convert('L'))<160).astype('uint8')*255
    _,_,stats,_=cv.connectedComponentsWithStats(ink)
    bars=[tuple(int(v) for v in s) for s in stats[1:]
          if s[2]>=4 and s[2]>=2.5*s[3] and s[2]<=image.width*.045]
    pairs=[]
    for a in bars:
        for b in bars:
            if b[1]<=a[1]: continue
            if abs(a[0]-b[0])<=max(2,a[2]*.25) and abs(a[2]-b[2])<=max(2,a[2]*.3) and a[3]<b[1]-a[1]<a[2]*1.1:
                pairs.append((a,b))
    results=[]
    for a,b in sorted(pairs,key=lambda p:(p[0][1],p[0][0]))[:8]:
        x,y,w,h,_=a
        size=max(12,round(w*3.5))
        top=max(0,y-size); bottom=min(image.height,b[1]+size)
        left=max(0,x-size*2)
        unit=_unit_from_image(image.crop((left,top,max(left+1,x-2),bottom)),fonts)
        if unit is None: continue
        # Limit crop width to a few digits; don't include another text block.
        digits=image.crop((x+w+2,top,min(image.width,x+w+size*2.7),bottom))
        bbox=digits.point(lambda p:255 if p<160 else 0).getbbox()
        if not bbox: continue
        digits=digits.crop(bbox)
        from PIL import ImageOps
        digits=ImageOps.expand(digits,border=max(8,digits.height//4),fill='white')
        path=work/'tempo-number.png'; digits.save(path)
        values=set()
        for psm in (7,8):
            text=commands.run(['tesseract',str(path),'stdout','-l','eng','--psm',str(psm)]).decode('utf-8','replace').strip()
            if re.fullmatch(r'\d{1,3}',text) and 10<=int(text)<=400:
                values.add(int(text))
        if len(values)!=1: continue
        number=values.pop(); bpm=number*unit[0]
        if 1<=bpm<=600:
            tight = _box([(left+unit[2][0],top+unit[2][1],unit[2][2],unit[2][3]),
                          (x,y,w,b[1]+b[3]-y),
                          (x+w+2+bbox[0],top+bbox[1],bbox[2]-bbox[0],bbox[3]-bbox[1])])
            results.append((bpm,TextLine(f'音符倍率 {unit[0]:g} × {number}',
                (left/image.width,top/image.height,(min(image.width,x+w+size*2.7)-left)/image.width,(bottom-top)/image.height)),False,
                ((left+unit[2][0])/image.width,(top+unit[2][1])/image.height,unit[2][2]/image.width,unit[2][3]/image.height),
                (tight[0]/image.width,tight[1]/image.height,tight[2]/image.width,tight[3]/image.height)))
    return results


def extract_metadata(path, existing, *, languages='jpn+eng', font_archive=None, timeout=30, force_scan=False):
    """Return values and provenance. Failures don't discard a recognized score."""
    from PIL import Image, ImageOps
    path=Path(path)
    values=dict(existing)
    fields={key:{'source':'musicxml','needs_confirmation':True} for key,val in existing.items() if val is not None and val!=''}
    report={'fields':fields,'warnings':[],'metronome_symbols':[]}
    missing={key for key in ('title','composer','tempo') if values.get(key) in (None,'')}
    if not missing and not force_scan: return values,report
    commands=_Commands(timeout)
    # Keep all intermediates beside the input, which is already in TemporaryDirectory.
    work=path.parent
    pdf=path.suffix.lower()=='.pdf'
    pdf_text=[]; image=None
    try:
        if pdf:
            if shutil.which('pdftotext'):
                try:
                    xml=commands.run(['pdftotext','-f','1','-l','1','-bbox-layout',str(path),'-'])
                    if len(xml)<=4*1024*1024: pdf_text=pdf_lines(xml)
                except (OSError,ValueError,ET.ParseError,subprocess.SubprocessError) as error:
                    report['warnings'].append('PDFの文字を直接取り出せなかったため画像OCRを試します。')
            else: report['warnings'].append('PDF文字抽出用のPopplerが未導入です。')
            if shutil.which('pdftoppm'):
                prefix=work/'metadata-page'
                try:
                    commands.run(['pdftoppm','-f','1','-l','1','-singlefile','-scale-to','3500','-png',str(path),str(prefix)])
                    with Image.open(prefix.with_suffix('.png')) as im: image=im.convert('RGB')
                except (OSError,ValueError,subprocess.SubprocessError):
                    report['warnings'].append('PDFの画像化に失敗したため、文字データだけを使用します。')
            else: report['warnings'].append('PDF補助OCR用の画像を作れません。Dockerを再ビルドしてください。')
        else:
            with Image.open(path) as im:
                if im.width*im.height>40_000_000: raise ValueError('補助OCR画像が大きすぎます。')
                image=ImageOps.exif_transpose(im).convert('RGB')
                image.thumbnail((3500,3500))
        bottom=_header(image) if image else None
        header_bottom=bottom/image.height if image else .22
        def apply(lines,source):
            candidates=header_candidates(lines,header_bottom)
            if 'tempo' in missing:
                tempos=[(tempo_text(l.text),l,False) for l in lines if l.box[1]+l.box[3]<=header_bottom and l.confidence>=65]
                tempos=[c for c in tempos if c[0] is not None]
                if len({c[0] for c in tempos})==1: candidates['tempo']=tempos[0]
                elif tempos: report['warnings'].append('複数のテンポ候補があるため、自動では選びませんでした。')
            for key,(value,line,inferred) in candidates.items():
                if key not in missing: continue
                values[key]=value; missing.remove(key)
                fields[key]={'source':source,'original_text':line.text,'page':0,
                             'box':dict(zip(('x','y','width','height'),line.box)),
                             'role_inferred':inferred,'needs_confirmation':True}
        apply(pdf_text,'pdf_text')
        if image is not None and (missing or force_scan):
            header=image.crop((0,0,image.width,bottom))
            if shutil.which('tesseract'):
                header_path=work/'metadata-header.png'; header.save(header_path,dpi=(300,300))
                tsv=commands.run(['tesseract',str(header_path),'stdout','-l',languages,'--psm','11','-c','tessedit_create_tsv=1']).decode('utf-8','replace')
                # Width/height are those of the full page, not the cropped header.
                lines=ocr_lines(tsv,image.width,image.height)
                apply(lines,'header_ocr')
                if 'tempo' in missing or force_scan:
                    from .verify_image import _font_bytes, ImageCheckError
                    try: fonts=_font_bytes(font_archive)
                    except (ImageCheckError,OSError): fonts={}
                    tempos=_image_tempo(header,commands,languages,work,fonts)
                    for bpm,_,_,box,mark_box in tempos:
                        x,y,w,h=box
                        report['metronome_symbols'].append({'bpm':bpm,'page':0,
                            'box':dict(zip(('x','y','width','height'),(x,y*bottom/image.height,w,h*bottom/image.height))),
                            'mark_box':dict(zip(('x','y','width','height'),
                                (mark_box[0],mark_box[1]*bottom/image.height,mark_box[2],mark_box[3]*bottom/image.height)))})
                    if len({c[0] for c in tempos})==1 and 'tempo' in missing:
                        value,line,_,_,_=tempos[0]
                        # _image_tempo boxes use the header height; map back to page.
                        x,y,w,h=line.box
                        line.box=(x,y*bottom/image.height,w,h*bottom/image.height)
                        values['tempo']=value; missing.remove('tempo')
                        fields['tempo']={'source':'metronome_image','original_text':line.text,'page':0,
                                         'box':dict(zip(('x','y','width','height'),line.box)),
                                         'role_inferred':False,'needs_confirmation':True}
                    elif len({c[0] for c in tempos})>1: report['warnings'].append('複数のテンポ候補があるため、自動では選びませんでした。')
            else: report['warnings'].append('補助OCRのTesseractが未導入です。Dockerを再ビルドしてください。')
    except (OSError,ValueError,ET.ParseError,subprocess.SubprocessError,TimeoutError) as error:
        report['warnings'].append('文字情報の補助認識を完了できませんでした: '+str(error)[:200])
    for key,info in fields.items():
        if info['source']!='musicxml':
            report['warnings'].append({'title':'タイトル','composer':'作曲者','tempo':'テンポ'}[key]+'を原本から補助抽出しました。原本と一致するか確認してください。')
    return values,report
