// In-page navigation history is ephemeral. Named bookmarks belong to the review backup.
(() => {
  'use strict';
  const {data, readonly, getChanges, getNodes, el, button} = window.reviewRevision;
  if (readonly) return;
  const byId = id => document.getElementById(id);
  const nav = window.reviewNavigation, records = window.reviewRecords;
  const back = byId('go-back'), forward = byId('go-forward');
  const main = document.querySelector('main');
  const panels = [...document.querySelectorAll('main .preview-side')];
  const controls = ['kind-filter','category-filter','review-filter','round-filter','reading-mode',
    'layout-mode','scroll-mode','translation-mode'].map(byId).filter(Boolean);
  const marks = new Map(), past = [], future = [];
  let targets, current = '', ready = false, restoring = false, checkpoint = null;
  function catalog() {
    if (targets) return targets;
    targets = new Map();
    for (const [id,node] of getNodes()) {
      const side = node.side==='old' ? '修改前' : '修改后';
      targets.set(id,{node, caption:side+' · '+node.section, text:node.text || node.section,
        anchor:node.bookmark && node.side+':'+node.bookmark});
    }
    for (const c of getChanges()) {
      targets.set(c.id,{change:c, caption:'变更 #'+c.number+' · '+c.section, text:c.detail || c.title,
        anchor:c.reliable ? 'change:'+c.anchor+':'+c.content : null});
    }
    return targets;
  }
  function uniqueAnchors() {
    const map = new Map();
    for (const [id,t] of catalog()) if (t.anchor) map.set(t.anchor,map.has(t.anchor) ? null : id);
    return map;
  }
  function merge(items, migrate=false, replace=false) {
    if (!Array.isArray(items) || !items.length) return;
    const anchors = migrate && uniqueAnchors();
    for (const item of items) {
      if (typeof item?.title!=='string' || !item.title.trim() || item.title.length>100 ||
          typeof item.note!=='string' || item.note.length>2000) continue;
      const id = migrate ? anchors.get(item.anchor) : item.id;
      if (catalog().has(id) && (replace || !marks.has(id))) marks.set(id,{id,title:item.title,note:item.note});
    }
    updated();
  }
  const updated = () => document.dispatchEvent(new Event('review-places-changed'));
  merge(records.bookmarks);
  if (records.previous) {
    try {
      const source = JSON.parse(localStorage.getItem('latex-review-reader-v1:'+records.previous));
      if (source?.round?.baseline===data.rounds.baseline && source.round.project===data.rounds.project)
        merge(source.ui?.bookmarks,true);
    } catch (_) { nav.notify('无法接续书签，请检查上一轮备份。'); }
  }
  function bookmarks() {
    return [...marks.values()].map(item=>({...item,anchor:catalog().get(item.id).anchor || null}));
  }
  function visible(id) {
    const t = catalog().get(id);
    const target = t?.node?.target || (byId('layout-mode').value==='compare' ?
      (t?.change?.after || t?.change?.before)?.target : byId('inline-'+id));
    const rect = target?.getBoundingClientRect();
    return rect?.height && rect.top < innerHeight && rect.bottom > document.querySelector('.report-controls').getBoundingClientRect().bottom;
  }
  function place() {
    if (current && visible(current)) return current;
    for (const panel of [...panels].reverse()) {
      const r = panel.getBoundingClientRect();
      if (!r.width) continue;
      const x = r.left+r.width/2;
      const top = Math.max(r.top,document.querySelector('.report-controls').getBoundingClientRect().bottom);
      const bottom = Math.min(innerHeight,r.bottom);
      for (let y=top+24;y<bottom;y+=32) {
        const node = document.elementsFromPoint(x,y).find(n=>n.classList.contains('review-node'));
        if (node && catalog().has(node.id)) return node.id;
      }
    }
    return current || nav.selected() || [...catalog().keys()].find(id=>id.startsWith('new-')) || '';
  }
  document.addEventListener('click',event=>{
    const node = event.target.closest('.preview-side .review-node');
    if (node && !event.target.closest('.inline-change,button,.change-trigger,a')) current = node.id;
  },true);
  function snapshot() {
    const id = place();
    return {id, label:catalog().get(id)?.caption || '报告开头',
      values:controls.map(field=>field.value), selected:nav.selected(), cursor:nav.resumeAfter,
      expanded:document.querySelector('.inline-change[open]')?.id,
      reader:byId('reader-tools').open, top:scrollY, main:main.scrollTop, panels:panels.map(p=>p.scrollTop)};
  }
  function refresh() {
    back.disabled = !past.length; forward.disabled = !future.length;
    updated();
  }
  function depart(id) {
    if (!ready || restoring) return;
    const origin = checkpoint || snapshot();
    checkpoint = null;
    if (current!==id || !visible(id) || origin.values.some((v,i)=>v!==controls[i].value)) {
      past.push(origin);
      if (past.length>60) past.shift();
      future.length = 0;
    }
    current = id;
    refresh();
  }
  function visit(id) {
    const item = catalog().get(id);
    if (!item) return;
    window.reviewWorkspace?.collapse();
    if (matchMedia('(max-width:1099px)').matches) {
      window.reviewSections.close();
      if (document.body.classList.contains('directory-open')) byId('close-changes').click();
    }
    if (item.change) nav.revisit(id);
    else nav.node(item.node.side,item.node.id,false,true);
  }
  function go(delta) {
    const from = delta<0 ? past : future, to = delta<0 ? future : past;
    if (!delta || Math.abs(delta)>from.length) return;
    window.reviewWorkspace?.collapse();
    to.push(snapshot());
    for (let i=1;i<Math.abs(delta);i++) to.push(from.pop());
    const state = from.pop();
    restoring = true;
    try {
      current = state.id;
      nav.reset();
      byId('reader-tools').open = state.reader;
      controls.forEach((field,i)=>{
        const value = state.values[i];
        if (value!==field.value && [...field.options].some(o=>o.value===value)) {
          field.value = value; field.dispatchEvent(new Event('change'));
        }
      });
      nav.filter();
      if (state.selected) nav.select(state.selected);
      else if (state.cursor) nav.restoreCursor(state.cursor);
      if (!state.expanded) {
        const detail = document.querySelector('.inline-change[open]');
        if (detail) detail.open = false;
      }
      if (catalog().get(current)?.node) visit(current);
      nav.arrangeInlineChanges();
      panels.forEach((p,i)=>p.scrollTop=state.panels[i]);
      main.scrollTop = state.main;
      window.scrollTo(0,state.top);
      nav.holdPosition();
      records.persist();
    } finally { restoring = false; refresh(); }
  }
  back.onclick = ()=>go(-1);
  forward.onclick = ()=>go(1);

  const editor = el('dialog','','workspace-dialog');
  editor.id = 'bookmark-editor'; editor.dataset.readerPrivate = '';
  editor.setAttribute('aria-labelledby','bookmark-title');
  editor.innerHTML = '<form><div class="workspace-heading"><h2 id="bookmark-title"></h2>'+
    '<button type="button" aria-label="关闭书签编辑">×</button></div>'+
    '<label>收藏位置<select id="bookmark-target"></select></label><p class="place-preview"></p>'+
    '<label>书签名称<input required maxlength="100" id="bookmark-name"></label>'+
    '<label>备注<textarea maxlength="2000" rows="3" id="bookmark-note"></textarea></label>'+
    '<div class="workspace-row"><button type="button" id="place-link">复制位置链接</button>'+
    '<button type="submit" class="desk-primary">保存书签</button></div>'+
    '<p role="status"></p></form>';
  document.body.append(editor);
  const select = byId('bookmark-target'), name = byId('bookmark-name'), note = byId('bookmark-note');
  editor.querySelector('.workspace-heading button').onclick = ()=>editor.close();
  function preview() {
    const item = catalog().get(select.value), saved = marks.get(select.value);
    byId('bookmark-title').textContent = saved ? '编辑书签' : '添加书签';
    editor.querySelector('.place-preview').textContent = item.text.slice(0,220);
    name.value = saved?.title || item.text.slice(0,45);
    note.value = saved?.note || '';
    editor.querySelector('[role=status]').textContent = '';
    name.setCustomValidity('');
  }
  select.onchange = preview;
  name.oninput = ()=>name.setCustomValidity('');
  function edit(id=place()) {
    if (!catalog().has(id)) return nav.notify('当前没有可收藏的正文或变更。');
    if (!select.options.length) {
      const options = document.createDocumentFragment();
      for (const [key,t] of catalog()) options.append(new Option(t.caption+' · '+t.text.slice(0,45),key));
      select.append(options);
    }
    select.value = id;
    preview(); editor.showModal(); name.select();
  }
  function save() {
    const saved = records.persist();
    updated();
    if (!saved) nav.notify('书签仅在本页有效，请导出审阅备份。');
    return saved;
  }
  editor.querySelector('form').onsubmit = event=>{
    event.preventDefault();
    if (!name.value.trim()) { name.setCustomValidity('请填写书签名称'); name.reportValidity(); return; }
    marks.set(select.value,{id:select.value,title:name.value.trim(),note:note.value});
    editor.close();
    if (save()) nav.notify('书签已保存');
  };
  function locationBase() {
    try {
      if (parent!==window && window.frameElement?.hasAttribute('data-report-frame')) return parent.location;
    } catch (_) { /* Cross-origin hosts do not provide a stable paper URL. */ }
    return location;
  }
  byId('place-link').onclick = async ()=>{
    const url = new URL(locationBase().href);
    url.hash = 'place='+data.fingerprint+'/'+encodeURIComponent(select.value);
    const status = editor.querySelector('[role=status]');
    try {
      await navigator.clipboard.writeText(url.href);
      status.textContent = '已复制。链接仅适用于能打开这份报告的读者。';
    } catch (_) {
      const input = el('input');
      input.value = url.href; input.readOnly = true;
      input.setAttribute('aria-label','位置链接');
      status.replaceChildren('请手动复制链接',input); input.select();
    }
  };
  function followLink() {
    const hash = locationBase().hash;
    if (!hash.startsWith('#place=')) return;
    const [fingerprint,key] = hash.slice(7).split('/');
    let id;
    try { id=decodeURIComponent(key); } catch (_) { return nav.notify('位置链接无效。'); }
    if (data.fingerprint!==fingerprint || !catalog().has(id))
      return nav.notify('链接来自其他版本或位置已失效。');
    visit(id);
  }
  byId('add-place').onclick = ()=>edit();
  window.reviewPlaces = Object.freeze({
    bookmarks, merge, depart, visit, edit, go,
    checkpoint() { checkpoint = snapshot(); queueMicrotask(()=>checkpoint=null); },
    start() {
      ready = true;
      current = nav.selected() || '';
      followLink();
      locationBase()===location && window.addEventListener('hashchange',followLink);
    },
    followLink,
    history() {
      return [...future].map((state,i)=>({...state,step:future.length-i})).concat(
        [{...snapshot(),step:0}], [...past].reverse().map((state,i)=>({...state,step:-i-1})));
    },
    describe(id) { return catalog().get(id); },
    remove(id) { if (confirm('删除这条书签及其备注？')) { marks.delete(id); save(); } }
  });
})();
