// Reader preferences are shared by reports at the same browser origin.
(() => {
  'use strict';
  const {el,button,readonly} = window.reviewRevision;
  if (readonly) return;
  const key = 'latex-review-preferences-v1';
  const root = document.documentElement, byId = id=>document.getElementById(id);
  const system = matchMedia('(prefers-color-scheme: dark)');
  const presets = {
    standard:['标准审阅',18,1.85,1,944], compact:['紧凑审阅',16,1.55,.65,1040],
    relaxed:['舒适阅读',20,1.95,1.15,860], bilingual:['双语精读',18,1.8,.8,980],
    present:['演示模式',24,1.7,1,1160]
  };
  const themes = {light:'浅色',night:'深色',warm:'护眼',system:'跟随系统',contrast:'高对比度'};
  const fonts = {serif:'衬线体',sans:'无衬线体',mono:'等宽字体'};
  const family = {serif:'var(--text)',sans:'var(--ui)',mono:'var(--mono)'};
  const palette = {classic:'经典红绿',accessible:'色觉友好 · 蓝橙',custom:'自定义'};
  const changes = {added:'新增',removed:'删除',modified:'修改'};
  const shortcuts = [
    ['previous-change','上一处变更','ArrowUp'],['next-change','下一处变更','ArrowDown'],
    ['review-next','已审阅并下一处','Enter'],['pending-next','待处理并下一处','Shift+Enter'],
    ['undo-review','撤销审阅状态','Z'],['go-back','阅读后退','J'],
    ['go-forward','阅读前进','L'],['add-place','添加书签','B'],['toggle-workspace','审阅工作台','W']
  ];
  const keyName = name => name ? 'Alt+'+name.replace('ArrowUp','↑').replace('ArrowDown','↓') : '已关闭';
  const initialLegend = document.querySelector('.review-keys').cloneNode(true);
  const initialKeys = shortcuts.map(([id])=>[id,byId(id).title,byId(id).getAttribute('aria-keyshortcuts')]);
  const defaults = {theme:'light',preset:'standard',size:18,leading:1.85,gap:1,width:944,
    original:'serif',translation:'serif',palette:'classic',added:'#16794e',removed:'#bd3541',modified:'#3569bd',
    ...Object.fromEntries(shortcuts.map(([id,,code])=>[id,code]))};
  const choices = {'':'关闭',ArrowUp:'↑',ArrowDown:'↓',Enter:'Enter','Shift+Enter':'Shift+Enter'};
  for (const c of 'ABCDEFGHIJKLMNOPQRSTUVWXYZ') choices[c] = c;
  const dialog = el('dialog','','workspace-dialog');
  dialog.id = 'reader-preferences'; dialog.dataset.readerPrivate = '';
  dialog.setAttribute('aria-labelledby','preferences-title');
  dialog.innerHTML = '<div class="workspace-heading"><h2 id="preferences-title">阅读偏好</h2>'+
    '<button aria-label="关闭阅读偏好">×</button></div><div class="pref-body">'+
    '<div class="pref-group"></div><div class="pref-example"><strong>Forecasting accuracy</strong>'+
    '<p>We evaluate the model at <del>four</del> <ins>eight</ins> sites.</p>'+
    '<span>我们在八个站点评估模型。</span></div><div class="pref-group"></div>'+
    '<details><summary>差异标记</summary><div class="pref-group"></div></details>'+
    '<details><summary>自定义快捷键</summary><p>使用 Alt 或 Option 组合键。选择已使用的按键可交换两个操作。</p>'+
    '<div class="pref-group"></div></details></div><p role="status"></p>'+
    '<div class="workspace-row"><button id="reset-preferences">恢复默认</button>'+
    '<button class="desk-primary">完成</button></div>';
  document.body.append(dialog);
  const groups = dialog.querySelectorAll('.pref-group'), fields = new Map();
  const notice = dialog.querySelector('[role=status]');
  function field(group,id,title,options) {
    const label = el('label',title);
    const input = el(Array.isArray(options) || !options ? 'input' : 'select');
    input.id = 'pref-'+id;
    input.setAttribute('aria-label',title);
    if (Array.isArray(options)) {
      const [min,max,step] = options;
      Object.assign(input,{type:'range',min,max,step});
      label.append(el('output'));
    } else if (options) {
      for (const [value,text] of Object.entries(options)) input.add(new Option(text,value));
    } else input.type='color';
    label.append(input); groups[group].append(label);
    fields.set(id,input);
  }
  field(0,'theme','主题',themes);
  field(0,'preset','阅读预设',{...Object.fromEntries(Object.entries(presets).map(([k,v])=>[k,v[0]])),custom:'自定义'});
  field(1,'size','正文字号',[14,28,1]);
  field(1,'leading','行距',[1.3,2.5,.05]);
  field(1,'gap','段落间距',[.25,2,.05]);
  field(1,'width','正文最大宽度',[600,1240,4]);
  field(1,'original','原文字体',fonts); field(1,'translation','译文字体',fonts);
  field(2,'palette','配色',palette);
  for (const [id,title] of Object.entries(changes)) field(2,id,title+'颜色');
  for (const [id,title] of shortcuts) field(3,id,title,choices);
  const settings = {...defaults};
  function restore() {
    try {
      const saved = JSON.parse(localStorage.getItem(key));
      if (!saved || typeof saved!=='object') return;
      // Native controls constrain saved values before they are used in CSS.
      for (const [id,input] of fields) {
        if (!Object.hasOwn(saved,id)) continue;
        const value = saved[id];
        if (input.type==='range' && Number.isFinite(value)) {
          input.value = value; settings[id] = input.valueAsNumber;
        } else if (input.type==='color' && /^#[a-f0-9]{6}$/i.test(value)) settings[id]=value;
        else if (input.options && [...input.options].some(o=>o.value===value)) settings[id]=value;
      }
    } catch (_) { notice.textContent='无法读取偏好，本页使用默认设置。'; }
  }
  function apply(save=false) {
    const s = settings;
    root.dataset.theme = s.theme==='system' ? (system.matches?'night':'light') : s.theme;
    root.dataset.palette = s.palette;
    const customized = s.preset!=='standard' || s.original!=='serif' || s.translation!=='serif';
    root.toggleAttribute('data-reader-style',customized);
    for (const [id,value] of Object.entries({size:s.size+'px',leading:s.leading,gap:s.gap+'em',width:s.width+'px',
      original:family[s.original],translation:family[s.translation]})) root.style.setProperty('--reader-'+id,value);
    for (const id of Object.keys(changes)) {
      if (s.palette==='custom') root.style.setProperty('--reader-'+id,s[id]);
      else root.style.removeProperty('--reader-'+id);
      fields.get(id).parentElement.hidden = s.palette!=='custom';
    }
    for (const [id,input] of fields) {
      input.value = s[id];
      if (input.type==='range') input.previousElementSibling.textContent = s[id]+
        (['size','width'].includes(id)?' px':id==='gap'?' em':'');
    }
    const legend = document.querySelector('.review-keys');
    legend.replaceChildren();
    for (const [id,title] of shortcuts) {
      const b = byId(id);
      b.title = title+(s[id]?'（'+keyName(s[id])+'）':'');
      if (s[id]) b.setAttribute('aria-keyshortcuts','Alt+'+s[id]);
      else b.removeAttribute('aria-keyshortcuts');
      legend.append(el('span',title),el('kbd',keyName(s[id])));
    }
    window.reviewNavigation.arrangeInlineChanges();
    if (save) {
      try { localStorage.setItem(key,JSON.stringify(s)); notice.textContent='已保存到当前浏览器'; }
      catch (_) { notice.textContent='无法保存偏好，更改仅在本页有效。'; }
    }
  }
  function change(id,value) {
    if (shortcuts.some(([name])=>id===name) && value) {
      const conflict = shortcuts.find(([other])=>settings[other]===value && other!==id);
      if (conflict) settings[conflict[0]]=settings[id];
    }
    settings[id]=value;
    if (id==='preset' && presets[value]) {
      [,settings.size,settings.leading,settings.gap,settings.width]=presets[value];
      const mode = byId('translation-mode');
      mode.value = value==='bilingual' ? 'bilingual' : 'original';
      mode.dispatchEvent(new Event('change'));
    } else if (['size','leading','gap','width'].includes(id)) settings.preset='custom';
    apply(true);
  }
  for (const [id,input] of fields)
    input.oninput = ()=>change(id,input.type==='range'?input.valueAsNumber:input.value);
  dialog.querySelectorAll('.workspace-heading button,.desk-primary').forEach(b=>b.onclick=()=>dialog.close());
  byId('open-preferences').onclick = ()=>dialog.showModal();
  byId('reset-preferences').onclick = ()=>{ Object.assign(settings,defaults); change('preset','standard'); };
  system.addEventListener('change',()=>{ if(settings.theme==='system') apply(); });
  restore();
  if (settings.preset==='bilingual' && !window.reviewRecords.savedTranslation) {
    byId('translation-mode').value='bilingual';
    byId('translation-mode').dispatchEvent(new Event('change'));
  }
  apply();
  document.addEventListener('keydown',event=>{
    if (!event.altKey || document.querySelector('dialog[open]') || event.ctrlKey || event.metaKey || event.isComposing || event.repeat || event.defaultPrevented ||
        event.target.isContentEditable || event.target.closest('input,textarea,select,dialog,.annotation-overview,#report-more')) return;
    const code = (event.shiftKey?'Shift+':'')+(event.code?.startsWith('Key') ? event.code.slice(3) : event.key);
    const command = shortcuts.find(([id])=>settings[id] && settings[id]===code);
    if (!command) return;
    const action = byId(command[0]);
    if (!action.disabled) { event.preventDefault(); action.click(); }
  });
  window.reviewPreferences = Object.freeze({
    snapshot:()=>({...settings}),
    validate(value) {
      const selected=new Set();
      for (const [name,input] of fields) {
        const v=value?.[name];
        if (input.type==='range') {
          const probe=input.cloneNode(); probe.value=v;
          if (probe.valueAsNumber!==v) throw Error('阅读范围设置无效。');
        } else if (input.type==='color') {
          if (typeof v!=='string' || !/^#[a-f0-9]{6}$/i.test(v)) throw Error('标记颜色无效。');
        } else if (![...input.options].some(option=>option.value===v)) throw Error('阅读选项无效。');
        if (v && shortcuts.some(([id])=>id===name)) {
          if (selected.has(v)) throw Error('阅读快捷键重复。');
          selected.add(v);
        }
      }
      return Object.fromEntries([...fields.keys()].map(k=>[k,value[k]]));
    },
    importSettings(value) {
      const checked=this.validate(value);
      localStorage.setItem(key,JSON.stringify(checked));
      Object.assign(settings,checked); apply();
    },
    cleanClone(clone) {
      clone.querySelector('.review-keys').replaceWith(initialLegend.cloneNode(true));
      for (const [id,title,key] of initialKeys) {
        const b=clone.querySelector('#'+id);
        b.title=title;
        if (key) b.setAttribute('aria-keyshortcuts',key);
        else b.removeAttribute('aria-keyshortcuts');
      }
    },
    toggleTheme() { change('theme',root.dataset.theme==='night'?'light':'night'); },
    shortcut(id) { return settings[id] ? keyName(settings[id]) : ''; }
  });
})();
