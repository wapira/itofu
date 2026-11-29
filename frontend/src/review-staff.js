import {activeReviewMeasures, reviewLevelFor} from './review-flags.js';
import {OpenSheetMusicDisplay} from 'opensheetmusicdisplay';
import {DIVISIONS} from './review-notation.js';
import {noteName, inspectScore} from './review-model.js';

/** Serial rendering prevents an older XML load from replacing the latest edit. */
export class ReviewStaff {
  constructor(container, onOpen, onLeave) {
    this.container=container;this.onOpen=onOpen;this.onLeave=onLeave;
    this.osmd=new OpenSheetMusicDisplay(container,{backend:'svg',autoResize:false,autoBeam:true,
      drawTitle:true,drawComposer:true,drawSubtitle:false,drawPartNames:false,
      newSystemFromXML:true,newSystemFromNewPageInXML:true,
      autoGenerateMultipleRestMeasuresFromRestMeasures:false});
    this.pending=null;this.running=false;this.generation=0;
  }
  async render(data,score,zoom=1) {
    const generation=++this.generation;
    return new Promise((resolve,reject)=>{
      if(this.pending)this.pending.resolve(false);
      this.pending={data,score,zoom,generation,resolve,reject};
      this.drain();
    });
  }
  clear() { this.generation++;if(this.pending)this.pending.resolve(false);this.pending=null;this.container.replaceChildren(); }
  async drain() {
    if(this.running)return;this.running=true;
    while(this.pending) {
      const task=this.pending;this.pending=null;
      try {
        await this.osmd.load(task.data.xml);
        if(task.generation!==this.generation){task.resolve(false);continue;}
        this.osmd.Zoom=task.zoom;this.osmd.render();
        const lookup=new Map(task.data.segments.map(s=>[s.measure+':'+s.offset,s.noteId]));
        const notes=new Map(task.score.notes.map(n=>[n._id,n]));
        const mapped=new Set();
        this.osmd.GraphicSheet.MeasureList.forEach((staffMeasures,measure)=>{
          for(const m of staffMeasures)for(const entry of m.staffEntries)for(const voice of entry.graphicalVoiceEntries)for(const graphical of voice.notes) {
            const offset=Math.round(graphical.sourceNote.ParentVoiceEntry.Timestamp.RealValue*4*DIVISIONS);
            const id=lookup.get(measure+':'+offset),note=notes.get(id);
            const group=graphical.getSVGGElement?.();
            if(!note||!group)continue;
            mapped.add(id);
            group.dataset.noteId=id;
            group.classList.add('editable-note');
            group.setAttribute('tabindex','0');group.setAttribute('role','button');
            group.setAttribute('aria-label',(measure+1)+'小節目・'+noteName(note.midi)+'・編集');
            group.setAttribute('aria-haspopup','dialog');
            const anchor=graphical.getNoteheadSVGs?.()[0]??group;
            group.addEventListener('pointerenter',e=>{if(e.pointerType!=='touch')this.onOpen(id,anchor,false);});
            group.addEventListener('pointerleave',()=>this.onLeave());
            group.addEventListener('click',()=>this.onOpen(id,anchor,true));
            group.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();this.onOpen(id,anchor,true);}});
          }
        });
        const problems=new Set([...activeReviewMeasures(task.score), ...inspectScore(task.score).errors.filter(e=>Number.isInteger(e.measure)).map(e=>e.measure)]);
        // Outline the whole measure, including held notes and empty measures.
        this.osmd.GraphicSheet.MeasureList.forEach((staffMeasures,measure)=>{
          if(!problems.has(measure))return;
          for(const m of staffMeasures){
            const group=m.getSVGGElement?.();if(!group)continue;
            const box=group.getBBox();
            const rect=document.createElementNS('http://www.w3.org/2000/svg','rect');
            rect.setAttribute('x',String(box.x-4));rect.setAttribute('y',String(box.y-7));
            rect.setAttribute('width',String(box.width+8));rect.setAttribute('height',String(box.height+14));
            const unverified=reviewLevelFor(task.score,measure)==='unverified'&&!inspectScore(task.score).errors.some(e=>e.measure===measure);
            rect.setAttribute('class','image-review-frame'+(unverified?' unverified':''));rect.setAttribute('rx','3');
            rect.setAttribute('aria-label',(measure+1)+(unverified?'小節目：画像の対応づけができず未検証':'小節目：不一致候補または拍数の問題を確認'));
            group.dataset.reviewMeasure=String(measure);
            group.prepend(rect);
          }
        });
        if(mapped.size!==notes.size)throw new Error('一部の音に編集位置を対応させられませんでした。テキスト編集をご利用ください。');
        task.resolve(true);
      }catch(error){if(task.generation===this.generation)this.container.replaceChildren();task.reject(error);}
    }
    this.running=false;
  }
}
