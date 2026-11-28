/**
 * 確認画面：読み取った楽譜を音で鳴らす。
 *
 * 目で1音ずつ見比べなくても、聞けば音の高さやリズムの違いに気づけるようにするため。
 * ブラウザの Web Audio API だけで鳴らす（ライブラリ・音のファイルは使わない）。
 * 音色は「弦をはじいた音」を Karplus-Strong という方法で計算して作る（箏に近い、はじいてすぐ弱くなる音）。
 *
 *   buildTimeline()：楽譜 → 「いつ・何秒・何の高さ」の予定表（画面に触らないので Node で確かめられる）
 *   createPlayer() ：予定表どおりに鳴らし、いま鳴っている音符を知らせる
 */
import { midiOf } from './adapter.js';
import { measureQuarters, noteQuarters } from './model.js';

const START_DELAY = 0.12;      // 再生ボタンを押してから鳴り始めるまで（秒）
const RELEASE = 0.06;          // 次の音の前に音を消すときの短いフェード（秒）
const MAX_RING = 4;            // 1つの音を計算する長さの上限（秒）。長い音も自然に弱くなる
const DEFAULT_TEMPO = 80;

export function midiToFrequency(midi) {
    return 440 * Math.pow(2, (midi - 69) / 12);
}

/**
 * 楽譜を、鳴らす音の予定表にする。
 *   tempo：♩=いくつ
 *   from ：ここから鳴らす { m, i }（i = -1 は空の小節の頭）。なければ曲の頭から
 * 返すもの：{
 *   events：鳴らす音 [{ start, duration, midi, frequency }]（秒。タイでつながった同じ高さの音は1つにまとめる）
 *   cursor：楽譜の音符・休符が始まる時刻 [{ time, m, i }]（再生中の音符に印を付けるため）
 *   total ：全体の長さ（秒）
 * }
 * 休符と音のない小節は、何も鳴らさずに時間だけ進める。
 */
export function buildTimeline(score, { tempo = DEFAULT_TEMPO, from = null } = {}) {
    const secPerQuarter = 60 / (tempo > 0 ? tempo : DEFAULT_TEMPO);
    const emptyQuarters = measureQuarters(score.time);

    // 曲の頭から、書いてある音符・休符を時間つきで並べる
    const written = [];
    let t = 0;
    score.measures.forEach((measure, m) => {
        if (!measure.notes.length) {
            written.push({ m, i: -1, time: t, length: emptyQuarters * secPerQuarter, note: null });
            t += emptyQuarters * secPerQuarter;
            return;
        }
        measure.notes.forEach((note, i) => {
            const length = noteQuarters(note) * secPerQuarter;
            written.push({ m, i, time: t, length, note });
            t += length;
        });
    });

    // どこから鳴らすか
    let startIndex = 0;
    if (from) {
        const k = written.findIndex((w) => w.m === from.m && (w.i === from.i || from.i === -1));
        if (k >= 0) startIndex = k;
    }
    const offset = written[startIndex]?.time ?? 0;

    const events = [];
    const cursor = [];
    let pending = null;   // タイでつながっている途中の音
    for (const w of written.slice(startIndex)) {
        const time = w.time - offset;
        cursor.push({ time, m: w.m, i: w.i });
        const note = w.note;
        if (!note || note.rest) {
            pending = null;
            continue;
        }
        const midi = midiOf(note.pitch);
        if (pending && pending.midi === midi) {
            pending.duration += w.length;          // タイ：鳴らし直さずに伸ばす
        } else {
            pending = { start: time, duration: w.length, midi, frequency: midiToFrequency(midi) };
            events.push(pending);
        }
        if (!note.tie) pending = null;
    }
    return { events, cursor, total: t - offset };
}

/**
 * 弦をはじいた音を計算する（Karplus-Strong）。
 * 雑音を「1周期ぶんの長さ」の輪に入れ、隣どうしを平均しながら回すと、
 * 高い成分から先に消えていき、はじいた弦のような音になる。
 */
function pluckBuffer(ctx, frequency, seconds) {
    const rate = ctx.sampleRate;
    const length = Math.ceil(rate * Math.min(seconds, MAX_RING));
    const buffer = ctx.createBuffer(1, length, rate);
    const out = buffer.getChannelData(0);
    const period = Math.max(2, Math.round(rate / frequency));
    const ring = new Float32Array(period);
    // はじいた瞬間：少しなめらかにした雑音（硬すぎない音にする）
    let prev = 0;
    for (let k = 0; k < period; k++) {
        const noise = Math.random() * 2 - 1;
        prev = prev * 0.5 + noise * 0.5;
        ring[k] = prev;
    }
    // 低い音ほどゆっくり弱くなる
    const decay = frequency < 300 ? 0.998 : frequency < 600 ? 0.996 : 0.993;
    let idx = 0;
    for (let n = 0; n < length; n++) {
        const next = (idx + 1) % period;
        const value = ring[idx];
        out[n] = value;
        ring[idx] = (value + ring[next]) * 0.5 * decay;
        idx = next;
    }
    return buffer;
}

/**
 * 鳴らす係を作る。
 *   onPosition({ m, i })：鳴っている音符が変わったとき
 *   onEnd()             ：最後まで鳴ったとき・止めたとき
 * 返すもの：{ play(score, options), stop(), get playing }
 * 音はユーザーがボタンを押したときからしか鳴らせない（ブラウザの決まり）ので、
 * play() はボタン・キーの操作の中で呼ぶ。
 */
export function createPlayer({ onPosition = () => {}, onEnd = () => {} } = {}) {
    let ctx = null;
    let master = null;
    let sources = [];
    let ticker = 0;
    let endTimer = 0;
    let playing = false;

    function ensureContext() {
        if (!ctx) {
            ctx = new AudioContext();
            const compressor = ctx.createDynamicsCompressor();   // 音が重なっても割れないように
            master = ctx.createGain();
            master.gain.value = 0.7;
            master.connect(compressor);
            compressor.connect(ctx.destination);
        }
        if (ctx.state === 'suspended') ctx.resume();
        return ctx;
    }

    function stop({ silent = false } = {}) {
        const wasPlaying = playing;
        playing = false;
        clearInterval(ticker);
        clearTimeout(endTimer);
        const now = ctx ? ctx.currentTime : 0;
        for (const { source, gain } of sources) {
            try {
                gain.gain.cancelScheduledValues(now);
                gain.gain.setTargetAtTime(0, now, 0.02);
                source.stop(now + 0.1);
            } catch { /* もう止まっている */ }
        }
        sources = [];
        if (wasPlaying && !silent) onEnd();
    }

    function play(score, options = {}) {
        stop({ silent: true });
        const { events, cursor, total } = buildTimeline(score, options);
        if (!cursor.length) return;
        const audio = ensureContext();
        const t0 = audio.currentTime + START_DELAY;
        const cache = new Map();
        for (const e of events) {
            const key = `${e.midi}:${Math.min(e.duration, MAX_RING).toFixed(2)}`;
            if (!cache.has(key)) cache.set(key, pluckBuffer(audio, e.frequency, e.duration + RELEASE));
            const source = audio.createBufferSource();
            source.buffer = cache.get(key);
            const gain = audio.createGain();
            const start = t0 + e.start;
            const end = start + e.duration;
            gain.gain.setValueAtTime(0.9, start);
            gain.gain.setValueAtTime(0.9, Math.max(start, end - RELEASE));
            gain.gain.linearRampToValueAtTime(0, end);
            source.connect(gain);
            gain.connect(master);
            source.start(start);
            source.stop(end + 0.02);
            sources.push({ source, gain });
        }
        playing = true;

        // いま鳴っている音符を知らせる（音の時計 audio.currentTime を見て、40ミリ秒ごとに確かめる。
        // requestAnimationFrame は画面が隠れていると止まるので使わない）
        let last = -1;
        ticker = setInterval(() => {
            if (!playing) return;
            const elapsed = audio.currentTime - t0;
            let k = last;
            while (k + 1 < cursor.length && cursor[k + 1].time <= elapsed + 1e-3) k++;
            if (k !== last && k >= 0) {
                last = k;
                onPosition({ m: cursor[k].m, i: cursor[k].i });
            }
        }, 40);
        endTimer = setTimeout(() => stop(), (START_DELAY + total + 0.15) * 1000);
    }

    return {
        play,
        stop: () => stop(),
        get playing() { return playing; },
    };
}
