const EPS = 1e-6;
let nextId = 1;
export const copy = value => structuredClone(value);
export const position = (note, score) => note.measure * score.beats + note.offset;
export const sorted = score => [...score.notes].sort((a, b) => position(a, score) - position(b, score));

export function prepareScore(data) {
  const score = copy(data.score ?? data);
  if (!Array.isArray(score.notes)) throw new Error('音のリストを含む読み取り結果を指定してください。');
  for (const field of ['beats', 'beat_type', 'tempo']) {
    if (!Number.isFinite(score[field])) throw new Error('拍子・テンポの形式を確認してください。');
  }
  if (score.notes.length > 10000) throw new Error('試作画面では10,000音まで対応しています。');
  score.title ??= '';
  score.composer ??= '';
  if (typeof score.title !== 'string' || typeof score.composer !== 'string') throw new Error('タイトル・作曲者は文字列で指定してください。');
  for (const n of score.notes) {
    if (!n || !Number.isFinite(n.measure) || !Number.isFinite(n.offset) || !Number.isFinite(n.beats) || typeof n.rest !== 'boolean' || (n.midi !== null && !Number.isFinite(n.midi))) throw new Error('音のデータ形式を確認してください。');
  }
  score.notes.forEach(note => { note._id = 'note-' + nextId++; });
  return score;
}

export function payload(score) {
  return {
    title: score.title, composer: score.composer, tempo: score.tempo,
    beats: score.beats, beat_type: score.beat_type,
    measure_count: score.measure_count ?? 0, key_sharps: score._notation?.fifths ?? score.key_sharps ?? 0,
    notes: sorted(score).map(({midi, measure, offset, beats, rest, tuplet=0, tuplet_n=0}) => ({midi, measure, offset, beats, rest, tuplet, tuplet_n})),
  };
}

export function noteName(midi) {
  if (midi === null) return '休符';
  if (!Number.isInteger(midi) || midi < 0 || midi > 127) return '音高を確認';
  return ['ド','ド♯','レ','ミ♭','ミ','ファ','ファ♯','ソ','ラ♭','ラ','シ♭','シ'][midi % 12] + (Math.floor(midi / 12) - 1);
}

export function lengthName(beats, beatType = 4) {
  const quarter = beats * 4 / beatType;
  const values = [[4,'全音符'],[3,'付点2分音符'],[2,'2分音符'],[1.5,'付点4分音符'],[1,'4分音符'],[0.75,'付点8分音符'],[0.5,'8分音符'],[0.375,'付点16分音符'],[0.25,'16分音符'],[0.125,'32分音符']];
  return values.find(([n]) => Math.abs(n - quarter) < EPS)?.[1] ?? (Number(beats.toFixed(4)) + '拍');
}

export function inspectScore(score) {
  const errors = [];
  const add = (message, measure = null) => errors.push({message, measure});
  if (!Number.isInteger(score.beats) || score.beats < 1 || score.beats > 16) add('拍子の分子は1〜16で指定してください。');
  if (![1,2,4,8,16,32].includes(score.beat_type)) add('拍子の分母を確認してください。');
  if (!Number.isInteger(score.tempo) || score.tempo < 1 || score.tempo > 4000) add('テンポを1〜4000の整数で指定してください。');
  if (!score.notes.length) add('音または休符を追加してください。');
  if (score.title.length > 200 || score.composer.length > 200) add('タイトル・作曲者は200文字までです。');
  const valid = [];
  for (const n of score.notes) {
    if (!Number.isInteger(n.measure) || n.measure < 0 || n.measure > 1999) { add('小節番号を確認してください。'); continue; }
    if (!Number.isFinite(n.offset) || n.offset < 0 || n.offset >= score.beats) { add('音の開始位置が小節の範囲外です。', n.measure); continue; }
    if (!Number.isFinite(n.beats) || n.beats <= 0 || n.beats > 64) { add('長さは0より大きく64拍以下にしてください。', n.measure); continue; }
    if (typeof n.rest !== 'boolean' || (!n.rest && (!Number.isInteger(n.midi) || n.midi < 0 || n.midi > 127)) || (n.rest && n.midi !== null)) {
      add('音名・休符の設定を確認してください。', n.measure); continue;
    }
    valid.push(n);
  }
  if (!Number.isInteger(score.beats) || score.beats <= 0 || score.beats > 16) return {errors, measures: []};
  const located = score.notes.filter(n => Number.isInteger(n.measure) && n.measure >= 0 && n.measure < 2000);
  let count = Math.max(1, Number.isInteger(score.measure_count) && score.measure_count > 0 ? score.measure_count : 0, ...located.map(n => n.measure + 1));
  for (const n of valid) count = Math.max(count, n.measure + 1, Math.ceil((position(n, score) + n.beats - EPS) / score.beats));
  if (count > 2000) { add('試作画面は2,000小節までです。'); return {errors, measures: []}; }
  const measures = Array.from({length: count}, (_, index) => ({index, events: [], held: [], intervals: [], gaps: [], overlaps: []}));
  // 入力途中で長さなどが不正になっても、行を消さず編集できるように残す。
  for (const n of located) measures[n.measure].events.push(n);
  for (const n of valid) {
    const start = position(n, score), end = start + n.beats;
    for (let m = n.measure; m < count && m * score.beats < end - EPS; m++) {
      const localStart = Math.max(0, start - m * score.beats), localEnd = Math.min(score.beats, end - m * score.beats);
      measures[m].intervals.push([localStart, localEnd]);
      if (m !== n.measure) measures[m].held.push(n);
    }
  }
  for (const m of measures) {
    let cursor = 0;
    m.events.sort((a,b) => a.offset - b.offset);
    for (const [start,end] of m.intervals.sort((a,b) => a[0] - b[0])) {
      if (start > cursor + EPS) m.gaps.push([cursor,start]);
      if (start < cursor - EPS) m.overlaps.push([start,Math.min(cursor,end)]);
      cursor = Math.max(cursor,end);
    }
    if (cursor < score.beats - EPS) m.gaps.push([cursor,score.beats]);
    const gap = m.gaps.reduce((n,[a,b]) => n+b-a,0);
    if (gap > EPS) add(Number(gap.toFixed(4)) + '拍分が空いています。音の長さ・休符を確認してください。', m.index);
    if (m.overlaps.length) add('音の時間が重なっています。開始位置・長さを確認してください。', m.index);
  }
  return {errors, measures};
}

export function mergeNext(score, id) {
  const order = sorted(score), index = order.findIndex(n => n._id === id);
  const a = order[index], b = order[index + 1];
  if (!a || !b || a.rest || b.rest || a.midi !== b.midi || Math.abs(position(a,score)+a.beats-position(b,score)) > EPS) {
    throw new Error('すぐ次に続く、同じ高さの音だけをタイでつなげます。');
  }
  a.beats += b.beats;
  score.notes = score.notes.filter(n => n._id !== b._id);
}

export function splitNote(score, id, at) {
  const n = score.notes.find(n => n._id === id);
  if (!n || !Number.isFinite(at) || at <= 0 || at >= n.beats) throw new Error('分割する位置は、音の長さより小さい正の拍数にしてください。');
  const start = position(n,score) + at;
  const measure = Math.floor((start + EPS) / score.beats);
  score.notes.push({...n, _id: 'note-' + nextId++, measure, offset: start - measure * score.beats, beats: n.beats-at});
  n.beats = at;
}

export function addNote(score, measure, offset = 0, beats = 1) {
  score.notes.push({_id: 'note-' + nextId++, midi: 60, rest: false, measure, offset, beats});
}
