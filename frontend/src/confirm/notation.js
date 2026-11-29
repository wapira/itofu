/**
 * 確認画面：読み取った楽譜を VexFlow で五線譜に描く。
 *
 * 編集するたびに全部描き直す。描いたあと、各音符の場所（当たり判定の四角）を覚えておき、
 * クリックされた場所から「何小節目の何番目の音符か」を返す。
 */
import {
    Accidental, Beam, Dot, Formatter, Renderer, Stave, StaveNote, StaveTie, Tuplet, Voice,
} from 'vexflow/bravura';

import { keyAlter, measureStatus, tupletOccupied } from './model.js';

const LINE_HEIGHT = 130;        // 1段の高さ
const TOP_PADDING = 30;         // 1段目の上の余白（高い音・小節番号のぶん）
const SIDE_PADDING = 10;
const NARROW_WIDTH = 640;       // これより狭いときは1段2小節までにする
const MAX_PER_LINE = 4;         // 1段に並べる小節の数の上限（音符が多い小節があれば、もっと少なくする）
const MEASURE_PADDING = 28;     // 小節の線と、最初・最後の音符のあいだのすき間
const EMPTY_MEASURE_WIDTH = 80; // 音のない小節の幅

const COLOR_SELECTED = '#b83227';
const COLOR_BAD_FILL = 'rgba(184, 50, 39, 0.10)';
const COLOR_BAD_STROKE = '#b83227';
const COLOR_SELECTED_MEASURE = 'rgba(31, 54, 77, 0.10)';
const COLOR_FLAGGED_NOTE = '#b83227';

/** 調号の#の数 → VexFlow の調号名 */
const MAJOR_KEYS = {
    '-7': 'Cb', '-6': 'Gb', '-5': 'Db', '-4': 'Ab', '-3': 'Eb', '-2': 'Bb', '-1': 'F',
    '0': 'C', '1': 'G', '2': 'D', '3': 'A', '4': 'E', '5': 'B', '6': 'F#', '7': 'C#',
};
const ACCIDENTAL_SYMBOL = { '-1': 'b', '0': 'n', '1': '#' };

let fontsReady = null;

/** VexFlow の楽譜フォント（Bravura）が読み込まれるのを待つ */
export function waitForFonts() {
    fontsReady ??= document.fonts.load('30px Bravura').catch(() => {});
    return fontsReady;
}

/**
 * 五線譜を描く。
 * container：描く場所（中身は消して描き直す）
 * score：確認画面のJSON
 * sel：選んでいる音符 { m, i }（なければ null）
 * flagged：原本画像との照合で指摘された場所（review.js の flaggedPlaces()）。その小節に赤枠、その音符に赤い点線の四角
 * 返すもの：{ hitTest(x, y) → sel | null, selectedBox }（x, y は container の中の座標）
 */
export function renderNotation(container, score, sel, { flagged = new Map() } = {}) {
    // VexFlow は描く先の要素に幅を書き込むので、中に描く用の要素を作る（container は幅を測るだけにする）
    container.innerHTML = '';
    const width = Math.max(container.clientWidth, 320);
    const target = document.createElement('div');
    container.appendChild(target);
    const maxPerLine = width < NARROW_WIDTH ? 2 : MAX_PER_LINE;
    const timeSig = `${score.time.beats}/${score.time.beatType}`;
    const keyName = MAJOR_KEYS[String(score.keySharps)] ?? 'C';
    const clef = score.clef === 'bass' ? 'bass' : 'treble';
    const layout = measureLayout(score, maxPerLine, width - SIDE_PADDING * 2, keyName, timeSig, clef);
    const lineCount = Math.max(1, layout.lineCount);
    const height = TOP_PADDING + lineCount * LINE_HEIGHT;

    const renderer = new Renderer(target, Renderer.Backends.SVG);
    renderer.resize(width, height);
    const ctx = renderer.getContext();

    const status = measureStatus(score);
    const beamGroups = Beam.getDefaultBeamGroups(timeSig);

    const hits = [];          // { m, i, x, y, w, h }
    const emptyBoxes = [];    // 音が1つもない小節 { m, x, y, w, h }（クリックで選べるように）
    const drawn = [];         // 曲の頭から順に { m, i, note, staveNote, line }
    let selectedBox = null;

    score.measures.forEach((measure, m) => {
        const { line, first } = layout.measures[m];
        const x = SIDE_PADDING + layout.measures[m].x;
        const staveWidth = layout.measures[m].width;
        const y = TOP_PADDING + line * LINE_HEIGHT;

        const stave = new Stave(x, y, staveWidth);
        if (first) stave.addClef(clef).addKeySignature(keyName);
        if (m === 0) stave.addTimeSignature(timeSig);
        stave.setMeasure(m + 1);
        stave.setContext(ctx);

        // 拍が合わない小節は、うしろに赤い四角を敷く
        if (!status[m].ok || flagged.has(m)) {
            const top = stave.getYForLine(0) - 14;
            const bottom = stave.getYForLine(4) + 14;
            ctx.save();
            ctx.setFillStyle(COLOR_BAD_FILL);
            ctx.fillRect(x, top, staveWidth, bottom - top);
            ctx.rect(x, top, staveWidth, bottom - top,
                { fill: 'none', stroke: COLOR_BAD_STROKE, 'stroke-width': 1.5 });
            ctx.restore();
        }
        stave.draw();

        if (!measure.notes.length) {
            const top = stave.getYForLine(0) - 14;
            const box = { m, i: -1, x, y: top, w: staveWidth, h: stave.getYForLine(4) + 14 - top };
            emptyBoxes.push(box);
            if (sel && sel.m === m && sel.i === -1) {
                ctx.save();
                ctx.setFillStyle(COLOR_SELECTED_MEASURE);
                ctx.fillRect(box.x + 2, box.y + 2, box.w - 4, box.h - 4);
                ctx.restore();
                selectedBox = box;
            }
            return;
        }

        const staveNotes = measure.notes.map((note, i) => {
            const isSelected = sel && sel.m === m && sel.i === i;
            const staveNote = buildStaveNote(note, isSelected, clef);
            drawn.push({ m, i, note, staveNote, line });
            return staveNote;
        });
        addAccidentals(measure.notes, staveNotes, score.keySharps);
        const tuplets = buildTuplets(measure.notes, staveNotes);

        const voice = new Voice({ numBeats: score.time.beats, beatValue: score.time.beatType })
            .setMode(Voice.Mode.SOFT)
            .addTickables(staveNotes);
        const beams = Beam.generateBeams(
            staveNotes.filter((n, i) => !measure.notes[i].tuplet),
            { groups: beamGroups },
        );
        const tupletBeams = tuplets.flatMap(({ notes }) =>
            notes.every((n) => !n.isRest()) && notes.length > 1 && canBeam(notes)
                ? [new Beam(notes)] : []);

        // 右端に少し余裕を残す（全音符・2分音符の大きい符頭が小節の線にかからないように）
        const noteWidth = Math.max(stave.getNoteEndX() - stave.getNoteStartX() - 22, 40);
        new Formatter().joinVoices([voice]).format([voice], noteWidth);
        voice.draw(ctx, stave);
        [...beams, ...tupletBeams].forEach((b) => b.setContext(ctx).draw());
        tuplets.forEach(({ tuplet }) => tuplet.setContext(ctx).draw());

        staveNotes.forEach((staveNote, i) => {
            const box = staveNote.getBoundingBox();
            const hit = { m, i, x: box.getX(), y: box.getY(), w: box.getW(), h: box.getH() };
            hits.push(hit);
            if (sel && sel.m === m && sel.i === i) selectedBox = hit;
        });
    });

    drawTies(ctx, drawn);
    drawFlaggedNotes(ctx, flagged, hits);

    return {
        selectedBox,
        hitTest(px, py) {
            const line = Math.floor((py - TOP_PADDING + LINE_HEIGHT * 0.15) / LINE_HEIGHT);
            let best = null;
            let bestDist = Infinity;
            for (const h of hits) {
                const hLine = Math.floor((h.y + h.h / 2 - TOP_PADDING) / LINE_HEIGHT);
                if (hLine !== line) continue;
                const dx = px < h.x ? h.x - px : px > h.x + h.w ? px - (h.x + h.w) : 0;
                if (dx > 18) continue;
                const cy = h.y + h.h / 2;
                const dist = dx * 4 + Math.abs(py - cy) * 0.2;
                if (dist < bestDist) { bestDist = dist; best = { m: h.m, i: h.i }; }
            }
            if (best) return best;
            // 音符に当たらなければ、空の小節をクリックしたか
            const empty = emptyBoxes.find((b) => px >= b.x && px <= b.x + b.w && py >= b.y - 10 && py <= b.y + b.h + 10);
            return empty ? { m: empty.m, i: -1 } : null;
        },
    };
}

/**
 * 小節を段に割り付け、各小節の横の位置と幅を決める。
 * 1. 小節ごとに、音符を詰めて並べたときに必要な幅（VexFlow の最小幅）を測る
 * 2. 前から順に段へ入れ、入りきらない小節は次の段へ送る（1段は最大 maxPerLine 小節）
 *    → 16分・32分音符が並ぶ小節が多いところは1段の小節が減り、音符が重ならない
 * 3. 段の余った幅は、必要な幅に合わせて分ける。段の最初の小節は音部記号・調号（1小節目は拍子も）のぶん広くする
 * 返すもの：{ lineCount, measures: [{ x, width, line, first }] }（x は左の余白を除いた位置）
 */
function measureLayout(score, maxPerLine, lineWidth, keyName, timeSig, clef) {
    const headWidth = (withTime) => {
        const plain = new Stave(0, 0, 400);
        const head = new Stave(0, 0, 400).addClef(clef).addKeySignature(keyName);
        if (withTime) head.addTimeSignature(timeSig);
        return head.getNoteStartX() - plain.getNoteStartX();
    };
    const needs = score.measures.map((measure) => minMeasureWidth(measure, score, clef));

    // 段に割り付ける
    const lines = [];
    let current = null;
    needs.forEach((need, m) => {
        if (current && (current.used + need > lineWidth || current.items.length >= maxPerLine)) {
            lines.push(current);
            current = null;
        }
        if (!current) {
            const head = headWidth(m === 0);
            current = { items: [], used: head, head };
        }
        current.items.push(m);
        current.used += need;
    });
    if (current) lines.push(current);

    // 幅を分ける
    const measures = [];
    lines.forEach((ln, lineIndex) => {
        const sumNeed = ln.items.reduce((sum, m) => sum + needs[m], 0);
        let target = lineWidth;
        const isLast = lineIndex === lines.length - 1;
        if (isLast && ln.items.length < maxPerLine) {
            // 最後の段は、小節が少なければ右端まで伸ばしすぎない
            target = Math.min(lineWidth, Math.max(ln.head + sumNeed, lineWidth * ln.items.length / maxPerLine));
        }
        const extra = Math.max(0, target - ln.head - sumNeed);
        let x = 0;
        ln.items.forEach((m, k) => {
            const first = k === 0;
            let width = needs[m] + (sumNeed > 0 ? extra * needs[m] / sumNeed : 0) + (first ? ln.head : 0);
            if (ln.items.length === 1) width = Math.max(width, Math.min(lineWidth, ln.head + needs[m]));
            measures[m] = { x, width, line: lineIndex, first };
            x += width;
        });
    });
    return { lineCount: lines.length, measures };
}

/** 小節の音符を詰めて並べたときに必要な幅 */
function minMeasureWidth(measure, score, clef) {
    if (!measure.notes.length) return EMPTY_MEASURE_WIDTH;
    try {
        const staveNotes = measure.notes.map((note) => buildStaveNote(note, false, clef));
        addAccidentals(measure.notes, staveNotes, score.keySharps);
        buildTuplets(measure.notes, staveNotes);
        const voice = new Voice({ numBeats: score.time.beats, beatValue: score.time.beatType })
            .setMode(Voice.Mode.SOFT)
            .addTickables(staveNotes);
        const min = new Formatter().joinVoices([voice]).preCalculateMinTotalWidth([voice]);
        return min * 1.2 + MEASURE_PADDING;
    } catch {
        return measure.notes.length * 22 + MEASURE_PADDING;   // 測れないときの目安
    }
}

/** 音符1つ → VexFlow の StaveNote（clef：'treble' か 'bass'） */
function buildStaveNote(note, selected, clef = 'treble') {
    const staveNote = note.rest
        ? new StaveNote({ keys: [clef === 'bass' ? 'd/3' : 'b/4'], duration: note.dur + 'r', dots: note.dots || 0, clef })
        : new StaveNote({
            keys: [`${note.pitch.step.toLowerCase()}/${note.pitch.octave}`],
            duration: note.dur,
            dots: note.dots || 0,
            autoStem: true,
            clef,
        });
    if (note.dots) Dot.buildAndAttach([staveNote], { all: true });
    if (selected) {
        staveNote.setStyle({ fillStyle: COLOR_SELECTED, strokeStyle: COLOR_SELECTED });
    }
    return staveNote;
}

/**
 * 臨時記号を付ける。調号と、同じ小節で前に付いた臨時記号から、
 * 書かなくても分かる音には付けない。
 */
function addAccidentals(notes, staveNotes, keySharps) {
    const current = new Map();  // "B4" → いま効いている変化
    notes.forEach((note, i) => {
        if (note.rest) return;
        const { step, alter, octave } = note.pitch;
        const id = step + octave;
        const now = current.has(id) ? current.get(id) : keyAlter(step, keySharps);
        const prevTied = i > 0 && notes[i - 1].tie && !notes[i - 1].rest
            && notes[i - 1].pitch.step === step && notes[i - 1].pitch.octave === octave;
        if (alter !== now && !prevTied) {
            const symbol = ACCIDENTAL_SYMBOL[String(alter)];
            if (symbol) staveNotes[i].addModifier(new Accidental(symbol), 0);
        }
        current.set(id, alter);
    });
}

/** 同じ連符のまとまりの音を集めて Tuplet を作る（小節をまたぐまとまりは、小節ごとに分ける） */
function buildTuplets(notes, staveNotes) {
    const groups = [];
    notes.forEach((note, i) => {
        if (!note.tuplet) return;
        const last = groups[groups.length - 1];
        if (last && last.id === note.tuplet && last.end === i - 1) {
            last.notes.push(staveNotes[i]);
            last.end = i;
        } else {
            groups.push({ id: note.tuplet, n: note.tupletN || 3, notes: [staveNotes[i]], end: i });
        }
    });
    return groups.map((g) => ({
        notes: g.notes,
        tuplet: new Tuplet(g.notes, {
            numNotes: g.n,
            notesOccupied: tupletOccupied(g.n),
            bracketed: g.notes.some((n) => n.isRest()) || !canBeam(g.notes),
        }),
    }));
}

/** 連桁でつなげる長さ（8分より短い）か */
function canBeam(staveNotes) {
    return staveNotes.every((n) => ['8', '16', '32'].includes(n.getDuration()));
}

/** 照合で指摘された音符を赤い点線で囲む */
function drawFlaggedNotes(ctx, flagged, hits) {
    for (const h of hits) {
        if (!flagged.get(h.m)?.has(h.i)) continue;
        ctx.save();
        ctx.rect(h.x - 5, h.y - 5, h.w + 10, h.h + 10,
            { fill: 'none', stroke: COLOR_FLAGGED_NOTE, 'stroke-width': 1.5, 'stroke-dasharray': '3,2' });
        ctx.restore();
    }
}

/** タイを描く。段をまたぐときは、段の終わりと次の段の始まりに分けて描く */
function drawTies(ctx, drawn) {
    drawn.forEach((cur, k) => {
        if (!cur.note.tie || cur.note.rest) return;
        const next = drawn[k + 1];
        if (!next || next.note.rest) return;
        const ties = cur.line === next.line
            ? [{ firstNote: cur.staveNote, lastNote: next.staveNote }]
            : [{ firstNote: cur.staveNote }, { lastNote: next.staveNote }];
        ties.forEach((t) => {
            new StaveTie({ ...t, firstIndexes: [0], lastIndexes: [0] }).setContext(ctx).draw();
        });
    });
}
