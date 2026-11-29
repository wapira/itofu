import test from 'node:test';
import assert from 'node:assert/strict';
import {prepareScore} from './review-model.js';
import {scoreToMusicXML,DIVISIONS} from './review-notation.js';

const note=(offset,beats,midi=60,measure=0)=>({offset,beats,midi,measure,rest:midi===null});
const score=(notes,extra={})=>prepareScore({title:'Test',composer:'',tempo:80,beats:4,beat_type:4,notes,...extra});

test('syncopated and cross-bar sustained notes retain their logical edit identity',()=>{
  const s=score([note(0,.75),note(.75,4.25)]);
  const {xml,segments}=scoreToMusicXML(s);
  const tied=segments.filter(p=>p.noteId===s.notes[1]._id);
  assert.deepEqual(tied.map(p=>[p.measure,p.offset,p.duration]),[[0,.75*DIVISIONS,.25*DIVISIONS],[0,DIVISIONS,3*DIVISIONS],[1,0,DIVISIONS]]);
  assert.equal((xml.match(/<tie type="start"/g)||[]).length,2);
  assert.equal((xml.match(/<tie type="stop"/g)||[]).length,2);
});

test('missing beats remain invisible spacers and are marked for review',()=>{
  const {xml,segments}=scoreToMusicXML(score([note(1,1)]));
  assert(xml.includes('要確認：3拍不足'));
  assert(xml.includes('print-object="no"'));
  assert.equal(segments.length,1);
});

test('overlapping events and unsupported tuplets cannot produce a misleading staff',()=>{
  assert.throws(()=>scoreToMusicXML(score([note(0,2),note(1,1)])),/重な/);
  assert.throws(()=>scoreToMusicXML(score([note(0,1/3),note(1/3,11/3)])),/未対応|対応していません/);
});

test('6/8 uses eighth-note beats, with a full measure rest',()=>{
  const {xml}=scoreToMusicXML(score([note(0,6,null)],{beats:6,beat_type:8}));
  assert(xml.includes('<rest measure="yes"/>'));
  assert(xml.includes('<duration>'+3*DIVISIONS+'</duration>'));
  assert(!xml.includes('<dot/>'));
});

test('metadata is XML escaped and a provisional tempo is not printed',()=>{
  const s=score([note(0,4)],{title:'<糸 & "譜">',composer:'A&B'});
  let {xml}=scoreToMusicXML(s);
  assert(xml.includes('&lt;糸 &amp; &quot;譜&quot;&gt;'));
  assert(xml.includes('A&amp;B'));assert(!xml.includes('<metronome>'));
  s._notation={fifths:-2,clef:'F',clefLine:4,showTempo:true};
  xml=scoreToMusicXML(s).xml;
  assert(xml.includes('<fifths>-2</fifths>'));assert(xml.includes('<sign>F</sign>'));
  assert(xml.includes('<per-minute>80</per-minute>'));
});

test('flat and sharp key spellings preserve sounding octave at B/C boundaries',()=>{
  const flat=score([note(0,4,59)]);flat._notation={fifths:-7};
  assert(scoreToMusicXML(flat).xml.includes('<step>C</step><alter>-1</alter><octave>4</octave>'));
  const sharp=score([note(0,4,60)]);sharp._notation={fifths:7};
  assert(scoreToMusicXML(sharp).xml.includes('<step>B</step><alter>1</alter><octave>3</octave>'));
});
