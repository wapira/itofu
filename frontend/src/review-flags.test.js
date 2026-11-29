import test from 'node:test';
import assert from 'node:assert/strict';
import {normalizeReview, activeReviewMeasures, reviewIssuesFor, reviewMeasureCount, reviewLevelFor} from './review-flags.js';
import {prepareScore, payload, inspectScore} from './review-model.js';

test('image issues include both ends of ties without mistaking raw noteIndex for merged indices',()=>{
  const s={_review:normalizeReview({reviewIssues:[{message:'タイ',measure:1,noteIndex:8,relatedMeasure:2}],suspiciousMeasures:[1]})};
  assert.deepEqual([...activeReviewMeasures(s)].sort(),[1,2]);
  assert.equal(reviewIssuesFor(s,2)[0].message,'タイ');
});
test('an unavailable image check can flag measures without a note-level issue',()=>{
  const s={_review:normalizeReview({verification:{suspiciousMeasures:[0,1],issues:[{measure:null,message:'照合できません'}]}})};
  assert.equal(activeReviewMeasures(s).size,2);
  assert.equal(reviewIssuesFor(s,0).length,1);
});
test('human confirmation resolves only the chosen measure and survives save/load',()=>{
  const review=normalizeReview({suspiciousMeasures:[0,1],warnings:['未検証']});
  review.resolvedMeasures=[0];
  const restored={_review:normalizeReview({review:JSON.parse(JSON.stringify(review))})};
  assert.deepEqual([...activeReviewMeasures(restored)],[1]);
  assert.deepEqual(restored._review.warnings,['未検証']);
});
test('invalid indices are discarded and legacy saved scores need no flags',()=>{
  assert.deepEqual(normalizeReview({suspiciousMeasures:[-1,null,'1',1,1,2000]}).suspiciousMeasures,[1]);
  assert.equal(activeReviewMeasures({}).size,0);
});
test('conversion payload preserves key signature, measure count, and tuplets',()=>{
  const s=prepareScore({title:'Test',composer:'',tempo:80,beats:4,beat_type:4,measure_count:2,key_sharps:-2,
    notes:[{midi:60,measure:0,offset:0,beats:1,rest:false,tuplet:1,tuplet_n:3}]});
  const data=payload(s);
  assert.equal(data.key_sharps,-2);assert.equal(data.measure_count,2);
  assert.equal(data.notes[0].tuplet_n,3);assert.equal(data.notes[0]._id,undefined);
});

test('a missed final measure stays visible and cannot vanish when flagged as reviewed',()=>{
  const review=normalizeReview({suspiciousMeasures:[19]});
  assert.equal(reviewMeasureCount(review),20);
  const s=prepareScore({title:'Test',composer:'',tempo:80,beats:4,beat_type:4,measure_count:reviewMeasureCount(review),
    notes:[{midi:60,measure:18,offset:0,beats:4,rest:false}]});
  assert.equal(inspectScore(s).measures.length,20);
  assert.deepEqual(inspectScore(s).measures[19].gaps,[[0,4]]);
  review.resolvedMeasures=[19];
  assert.equal(reviewMeasureCount(review),20);
});

test('unverified mapping is amber even for legacy all-warning responses',()=>{
  const s={_review:normalizeReview({reviewIssues:[{code:'image_note_count_mismatch',severity:'warning',measure:0,message:'数を対応付けられません'}]})};
  assert.equal(reviewLevelFor(s,0),'unverified');
});
test('a genuine pitch discrepancy remains a red mismatch candidate',()=>{
  const s={_review:normalizeReview({reviewIssues:[{code:'pitch_mismatch',severity:'warning',measure:0,message:'音高差'}]})};
  assert.equal(reviewLevelFor(s,0),'mismatch');
  s._review.resolvedMeasures=[0];assert.equal(reviewLevelFor(s,0),null);
});
test('a whole-page check failure is unverified rather than declaring all notes wrong',()=>{
  const s={_review:normalizeReview({reviewIssues:[{code:'image_check_unavailable',measure:null,message:'検査不能'}],suspiciousMeasures:[0,1,2]})};
  assert.deepEqual([0,1,2].map(m=>reviewLevelFor(s,m)),['unverified','unverified','unverified']);
});
