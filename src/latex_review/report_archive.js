// Optional, private reading copies. Imported material is always displayed as text.
(() => {
  'use strict';
  const {data,readonly,getNodes,el} = window.reviewRevision;
  if (readonly) return;
  const key = 'latex-review-reading-copies-v1:'+data.fingerprint;
  const local = location.hostname==='127.0.0.1' && location.pathname.match(/^\/papers\/([^/]+)\/diff\/worker\//);
  const validate=(part,items)=>{
    const ids=new Set();
    if (!Array.isArray(items)) throw Error('阅读副本格式无效。');
    return items.map(({id,text,label})=>{
      if (typeof id!=='string' || !id || id.length>180 || ids.has(id) ||
          typeof text!=='string' || !text.trim() || typeof label!=='string' || label.length>200 ||
          (part==='translations' && !getNodes().has(id))) throw Error('译文或快照与当前报告不匹配。');
      ids.add(id);
      return {id,label,text};
    });
  };
  let saved={history:[],translations:[]};
  try {
    const copy=JSON.parse(localStorage.getItem(key));
    if (copy) saved={history:validate('history',copy.history),translations:validate('translations',copy.translations)};
  } catch (_) { /* Reading and export remain available without browser storage. */ }
  function display() {
    document.querySelectorAll('.recovered-translation').forEach(block=>block.remove());
    for (const {id,text} of saved.translations) {
      const node=getNodes().get(id);
      if (node.target.querySelector(':scope > .translation-block')) continue;
      const block=el('div','','translation-block recovered-translation');
      block.dataset.readerPrivate='';
      block.append(el('span','备份译文','translation-label'),el('span',text,'translated-sentence'));
      node.target.append(block);
    }
  }
  function translations() {
    const items=new Map(saved.translations.map(t=>[t.id,t]));
    for (const [id,node] of getNodes()) {
      const block=node.target.querySelector(':scope > .translation-block:not(.recovered-translation)');
      if (!block) continue;
      const text=[...block.querySelectorAll('.translated-sentence')].map(s=>s.textContent).join(' ').trim();
      if (text) items.set(id,{id,text,label:node.section.slice(0,200)});
    }
    return [...items.values()];
  }
  function snapshot(nodes) {
    return ['old','new'].map(side=>(side==='old'?'修改前':'修改后')+'\n\n'+
      nodes.filter(n=>n.side===side).map(n=>n.text).join('\n\n')).join('\n\n');
  }
  async function history() {
    const items=new Map(saved.history.map(h=>[h.id,h]));
    let current=items.has(data.fingerprint);
    if (local) {
      const response=await fetch('/api/v1/history/reports');
      if (!response.ok) throw Error('无法读取本机历史报告。');
      const {reports}=await response.json();
      for (const r of reports) {
        if (r.paper_id!==local[1] || !/^[\w-]+$/.test(r.report_id) || items.has(r.report_id)) continue;
        const source=await fetch('/history/'+r.report_id+'/report.html');
        if (!source.ok) throw Error('无法取得历史快照，请刷新后重试。');
        // Only same-origin service snapshots reach this inert template. Never insert it into the page.
        const template=document.createElement('template');
        template.innerHTML=await source.text();
        const nodes=[];
        for (const node of template.content.querySelectorAll('.preview-side .review-node')) {
          const side=node.closest('.preview-side').dataset.side;
          const copy=node.cloneNode(true);
          copy.querySelectorAll('.review-node,.inline-change,button,.annotation-card,.translation-block').forEach(n=>n.remove());
          nodes.push({side,text:copy.textContent.trim()});
        }
        if (nodes.length && r.reader_fingerprint===data.fingerprint) current=true;
        if (nodes.length) items.set(r.report_id,{id:r.report_id,label:(r.name || r.created_at).slice(0,200),text:snapshot(nodes)});
      }
    }
    if (!current) items.set(data.fingerprint,{
      id:data.fingerprint,label:'当前报告 · '+data.fingerprint.slice(0,10),text:snapshot([...getNodes().values()])});
    return [...items.values()];
  }
  function merge(incoming) {
    const next={...saved};
    for (const part of ['history','translations']) {
      const items=new Map(saved[part].map(t=>[t.id,t]));
      for (const item of incoming[part] || []) items.set(item.id,item);
      next[part]=[...items.values()];
    }
    localStorage.setItem(key,JSON.stringify(next));
    saved=next;
    display();
    if (incoming.translations?.length) {
      const mode=document.getElementById('translation-mode');
      mode.value='bilingual'; mode.dispatchEvent(new Event('change'));
    }
  }
  document.addEventListener('review-translations-updated',display);
  if (saved.translations.length) display();
  window.reviewArchive=Object.freeze({validate,merge,translations,history,snapshots:()=>saved.history});
})();
