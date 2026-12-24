// Compose existing review queues without changing their individual counting rules.
(() => {
  'use strict';
  const {el, button, readonly} = window.reviewRevision;
  const byId = id=>document.getElementById(id);
  const toggle = byId('toggle-workspace');
  if (readonly) {
    for (const id of ['toggle-workspace','open-commands','add-place','open-places','open-preferences']) byId(id).hidden=true;
    document.querySelector('.place-actions').hidden=true;
    return;
  }
  const places = window.reviewPlaces, nav = window.reviewNavigation;
  const checklist = window.reviewChecklist, consistency = window.reviewConsistency, responses = window.reviewResponses;
  const narrow = matchMedia('(max-width:1099px)');
  const panel = el('aside');
  panel.id='review-workspace'; panel.hidden=true; panel.dataset.readerPrivate='';
  panel.setAttribute('aria-label','审阅工作台');
  panel.innerHTML = '<div class="workspace-heading"><h2>审阅工作台</h2>'+
    '<button id="desk-options" aria-label="阅读偏好" title="阅读偏好">Aa</button>'+
    '<button id="desk-close" aria-label="收起工作台" title="收起工作台">×</button></div>'+
    '<nav aria-label="工作台视图"></nav><div class="desk-scroll"></div>'+
    '<div class="desk-footer"></div><div role="separator" aria-label="调整工作台宽度" tabindex="0" '+
    'aria-orientation="vertical" aria-valuemin="280" aria-valuemax="460" class="desk-grip"></div>';
  document.body.append(panel);
  const content = panel.querySelector('.desk-scroll'), footer = panel.querySelector('.desk-footer');
  const tabs = panel.querySelector('nav'), grip = panel.querySelector('.desk-grip');
  const cards = [...document.querySelectorAll('.change-card')];
  const widthKey = 'latex-review-desk-width-v1';
  let width = 340, active='tasks', group='', cursor=null, limit=40;
  let previousRail=null, wasFocused=false;
  function layout() {
    document.body.classList.toggle('workspace-open',!panel.hidden);
    toggle.setAttribute('aria-expanded',String(!panel.hidden));
    nav.arrangeInlineChanges();
    window.reviewRecords.persist();
  }
  function setWidth(value,save=false) {
    width=Math.round(Math.max(280,Math.min(460,value)));
    document.documentElement.style.setProperty('--reader-dock',width+'px');
    grip.setAttribute('aria-valuenow',String(width));
    if (!panel.hidden) nav.arrangeInlineChanges();
    if (save) try { localStorage.setItem(widthKey,String(width)); } catch (_) { /* session width */ }
  }
  try { setWidth(Number(localStorage.getItem(widthKey)) || width); } catch (_) { setWidth(width); }
  grip.onpointerdown = e=>{ if (!e.button) grip.setPointerCapture(e.pointerId); };
  grip.onpointermove = e=>{ if (grip.hasPointerCapture(e.pointerId)) setWidth(e.clientX); };
  grip.onlostpointercapture = ()=>setWidth(width,true);
  grip.onkeydown = e=>{
    if (!['ArrowLeft','ArrowRight'].includes(e.key)) return;
    e.preventDefault(); setWidth(width+(e.key==='ArrowRight'?20:-20),true);
  };
  grip.ondblclick = ()=>setWidth(340,true);
  function close(restore=false) {
    if (panel.hidden) return;
    panel.hidden=true;
    if (restore && !narrow.matches && previousRail) {
      if (previousRail.directory) byId('toggle-changes').click();
      else window.reviewSections.restore(previousRail.sections);
    }
    previousRail=null;
    layout();
  }
  function collapse() { if (narrow.matches) close(); }
  function open(view=active) {
    if (document.body.classList.contains('focus-reading')) byId('exit-focus').click();
    if (panel.hidden) {
      previousRail={directory:document.body.classList.contains('directory-open'),sections:window.reviewSections.snapshot()};
      if (previousRail.directory) byId('close-changes').click();
      window.reviewSections.close();
      if (narrow.matches && byId('annotation-overview')) byId('annotation-overview').open=false;
      panel.hidden=false;
      layout();
    }
    active=view;
    render();
    tabs.querySelector('[aria-pressed=true]').focus({preventScroll:true});
  }
  function dismiss() { close(true); toggle.focus({preventScroll:true}); }
  toggle.onclick=()=>panel.hidden ? open() : dismiss();
  byId('open-places').onclick=()=>open('marks');
  byId('desk-close').onclick=dismiss;
  byId('desk-options').onclick=()=>byId('open-preferences').click();
  byId('focus-reading').addEventListener('click',()=>{wasFocused=!panel.hidden; close();},true);
  byId('exit-focus').addEventListener('click',()=>{if (wasFocused) open(); wasFocused=false;});
  narrow.addEventListener('change',collapse);
  document.addEventListener('keydown',e=>{
    if (e.key==='Escape' && !panel.hidden && !e.defaultPrevented && !e.target.closest('dialog') &&
        !document.querySelector('dialog[open]') && !byId('annotation-overview')?.open && (narrow.matches || panel.contains(e.target))) dismiss();
  });
  document.addEventListener('pointerdown',e=>{
    if (!panel.hidden && narrow.matches && !e.target.closest('#review-workspace,dialog,#toggle-workspace')) collapse();
  });
  const text = (value,cls='desk-hint')=>el('p',value,cls);
  const primary = (label,fn)=>button(label,fn,'desk-primary');
  function row(label,title,fn) {
    const action=button('',fn,'desk-item');
    action.append(el('span',label),el('strong',title));
    return action;
  }
  function queues() {
    const all=checklist.collect(), threads=window.reviewAnnotations?.getSnapshot()?.threads || [];
    const groups = {
      changes:{label:'变更审阅',total:cards.length,items:[]},
      notes:{label:'批注复核',total:threads.length,items:[]},
      issues:{label:'报告诊断',total:0,items:[]},
      checks:{label:'一致性检查',total:0,items:[]},
      replies:{label:'审稿回复',total:0,items:[]}
    };
    if (!window.reviewAnnotations?.isReady()) groups.notes.hint='批注尚未载入';
    for (const task of all) {
      if (task.diagnostic && task.actionable) groups.issues.total++;
      if (!task.groups.includes('all')) continue;
      const kind = task.card?'changes':task.thread?'notes':'issues';
      const visit = ()=>checklist.visit(task);
      const action = {id:task.card?.id || task.thread?.id || task.diagnostic.dataset.key,
        label:task.meta,title:task.description && task.card ? task.description : task.title,visit};
      if (kind==='issues') {
        const link = task.diagnostic.querySelector('.diagnostic-jump');
        if (link) { action.visit=()=>link.click(); action.review=visit; }
      }
      groups[kind].items.push(action);
    }
    const team=window.reviewTeamData.snapshot();
    if (team.length) {
      groups.team={label:'协作审阅',total:team.length,open:()=>window.reviewTeam.open(),
        items:team.filter(t=>t.state!=='done').map(t=>({id:t.id,title:t.title,
          label:window.reviewTeamData.describe(t),visit:()=>window.reviewTeam.open({id:t.id})}))};
    }
    const findings=consistency.findings();
    if (!findings) groups.checks.hint='尚未检查';
    else {
      groups.checks.total=findings.length;
      if (!findings.length) groups.checks.hint='已检查 · 无提示';
      for (const item of findings) if (!window.reviewRecords.checkedFindings.has(item.key)) {
        groups.checks.items.push({id:item.key,label:consistency.categories[item.group], title:item.title,
          visit:()=>consistency.open(item),
          links:item.evidence.map(({node})=>({id:node.side+'-'+node.id,label:node.section}))});
      }
    }
    const {entries,storageError,prior}=responses.snapshot();
    groups.replies.total=entries.length;
    if (prior) groups.replies.hint='可接续上轮 '+prior+' 条意见';
    else if (!entries.length) groups.replies.hint='尚未导入意见';
    if (storageError) groups.replies.hint=storageError;
    for (const item of entries) if (item.state!=='done') {
      groups.replies.items.push({id:item,label:responses.heading(item)+' · '+responses.states[item.state]+
        (item.missing.length?' · 关联失效 '+item.missing.length:''),title:item.text,visit:()=>responses.open(item),
        links:item.links.map(id=>({id,label:places.describe(id)?.caption || '关联修改'}))});
    }
    groups.checks.open=()=>consistency.open();
    groups.replies.open=()=>responses.open();
    for (const [key,g] of Object.entries(groups)) for (const action of g.items) action.group=key;
    return groups;
  }
  function perform(item,queue,fn=item.visit) {
    cursor={group:item.group,id:item.id,index:queue.indexOf(item)};
    group=item.group;
    collapse();
    if (!panel.hidden) render();
    fn();
  }
  function next(queue) {
    const found=cursor ? queue.findIndex(t=>t.group===cursor.group && t.id===cursor.id) : -1;
    const index = found>=0 ? found+1 : cursor?.index || 0;
    if (queue.length) perform(queue[index%queue.length],queue);
    else nav.notify('当前没有已载入的待办');
  }
  function tasks() {
    const groups=queues(), all=Object.values(groups);
    const queue=all.flatMap(g=>g.items), total=all.reduce((sum,g)=>sum+g.total,0);
    const summary=el('div','','desk-summary');
    const headline=el('div','','workspace-row');
    headline.append(el('strong',queue.length+' 项待办'),el('span','已处理 '+(total-queue.length)+' / '+total));
    const progress=el('progress'); progress.max=total||1; progress.value=total-queue.length;
    progress.setAttribute('aria-label','已载入事项进度');
    summary.append(headline,progress,el('small','仅统计已载入事项，同一条记录只计一次'));
    content.append(summary);
    for (const [key,g] of Object.entries(groups)) {
      const section=el('section','','desk-group');
      const hasItems=g.items.length>0, expanded=group===key && hasItems;
      const action=button('',()=>{
        if (!hasItems) return g.open?.();
        group=expanded?'':key; limit=40; render();
        content.querySelector('[data-queue="'+key+'"]').focus({preventScroll:true});
      },'desk-toggle');
      action.dataset.queue=key;
      if (hasItems) action.setAttribute('aria-expanded',String(expanded));
      action.disabled=!hasItems && !g.open;
      const count=g.hint && !g.total ? g.hint : !g.total ? '无待办' : hasItems ? '待办 '+g.items.length+' / '+g.total : '全部完成';
      action.append(el('strong',g.label),el('span',count),el('b',hasItems?(expanded?'−':'+'):g.open?'↗':''));
      section.append(action);
      if (g.hint && g.total) section.append(text(g.hint));
      if (expanded) {
        const selected=g.items.findIndex(t=>t.id===cursor?.id);
        const visible=Math.max(limit,selected+1);
        for (const item of g.items.slice(0,visible)) {
          const b=row(item.label,item.title,()=>perform(item,queue));
          if (item.id===cursor?.id) b.setAttribute('aria-current','step');
          section.append(b);
          if (item.links?.length) {
            const links=el('div','','desk-links');
            for (const link of item.links.slice(0,3)) {
              const jump=button(link.label+' ↗',()=>perform(item,queue,()=>places.visit(link.id)),'desk-mini');
              jump.title=(key==='checks'?'定位证据 · ':'定位修改 · ')+link.label;
              links.append(jump);
            }
            if (item.links.length>3) links.append(button('更多…',()=>perform(item,queue),'desk-mini'));
            section.append(links);
          }
          if (item.review) section.append(button('查看依据与核对',()=>perform(item,queue,item.review),'desk-mini'));
        }
        if (g.items.length>visible) section.append(button('加载更多',()=>{limit=visible+40; render();}));
        if (g.open) section.append(button('查看全部'+g.label+' ↗',g.open,'desk-mini'));
      }
      content.append(section);
    }
    const step=primary('继续处理下一项  →',()=>next(queue));
    step.id='desk-next'; step.disabled=!queue.length;
    footer.append(step,button('完整清单',()=>byId('open-checklist').click()),
      button('协作审阅',()=>byId('open-team').click()),button('提交前检查',()=>byId('open-preflight').click()));
  }
  function bookmarks() {
    const items=places.bookmarks();
    if (!items.length) content.append(text('点击正文或变更卡片，再添加书签。也可以在编辑时选择公式、图表和其他段落。'));
    for (const item of items) {
      const section=el('section','','desk-group');
      section.append(row(places.describe(item.id).caption,item.title,()=>places.visit(item.id)));
      if (item.note) section.append(text(item.note));
      section.append(button('编辑',()=>places.edit(item.id),'desk-mini'),
        button('删除',()=>places.remove(item.id),'desk-mini'));
      content.append(section);
    }
    footer.append(primary('＋ 添加书签',()=>places.edit()));
  }
  function history() {
    for (const item of places.history()) {
      const b=row((item.step<0?'之前':item.step>0?'之后':'当前位置')+' · '+item.label,
        places.describe(item.id)?.text || '报告开头',()=>places.go(item.step));
      if (!item.step) {b.disabled=true; b.setAttribute('aria-current','location');}
      content.append(b);
    }
    for (const [label,n,id] of [['← 后退',-1,'go-back'],['前进 →',1,'go-forward']]) {
      const b=button(label,()=>places.go(n)); b.disabled=byId(id).disabled; footer.append(b);
    }
  }
  for (const [key,label] of [['tasks','待办'],['marks','书签'],['history','阅读历史']]) {
    const b=button(label,()=>{active=key; content.scrollTop=0; render();});
    b.dataset.view=key; tabs.append(b);
  }
  function render() {
    if (panel.hidden) return;
    for (const tab of tabs.children) tab.setAttribute('aria-pressed',String(tab.dataset.view===active));
    const top=content.scrollTop;
    content.replaceChildren(); footer.replaceChildren();
    ({tasks,marks:bookmarks,history})[active]();
    content.scrollTop=top;
    content.querySelector('[aria-current]')?.scrollIntoView({block:'nearest'});
  }
  for (const event of ['review-tasks-changed','review-annotations-updated','review-places-changed'])
    document.addEventListener(event,()=>{
      if ((event==='review-places-changed') === (active!=='tasks')) render();
    });
  window.reviewWorkspace=Object.freeze({open,close,collapse,
    width:()=>panel.hidden || narrow.matches ? 0 : width,
    snapshot:()=>({open:!panel.hidden && !narrow.matches,active,group,previousRail})
  });
  const saved = window.reviewRecords.desk;
  if (['tasks','marks','history'].includes(saved?.active)) {
    active=saved.active;
    if (typeof saved.group==='string') group=saved.group;
    if (saved.open && !narrow.matches) {
      open();
      if (saved.previousRail?.sections) previousRail=saved.previousRail;
    }
  }

  // Command palette. Only offer actions available in this report.
  const palette=el('dialog','','workspace-dialog');
  palette.id='command-palette'; palette.dataset.readerPrivate='';
  palette.setAttribute('aria-label','命令面板');
  palette.innerHTML='<input type="search" placeholder="搜索命令或功能…" aria-label="搜索命令" role="combobox" '+
    'aria-controls="command-list" aria-expanded="true"><div id="command-list" role="listbox"></div>'+
    '<p class="desk-hint">↑ ↓ 选择　Enter 执行　Esc 关闭</p>';
  document.body.append(palette);
  const input=palette.querySelector('input'), list=byId('command-list');
  let commands=[],index=0;
  function catalog() {
    commands=[];
    const add=(label,run,key='')=>commands.push({label,run,key});
    function click(label,id,key) {
      const target=byId(id);
      if (target && !target.hidden && !target.disabled)
        add(label,()=>target.click(),key || window.reviewPreferences.shortcut(id));
    }
    add('打开审阅工作台',()=>open('tasks'));
    add('继续处理下一项',()=>next(Object.values(queues()).flatMap(g=>g.items)));
    click('全文搜索','open-search','Ctrl / ⌘ K');
    click('提交前检查','open-preflight');
    click('协作审阅 · 任务分配与合并','open-team');
    click('AI 辅助审阅','open-assist');
    for (const [group,label] of Object.entries({pages:'编译页对照',figure:'插图对照',table:'表格对照'}))
      add(label,()=>window.reviewInspect.open({group}));
    add('批量源码建议',()=>window.reviewPatch.open());
    click('项目备份与恢复','open-backup');
    click('阅读偏好与快捷键','open-preferences');
    click('添加书签 · 复制位置链接','add-place');
    add('查看书签',()=>open('marks'));
    add('阅读历史',()=>open('history'));
    click('阅读后退','go-back'); click('阅读前进','go-forward');
    click('打开审阅清单','open-checklist');
    add('论文一致性检查',()=>consistency.open());
    add('审稿回复工作台 · 导入与导出',()=>responses.open());
    add('跳转到未解决批注',()=>{
      const g=queues().notes;
      if (g.items.length) g.items[0].visit();
      else nav.notify(g.hint || '没有未解决批注');
    });
    click('开始审阅本轮变化','start-round');
    click('上一处变更','previous-change'); click('下一处变更','next-change');
    click('已审阅并下一处','review-next'); click('待处理并下一处','pending-next');
    click('撤销审阅状态','undo-review');
    function set(id,value) {
      const field=byId(id);
      field.value=value; field.dispatchEvent(new Event('change'));
    }
    const compare=byId('layout-mode').value==='compare';
    add(compare?'切换新稿阅读':'切换双稿对照',()=>set('layout-mode',compare?'reading':'compare'));
    const focus=document.body.classList.contains('focus-reading');
    click(focus?'退出专注阅读':'专注阅读',focus?'exit-focus':'focus-reading');
    add('切换深色 / 浅色模式',window.reviewPreferences.toggleTheme);
    for (const [key,label] of [['equation','公式'],['figure','图'],['table','表格'],['citation','引用'],['text','正文']]) {
      add('仅显示'+label+'修改',()=>{
        places.checkpoint();
        for (const id of ['review-filter','kind-filter','round-filter']) if (byId(id)) set(id,'all');
        set('category-filter',key); set('reading-mode','context');
        const first=cards.find(c=>!c.hidden);
        if (first) nav.revisit(first.id); else nav.notify('当前报告没有'+label+'修改');
      });
    }
    add('清除变更筛选 · 显示完整文档',()=>{
      for (const id of ['review-filter','kind-filter','category-filter','round-filter']) if (byId(id)) set(id,'all');
      set('reading-mode','full');
    });
    click('导出审阅备份','review-export');
  }
  function highlight(n) {
    const items=list.querySelectorAll('button');
    if (!items.length) {input.removeAttribute('aria-activedescendant'); return;}
    index=(n+items.length)%items.length;
    items.forEach((b,i)=>b.setAttribute('aria-selected',String(i===index)));
    input.setAttribute('aria-activedescendant',items[index].id);
    items[index].scrollIntoView({block:'nearest'});
  }
  function search() {
    const words=input.value.trim().toLowerCase().split(/\s+/);
    list.replaceChildren();
    for (const {label,key,run} of commands) if (words.every(w=>label.toLowerCase().includes(w))) {
      const b=button(label,()=>{palette.close(); run();});
      b.id='cmd-'+list.childElementCount; b.setAttribute('role','option'); b.tabIndex=-1;
      if (key) b.append(el('kbd',key));
      list.append(b);
    }
    if (!list.children.length) list.append(text('未找到匹配的命令'));
    highlight(0);
  }
  input.oninput=search;
  input.onkeydown=e=>{
    if (e.isComposing) return;
    if (e.key==='Enter') {e.preventDefault(); list.querySelector('[aria-selected=true]')?.click();}
    if (['ArrowDown','ArrowUp'].includes(e.key)) {e.preventDefault();highlight(index+(e.key==='ArrowDown'?1:-1));}
  };
  function launch() {
    byId('report-more').open=false;
    input.value=''; catalog(); palette.showModal(); input.focus(); search();
  }
  palette.onclick=e=>{ if (e.target===palette) palette.close(); };
  byId('open-commands').onclick=launch;
  document.addEventListener('keydown',e=>{
    if (!(e.ctrlKey || e.metaKey) || !e.shiftKey || e.altKey || e.isComposing || e.defaultPrevented ||
        document.querySelector('dialog[open]') || (e.code!=='KeyP' && e.key.toLowerCase()!=='p')) return;
    e.preventDefault(); launch();
  });
})();
