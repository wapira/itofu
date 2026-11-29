// Backend issues refer to printed MusicXML notes, not merged Score.notes.
// Keep flags at measure level until a person explicitly reviews them.
const validMeasure = value => Number.isInteger(value) && value >= 0 && value < 2000;
export function normalizeReview(data = {}) {
  const previous = data.review ?? data._review ?? {};
  const issues = data.reviewIssues ?? data.verification?.issues ?? previous.issues ?? [];
  const suspicious = data.suspiciousMeasures ?? data.verification?.suspiciousMeasures ?? previous.suspiciousMeasures ?? [];
  return {
    issues: Array.isArray(issues) ? issues.filter(x => x && typeof x.message === 'string').slice(0,10000) : [],
    suspiciousMeasures: Array.isArray(suspicious) ? [...new Set(suspicious.filter(validMeasure))] : [],
    warnings: Array.isArray(data.warnings ?? previous.warnings) ? (data.warnings ?? previous.warnings).filter(x=>typeof x==='string') : [],
    selection: data.selection ?? previous.selection ?? {},
    resolvedMeasures: Array.isArray(previous.resolvedMeasures) ? previous.resolvedMeasures.filter(validMeasure) : [],
  };
}
export function activeReviewMeasures(score) {
  const review = score._review ?? {};
  const resolved = new Set(review.resolvedMeasures ?? []);
  const measures = new Set(review.suspiciousMeasures ?? []);
  for (const issue of review.issues ?? []) {
    if (validMeasure(issue.measure)) measures.add(issue.measure);
    if (validMeasure(issue.relatedMeasure)) measures.add(issue.relatedMeasure);
  }
  return new Set([...measures].filter(m=>validMeasure(m)&&!resolved.has(m)));
}
export function reviewIssuesFor(score, measure) {
  if (!activeReviewMeasures(score).has(measure)) return [];
  const issues = (score._review?.issues ?? []).filter(i=>i.measure===measure||i.relatedMeasure===measure);
  return issues.length ? issues : [{message:'原本画像との照合が必要な小節です。'}];
}

export function reviewMeasureCount(review) {
  const indices = [...(review.suspiciousMeasures ?? [])];
  for (const issue of review.issues ?? []) indices.push(issue.measure, issue.relatedMeasure);
  return Math.max(0, ...indices.filter(validMeasure).map(m=>m+1));
}

const mismatchCodes = new Set(['pitch_mismatch','missing_tie','invalid_tie','notation_context_mismatch']);
export function reviewLevelFor(score, measure) {
  if (!activeReviewMeasures(score).has(measure)) return null;
  return reviewIssuesFor(score, measure).some(i=>mismatchCodes.has(i.code)) ? 'mismatch' : 'unverified';
}
