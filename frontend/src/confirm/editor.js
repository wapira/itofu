/**
 * 確認画面：原本・五線譜・ツールバー・キー操作をまとめて動かす。
 *
 * main.js からは createConfirmScreen() で作り、open(原本のファイル, 確認画面のJSON) で開く。
 * 「これで糸譜を作る」が押されたら onSubmit(直したJSON) を呼ぶ。
 * 曲名・作曲者・テンポは五線譜の編集（元に戻すの対象）とは別に、入力欄から読んで送るときに入れる。
 */
import {
    History, addMeasureAfter, badMeasures, clampSel, deleteMeasure, deleteNote, describeNote,
    firstSel, getNote, insertAfter, isEmptyMeasureSel, moveSel, setAlter, setDuration, stepPitch,
    toggleDot, toggleRest, toggleTie,
} from './model.js';
import { renderNotation, waitForFonts } from './notation.js';
import { createOriginalView } from './original.js';
import { createPlayer } from './player.js';
import { STATUS_TEXT, dismissIssue, flaggedPlaces, issueList, prepareReview } from './review.js';

/** 数字キー → 音符の種類（MuseScore と同じ並び） */
const KEY_DURATIONS = { '2': '32', '3': '16', '4': '8', '5': 'q', '6': 'h', '7': 'w' };

export function createConfirmScreen({ root, onSubmit }) {
    const $ = (sel) => root.querySelector(sel);
    const notationEl = $('#confirm-notation');
    const notationScroll = $('#confirm-notation-scroll');
    const originalView = createOriginalView($('#confirm-original'));
    const summaryEl = $('#confirm-summary');
    const selectionEl = $('#confirm-selection');
    const errorEl = $('#confirm-error');
    const warningsEl = $('#confirm-warnings');
    const reviewEl = $('#confirm-review');
    const reviewHeadEl = $('#review-head');
    const reviewListEl = $('#review-issues');
    const submitBtn = $('#btn-confirm-submit');
    const playBtn = $('#btn-play');
    const playFromStartBtn = $('#btn-play-start');
    const metaInputs = {
        title: $('#meta-title'),
        composer: $('#meta-composer'),
        tempo: $('#meta-tempo'),
    };

    let score = null;
    let sel = null;
    let history = new History();
    let layout = null;
    let busy = false;
    let reviewState = null;   // 原本画像との照合の指摘（review.js）

    // ---------- 描く ----------

    function render({ scrollToSelection = false } = {}) {
        if (!score) return;
        layout = renderNotation(notationEl, score, sel, { flagged: flaggedPlaces(reviewState, score) });
        updateSummary();
        renderReview();
        updateSelectionInfo();
        updateButtons();
        if (scrollToSelection && layout.selectedBox) scrollIntoView(layout.selectedBox);
    }

    function updateSummary() {
        const bad = badMeasures(score);
        const count = score.measures.length;
        summaryEl.classList.toggle('has-bad', bad.length > 0);
        const empty = score.measures.map((x, m) => (x.notes.length ? -1 : m)).filter((m) => m >= 0);
        const emptyText = empty.length
            ? `${empty.map((m) => m + 1).join('・')}小節目は音を読み取れませんでした（全音符を見落とすことがあります）。`
            : '';
        summaryEl.textContent = bad.length
            ? `${count}小節を読み取りました。赤い小節（${bad.map((m) => m + 1).join('・')}小節目）は拍が合いません。${emptyText}原本と見比べて直してください。`
            : `${count}小節を読み取りました。原本と見比べて、違うところや足りない小節があれば直してください。`;
    }

    /** まだ見てほしい照合の指摘（照合できなかったときの「全体」の指摘は除く） */
    function activeImageIssues() {
        if (!reviewState || reviewState.status === 'unavailable') return [];
        return issueList(reviewState, score).filter((x) => x.active);
    }

    /** 照合の指摘の一覧を描く */
    function renderReview() {
        if (!reviewState?.status) {
            reviewEl.hidden = true;
            return;
        }
        reviewEl.hidden = false;
        const list = issueList(reviewState, score);
        const active = list.filter((x) => x.active).length;
        const status = STATUS_TEXT[reviewState.status] ?? reviewState.status;
        reviewEl.classList.toggle('has-active', active > 0);
        reviewHeadEl.textContent = reviewState.status === 'unavailable'
            ? `原本の画像との照合：${status}。印が付かないので、全部の小節を原本と見比べてください。`
            : `原本の画像との照合：${status}。` + (active
                ? `見てほしい所が${active}か所あります（赤枠・赤い点線）。直すか「確認した」を押してください。`
                : '見てほしい所は残っていません。') + '印のない所も間違っていることがあります。';
        reviewListEl.replaceChildren(...list.map((issue) => {
            const li = document.createElement('li');
            li.className = issue.resolved ? 'resolved' : issue.dismissed ? 'dismissed' : 'active';
            const text = document.createElement('span');
            text.className = 'review-message';
            text.textContent = issue.message;
            li.append(text);
            if (issue.resolved || issue.dismissed) {
                const state = document.createElement('span');
                state.className = 'review-state';
                state.textContent = issue.resolved ? '✓ 直しました' : '確認済み';
                li.append(state);
                return li;
            }
            if (issue.m !== null) {
                const show = document.createElement('button');
                show.type = 'button';
                show.className = 'tool-btn';
                show.textContent = '見る';
                show.addEventListener('click', () => {
                    stopPlaying();
                    const notes = score.measures[issue.m].notes;
                    const i = notes.length === 0 ? -1 : Math.min(issue.noteIndex ?? 0, notes.length - 1);
                    select({ m: issue.m, i });
                });
                li.append(show);
            }
            const ok = document.createElement('button');
            ok.type = 'button';
            ok.className = 'tool-btn';
            ok.textContent = '確認した';
            ok.title = '原本と見比べて、このままで正しかったとき';
            ok.addEventListener('click', () => {
                reviewState = dismissIssue(reviewState, issue.id);
                render();
            });
            li.append(ok);
            return li;
        }));
    }

    function updateSelectionInfo() {
        const note = getNote(score, sel);
        if (note) selectionEl.textContent = `${sel.m + 1}小節目・${sel.i + 1}つ目：${describeNote(note)}`;
        else if (isEmptyMeasureSel(score, sel)) selectionEl.textContent = `${sel.m + 1}小節目（音がありません）：「＋ 足す」で音を入れられます`;
        else selectionEl.textContent = '音符をクリックして選んでください';
    }

    function updateButtons() {
        const note = getNote(score, sel);
        const emptyMeasure = isEmptyMeasureSel(score, sel);
        root.querySelectorAll('[data-op]').forEach((btn) => {
            const op = btn.dataset.op;
            let disabled = !note;
            if (op === 'undo') disabled = !history.canUndo;
            if (op === 'redo') disabled = !history.canRedo;
            if (op === 'insert') disabled = !note && !emptyMeasure;
            if (op === 'addMeasure') disabled = !sel;
            if (op === 'deleteMeasure') disabled = !sel || score.measures.length <= 1;
            if (note?.rest && ['up', 'down', 'sharp', 'flat', 'natural', 'tie'].includes(op)) disabled = true;
            btn.disabled = disabled;
            // 今の音に当てはまるボタンを押した見た目にする
            let pressed = false;
            if (note) {
                if (btn.dataset.dur) pressed = note.dur === btn.dataset.dur;
                if (op === 'dot') pressed = !!note.dots;
                if (op === 'rest') pressed = !!note.rest;
                if (op === 'tie') pressed = !!note.tie;
                if (op === 'sharp') pressed = note.pitch?.alter === 1;
                if (op === 'flat') pressed = note.pitch?.alter === -1;
            }
            btn.classList.toggle('pressed', pressed);
        });
    }

    function scrollIntoView(box) {
        const top = box.y - 30;
        const bottom = box.y + box.h + 30;
        if (top < notationScroll.scrollTop) notationScroll.scrollTop = top;
        else if (bottom > notationScroll.scrollTop + notationScroll.clientHeight) {
            notationScroll.scrollTop = bottom - notationScroll.clientHeight;
        }
    }

    // ---------- 再生 ----------

    // 鳴っている音符を選んだ状態にして目で追えるようにする（止めたら、そこを直せる）
    const player = createPlayer({
        onPosition: (pos) => {
            sel = pos;
            render({ scrollToSelection: true });
        },
        onEnd: () => updatePlayButtons(),
    });

    function updatePlayButtons() {
        const playing = player.playing;
        playBtn.textContent = playing ? '■ 停止' : '▶ 選んだ音から再生';
        playBtn.classList.toggle('pressed', playing);
        playFromStartBtn.disabled = playing;
    }

    /** テンポの入力欄の値（読めないときは80） */
    function currentTempo() {
        const tempo = Number(metaInputs.tempo.value);
        return tempo >= 1 && tempo <= 400 ? tempo : 80;
    }

    /** 再生・停止を切り替える。fromStart なら曲の頭から、そうでなければ選んでいる音から */
    function togglePlay({ fromStart = false } = {}) {
        if (player.playing) {
            player.stop();
        } else {
            player.play(score, { tempo: currentTempo(), from: fromStart ? null : sel });
        }
        updatePlayButtons();
    }

    function stopPlaying() {
        if (player.playing) player.stop();
        updatePlayButtons();
    }

    // ---------- 編集 ----------

    /** 編集を1つ行う。fn は { score, sel } を返す */
    function edit(fn) {
        if (!sel) return;
        stopPlaying();   // 古い楽譜のまま鳴り続けないように
        const result = fn(score, sel);
        if (result.score === score) return;
        history.push({ score, sel });
        score = result.score;
        sel = clampSel(score, result.sel ?? sel);
        render({ scrollToSelection: true });
    }

    const keep = (f) => (s, p) => ({ score: f(s, p) });

    const OPS = {
        up: keep((s, p) => stepPitch(s, p, 1)),
        down: keep((s, p) => stepPitch(s, p, -1)),
        sharp: keep((s, p) => setAlter(s, p, getNote(s, p).pitch?.alter === 1 ? 0 : 1)),
        flat: keep((s, p) => setAlter(s, p, getNote(s, p).pitch?.alter === -1 ? 0 : -1)),
        natural: keep((s, p) => setAlter(s, p, 0)),
        dot: keep(toggleDot),
        rest: keep(toggleRest),
        tie: keep(toggleTie),
        insert: insertAfter,
        delete: deleteNote,
        addMeasure: addMeasureAfter,
        deleteMeasure,
    };

    function runOp(op, btn) {
        if (op === 'undo') return undo();
        if (op === 'redo') return redo();
        if (op === 'dur') return edit(keep((s, p) => setDuration(s, p, btn.dataset.dur)));
        if (OPS[op]) edit(OPS[op]);
    }

    function undo() {
        stopPlaying();
        const prev = history.undo({ score, sel });
        if (!prev) return;
        ({ score, sel } = prev);
        render({ scrollToSelection: true });
    }

    function redo() {
        stopPlaying();
        const next = history.redo({ score, sel });
        if (!next) return;
        ({ score, sel } = next);
        render({ scrollToSelection: true });
    }

    function select(next) {
        sel = next;
        render({ scrollToSelection: true });
    }

    // ---------- イベント ----------

    root.querySelectorAll('[data-op]').forEach((btn) => {
        btn.addEventListener('click', () => runOp(btn.dataset.op, btn));
    });
    playBtn.addEventListener('click', () => togglePlay());
    playFromStartBtn.addEventListener('click', () => togglePlay({ fromStart: true }));
    $('#btn-zoom-in').addEventListener('click', () => originalView.zoomIn());
    $('#btn-zoom-out').addEventListener('click', () => originalView.zoomOut());

    notationEl.addEventListener('click', (e) => {
        if (!layout) return;
        const rect = notationEl.getBoundingClientRect();
        const hit = layout.hitTest(e.clientX - rect.left, e.clientY - rect.top);
        if (hit) {
            stopPlaying();
            select(hit);
        }
    });

    document.addEventListener('keydown', (e) => {
        if (root.hidden || !score || busy) return;
        if (e.target instanceof Element && e.target.closest('input, textarea, select')) return;
        const ctrl = e.ctrlKey || e.metaKey;
        let handled = true;
        if (ctrl && e.key.toLowerCase() === 'z' && !e.shiftKey) undo();
        else if (ctrl && (e.key.toLowerCase() === 'y' || (e.key.toLowerCase() === 'z' && e.shiftKey))) redo();
        else if (ctrl || e.altKey) handled = false;
        else if (e.key === ' ') togglePlay();
        else if (e.key === 'ArrowRight') select(moveSel(score, sel, 1));
        else if (e.key === 'ArrowLeft') select(moveSel(score, sel, -1));
        else if (e.key === 'ArrowUp') edit(OPS.up);
        else if (e.key === 'ArrowDown') edit(OPS.down);
        else if (KEY_DURATIONS[e.key]) edit(keep((s, p) => setDuration(s, p, KEY_DURATIONS[e.key])));
        else if (e.key === '.') edit(OPS.dot);
        else if (e.key === '0') edit(OPS.rest);
        else if (e.key.toLowerCase() === 't') edit(OPS.tie);
        else if (e.key === 'Delete' || e.key === 'Backspace') edit(OPS.delete);
        else handled = false;
        if (handled) e.preventDefault();
    });

    // 幅が変わったら描き直す（1段の小節数・音符の間隔が変わるため）
    let resizeTimer = 0;
    let lastWidth = 0;
    new ResizeObserver(() => {
        const w = notationEl.clientWidth;
        if (!score || w === lastWidth) return;
        lastWidth = w;
        clearTimeout(resizeTimer);
        resizeTimer = setTimeout(() => render(), 120);
    }).observe(notationEl);

    submitBtn.addEventListener('click', async () => {
        const tempo = Number(metaInputs.tempo.value);
        if (!Number.isInteger(tempo) || tempo < 1 || tempo > 400) {
            errorEl.textContent = 'テンポは1〜400の整数で入れてください。';
            errorEl.hidden = false;
            metaInputs.tempo.focus();
            return;
        }
        stopPlaying();
        const bad = badMeasures(score);
        if (bad.length && !window.confirm(
            `${bad.map((m) => m + 1).join('・')}小節目は拍が合っていません。このまま糸譜を作りますか？`)) return;
        const imageIssues = activeImageIssues();
        if (imageIssues.length && !window.confirm(
            `原本の画像との照合で、まだ見ていない所が${imageIssues.length}か所あります。このまま糸譜を作りますか？`)) return;
        errorEl.hidden = true;
        busy = true;
        submitBtn.disabled = true;
        const label = submitBtn.textContent;
        submitBtn.textContent = '糸譜を作っています…';
        try {
            const { suspiciousMeasures, ...data } = score;
            await onSubmit({
                ...data,
                title: metaInputs.title.value.trim(),
                composer: metaInputs.composer.value.trim(),
                tempo,
            });
        } catch (err) {
            errorEl.textContent = err.message || '糸譜を作れませんでした。';
            errorEl.hidden = false;
        } finally {
            busy = false;
            submitBtn.disabled = false;
            submitBtn.textContent = label;
        }
    });

    // ---------- 曲の情報 ----------

    function showMeta(data, missingFields) {
        metaInputs.title.value = data.title ?? '';
        metaInputs.composer.value = data.composer ?? '';
        metaInputs.tempo.value = data.tempo ?? 80;
        root.querySelectorAll('.meta-field').forEach((label) => {
            const missing = missingFields.includes(label.dataset.field);
            label.classList.toggle('missing', missing);
            label.title = missing ? '読み取れませんでした。原本を見て入れてください' : '';
        });
    }
    Object.values(metaInputs).forEach((input) => {
        // 入れ直したら「読み取れなかった」の印を外す
        input.addEventListener('input', () => input.closest('.meta-field').classList.remove('missing'));
    });

    // ---------- 開く ----------

    return {
        /**
         * 原本のファイルと確認画面のJSONで開く。画面を表示してから呼ぶ（幅を測るため）。
         * warnings：読み取りの注意（そのまま並べて出す）、missingFields：読み取れなかった曲の情報（title / composer / tempo）
         * review：原本画像との照合の結果（api.js の convertFile() の review。なければ照合なし）
         */
        async open(file, data, { warnings = [], missingFields = [], review = null } = {}) {
            stopPlaying();
            score = structuredClone(data);
            reviewState = prepareReview(score, review);   // 小節に目印を付け、照合の指摘を覚える
            showMeta(data, missingFields);
            warningsEl.replaceChildren(...warnings.map((w) => {
                const li = document.createElement('li');
                li.textContent = w;
                return li;
            }));
            warningsEl.hidden = warnings.length === 0;
            history = new History();
            sel = firstSel(score);
            errorEl.hidden = true;
            notationScroll.scrollTop = 0;
            const original = originalView.show(file).catch(() => {
                $('#confirm-original').textContent = '原本を表示できませんでした。';
            });
            await waitForFonts();
            lastWidth = notationEl.clientWidth;
            render();
            await original;
        },

        /** 再生を止める（ほかの画面に移るとき） */
        stop: stopPlaying,
    };
}
