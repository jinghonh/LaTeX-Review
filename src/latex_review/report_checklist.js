(() => {
  'use strict';
  const readonly = document.querySelector('meta[name="latex-review-readonly"]')?.content === 'snapshot';
  const live = document.body.classList.contains('live-view');
  const annotations = window.reviewAnnotations;
  const records = window.reviewRecords;
  const checked = records?.checkedDiagnostics || new Set();
  const dialog = document.createElement('dialog');
  dialog.id = 'review-checklist';
  dialog.setAttribute('aria-labelledby','checklist-title');
  dialog.innerHTML = '<header><div><h2 id="checklist-title">审阅清单</h2><p id="checklist-progress"></p></div>' +
    '<button type="button" id="export-tasks">导出待办 Markdown</button>' +
    '<button type="button" id="close-checklist" aria-label="关闭审阅清单">×</button></header>' +
    '<div class="checklist-body"><nav aria-label="清单筛选"></nav><section>' +
    '<div class="checklist-batch"><label><input type="checkbox"> 本页批注</label>' +
    '<button type="button" id="batch-mark">标为待复核</button><button type="button" id="batch-resolve">复核通过并解决</button></div>' +
    '<p role="status"></p><ul class="task-list"></ul><div class="task-pages"></div></section></div>';
  document.body.append(dialog);
  const get = selector => dialog.querySelector(selector);
  const list = get('.task-list'), nav = get('nav'), notice = get('[role=status]');
  const batch = get('.checklist-batch'), mark = get('#batch-mark'), resolve = get('#batch-resolve');
  const selectPage = get('input'), pages = get('.task-pages');
  const labels = {all:'全部待办',unreviewed:'未审阅变更',pending:'待处理变更',uncertain:'定位不确定',
    comments:'未解决批注',review:'待复核',changed:'正文有变化',suggestions:'待确认源码建议',
    references:'新增引用异常',issues:'待核对诊断',diagnostics:'全部诊断'};
  const referenceCodes = new Set(['unresolved_reference','bibliography_key_unresolved','duplicate_label',
    'figure_unreferenced','table_unreferenced']);
  const compactFilter = document.createElement('select');
  compactFilter.setAttribute('aria-label','清单分类');
  compactFilter.onchange = () => nav.querySelector('[data-group="'+compactFilter.value+'"]').click();
  nav.after(compactFilter);
  const pageSize = 40;
  let filter = 'all', page = 0, tasks = [], submitting = false;
  const selected = new Set();
  const el = (tag, text, cls) => {
    const node = document.createElement(tag);
    node.textContent = text;
    if (cls) node.className = cls;
    return node;
  };
  function button(text, fn, cls) {
    const b = el('button',text,cls);
    b.type = 'button'; b.onclick = fn;
    return b;
  }
  function showPaper() {
    dialog.close();
    const panel = document.getElementById('annotation-overview');
    if (panel) panel.open = false;
    if (matchMedia('(max-width:1099px)').matches) {
      window.reviewSections.close();
      if (document.body.classList.contains('directory-open')) document.getElementById('close-changes').click();
    }
    const livePanel = document.getElementById('live-navigation');
    if (livePanel) livePanel.open = false;
  }
  document.addEventListener('click', event => {
    const link = event.target.closest('.diagnostic-jump');
    if (!link) return;
    const {side,node} = link.dataset;
    showPaper();
    if (!live) return window.reviewNavigation.node(side,node);
    const target = document.getElementById(side + '-' + node);
    if (!target) return;
    for (let p = target.parentElement; p; p = p.parentElement) if (p.tagName === 'DETAILS') p.open = true;
    target.scrollIntoView({block:'center'});
    target.tabIndex = -1; target.focus({preventScroll:true});
  });
  function collect() {
    const rows = [];
    const diagnostics = document.querySelectorAll('.report-supplement .diagnostic-row');
    const reasons = new Map();
    for (const diagnostic of diagnostics) {
      const id = diagnostic.dataset.change;
      if (id) reasons.set(id,diagnostic.querySelector('.diagnostic-message').textContent);
    }
    document.querySelectorAll('.change-card').forEach((card,i) => {
      const state = card.dataset.reviewState;
      if (state === 'reviewed') return;
      const groups = [state];
      if (reasons.has(card.id) || card.querySelector('.card-meta[data-uncertain="1"]')) groups.push('uncertain');
      const jump = card.querySelector('.change-jump');
      const excerpt = document.getElementById('inline-' + card.id)?.querySelector('.change-excerpt');
      rows.push({groups, card, title:jump.querySelector('strong').textContent,
        meta:'第 ' + (i+1) + ' 项 · ' + jump.querySelector('.kind').textContent + ' · ' + (state === 'pending' ? '待处理' : '未审阅') +
          (card.dataset.round ? ' · ' + card.querySelector('.round-label').textContent : '') +
          (groups.includes('uncertain') ? ' · 定位不确定' : ''),
        description:excerpt?.textContent, reason:reasons.get(card.id), note:records.note(card.id),
        location:jump.dataset.new ? jump.dataset.newLocation : jump.dataset.oldLocation});
    });
    for (const t of annotations?.getSnapshot().threads || []) {
      if (t.resolved) continue;
      const info = annotations.reviewInfo(t);
      const groups = ['comments'];
      if (info.tagged) groups.push('review');
      if (info.changed) groups.push('changed');
      if (info.pending.length) groups.push('suggestions');
      const m = t.messages.find(m => !m.deleted_at);
      const a = t.association.anchor;
      rows.push({groups, thread:t, title:m?.body || '空批注',
        meta:[m?.author.name || '批注', info.tagged ? '待复核' : '未解决', info.changed && '正文有变化',
          info.applied && '建议已应用', !a && '待重新定位', info.pending.length && '待确认建议 × ' + info.pending.length].filter(Boolean).join(' · '),
        description:t.original_anchor.quote + (a && a.quote !== t.original_anchor.quote ? ' → ' + a.quote : ''),
        location:a?.source?.file && [a.source.file,a.source.start_line].filter(Boolean).join(':'),
        suggestions:info.pending});
    }
    diagnostics.forEach(diagnostic => {
      const {key,ruleStatus,severity,code} = diagnostic.dataset;
      const done = checked.has(key), resolved = ruleStatus === 'resolved';
      // A pairing warning already follows the review state of its primary change.
      const actionable = !resolved && !diagnostic.dataset.change &&
        (severity !== 'info' || ruleStatus === 'new' || (live && referenceCodes.has(code)));
      const groups = ['diagnostics'];
      if (actionable && !done) {
        groups.push('issues');
        if (ruleStatus === 'new' && referenceCodes.has(code)) groups.push('references');
      }
      const location = Array.from(diagnostic.querySelector('.diagnostic-links').children,n => n.textContent).join(' / ');
      rows.push({groups, diagnostic, actionable, done, title:diagnostic.querySelector('.diagnostic-message').textContent,
        meta:'诊断 · ' + diagnostic.querySelector('strong').textContent + (done ? ' · 已核对' : ''), location});
    });
    for (const task of rows) if (!task.diagnostic || task.groups.includes('issues')) task.groups.push('all');
    return rows;
  }
  function row(task) {
    const li = el('li','','task-row');
    const content = el('div','','task-content');
    if (task.thread && !readonly && filter !== 'all') {
      const check = el('input','');
      check.thread = task.thread;
      check.type = 'checkbox'; check.checked = selected.has(task.thread); check.disabled = submitting;
      check.setAttribute('aria-label','选择批注 ' + task.title.slice(0,70));
      check.onchange = () => {
        if (check.checked) selected.add(task.thread); else selected.delete(task.thread);
        updateSelection();
      };
      li.append(check);
    }
    content.append(el('span',task.meta,'task-meta'),el('div',task.title,'task-title'));
    if (task.description) content.append(el('p',task.description,'task-description'));
    if (task.reason) content.append(el('p',task.reason,'task-note'));
    if (task.note) content.append(el('p','备注 · ' + task.note,'task-note'));
    li.append(content);
    if (task.diagnostic) {
      content.append(task.diagnostic.querySelector('.diagnostic-links').cloneNode(true));
      const evidence = task.diagnostic.querySelector('details');
      if (evidence) content.append(evidence.cloneNode(true));
      if (task.diagnostic.dataset.change) {
        li.append(button('查看改动',() => {
          showPaper();
          window.reviewNavigation.revisit(task.diagnostic.dataset.change);
        }));
      }
      if (!readonly && task.actionable) {
        li.append(button(task.done?'撤销核对':'已核对',() => {
          const key = task.diagnostic.dataset.key;
          if (task.done) checked.delete(key); else checked.add(key);
          const saved = records?.persist();
          document.dispatchEvent(new Event('review-tasks-changed'));
          refresh();
          notice.textContent = (task.done ? '已恢复待核对。' : '已核对，可在全部诊断中撤销。') +
            (saved ? '' : '本次核对仅在当前页面有效。');
        }));
      }
    } else {
      li.append(button(task.card?'查看改动':'复核批注',() => {
        showPaper();
        if (task.card) window.reviewNavigation.revisit(task.card.id);
        else annotations.reveal(task.thread.id,filter === 'suggestions');
      }));
    }
    return li;
  }
  function updateSelection() {
    const boxes = list.querySelectorAll('input');
    batch.hidden = !boxes.length;
    selectPage.checked = !!boxes.length && selected.size === boxes.length;
    selectPage.indeterminate = selected.size > 0 && !selectPage.checked;
    selectPage.disabled = submitting;
    mark.disabled = submitting || ![...selected].some(t => !annotations.reviewInfo(t).tagged);
    resolve.disabled = submitting || !selected.size;
    resolve.textContent = '复核通过并解决' + (selected.size ? ' (' + selected.size + ')' : '');
  }
  selectPage.onchange = () => {
    selected.clear();
    for (const box of list.querySelectorAll('input')) {
      box.checked = selectPage.checked;
      if (box.checked) selected.add(box.thread);
    }
    updateSelection();
  };
  async function submit(action) {
    if (submitting || !selected.size) return;
    const threads = [...selected];
    if (action === 'resolve' && !confirm('确认复核通过并解决选中的 ' + threads.length + ' 条批注？不会应用源码建议。')) return;
    submitting = true;
    list.querySelectorAll('input').forEach(b => b.disabled = true);
    updateSelection();
    try {
      const ok = await annotations.reviewThreads(threads,action);
      if (dialog.open) notice.textContent = ok ? '已' + (action === 'mark'?'标为待复核':'解决') + ' · ' + threads.length + ' 条批注' :
        document.getElementById('annotation-status').textContent;
    } finally {
      submitting = false; selected.clear();
      if (dialog.open) refresh(true);
    }
  }
  mark.onclick = () => submit('mark');
  resolve.onclick = () => submit('resolve');
  function render() {
    const filtered = tasks.filter(t=>t.groups.includes(filter));
    page = Math.min(page,Math.max(0,Math.ceil(filtered.length/pageSize)-1));
    const start = page * pageSize;
    const visible = filtered.slice(start,start+pageSize);
    for (const t of selected) if (!visible.some(item=>item.thread===t)) selected.delete(t);
    list.replaceChildren(...visible.map(row));
    if (!filtered.length) list.append(el('li',filter === 'all' ? '当前没有待办。' : '当前分类没有事项。','task-empty'));
    updateSelection();
    pages.replaceChildren();
    if (filtered.length > pageSize) {
      const change = delta => { selected.clear(); page+=delta; list.scrollTop=0; render(); };
      const prev = button('上一页',()=>change(-1)), next = button('下一页',()=>change(1));
      prev.disabled = !page; next.disabled = start+pageSize>=filtered.length;
      pages.append(prev,el('span',(start+1)+'–'+(start+visible.length)+' / '+filtered.length),next);
    }
    for (const [index,b] of Array.from(nav.children).entries()) {
      b.setAttribute('aria-pressed',String(b.dataset.group===filter));
      const group = b.dataset.group;
      const count = tasks.filter(t=>t.groups.includes(group)).length;
      b.lastElementChild.textContent = count;
      compactFilter.options[index].text = labels[group] + ' · ' + count;
    }
    compactFilter.value = filter;
    const patch=get('.open-source-batch');
    if (patch) {
      patch.hidden=filter!=='suggestions' || !filtered.length;
      patch.textContent=window.reviewAnnotationDelivery?.hasSourceService()?'批量预览与应用源码建议':'查看全部源码建议';
    }
  }
  function refresh(keepNotice = false) {
    tasks = collect();
    const total = tasks.filter(t=>t.groups.includes('all')).length;
    const reviewed = document.querySelectorAll('.change-card[data-review-state="reviewed"]').length;
    const changes = document.querySelectorAll('.change-card').length;
    get('#checklist-progress').textContent = total + ' 项待办' +
      (changes ? ' · 已审阅 ' + reviewed + ' / ' + changes + ' 项变更' : '') + ' · 重叠项只计一次';
    if (!keepNotice) notice.textContent = annotations?.isReady() ? '' : '批注未计入 · ' + (document.getElementById('annotation-status')?.textContent || '批注服务不可用');
    render();
  }
  for (const [key,label] of Object.entries(labels)) {
    if (live && ['unreviewed','pending','uncertain','references'].includes(key)) continue;
    const b = button(label, () => {
      filter = key; page = 0; selected.clear(); list.scrollTop = 0;
      refresh();
    });
    compactFilter.add(new Option(label,key));
    b.dataset.group = key; b.append(el('span','')); nav.append(b);
  }
  for (const opener of document.querySelectorAll('.open-checklist')) opener.onclick = () => {
    refresh(); dialog.showModal();
    nav.querySelector('[aria-pressed=true]').scrollIntoView({block:'nearest',inline:'nearest'});
  };
  if (!live && !readonly) window.reviewChecklist = Object.freeze({
    collect,
    visit(task) {
      showPaper();
      if (task.card) window.reviewNavigation.revisit(task.card.id);
      else if (task.thread) annotations.reveal(task.thread.id, false);
      else {
        filter = 'issues';
        refresh();
        const index = tasks.filter(t=>t.groups.includes(filter)).findIndex(t=>t.diagnostic===task.diagnostic);
        if (index < 0) return;
        page = Math.floor(index / pageSize);
        render(); dialog.showModal();
        const row = list.children[index % pageSize];
        row.tabIndex = -1;
        row.focus(); row.scrollIntoView({block:'center'});
      }
    }
  });
  get('#close-checklist').onclick = () => dialog.close();
  dialog.onclose = () => {selected.clear();list.replaceChildren();tasks = [];};
  document.addEventListener('review-annotations-updated', () => {
    if (dialog.open && !submitting) refresh();
  });
  get('#export-tasks').hidden = readonly;
  get('#export-tasks').onclick = () => {
    const pending = collect().filter(t=>t.groups.includes('all'));
    const entry = document.querySelector('.report-entry')?.textContent.trim();
    const lines = ['# 论文审阅待办','', (entry ? plain(entry)+' · ' : '') + pending.length+' 项待办',''];
    if (!annotations?.isReady()) lines.push('批注尚未载入，本次导出未包含批注。','');
    for (const task of pending) {
      lines.push('- [ ] ' + plain(task.meta) + ' · ' + plain(task.title));
      for (const detail of [task.description,task.location,task.reason,task.note]) if (detail) lines.push('  - ' + plain(detail));
      for (const m of task.suggestions || []) {
        const s = m.suggested_replacement;
        lines.push('  - 待确认源码建议 · ' + plain(s.original_chunk) + ' → ' + plain(s.replacement_chunk));
      }
    }
    function plain(text) {
      return text.replace(/\s+/g,' ').trim().replace(/[\\*_[\]<>!`~|]/g,'\\$&');
    }
    const link = el('a','');
    link.href = URL.createObjectURL(new Blob([lines.join('\n')+'\n'],{type:'text/markdown;charset=utf-8'}));
    link.download = 'review-tasks.md'; link.click(); setTimeout(()=>URL.revokeObjectURL(link.href),1000);
  };
})();
