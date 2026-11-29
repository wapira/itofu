"""Select staff 1 explicitly, preserving MusicXML time before monophonic parsing."""
from copy import deepcopy
from fractions import Fraction
import math
import xml.etree.ElementTree as ET


MAX_XML_BYTES = 20 * 1024 * 1024


def _root(data):
    if len(data) > MAX_XML_BYTES:
        raise ValueError('MusicXMLが大きすぎます。')
    root = ET.fromstring(data)
    for node in root.iter():
        node.tag = node.tag.rsplit('}', 1)[-1]
    if root.tag != 'score-partwise':
        raise ValueError('score-partwise形式のMusicXMLを指定してください。')
    return root


def select_upper_staff(data):
    """Return selected XML plus provenance; ordinary single-staff input is unchanged.

    A grand staff is a single MusicXML part with staff numbers, NOT two parts.
    Select the first part, its staff 1, and the first voice actually on staff 1.
    Retain chord members for the existing highest-tone policy. Lower-staff notes
    never advance/compress the selected voice; their absent spans become rests.
    """
    root = _root(data)
    parts = root.findall('part')
    if not parts:
        raise ValueError('MusicXMLにパートがありません。')
    part = parts[0]
    measures = part.findall('measure')
    if len(measures) > 2000:
        raise ValueError('2,000小節以内のMusicXMLを指定してください。')
    def count_staves(p):
        return max([1] + [int(n.text) for n in p.findall('.//staves')]
                   + [int(n.text) for n in p.findall('./measure/note/staff')])
    staff_count = count_staves(part)
    system_staff_count = sum(count_staves(p) for p in parts)
    top = [n for n in part.findall('./measure/note') if n.findtext('staff', '1') == '1']
    voice = next((n.findtext('voice', '1') for n in top
                  if n.find('grace') is None and n.find('cue') is None), '1')
    excluded_voice_measures = [i for i, m in enumerate(measures)
                               if any(n.findtext('staff', '1') == '1'
                                      and n.findtext('voice', '1') != voice
                                      and n.find('pitch') is not None
                                      and n.find('grace') is None and n.find('cue') is None
                                      for n in m.findall('note'))]
    report = {'part': part.get('id', ''), 'partCount': len(parts),
              'sourceStaffCount': staff_count, 'sourceSystemStaffCount': system_staff_count,
              'staff': 1, 'voice': voice, 'excludedVoiceMeasures': excluded_voice_measures,
              'applied': staff_count > 1 or len(parts) > 1,
              'policy': 'upper_staff_first_voice_highest_chord',
              'discardedNotes': sum(len(p.findall('./measure/note')) for p in parts[1:])}
    if not report['applied']:
        return data, report
    divisions = 1
    for measure in measures:
        cursor, last_onset, end = Fraction(0), Fraction(0), Fraction(0)
        events, directions, preserved, attributes = [], [], [], []
        for node in measure:
            if node.tag == 'attributes':
                if node.find('divisions') is not None:
                    value = int(node.findtext('divisions'))
                    if value <= 0:
                        raise ValueError('MusicXMLのdivisionsは正の整数が必要です。')
                    divisions = value
                attrs = deepcopy(node)
                for child in list(attrs):
                    number = child.get('number')
                    if number and number != '1' and child.tag in ('clef','key','time','staff-details','transpose'):
                        attrs.remove(child)
                    elif child.tag in ('clef','key','time','staff-details','transpose'):
                        child.attrib.pop('number', None)
                    elif child.tag == 'staves':
                        child.text = '1'
                attributes.append(attrs)
                continue
            if node.tag in ('backup', 'forward'):
                duration = Fraction(node.findtext('duration', '0')) / divisions
                if duration < 0:
                    raise ValueError('MusicXMLの時間移動が不正です。')
                cursor += -duration if node.tag == 'backup' else duration
                if cursor < 0:
                    raise ValueError('MusicXMLの時間が小節の先頭より前に戻っています。')
                end = max(end, cursor)
                continue
            if node.tag == 'note':
                is_grace = node.find('grace') is not None or node.find('cue') is not None
                duration = Fraction(node.findtext('duration', '0')) / divisions if not is_grace else Fraction(0)
                if duration < 0:
                    raise ValueError('音符の長さが不正です。')
                if node.find('chord') is None:
                    onset = cursor
                    last_onset = onset
                    cursor += duration
                else:
                    onset = last_onset
                end = max(end, onset + duration, cursor)
                if (node.findtext('staff', '1') == '1'
                        and node.findtext('voice', '1') == voice and not is_grace and duration > 0):
                    events.append((onset, duration, deepcopy(node)))
                else:
                    report['discardedNotes'] += 1
                continue
            if node.tag in ('direction', 'harmony'):
                if node.findtext('staff', '1') != '1':
                    continue
                copy = deepcopy(node)
                offset = copy.find('offset')
                target = cursor + (Fraction(offset.text) / divisions if offset is not None else 0)
                if offset is not None:
                    copy.remove(offset)
                for child in list(copy):
                    if child.tag == 'staff': copy.remove(child)
                directions.append((target, copy))
            else:
                preserved.append(deepcopy(node))
        # Re-encode quarter-length fractions on one exact tick grid per measure.
        ticks = math.lcm(*[v.denominator for e in events for v in e[:2]],
                         *[t.denominator for t, _ in directions], end.denominator)
        if ticks > 1_000_000:
            raise ValueError('音符の時間を安全に表現できません。')
        if not attributes:
            attributes = [ET.Element('attributes')]
        for attrs in attributes:
            d = attrs.find('divisions')
            if d is None:
                d = ET.Element('divisions'); attrs.insert(0, d)
            d.text = str(ticks)
        # Mid-measure changes of clef/key/time must not silently be moved to start.
        if len(attributes) > 1:
            raise ValueError('小節途中の属性変更を含む大譜表には未対応です。')
        measure[:] = []
        for node in preserved:
            if node.tag == 'print': measure.append(node)
        for attrs in attributes: measure.append(attrs)
        for target, node in directions:
            if target:
                offset = ET.Element('offset'); offset.text = str(int(target*ticks))
                # direction-type precedes offset; sound follows offset in MusicXML.
                sound = node.find('sound')
                node.insert(list(node).index(sound) if sound is not None else len(node), offset)
            measure.append(node)
        position, previous_onset = Fraction(0), None
        def rest(start, stop):
            if stop <= start: return
            n = ET.SubElement(measure, 'note')
            ET.SubElement(n, 'rest')
            ET.SubElement(n, 'duration').text = str(int((stop-start)*ticks))
            ET.SubElement(n, 'voice').text = '1'
        for onset, duration, node in sorted(events, key=lambda e:e[0]):
            old_chord = node.find('chord')
            if old_chord is not None: node.remove(old_chord)
            if onset < position:
                if onset != previous_onset:
                    raise ValueError('選んだ声部内で音が重なっています。')
                node.insert(0, ET.Element('chord'))
            else:
                rest(position, onset)
            for child in list(node):
                if child.tag == 'staff': node.remove(child)
            v = node.find('voice')
            if v is not None: v.text = '1'
            node.find('duration').text = str(int(duration*ticks))
            measure.append(node)
            position = max(position, onset+duration)
            previous_onset = onset
        rest(position, end)
        for node in preserved:
            if node.tag != 'print': measure.append(node)
    for p in parts[1:]: root.remove(p)
    part_list = root.find('part-list')
    if part_list is not None:
        for child in list(part_list):
            if child.tag != 'score-part' or child.get('id') != part.get('id'):
                part_list.remove(child)
    return ET.tostring(root, encoding='utf-8', xml_declaration=True), report
