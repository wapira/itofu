import workerURL from 'pdfjs-dist/build/pdf.worker.min.mjs?url';

/** Render PDFs locally; embedded native PDF viewers are unavailable in some browsers. */
export class PDFPreview {
  constructor(container,onPage) {this.container=container;this.onPage=onPage;this.version=0;this.page=1;this.zoom=1;this.document=null;this.task=null;this.renderTask=null;}
  clear() {this.version++;this.renderTask?.cancel();this.renderTask=null;this.task?.destroy();this.task=null;this.document=null;this.container.replaceChildren();}
  async open(file) {
    this.clear();const version=this.version;
    const pdfjs=await import('pdfjs-dist');
    if(version!==this.version)return;
    pdfjs.GlobalWorkerOptions.workerSrc=workerURL;
    const data=new Uint8Array(await file.arrayBuffer());
    if(version!==this.version)return;
    this.task=pdfjs.getDocument({data,isEvalSupported:false});
    const document=await this.task.promise;
    if(version!==this.version){await document.destroy();return;}
    this.document=document;this.page=1;await this.render();
  }
  async render() {
    if(!this.document)return;
    this.renderTask?.cancel();const version=++this.version;
    const page=await this.document.getPage(this.page);
    if(version!==this.version)return;
    const width=Math.max(200,this.container.clientWidth)*this.zoom;
    const base=page.getViewport({scale:1});
    const scale=Math.min(2,window.devicePixelRatio||1);
    const viewport=page.getViewport({scale:width/base.width*scale});
    const canvas=document.createElement('canvas');
    canvas.width=Math.ceil(viewport.width);canvas.height=Math.ceil(viewport.height);
    canvas.style.width=width+'px';canvas.style.height=width*base.height/base.width+'px';
    canvas.setAttribute('aria-label','原本のPDF '+this.page+'ページ目');canvas.setAttribute('role','img');
    this.container.replaceChildren(canvas);
    this.onPage(this.page,this.document.numPages);
    const task=page.render({canvasContext:canvas.getContext('2d'),canvas,viewport});
    this.renderTask=task;
    try{await task.promise;}catch(error){if(error.name!=='RenderingCancelledException')throw error;}
  }
  async go(delta) {if(!this.document)return;this.page=Math.max(1,Math.min(this.document.numPages,this.page+delta));await this.render();}
}
