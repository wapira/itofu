import {normalizeReview, activeReviewMeasures, reviewIssuesFor, reviewMeasureCount, reviewLevelFor} from './review-flags.js';
import {PDFPreview} from './review-source.js';
import {scoreToMusicXML, readNotation} from './review-notation.js';
import {ReviewStaff} from './review-staff.js';
import {prepareScore, payload, copy, sorted, position, noteName, lengthName, inspectScore, mergeNext, splitNote, addNote} from './review-model.js';

const $ = id => document.getElementById(id);
const API = (import.meta.env.VITE_API_BASE || 'http://localhost:8000').replace(/\/$/, '');
const state = {score: null, original: null, history: [], file: null, url: null, missing: [], response: null, busy: false};
const escape = value => String(value).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const pitches = ['ド','ド♯','レ','ミ♭','ミ','ファ','ファ♯','ソ','ラ♭','ラ','シ♭','シ'];
const options = (values, selected) => values.map(([v,label]) => '<option value="'+v+'"'+(Number(v)===selected?' selected':'')+'>'+escape(label)+'</option>').join('');

function message(text) { $('status').textContent = text; }
function showError(error) { $('error').hidden = false; $('error').textContent = error.message || String(error); }
function clearError() { $('error').hidden = true; }
function invalidate() {
  $('confirmed').checked = false;
  $('conversion-result').hidden = true;
  state.response = null;
}
function busy(on) {
  state.busy = on;
  if(on)closeNote();
  $('recognize').disabled = on || !state.file;
  $('recognize').textContent = on ? '読み取り中…' : 'この原本を読み取る';
  $('source-file').disabled = on;
  $('result-file').disabled = on;
  $('editor-content').inert = on;
  $('confirmed').disabled = on || !state.score;
  updateConfirm();
}
async function request(path, body) {
  const response = await fetch(API + path, {method:'POST', body,
    ...(typeof body === 'string' ? {headers:{'Content-Type':'application/json'}} : {})});
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = Array.isArray(data.detail) ? data.detail.map(x => x.msg).join(' / ') : data.detail;
    throw new Error(detail || '処理に失敗しました。');
  }
  return data;
}
function loadResult(data) {
  const score = prepareScore(data);
  if (inspectScore(score).measures.length > 2000) throw new Error('小節数が多すぎます。');
  score._review = normalizeReview({...data, _review: data.review ?? score._review});
  score.measure_count = Math.max(score.measure_count ?? 0, reviewMeasureCount(score._review));
  score._notation = {...readNotation(data.musicxml), ...(data.notation ?? score._notation ?? {})};
  if ((data.missing_fields ?? []).includes('tempo')) score._notation.showTempo=false;
  state.score = score;
  state.original = copy(score);
  state.history = [];
  state.missing = data.missing_fields ?? [];
  $('editor-empty').hidden = true;
  $('editor-content').hidden = false;
  $('confirmed').disabled = false;
  invalidate(); render();
  message('読み取り結果を表示しました。原本と見比べて、音・休符・タイを確認してください。');
}
function changeScore(action, {reviewOnly = false} = {}) {
  closeNote();
  const before = copy(state.score);
  try { action(state.score); }
  catch (error) { state.score = before; showError(error); return; }
  if (!reviewOnly && state.score._review) state.score._review.resolvedMeasures = [];
  state.history.push(before);
  if (state.history.length > 50) state.history.shift();
  invalidate(); render();
}
function row(note) {
  const midi = Number.isInteger(note.midi) ? note.midi : 60;
  const octave = Math.floor(midi / 12) - 1;
  const sampleSplit = Math.min(1, note.beats / 2);
  return '<div class="note-row" data-note="'+escape(note._id)+'">' +
    '<p class="note-summary">'+escape(noteName(note.midi))+'・'+escape(lengthName(note.beats,state.score.beat_type))+
    '<span>'+escape(Number(note.beats.toFixed(4)))+'拍</span></p>' +
    '<div class="note-fields">' +
    '<label>種類<select data-field="rest"><option value="false"'+(!note.rest?' selected':'')+'>音符</option><option value="true"'+(note.rest?' selected':'')+'>休符</option></select></label>'+
    '<label>音名<select data-field="pitch"'+(note.rest?' disabled':'')+'>'+options(pitches.map((p,i)=>[i,p]),midi%12)+'</select></label>'+
    '<label>高さ<select data-field="octave"'+(note.rest?' disabled':'')+'>'+options(Array.from({length:11},(_,i)=>[i-1,String(i-1)]),octave)+'</select></label>'+
    '<label>開始（拍）<input data-field="offset" type="number" step="any" min="0" value="'+escape(note.offset)+'"></label>'+
    '<label>長さ（拍）<input data-field="beats" type="number" step="any" min="0.0625" max="64" value="'+escape(note.beats)+'"></label></div>'+
    '<div class="note-actions"><button data-action="merge"'+(note.rest?' disabled':'')+'>次の音とタイでつなぐ</button>'+
    '<details><summary>分割・削除</summary><div class="split-fields"><label>分割位置 <input data-split type="number" step="any" value="'+escape(sampleSplit)+'"></label><button data-action="split">音を分ける</button><button class="delete" data-action="delete">削除</button></div></details></div></div>';
}
function render() {
  const score = state.score;
  if (!score) return;
  const checks = inspectScore(score);
  $('key-fifths').value = score._notation.fifths;
  $('clef').value = score._notation.clef+':'+score._notation.clefLine;
  $('title').value = score.title;
  $('composer').value = score.composer;
  $('tempo').value = score.tempo;
  $('beats').value = score.beats;
  $('beat-type').value = score.beat_type;
  $('editor-count').textContent = checks.measures.length+'小節 / '+score.notes.filter(n=>!n.rest).length+'音 / '+score.notes.filter(n=>n.rest).length+'休符';
  const problemMeasures = new Set([...checks.errors.filter(e=>e.measure!==null).map(e=>e.measure), ...activeReviewMeasures(score)]);
  $('check-count').hidden = false;
  const unverifiedCount = [...activeReviewMeasures(score)].filter(m=>reviewLevelFor(score,m)==='unverified'&&!checks.errors.some(e=>e.measure===m)).length;
  const problemCount = problemMeasures.size-unverifiedCount;
  $('check-count').className = 'badge'+(problemCount||checks.errors.length?' problem':unverifiedCount?' unverified':'');
  $('check-count').textContent = [problemCount?problemCount+'小節を要確認':'',unverifiedCount?unverifiedCount+'小節は未検証':''].filter(Boolean).join(' / ') || (checks.errors.length?'入力内容を確認':'拍数チェック OK');
  $('recognition-info').textContent = state.missing.length ? '原譜から読み取れなかった項目：'+state.missing.map(n=>({title:'タイトル',composer:'作曲者',tempo:'テンポ'}[n]??n)).join('・')+(state.missing.includes('tempo')?'。テンポは読み取り時の仮設定です。必要に応じて編集してください。':'。必要に応じて入力してください。') : '文字情報も、原本に合っているか確認してください。';
  if (score._notation.inferred) $('recognition-info').textContent += ' 調号・音部記号の情報がないため、調号なし・ト音記号で表示しています。上の設定から変更できます。';
  const review = score._review ?? {};
  const notices = [...new Set([...(review.warnings ?? []), ...(review.issues ?? []).filter(i=>i.measure===null).map(i=>i.message)])];
  if (review.selection?.applied) notices.unshift('変換対象：先頭パートの上段。下段は糸譜に含めません。');
  $('recognition-warnings').hidden = !notices.length && !activeReviewMeasures(score).size;
  $('recognition-warnings').innerHTML = '<strong>読み取り時の注意</strong><ul>'+notices.map(text=>'<li>'+escape(text)+'</li>').join('')+'</ul>' +
    (activeReviewMeasures(score).size ? '<p>赤枠は不一致候補・拍数の問題、黄枠は対応づけができない未検証です。未検証は間違いの判定ではありません。編集しても自動では消えません。「次の要確認へ」から原本と見比べてください。</p>' : '');
  const globalErrors = checks.errors.filter(e=>e.measure===null);
  $('global-issues').hidden = !globalErrors.length;
  $('global-issues').textContent = globalErrors.map(e=>e.message).join(' ');
  $('measures').innerHTML = checks.measures.map(m => {
    const imageIssues = reviewIssuesFor(score, m.index);
    const rhythmIssues = checks.errors.filter(e=>e.measure===m.index);
    const unverified = !rhythmIssues.length && reviewLevelFor(score,m.index)==='unverified';
    const issues = [...rhythmIssues, ...imageIssues];
    return '<section class="measure'+(unverified?' unverified':issues.length?' problem':'')+'" id="measure-'+m.index+'" data-measure="'+m.index+'">'+
      '<div class="measure-header"><h3>'+(m.index+1)+'小節目</h3><span class="measure-status">'+(unverified?'未検証':issues.length?'要確認':'拍数 OK')+'</span><button data-add="'+m.index+'">音を追加</button></div>'+
      issues.map(e=>'<p class="measure-issue">'+escape(e.message)+'</p>').join('')+
      (imageIssues.length?'<button data-reviewed="'+m.index+'">原本と照合して、この小節を確認済みにする</button>':'')+
      m.held.map(n=>'<div class="held">前の小節から '+escape(noteName(n.midi))+' を伸ばしています（タイ・持続）。</div>').join('')+
      m.events.map(row).join('')+'</section>';
  }).join('');
  $('undo').disabled = !state.history.length;
  $('next-error').disabled = !problemMeasures.size;
  updateConfirm();
  scheduleNotation();
}
function updateConfirm() {
  if (!state.score) { $('convert').disabled=true; return; }
  const errors = inspectScore(state.score).errors;
  $('convert').disabled = state.busy || errors.length > 0 || !$('confirmed').checked;
  $('confirm-help').textContent = errors.length ? '拍数の不足・重なりなどを直してから確定できます。音高とタイは原本でも確認してください。' : '拍数は整っています。音高・休符・タイも原本と見比べ、確認にチェックを入れてください。';
}
function download(data, name) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));
  const a = document.createElement('a'); a.href=url; a.download=name; a.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}
function renderConverted() {
  const candidate = state.response.candidates.find(c=>c.id===$('candidate').value) ?? state.response.candidates[0];
  if (!candidate) return;
  $('candidate-info').textContent = candidate.description+' / 押し手'+candidate.oshiCount+'回 / 調弦変更'+candidate.changedStrings+'本';
  const text = item => item.rest ? (item.short?'△':'⊙') : item.repeat ? '、' : (item.oshi??'')+item.string;
  $('score-preview').innerHTML = candidate.measures.map((m,i)=>'<div class="score-measure"><span>'+(i+1)+'小節</span>'+m.map(beat=>'<div class="score-beat">'+beat.map(item=>'<span>'+escape(text(item))+'</span>').join('')+'</div>').join('')+'</div>').join('');
}

$('source-file').addEventListener('change', async event => {
  const file = event.target.files[0];
  if (!file) return;
  clearError();
  if (file.size > 25*1024*1024) { showError(new Error('原本は25MiB以下にしてください。')); return; }
  const signature = new Uint8Array(await file.slice(0,8).arrayBuffer());
  const pdf = String.fromCharCode(...signature.slice(0,5)) === '%PDF-';
  const png = signature.length===8 && [137,80,78,71,13,10,26,10].every((v,i)=>signature[i]===v);
  if (!pdf&&!png) {showError(new Error('PDFまたはPNGを選択してください。'));return;}
  if (state.url) URL.revokeObjectURL(state.url);
  state.file=file;
  state.url=URL.createObjectURL(new Blob([await file.arrayBuffer()],{type:pdf?'application/pdf':'image/png'}));
  pdfPreview.clear();
  $('pdf-navigation').hidden=!pdf;
  $('source-view').replaceChildren();
  if(pdf) {pdfPreview.zoom=1;pdfPreview.open(file).catch(showError);}
  else {const preview=document.createElement('img');preview.alt='原本の譜面';preview.src=state.url;preview.style.width='100%';$('source-view').append(preview);}
  $('zoom-control').hidden=false; $('zoom').value='100';$('zoom-value').textContent='100%';
  $('source-open').hidden=false;$('source-open').href=state.url;
  $('source-type').textContent=pdf?'PDF':'PNG';$('file-name').textContent=file.name;
  $('recognize').disabled=false;
  // 別の原本を選んだら、前の原本の認識結果を残さない。
  closeNote();clearTimeout(renderTimer);notationVersion++;staff.clear();generatedXML='';
  state.score=null;state.original=null;state.history=[];state.response=null;
  $('editor-empty').hidden=false;$('editor-content').hidden=true;$('check-count').hidden=true;
  $('confirmed').checked=false;$('confirmed').disabled=true;$('convert').disabled=true;
  $('conversion-result').hidden=true;
  message('原本を表示しました。「この原本を読み取る」を押すと認識を始めます。');
});
$('zoom').addEventListener('input',()=>{$('source-view').querySelector('img')?.style.setProperty('width',$('zoom').value+'%');$('zoom-value').textContent=$('zoom').value+'%';pdfPreview.zoom=Number($('zoom').value)/100;clearTimeout(pdfResizeTimer);pdfResizeTimer=setTimeout(()=>pdfPreview.render().catch(showError),100);});
$('recognize').addEventListener('click', async()=>{
  clearError();busy(true);message('譜面を読み取っています。原本の大きさにより数十秒かかることがあります。');
  try { const form=new FormData();form.append('file',state.file);loadResult(await request('/api/review/recognize',form)); }
  catch(error){showError(error);message('読み取りに失敗しました。原本を選び直すか、バックエンドの起動を確認してください。');}
  finally{busy(false);}
});
$('result-file').addEventListener('change',async event=>{
  const file=event.target.files[0];if(!file)return;clearError();
  try {if(file.size>10*1024*1024)throw new Error('JSONは10MiB以下にしてください。');loadResult(JSON.parse(await file.text()));}
  catch(error){showError(error);}
  finally{event.target.value='';}
});
for (const [id,field,numeric] of [['title','title',false],['composer','composer',false],['tempo','tempo',true],['beats','beats',true],['beat-type','beat_type',true]]) {
  $(id).addEventListener('change',event=>{clearError();changeScore(score=>{score[field]=numeric?Number(event.target.value):event.target.value;if(field==='tempo')score._notation.showTempo=true;});});
}
$('measures').addEventListener('change',event=>{
  const field=event.target.dataset.field;if(!field)return;
  const id=event.target.closest('[data-note]')?.dataset.note;
  const value=event.target.value;clearError();
  changeScore(score=>{
    const note=score.notes.find(n=>n._id===id);
    if(field==='rest'){note.rest=value==='true';note.midi=note.rest?null:60;}
    else if(field==='pitch')note.midi=(Math.floor(note.midi/12))*12+Number(value);
    else if(field==='octave')note.midi=(Number(value)+1)*12+(note.midi%12);
    else note[field]=Number(value);
  });
});
$('measures').addEventListener('click',event=>{
  const reviewed=event.target.closest('[data-reviewed]');
  if(reviewed){changeScore(score=>{score._review.resolvedMeasures.push(Number(reviewed.dataset.reviewed));},{reviewOnly:true});return;}
  const add=event.target.closest('[data-add]');
  if(add){changeScore(score=>{const measure=Number(add.dataset.add);const gap=inspectScore(score).measures[measure]?.gaps[0];addNote(score,measure,gap?.[0]??0,gap?Math.min(1,gap[1]-gap[0]):1);});return;}
  const button=event.target.closest('[data-action]');if(!button)return;
  const card=button.closest('[data-note]'),id=card.dataset.note;
  clearError();
  changeScore(score=>{
    if(button.dataset.action==='merge')mergeNext(score,id);
    if(button.dataset.action==='split')splitNote(score,id,Number(card.querySelector('[data-split]').value));
    if(button.dataset.action==='delete')score.notes=score.notes.filter(n=>n._id!==id);
  });
});
$('undo').addEventListener('click',()=>{if(!state.history.length)return;state.score=state.history.pop();clearError();invalidate();render();});
$('reset').addEventListener('click',()=>changeScore(()=>{state.score=copy(state.original);}));
$('download').addEventListener('click',()=>download({score:payload(state.score),notation:state.score._notation,review:state.score._review,missing_fields:state.missing.filter(f=>f!=='tempo'||!state.score._notation.showTempo)},'itofu-reviewed-score.json'));
$('next-error').addEventListener('click',()=>{
  $('text-editor').open=true;
  const boxes=[...$('measures').querySelectorAll('.measure.problem')],view=$('measures');
  const next=boxes.find(el=>el.offsetTop>view.scrollTop+view.offsetTop+10)??boxes[0];
  next?.scrollIntoView({behavior:'smooth',block:'start'});
});
$('add-measure').addEventListener('click',()=>changeScore(score=>{const count=inspectScore(score).measures.length;addNote(score,count,0,score.beats);score.notes.at(-1).rest=true;score.notes.at(-1).midi=null;}));
$('confirmed').addEventListener('change',updateConfirm);
$('convert').addEventListener('click',async()=>{
  if(!state.score||inspectScore(state.score).errors.length||!$('confirmed').checked)return;
  clearError();busy(true);message('修正したデータで調弦・糸譜を生成しています。');
  try{
    state.response=await request('/api/review/convert',JSON.stringify({score:payload(state.score),confirmed:true}));
    const select=$('candidate');select.replaceChildren();
    for(const c of state.response.candidates){const option=document.createElement('option');option.value=c.id;option.textContent=c.id+'：'+c.label;select.append(option);}
    $('conversion-result').hidden=false;renderConverted();
    message('確認・修正した内容を使って糸譜を生成しました。');
    $('conversion-result').scrollIntoView({behavior:'smooth',block:'start'});
  }catch(error){showError(error);}
  finally{busy(false);}
});
$('candidate').addEventListener('change',renderConverted);
$('download-response').addEventListener('click',()=>download(state.response,'itofu-reviewed-result.json'));
window.addEventListener('beforeunload',()=>{if(state.url)URL.revokeObjectURL(state.url);});

const popover=$('note-popover');
let activeNote=null, pinned=false, anchor=null, closeTimer, hoverTimer, lastFocus=null;
const staff=new ReviewStaff($('notation'),openNote,leaveNote);
let notationVersion=0, generatedXML='', renderTimer;
function closeNote(restore=false) {
  clearTimeout(closeTimer);clearTimeout(hoverTimer);
  popover.hidden=true;activeNote=null;pinned=false;
  $('notation').querySelectorAll('.selected-note').forEach(el=>el.classList.remove('selected-note'));
  if(restore&&lastFocus?.isConnected)lastFocus.focus();
}
function leaveNote() {
  clearTimeout(hoverTimer);
  if(!pinned)closeTimer=setTimeout(()=>closeNote(),350);
}
function placePopover() {
  if(popover.hidden||!anchor?.isConnected)return;
  const rect=anchor.getBoundingClientRect(),w=popover.offsetWidth,h=popover.offsetHeight;
  const left=Math.max(8,Math.min(window.innerWidth-w-8,rect.left-24));
  let top=rect.bottom+12;
  if(top+h>window.innerHeight-8)top=Math.max(8,rect.top-h-12);
  popover.style.left=left+'px';popover.style.top=top+'px';
}
function openNote(id,target,pin) {
  clearTimeout(closeTimer);clearTimeout(hoverTimer);
  if(state.busy)return;
  if(pinned&&id!==activeNote)return;
  if(id===activeNote&&!popover.hidden){if(pin){pinned=true;$('pop-kind').focus();}return;}
  const open=()=>{
    const note=state.score?.notes.find(n=>n._id===id);if(!note)return;
    activeNote=id;pinned=pin;anchor=target;lastFocus=target.closest('[tabindex]');
    $('pop-title').textContent=(note.measure+1)+'小節目 · '+noteName(note.midi);
    $('pop-kind').value=String(note.rest);const midi=note.midi??60;
    $('pop-pitch').innerHTML=options(pitches.map((p,i)=>[i,p]),midi%12);
    $('pop-octave').innerHTML=options(Array.from({length:11},(_,i)=>[i-1,String(i-1)]),Math.floor(midi/12)-1);
    $('pop-offset').value=note.offset;$('pop-length').value=note.beats;
    $('pop-split-at').value=Math.min(1,note.beats/2);
    $('pop-help').textContent='長さは拍単位。タイでつながる音はまとめて変更します。音の追加は「テキストで編集」からできます。';
    $('pop-error').hidden=true;togglePitch();
    $('notation').querySelectorAll('[data-note-id]').forEach(el=>el.classList.toggle('selected-note',el.dataset.noteId===id));
    popover.hidden=false;placePopover();
    if(pin)$('pop-kind').focus();
  };
  if(pin)open();else hoverTimer=setTimeout(open,160);
}
function togglePitch() {
  const rest=$('pop-kind').value==='true';
  $('pop-pitch').disabled=rest;$('pop-octave').disabled=rest;$('pop-merge').disabled=rest;
}
async function renderNotation() {
  if(!state.score)return;
  const version=++notationVersion;closeNote();
  $('notation-status').textContent='五線譜を描き直しています…';$('download-xml').disabled=true;generatedXML='';
  try {
    const score=copy(state.score),data=scoreToMusicXML(score);
    const ready=await staff.render(data,score,Number($('staff-zoom').value)/100);
    if(version!==notationVersion||!ready)return;
    generatedXML=data.xml;$('download-xml').disabled=false;
    const checks=inspectScore(score);
    $('notation-status').textContent='音符・休符にカーソルを合わせると編集できます。クリック・タップで編集画面を固定。'+(checks.errors.length||activeReviewMeasures(score).size?' 原本の上段だけを照合しています。赤枠は不一致候補・拍数の問題、黄枠は未検証です。':'');
  }catch(error){
    if(version!==notationVersion)return;
    staff.clear();$('notation-status').textContent='五線譜を表示できません：'+error.message;$('text-editor').open=true;
  }
}
function scheduleNotation() {clearTimeout(renderTimer);renderTimer=setTimeout(renderNotation,80);}
popover.addEventListener('pointerenter',()=>{clearTimeout(closeTimer);clearTimeout(hoverTimer);});
popover.addEventListener('pointerleave',()=>{if(!popover.contains(document.activeElement))leaveNote();});
popover.addEventListener('focusin',()=>{pinned=true;clearTimeout(closeTimer);});
$('pop-kind').addEventListener('change',togglePitch);
$('pop-close').addEventListener('click',()=>closeNote(true));
$('pop-cancel').addEventListener('click',()=>closeNote(true));
document.addEventListener('keydown',event=>{if(event.key==='Escape'&&!popover.hidden){event.preventDefault();closeNote(true);}});
let staffWidth=$('notation-scroll').clientWidth;
window.addEventListener('resize',()=>{const width=$('notation-scroll').clientWidth;if(width!==staffWidth){staffWidth=width;if(!pinned&&state.score)scheduleNotation();}placePopover();});
$('notation-scroll').addEventListener('scroll',()=>{if(!pinned)closeNote();else placePopover();});
window.addEventListener('scroll',placePopover,{passive:true});
function popupEdit(action) {
  clearError();
  const candidate=copy(state.score);
  try {
    action(candidate);scoreToMusicXML(candidate);
    closeNote();changeScore(()=>{state.score=candidate;});
  }catch(error){$('pop-error').textContent=error.message;$('pop-error').hidden=false;placePopover();}
}
$('note-form').addEventListener('submit',event=>{
  event.preventDefault();
  popupEdit(score=>{
    const note=score.notes.find(n=>n._id===activeNote);
    note.rest=$('pop-kind').value==='true';
    note.midi=note.rest?null:(Number($('pop-octave').value)+1)*12+Number($('pop-pitch').value);
    note.offset=Number($('pop-offset').value);note.beats=Number($('pop-length').value);
  });
});
$('pop-merge').addEventListener('click',()=>popupEdit(score=>mergeNext(score,activeNote)));
$('pop-split').addEventListener('click',()=>popupEdit(score=>splitNote(score,activeNote,Number($('pop-split-at').value))));
$('pop-delete').addEventListener('click',()=>popupEdit(score=>{score.notes=score.notes.filter(n=>n._id!==activeNote);}));
$('staff-zoom').addEventListener('input',()=>{$('staff-zoom-value').textContent=$('staff-zoom').value+'%';scheduleNotation();});
$('key-fifths').addEventListener('change',event=>changeScore(score=>{score._notation.fifths=Number(event.target.value);score._notation.inferred=false;}));
$('clef').addEventListener('change',event=>changeScore(score=>{const [clef,clefLine]=event.target.value.split(':');Object.assign(score._notation,{clef,clefLine:Number(clefLine)});}));
$('download-xml').addEventListener('click',()=>{
  if(!generatedXML)return;
  const url=URL.createObjectURL(new Blob([generatedXML],{type:'application/vnd.recordare.musicxml+xml'}));
  const a=document.createElement('a');a.href=url;a.download='itofu-reviewed.musicxml';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
});

const pdfPreview=new PDFPreview($('source-view'),(page,count)=>{
  $('pdf-page').textContent=page+' / '+count+'ページ';
  $('pdf-prev').disabled=page<=1;$('pdf-next').disabled=page>=count;
});
let pdfResizeTimer;
$('pdf-prev').addEventListener('click',()=>pdfPreview.go(-1).catch(showError));
$('pdf-next').addEventListener('click',()=>pdfPreview.go(1).catch(showError));
let sourceWidth=$('source-view').clientWidth;
new ResizeObserver(()=>{
  const width=$('source-view').clientWidth;
  if(width===sourceWidth)return;sourceWidth=width;clearTimeout(pdfResizeTimer);
  pdfResizeTimer=setTimeout(()=>pdfPreview.render().catch(showError),120);
}).observe($('source-view'));
