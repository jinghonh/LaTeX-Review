(function(deferredURL){
  'use strict';
  window.MathJax={loader:{load:['[tex]/boldsymbol']},startup:{typeset:false},tex:{packages:{'[+]':['ams','newcommand','boldsymbol']}}};
  const status=document.getElementById('math-status'),states=new WeakMap();
  let engine=false,failed=false,running=null,errors=0;
  window.reviewRenderDiagnostics=[];
  const pause=()=>new Promise(resolve=>setTimeout(resolve,0));
  function source(node){if(!node.querySelector('mjx-container,img')&&!node.dataset.renderError)return node.textContent;return node.dataset.reviewMathSource||node.dataset.annotationMathSource||node.dataset.annotationLatex||node.textContent;}
  function unavailable(node,reason){
    const original=source(node);node.dataset.reviewMathSource=original;
    if(node.dataset.fallbackSrc){const image=document.createElement('img');image.src=node.dataset.fallbackSrc;image.alt='公式预览';image.className='compiled-fragment';node.replaceChildren(image);}
    else {node.textContent=original;node.classList.add('preview-unavailable');node.title='此处暂无法预览；保留公式原文。';}
    node.style.visibility='visible';node.dataset.renderError=String(reason);
    window.reviewRenderDiagnostics.push({kind:'math',reason:String(reason)});
  }
  // tex2chtml only returns DOM; CSS for newly used structures (e.g. \tag tables) needs a stylesheet update.
  function refreshStyles(){const doc=window.MathJax?.startup?.document;if(!doc?.updateDocument)return;try{doc.clear?.();doc.updateDocument();}catch(error){window.reviewRenderDiagnostics.push({kind:'math-style',reason:String(error.message||error)});}}
  const lazy=document.body.classList?.contains('live-view') &&
    document.querySelectorAll('.math-tex').length>120 && typeof IntersectionObserver!=='undefined';
  const eligible=new WeakSet(), urgent=new WeakSet();
  let flushAll=false, settleTimer=0;
  const viewport=lazy && new IntersectionObserver(entries=>{
    for(const entry of entries){
      if(entry.isIntersecting)eligible.add(entry.target);
      else eligible.delete(entry.target);
    }
    if(!settleTimer && entries.some(entry=>entry.isIntersecting))drain();
  },{rootMargin:'1200px 0px'});
  if(lazy){
    let lastTime=-Infinity,lastY=window.scrollY;
    window.addEventListener('scroll',()=>{
      if(flushAll||failed)return;
      const now=performance.now(),elapsed=now-lastTime;
      // Only defer a burst of fast moves. A single jump remains immediate.
      const fast=elapsed<130 && Math.abs(window.scrollY-lastY)>elapsed*1.6;
      lastTime=now;lastY=window.scrollY;
      if(!fast)return;
      clearTimeout(settleTimer);
      settleTimer=setTimeout(()=>{settleTimer=0;drain();},160);
    },{passive:true});
  }
  function requested(node){
    return !lazy||flushAll||failed||urgent.has(node)||(!settleTimer&&eligible.has(node));
  }
  function pending(all=false){
    const nodes=[];
    for(const node of document.querySelectorAll('.math-tex')){
      if(states.has(node)||node.querySelector('mjx-container'))continue;
      if(all||requested(node))nodes.push(node);
      else viewport.observe(node);
    }
    return nodes;
  }
  function update(){status.dataset.state=failed?'failed':errors?'partial':'ready';status.textContent=failed?'在线公式排版不可用；保留公式原文。':errors?'部分公式暂无法预览；保留公式原文。':(lazy&&pending(true).length?'可见公式排版完成，滚动时继续排版。':'公式排版完成。');window.dispatchEvent(new Event('review-math-ready'));}
  async function drain(){
    if(running)return running;
    if(!engine&&!failed)return;
    running=(async()=>{
      await Promise.resolve();
      status.dataset.state='rendering';status.textContent='公式正在分批排版。';
      let nodes=pending(),index=0;
      while(index<nodes.length){
        const start=performance.now();let count=0;
        while(index<nodes.length){
          const node=nodes[index++];
          if(!node.isConnected||states.has(node)||!requested(node))continue;
          if(viewport)viewport.unobserve(node);
          const latex=source(node),before=node.textContent;node.dataset.reviewMathSource=latex;states.set(node,'running');
          try{
            if(failed)throw Error('公式引擎不可用');
            const rendered=await MathJax.tex2chtmlPromise(latex,{display:node.dataset.display==='true'});
            if(rendered.querySelector('mjx-merror,[data-mjx-error],mtext[mathcolor="red"],mjx-mtext[style*="color: red"]'))throw Error('公式语法或命令不受支持');
            if(node.isConnected&&node.textContent!==before){states.delete(node);delete node.dataset.reviewMathSource;continue;}
            if(node.isConnected){node.replaceChildren(rendered);node.style.visibility='visible';node.classList.remove('preview-unavailable');delete node.dataset.renderError;}
          }catch(error){errors++;if(node.isConnected)unavailable(node,error.message||error);}
          states.set(node,'done');
          if(++count>=(failed?64:24)||performance.now()-start>=12)break;
        }
        if(engine&&!failed)refreshStyles();
        await pause();if(index>=nodes.length){nodes=pending();index=0;}
      }
      update();
    })().finally(()=>{running=null;});
    return running;
  }
  let timer,preload,resolveDependency;
  const dependency=new Promise(resolve=>{resolveDependency=resolve;});
  function dependencyFailed(){
    if(engine||failed)return;
    failed=true;clearTimeout(timer);resolveDependency();drain();
  }
  window.mathDependencyFailed=dependencyFailed;
  window.mathDependencyReady=function(){
    if(!window.MathJax?.startup?.promise){dependencyFailed();return;}
    MathJax.startup.promise.then(()=>{
      if(failed)return;
      if(!MathJax.tex2chtmlPromise){dependencyFailed();return;}
      clearTimeout(timer);engine=true;resolveDependency();drain();
    },dependencyFailed);
  };
  function ensureEngine(){
    if(deferredURL&&!timer&&!engine&&!failed){
      preload?.disconnect();
      timer=setTimeout(dependencyFailed,10000);
      status.dataset.state='loading';status.textContent='正在加载在线公式排版。';
      const script=document.createElement('script');
      script.dataset.reviewMathLoader='';
      script.src=deferredURL;
      script.onload=window.mathDependencyReady;script.onerror=dependencyFailed;
      document.head.append(script);
    }
    return dependency;
  }
  function enqueue(){
    if(!deferredURL||timer||engine||failed)return drain();
    const nodes=document.querySelectorAll('.math-tex');
    if(!nodes.length)return;
    if(!preload||flushAll)return ensureEngine();
    for(const node of nodes)preload.observe(node);
  }
  if(deferredURL){
    status.dataset.state='ready';status.textContent='接近公式时自动加载排版。';
    if(typeof IntersectionObserver!=='undefined'){
      preload=new IntersectionObserver(entries=>{
        if(entries.some(entry=>entry.isIntersecting))ensureEngine();
      },{rootMargin:'1500px 0px'});
    }
    enqueue();
  }else timer=setTimeout(dependencyFailed,10000);
  // All source nodes stay in the DOM. Search, selection and browser find remain available.
  const observer=new MutationObserver(records=>{
    let changed=false;
    for(const record of records){
      const node=(record.target.nodeType===1?record.target:record.target.parentElement)?.closest('.math-tex');
      if(node&&states.get(node)==='done'&&!node.querySelector('mjx-container,img')&&node.textContent!==node.dataset.reviewMathSource){states.delete(node);delete node.dataset.reviewMathSource;delete node.dataset.renderError;changed=true;}
      for(const added of record.addedNodes||[]){if(added.nodeType===1&&(added.matches('.math-tex')||added.querySelector('.math-tex')))changed=true;}
    }
    if(changed&&!running)enqueue();
  });
  observer.observe(document.body,{childList:true,subtree:true,characterData:true});
  async function complete(){
    if(deferredURL&&!timer&&!document.querySelector('.math-tex'))return {failed,errors,total:0};
    await ensureEngine();
    flushAll=true;clearTimeout(settleTimer);settleTimer=0;
    if(viewport)viewport.disconnect();
    do {await drain();}while(pending(true).length);
    if(document.querySelector('.math-tex:not([data-review-math-source]):not(:has(mjx-container))'))throw Error('公式排版未完成');
    return {failed,errors,total:document.querySelectorAll('.math-tex').length};
  }
  function prioritize(root){
    if(flushAll||failed||(!lazy&&!deferredURL))return;
    let changed=false;
    const targets=root.matches('.math-tex')?[root]:root.querySelectorAll('.math-tex');
    for(const node of targets){
      if(states.has(node)||node.querySelector('mjx-container'))continue;
      urgent.add(node);changed=true;
    }
    if(changed){ensureEngine();drain();}
  }
  window.reviewMath=Object.freeze({complete,enqueue,prioritize,ensureEngine});

  // MathJax draws glyphs with CSS. Even a complete visual selection can have
  // no text, and the assistive MathML is not the author's LaTeX.
  const formulaSelector='.math-tex,[data-copy-latex]';
  const copySource=node=>node.dataset.annotationLatex??node.dataset.copyLatex??source(node);
  document.addEventListener('click',event=>{
    if(event.button!==0||event.shiftKey||event.ctrlKey||event.metaKey||event.altKey)return;
    const formula=event.target.closest?.(formulaSelector);
    if(!formula||event.target.closest('a,button')||formula.isContentEditable)return;
    const selection=getSelection();
    if(!selection.isCollapsed)return;
    // Keep the range intact if typesetting replaces the children before Copy.
    const range=document.createRange();
    range.selectNode(formula);
    selection.removeAllRanges();
    selection.addRange(range);
  },true);

  function selectedLatex(range){
    const root=range.commonAncestorContainer;
    const formula=(root.nodeType===1?root:root.parentElement)?.closest(formulaSelector);
    if(formula)return copySource(formula);
    if(!root.querySelector?.(formulaSelector))return;

    // Read only selected, visible content. Stop at each formula, including
    // when a selection starts or ends inside one of its rendered glyphs.
    let text='',separator='',hasMath=false;
    function append(value){
      if(!value)return;
      text+=(text?separator:'')+value;
      separator='';
    }
    function visit(node){
      if(!range.intersectsNode(node))return;
      if(node.nodeType===Node.TEXT_NODE){
        append(node.data.slice(node===range.startContainer?range.startOffset:0,
          node===range.endContainer?range.endOffset:undefined));
        return;
      }
      if(node.nodeType!==Node.ELEMENT_NODE||node.matches('.change-anchor,.annotation-mark,.annotation-card,.translation-item-controls'))return;
      const style=getComputedStyle(node);
      if(style.display==='none'||style.visibility==='hidden'||style.userSelect==='none')return;
      // Children of closed <details> can still have display:block and visibility:visible.
      if(style.display!=='contents'&&node.checkVisibility?.()===false)return;
      if(node.tagName==='BR'){separator='\n';return;}
      const block=['block','list-item','table-row','flex','grid'].includes(style.display);
      if(block)separator='\n';
      if(node.matches(formulaSelector)){
        append(copySource(node));
        hasMath=true;
      }else{
        for(const child of node.childNodes)visit(child);
      }
      if(block)separator='\n';
      else if(style.display==='table-cell')separator='\t';
    }
    for(const child of root.childNodes)visit(child);
    return hasMath?text:undefined;
  }
  document.addEventListener('copy',event=>{
    if(event.defaultPrevented||!event.clipboardData||event.target.isContentEditable||
       event.target.closest?.('input,textarea,select'))return;
    const selection=getSelection();
    if(selection.rangeCount!==1||selection.isCollapsed)return;
    const text=selectedLatex(selection.getRangeAt(0));
    if(!text)return;
    event.clipboardData.setData('text/plain',text);
    event.preventDefault();
  });

  const originalPrint=window.print.bind(window);
  window.print=async()=>{await complete();originalPrint();};
  document.addEventListener('keydown',event=>{if(!event.defaultPrevented&&!event.shiftKey&&!event.altKey&&(event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='p'){event.preventDefault();window.print().catch(e=>{status.textContent=e.message;});}},true);
  window.addEventListener('beforeprint',()=>{if(running||pending(true).length){status.textContent='公式排版尚未完成；未完成公式保留原文。';status.dataset.state='printing-source';const warning=document.createElement('p');warning.className='review-print-warning';warning.textContent=status.textContent;document.body.prepend(warning);}});
  window.addEventListener('afterprint',()=>document.querySelectorAll('.review-print-warning').forEach(node=>node.remove()));
})(/* deferred MathJax URL */);
