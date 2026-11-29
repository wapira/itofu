/**
 * 確認画面：バックエンドの「原本画像との照合」（verify_image）の指摘を扱う。
 *
 * 指摘（reviewIssues）は読み取った直後の楽譜の位置（小節・小節の中の何番目か、0始まり）で返ってくる。
 * 編集で小節を足したり消したりすると番号がずれるので、開いたときに各小節へ目印（_id）を付け、
 * 指摘は目印で覚えておく。_id は画面の中だけで使い、バックエンドには送らない。
 *
 * 指摘された小節（タイの相手の小節も）を編集したら「直した」とみなして印を外す。
 * 「確認した」ボタンで、直さずに外すこともできる（照合のまちがいもあるため）。
 * ここの関数は画面に触らない。
 */

/** 照合の状態 → 画面に出す言葉 */
export const STATUS_TEXT = {
    checked: '照合しました',
    partial: '一部だけ照合しました',
    unavailable: '照合できませんでした',
};

/**
 * 開いたときに呼ぶ。score の各小節に _id を付け（score を直接書き換える）、指摘を目印で覚える。
 * review：api.js の convertFile() が返す { status, summary, limits, issues }（なければ照合なし）
 * 返すもの：{ status, summary, limits, issues, originals }
 *   issues   ：[{ id, code, message, measureId, relatedId, noteIndex, dismissed }]
 *   originals：小節の目印 → 読み取った直後の音（編集したかどうかを比べるため）
 */
export function prepareReview(score, review) {
    score.measures.forEach((measure, m) => { measure._id = m; });
    const originals = new Map(score.measures.map((measure) => [measure._id, notesKey(measure)]));
    const idOf = (m) => (Number.isInteger(m) && m >= 0 && m < score.measures.length ? m : null);
    const issues = (review?.issues ?? []).map((issue, k) => ({
        id: k,
        code: issue.code ?? '',
        message: issue.message ?? '',
        measureId: idOf(issue.measure),
        relatedId: issue.relatedMeasure !== issue.measure ? idOf(issue.relatedMeasure) : null,
        noteIndex: Number.isInteger(issue.noteIndex) ? issue.noteIndex : null,
        dismissed: false,
    }));
    return {
        status: review?.status ?? null,
        summary: review?.summary ?? null,
        limits: review?.limits ?? [],
        issues,
        originals,
    };
}

function notesKey(measure) {
    return JSON.stringify(measure.notes);
}

/** 目印の小節が今何小節目か（消されていたら -1） */
function indexOf(score, id) {
    return score.measures.findIndex((measure) => measure._id === id);
}

/** 目印の小節を、読み取った直後から編集したか（消した場合も編集したとみなす） */
function edited(state, score, id) {
    if (id === null) return false;
    const m = indexOf(score, id);
    return m < 0 || notesKey(score.measures[m]) !== state.originals.get(id);
}

/**
 * 今の楽譜での指摘の一覧。
 * 返すもの：[{ ...指摘, m（今何小節目か。小節がなければ null）, resolved（直した）, active（まだ見てほしい） }]
 */
export function issueList(state, score) {
    if (!state) return [];
    return state.issues.map((issue) => {
        const m = issue.measureId === null ? null : indexOf(score, issue.measureId);
        const resolved = issue.measureId !== null
            && (edited(state, score, issue.measureId) || edited(state, score, issue.relatedId));
        return {
            ...issue,
            m: m !== null && m >= 0 ? m : null,
            resolved,
            active: !resolved && !issue.dismissed,
        };
    });
}

/**
 * 赤枠・音符の印を付ける場所。
 * 照合できなかったとき（unavailable）は全部の小節が指摘されるので、印は付けない（お知らせで伝える）。
 * 返すもの：Map（小節番号 → その小節で印を付ける音の番号の Set。小節全体の指摘は null を入れる）
 */
export function flaggedPlaces(state, score) {
    const places = new Map();
    if (!state || state.status === 'unavailable') return places;
    for (const issue of issueList(state, score)) {
        if (!issue.active || issue.m === null) continue;
        if (!places.has(issue.m)) places.set(issue.m, new Set());
        places.get(issue.m).add(issue.noteIndex);
    }
    return places;
}

/** 指摘を「確認した」（直さずに外す）にした新しい状態を返す */
export function dismissIssue(state, id) {
    return {
        ...state,
        issues: state.issues.map((issue) => (issue.id === id ? { ...issue, dismissed: true } : issue)),
    };
}
