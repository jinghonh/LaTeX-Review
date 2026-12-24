// All reverse links are derived from private responses and stripped on HTML export.
(() => {
  'use strict';
  const {data,readonly,getChanges,getNodes,el,button,install} = window.reviewRevision;
  if (readonly) return;
  const responses=window.reviewResponses, notes=window.reviewAnnotations;
  const byId=id=>document.getElementById(id);
  const threads=()=>notes?.getSnapshot()?.threads || [];
  const category=f=>window.reviewConsistency.categories[f.group];
  const threadState=t=>t.resolved?'已解决':notes.reviewInfo(t).tagged?'已修改，待复核':'未解决';
  const threadText=t=>(t.title || t.messages.find(m=>!m.deleted_at)?.body || '批注').slice(0,90);
  function view(item) {
    byId('consistency')?.close();
    window.reviewWorkspace?.collapse();
    responses.open(item);
  }
  function field(target,item) {
    if (target.change) return [item.links,target.change.id,item.links.indexOf(target.change.id)];
    if (target.thread) return [item.threads,target.thread.id,item.threads.indexOf(target.thread.id)];
    if (target.passage) {
      const p=target.passage;
      return [item.passages,p,item.passages.findIndex(q=>q.id===p.id && q.quote===p.quote)];
    }
    const f=target.finding;
    return [item.tasks,{text:(category(f)+' · '+f.title).slice(0,500),done:false,finding:f.key,report:data.fingerprint},
      item.tasks.findIndex(t=>t.finding===f.key && t.report===data.fingerprint)];
  }
  const picker = install('link-opinion','关联审稿意见',
    '<div class="opinion-body"><input type="search" placeholder="搜索审稿人、意见或回复" aria-label="查找要关联的意见">'+
    '<p role="status"></p><div class="opinion-list"></div></div>',({dialog,get})=>{
      const query=get('input'), list=get('.opinion-list'), status=get('[role=status]');
      return target=>{
        const {change,thread,passage,finding}=target;
        get('.revision-progress').textContent=change?'修改 #'+change.number+' · '+change.section:
          thread?'批注 · '+threadText(thread):passage?'选文 · '+passage.quote.slice(0,140):'待补修改 · '+finding.title;
        query.value=''; status.textContent='';
        function render() {
          list.replaceChildren();
          const {entries,storageError}=responses.snapshot();
          if (storageError) status.textContent=storageError;
          const text=query.value.trim().toLowerCase();
          for (const entry of entries) {
            if (![responses.heading(entry),entry.text,entry.reply].join(' ').toLowerCase().includes(text)) continue;
            const [items,value,index]=field(target,entry);
            const row=el('div','','opinion-row');
            const label=el('div');
            label.append(el('strong',responses.heading(entry)+(entry.only?' · 仅回复':'')),el('p',entry.text.slice(0,180)));
            const open=button('查看回复',()=>{dialog.close(); view(entry);});
            const toggle=button(finding?(index>=0?'已添加':'添加待补'):index>=0?'解除关联':'关联',()=>{
              if (index>=0) {
                items.splice(index,1);
                if (change) delete entry.comparisons[change.id];
              } else items.push(value);
              responses.update(entry);
              status.textContent=responses.heading(entry)+(index>=0?' 已解除关联':finding?' 已添加待补修改':' 已关联');
              render();
            },'link-toggle');
            toggle.disabled=!!((finding && index>=0) || (change && entry.only));
            if (change && entry.only) toggle.title='先在回复中取消“仅回复”';
            toggle.setAttribute('aria-pressed',String(index>=0));
            row.append(label,open,toggle); list.append(row);
          }
          if (!entries.length) list.append(el('p','请先在审稿回复工作台导入或接续意见。'),
            button('打开审稿回复',()=>{dialog.close(); view();}));
          else if (!list.children.length) list.append(el('p','未找到匹配的意见'));
        }
        query.oninput=render; render();
      };
    });
  function select(id,text) {
    const node=getNodes().get('new-'+id);
    if (!node) { window.reviewNavigation.notify('请在修改后版本中选择正文。'); return; }
    picker.open({passage:{id,quote:(text || node.text || node.section).slice(0,2000),anchor:node.bookmark || ''}});
  }
  function highlight(id,quote) {
    if (!window.CSS?.highlights || !window.Highlight) return;
    // Offsets are derived again from the current unit. An ambiguous quote stays at paragraph level.
    const hits=[];
    for (const unit of notes.getContent().units) {
      if (unit.kind!=='text' || !unit.text.includes(quote) || notes.nodeId(unit)!==id) continue;
      const start=unit.text.indexOf(quote);
      if (start!==unit.text.lastIndexOf(quote)) return;
      hits.push({unit,start});
    }
    if (hits.length!==1) return;
    const {unit,start}=hits[0], root=document.querySelector(unit.selector);
    if (!root) return;
    const map=notes.coordinates(root);
    if (map.text!==unit.text) return;
    const mark=new Highlight(map.range(start,start+quote.length));
    CSS.highlights.set('response-quote',mark);
    setTimeout(()=>{if (CSS.highlights.get('response-quote')===mark) CSS.highlights.delete('response-quote');},6000);
  }
  function evidenceRows(item,box,visit,update) {
    box.replaceChildren();
    function row(list,value,label,target) {
      const line=el('div');
      const jump=button(label,()=>visit(target));
      jump.disabled=!target;
      line.append(jump,button('解除关联',()=>{list.splice(list.indexOf(value),1); update();}));
      box.append(line);
    }
    for (const passage of item.passages)
      row(item.passages,passage,'选文 · '+passage.quote+' →',{side:'new',id:passage.id,quote:passage.quote});
    for (const id of item.threads) {
      const t=threads().find(t=>t.id===id);
      row(item.threads,id,t?'批注 · '+threadState(t)+' · '+threadText(t)+' →':
        notes?.isReady()?'未找到关联批注，请检查批注备份':'正在读取批注',t && {thread:id});
    }
    box.hidden=!box.children.length;
  }
  function group(map,key,value) {
    if (!key) return;
    if (!map.has(key)) map.set(key,new Set());
    map.get(key).add(value);
  }
  function render() {
    const {entries}=responses.snapshot();
    const changes=new Map(), annotations=new Map(), quotes=new Map(), citations=new Map(), checks=new Map();
    for (const item of entries) {
      for (const id of item.links) group(changes,id,item);
      for (const id of item.threads) group(annotations,id,item);
      for (const p of item.passages) group(quotes,p.id,item);
    }
    const all=threads();
    const byThread=new Map(all.map(t=>[t.id,t]));
    for (const t of all) group(citations,notes.nodeId(t.association.anchor || t.association.container),t);
    for (const f of window.reviewConsistency.findings() || [])
      for (const {node} of f.evidence) group(checks,node.side+'-'+node.id,f);
    document.querySelectorAll('.opinion-links').forEach(n=>n.remove());
    function bar(parent,items,target) {
      const box=el('div','','opinion-links');
      box.dataset.readerPrivate='';
      if (target) box.append(button('＋ 关联审稿意见',()=>picker.open(target)));
      for (const item of items || []) {
        const b=button(responses.heading(item)+' →',()=>view(item),'linked-opinion');
        b.title='查看回复 · '+item.text.slice(0,140);
        box.append(b);
      }
      parent.append(box);
      return box;
    }
    const taskLinks=new Map();
    for (const item of entries) for (const t of item.tasks)
      if (t.report===data.fingerprint && t.finding) group(taskLinks,t.finding,item);
    for (const c of getChanges()) {
      const id=c.after?.id;
      const items=new Set([...(changes.get(c.id)||[]),...(quotes.get(id)||[])]);
      const notesHere=citations.get(id) || [];
      for (const t of notesHere) for (const entry of annotations.get(t.id) || []) items.add(entry);
      const findings=new Set([...(checks.get('new-'+id)||[]),...(checks.get('old-'+c.before?.id)||[])]);
      for (const f of findings) for (const entry of taskLinks.get(f.key) || []) items.add(entry);
      for (const parent of [byId(c.id),byId('inline-'+c.id)]) {
        if (!parent) continue;
        const box=bar(parent,items,{change:c});
        const related=new Set(notesHere);
        for (const item of items) for (const id of item.threads) if (byThread.has(id)) related.add(byThread.get(id));
        for (const t of related) {
          const b=button('批注 · '+threadState(t),()=>notes.reveal(t.id));
          b.title=threadText(t); box.append(b);
        }
        for (const f of findings) {
          const b=button('核对'+category(f),()=>window.reviewConsistency.open(f));
          b.title=f.title; box.append(b);
        }
      }
      quotes.delete(id);
    }
    for (const [id,items] of quotes) {
      const node=getNodes().get('new-'+id);
      if (node) bar(node.target,items);
    }
    for (const card of document.querySelectorAll('.annotation-card')) {
      const t=byThread.get(card.dataset.annotationThread);
      if (t) bar(card,annotations.get(t.id),{thread:t});
    }
    window.reviewNavigation.arrangeInlineChanges();
  }
  let scheduled=false;
  function schedule() {
    if (scheduled) return;
    scheduled=true;
    requestAnimationFrame(()=>{scheduled=false; render();});
  }
  for (const event of ['review-annotations-updated','review-replies-updated','review-checks-updated'])
    document.addEventListener(event,schedule);
  window.reviewLinks=Object.freeze({choose:picker.open,select,evidenceRows,highlight});
  document.dispatchEvent(new Event('review-links-ready'));
  render();
})();
