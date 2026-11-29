import {inspectScore, sorted, position} from './review-model.js';

export const DIVISIONS = 3840;
const xmlEscape = value => String(value).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&apos;'}[c]));
export function readNotation(xml) {
  const fallback = {fifths:0, clef:'G', clefLine:2, systemBreaks:[], showTempo:false, inferred:true};
  if (!xml) return fallback;
  const doc = new DOMParser().parseFromString(xml, 'application/xml');
  if (doc.querySelector('parsererror')) return fallback;
  const part = doc.querySelector('part');
  if (!part) return fallback;
  const fifths = Number(part.querySelector('attributes key fifths')?.textContent ?? 0);
  const clef = part.querySelector('attributes clef sign')?.textContent ?? 'G';
  const clefLine = Number(part.querySelector('attributes clef line')?.textContent ?? 2);
  return {...fallback, fifths: Number.isInteger(fifths)&&Math.abs(fifths)<=7?fifths:0,
    clef:['G','F','C'].includes(clef)?clef:'G', clefLine:clefLine>=1&&clefLine<=5?clefLine:2,
    systemBreaks:[...part.querySelectorAll(':scope > measure')].flatMap((m,i)=>m.querySelector('print[new-system="yes"], print[new-page="yes"]')?[i]:[]),
    showTempo:!!part.querySelector('sound[tempo], metronome'), inferred:false};
}
const types = [[4,'whole'],[2,'half'],[1,'quarter'],[.5,'eighth'],[.25,'16th'],[.125,'32nd'],[.0625,'64th']];
const values = types.flatMap(([q,type])=>[{ticks:q*DIVISIONS,type,dot:false},{ticks:q*1.5*DIVISIONS,type,dot:true}]).sort((a,b)=>b.ticks-a.ticks);
function ticks(value) {
  const n = Math.round(value * DIVISIONS);
  if (Math.abs(n-value*DIVISIONS)>0.01) throw new Error('この長さは五線譜表示に対応していません。テキスト編集で拍数を確認してください。');
  return n;
}
function spell(midi, fifths) {
  const flats = [['C',0],['D',-1],['D',0],['E',-1],['E',0],['F',0],['G',-1],['G',0],['A',-1],['A',0],['B',-1],['B',0]];
  const sharps = [['C',0],['C',1],['D',0],['D',1],['E',0],['F',0],['F',1],['G',0],['G',1],['A',0],['A',1],['B',0]];
  let [step,alter] = (fifths < 0 ? flats : sharps)[midi%12], octave = Math.floor(midi/12)-1;
  // Match the key's diatonic spelling, including E#/B# and Cb/Fb.
  const key = {};
  const order = fifths < 0 ? ['B','E','A','D','G','C','F'] : ['F','C','G','D','A','E','B'];
  order.slice(0,Math.abs(fifths)).forEach(s=>{key[s]=Math.sign(fifths);});
  for (const [s,pc] of Object.entries({C:0,D:2,E:4,F:5,G:7,A:9,B:11})) {
    if (key[s] && ((pc+key[s]+12)%12)===midi%12) {
      step=s;alter=key[s];octave=(midi-pc-alter)/12-1;break;
    }
  }
  return '<pitch><step>'+step+'</step>'+(alter?'<alter>'+alter+'</alter>':'')+'<octave>'+octave+'</octave></pitch>';
}

/** Recreate a monophonic staff from the editable Score. Missing beats are invisible spacers, never invented rests. */
export function scoreToMusicXML(score) {
  const checks = inspectScore(score);
  const fatal = checks.errors.find(e=>!e.message.includes('拍分が空いて'));
  if (fatal) throw new Error((fatal.measure===null?'':(fatal.measure+1)+'小節目：')+fatal.message+' テキスト編集で修正できます。');
  const notation = score._notation ?? {};
  const fifths = Number.isInteger(notation.fifths)&&Math.abs(notation.fifths)<=7?notation.fifths:0;
  const clef = ['G','F','C'].includes(notation.clef)?notation.clef:'G';
  const line = Number.isInteger(notation.clefLine)&&notation.clefLine>=1&&notation.clefLine<=5?notation.clefLine:2;
  const beatTicks = DIVISIONS*4/score.beat_type, barTicks = beatTicks*score.beats;
  const measures = checks.measures.map(()=>[]);
  const segments = [];
  const addPieces = (start,end,note) => {
    const pieces = [];
    while(start<end) {
      const measure = Math.floor(start/barTicks), offset = start%barTicks;
      const barEnd = Math.min(end,(measure+1)*barTicks);
      if (note?.rest && offset===0 && barEnd-start===barTicks) {
        pieces.push({measure,offset,duration:barTicks,type:null,wholeRest:true,note}); start=barEnd; continue;
      }
      // At a partial beat, first finish the beat so syncopations keep a readable tie.
      const partial = offset%beatTicks;
      const limit = Math.min(barEnd-start,partial?beatTicks-partial:barTicks);
      const value = values.find(v=>v.ticks<=limit);
      if (!value) throw new Error((measure+1)+'小節目：連符や細かな長さは、現在の五線譜表示では未対応です。テキスト編集で確認してください。');
      pieces.push({measure,offset,duration:value.ticks,type:value.type,dot:value.dot,note});
      start+=value.ticks;
      if (pieces.length>4096) throw new Error('音の分割数が多すぎます。');
    }
    pieces.forEach((piece,index)=>{
      piece.stop=!!note&&!note.rest&&index>0;
      piece.start=!!note&&!note.rest&&index<pieces.length-1;
      measures[piece.measure].push(piece);
      if(note) segments.push({noteId:note._id,measure:piece.measure,offset:piece.offset,duration:piece.duration});
    });
  };
  let cursor=0;
  for(const note of sorted(score)) {
    const start=ticks(position(note,score)*4/score.beat_type),end=ticks((position(note,score)+note.beats)*4/score.beat_type);
    if(start>cursor)addPieces(cursor,start,null);
    addPieces(start,end,note);cursor=end;
  }
  const total=measures.length*barTicks;
  if(cursor<total)addPieces(cursor,total,null);
  const body=measures.map((pieces,index)=>{
    const attributes=index===0?'<attributes><divisions>'+DIVISIONS+'</divisions><key><fifths>'+fifths+'</fifths></key><time><beats>'+score.beats+'</beats><beat-type>'+score.beat_type+'</beat-type></time><clef><sign>'+clef+'</sign><line>'+line+'</line></clef></attributes>':'';
    const tempo=index===0&&notation.showTempo?'<direction placement="above"><direction-type><metronome><beat-unit>quarter</beat-unit><per-minute>'+score.tempo+'</per-minute></metronome></direction-type><sound tempo="'+score.tempo+'"/></direction>':'';
    const gap=checks.measures[index].gaps;
    const warning=gap.length?'<direction placement="above"><direction-type><words color="#A93228">要確認：'+Number(gap.reduce((n,[a,b])=>n+b-a,0).toFixed(4))+'拍不足</words></direction-type></direction>':'';
    return '<measure number="'+(index+1)+'">'+(index>0&&notation.systemBreaks?.includes(index)?'<print new-system="yes"/>':'')+attributes+tempo+warning+pieces.map(p=>{
      const n=p.note,hidden=!n;
      const ties=(p.stop?'<tie type="stop"/>':'')+(p.start?'<tie type="start"/>':'');
      return '<note'+(hidden?' print-object="no" print-spacing="yes"':'')+'>'+(hidden||n.rest?'<rest'+(p.wholeRest?' measure="yes"':'')+'/>':spell(n.midi,fifths))+'<duration>'+p.duration+'</duration>'+ties+'<voice>1</voice>'+(p.type?'<type>'+p.type+'</type>':'')+(p.dot?'<dot/>':'')+((p.start||p.stop)?'<notations>'+(p.stop?'<tied type="stop"/>':'')+(p.start?'<tied type="start"/>':'')+'</notations>':'')+'</note>';
    }).join('')+(index===measures.length-1?'<barline location="right"><bar-style>light-heavy</bar-style></barline>':'')+'</measure>';
  }).join('');
  return {xml:'<?xml version="1.0" encoding="UTF-8"?>\n<score-partwise version="4.0"><work><work-title>'+xmlEscape(score.title)+'</work-title></work><identification><creator type="composer">'+xmlEscape(score.composer)+'</creator></identification><part-list><score-part id="P1"><part-name> </part-name></score-part></part-list><part id="P1">'+body+'</part></score-partwise>',segments};
}
