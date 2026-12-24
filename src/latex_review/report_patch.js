// Only a locally connected report may request a version-checked source transaction.
(() => {
  'use strict';
  const api=window.reviewAnnotations;
  if (!api || document.querySelector('meta[name="latex-review-readonly"]')?.content==='snapshot') return;
  const make=(tag,text,cls)=>{
    const e=document.createElement(tag);
    if (cls) e.className=cls;
    e.textContent=text || '';
    return e;
  };
  const dialog=make('dialog');
  dialog.id='source-batch'; dialog.dataset.readerPrivate='';
  dialog.setAttribute('aria-labelledby','patch-title');
  dialog.innerHTML='<header><div><h2 id="patch-title">批量源码建议</h2><p></p></div>'+
    '<button type="button" aria-label="关闭批量源码建议">×</button></header>'+
    '<div class="patch-area"><section><label><input type="checkbox" id="patch-all"> 全选可预览建议</label>'+
    '<div class="patch-list"></div></section><section class="patch-result">'+
    '<h3>合并差异</h3><p>先勾选建议，预览将写入的文件和完整差异。预览不会修改论文。</p>'+
    '<pre hidden></pre></section></div><p role="status"></p>'+
    '<footer><button id="patch-preview">预览合并差异</button><button id="patch-save" hidden>下载补丁</button>'+
    '<button id="patch-apply" disabled>确认写入源码</button></footer>';
  document.body.append(dialog);
  const get=q=>dialog.querySelector(q);
  const status=get('[role=status]'), list=get('.patch-list'), all=get('#patch-all'), close=get('header button');
  const preview=get('#patch-preview'), apply=get('#patch-apply'), save=get('#patch-save'), diff=get('pre');
  let rows=[], revision, plan, busy=false;
  const chosen=()=>rows.filter(r=>r.box.checked);
  const connected=()=>window.reviewAnnotationDelivery?.hasSourceService() && api.isReady();
  function pending() {
    const rows=[];
    for (const thread of api.getSnapshot()?.threads || []) {
      if (thread.resolved) continue;
      for (const message of thread.messages) {
        const suggestion=message.suggested_replacement;
        if (!message.deleted_at && suggestion?.status==='pending')
          rows.push({message,thread,suggestion,span:suggestion.source_span});
      }
    }
    return rows;
  }
  function reset() {
    plan=null; diff.replaceChildren(); diff.hidden=save.hidden=true; apply.disabled=true;
    get('.patch-result p').textContent='同一文件的修改将基于原文合并。写入后仍需人工复核批注。';
    const active=chosen(), eligible=rows.filter(r=>!r.box.disabled);
    all.disabled=!eligible.length;
    all.checked=!!eligible.length && active.length===eligible.length;
    all.indeterminate=!!active.length && !all.checked;
    get('header p').textContent=rows.length+' 条待处理 · 已选 '+active.length+' 条 · '+
      new Set(active.map(r=>r.span.file)).size+' 个文件';
    let overlap=false;
    for (const r of rows) {
      const conflict=r.box.checked && active.some(o=>o!==r && r.span.file===o.span.file &&
        r.span.start<o.span.end && o.span.start<r.span.end);
      r.label.classList.toggle('overlap',conflict);
      overlap ||= conflict;
    }
    preview.disabled=!connected() || !active.length || active.length>100 || overlap;
    status.textContent=!connected()?'当前未连接本机源码服务，仅可查看建议。':overlap?
      '所选建议的源码区间重叠，请取消冲突项。':active.length>100?'每次最多选择 100 条。':'';
  }
  function render() {
    revision=api.getSnapshot()?.revision;
    const viewOnly=!connected();
    get('footer').hidden=get('.patch-result').hidden=viewOnly;
    get('.patch-area').classList.toggle('patch-view-only',viewOnly);
    rows=pending(); list.replaceChildren();
    for (const r of rows) {
      const label=r.label=make('label'), box=r.box=make('input');
      const {suggestion:s,span}=r;
      box.type='checkbox'; box.onchange=reset;
      const reason=!span ? s.reason || '无法确认源码位置' :
        s.version_id!==api.getContent().version_id ? '非本轮建议，请重新定位' : '';
      box.disabled=!!reason || viewOnly;
      const body=make('span');
      body.append(make('strong',(span?.file || '位置不确定')+' · '+r.message.author.name),
        make('span',r.message.body),make('del',s.original_chunk),make('ins',s.replacement_chunk || '（删除）'));
      if (reason) body.append(make('small',reason));
      label.append(box,body); list.append(label);
    }
    if (!rows.length) list.append(make('p','没有未解决的待应用源码建议。'));
    reset();
  }
  all.onchange=()=>{for (const r of rows) if (!r.box.disabled) r.box.checked=all.checked; reset();};
  async function run(write) {
    if (busy || (write && !plan)) return;
    const items=chosen().map(r=>({thread_id:r.thread.id,message_id:r.message.id}));
    if (!items.length || !connected()) return;
    if (write && !confirm('确认将 '+items.length+' 条建议写入 '+plan.files.length+' 个源码文件？请先检查合并差异。')) return;
    busy=true; close.disabled=apply.disabled=preview.disabled=true; get('.patch-area').inert=true;
    status.textContent=write?'正在校验并写入源码…':'正在核对原文件与建议位置…';
    try {
      const result=await api.update({operation:write?'suggestions_apply':'suggestions_preview',
        expected_revision:revision,items,...(write?{preview_id:plan.preview_id}:{})});
      if (!result) {
        render(); status.textContent=document.getElementById('annotation-status').textContent;
      } else if (write) {
        render(); status.textContent='已写入 '+result.files.length+' 个文件，批注保留待复核。'+(result.rebuild?.message || '');
      } else {
        plan=result;
        get('.patch-result p').textContent='将修改 '+result.files.join('、')+'。确认写入前请检查下方差异。';
        diff.replaceChildren();
        for (const line of plan.diff.split('\n'))
          diff.append(make('span',line+'\n',line.startsWith('+')?'plus':line.startsWith('-')?'minus':''));
        diff.hidden=save.hidden=apply.disabled=preview.disabled=false;
        status.textContent='预览完成，尚未写入。';
        get('.patch-result').scrollIntoView({block:'nearest'});
      }
    } finally { busy=close.disabled=get('.patch-area').inert=false; }
  }
  preview.onclick=()=>run(false); apply.onclick=()=>run(true);
  save.onclick=()=>{
    if (!plan) return;
    const link=make('a');
    link.href=URL.createObjectURL(new Blob([plan.diff],{type:'text/x-diff;charset=utf-8'}));
    link.download='review-changes.patch'; link.click(); setTimeout(()=>URL.revokeObjectURL(link.href),1000);
  };
  close.onclick=()=>dialog.close();
  dialog.oncancel=e=>{if (busy) e.preventDefault();};
  dialog.onclose=()=>{list.replaceChildren(); diff.replaceChildren(); rows=[]; plan=null;};
  document.addEventListener('review-annotations-updated',()=>{
    if (dialog.open && !busy && revision!==api.getSnapshot()?.revision) {
      render(); status.textContent='批注已更新，请重新选择并预览。';
    }
  });
  function open() {
    window.reviewWorkspace?.collapse();
    render(); dialog.showModal();
  }
  const action=make('button','批量预览与应用源码建议','open-source-batch');
  action.type='button'; action.hidden=true;
  action.onclick=()=>{document.getElementById('review-checklist').close(); open();};
  document.querySelector('#review-checklist .checklist-batch')?.before(action);
  window.reviewPatch=Object.freeze({pending,open});
})();
