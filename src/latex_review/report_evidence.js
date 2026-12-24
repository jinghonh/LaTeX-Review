// Private evidence on a response is resolved against the immutable source, never translated DOM.
(() => {
  'use strict';
  const {data,readonly,getNodes,getChanges,button,el} = window.reviewRevision;
  if (readonly) return;
  const key = id=>'latex-review-responses-v1:'+id;
  const valid = (v,max)=>typeof v==='string' && v.length<=max;
  function requireValue(condition) {
    if (!condition) throw Error('回复备份中的关联依据无效。');
  }
  function unique(items,field) {
    const map = new Map();
    for (const item of items) {
      const id = item[field];
      if (id) map.set(id,map.has(id) ? null : item);
    }
    return map;
  }
  let anchors, passages;
  function candidate(ref) {
    if (!ref?.reliable) return;
    anchors ||= unique(getChanges(),'anchor');
    const c = anchors.get(ref.anchor);
    return c?.reliable ? c : undefined;
  }
  function reference(ref) {
    requireValue(valid(ref.anchor,160) && typeof ref.reliable==='boolean' &&
      (ref.after===undefined || valid(ref.after,2000)));
    return {anchor:ref.anchor,reliable:ref.reliable,after:ref.after || ref.summary || ''};
  }
  function empty() {
    return {only:false,threads:[],passages:[],prior:[],comparisons:{},confirmed:false};
  }
  function restore(entry,source,same) {
    Object.assign(entry,empty());
    for (const k of ['only','confirmed']) requireValue(source[k]===undefined || typeof source[k]==='boolean');
    entry.only = !!source.only;
    entry.confirmed = same && !!source.confirmed;
    requireValue(!entry.only || !source.links.length);
    const {threads=[], passages:quotes=[],prior=[],comparisons={}} = source;
    requireValue(Array.isArray(threads) && Array.isArray(quotes) && Array.isArray(prior) &&
      comparisons && typeof comparisons==='object' && !Array.isArray(comparisons));
    for (const id of threads) {
      requireValue(valid(id,160) && !!id && !entry.threads.includes(id));
      entry.threads.push(id);
    }
    entry.prior = source.missing.map((_,i)=>prior[i] ? reference(prior[i]) : null);
    for (const p of quotes) {
      requireValue(valid(p?.id,160) && valid(p.quote,2000) && p.quote && valid(p.anchor,160));
      if (!same) passages ||= unique([...getNodes().values()].filter(n=>n.side==='new'),'bookmark');
      const node = same ? getNodes().get('new-'+p.id) : passages.get(p.anchor);
      if (node && (node.bookmark || '')===p.anchor) {
        entry.passages.push({id:node.id,quote:p.quote,anchor:p.anchor});
      } else {
        requireValue(!same);
        entry.missing.push(('上轮选文 · '+p.quote).slice(0,500));
        entry.prior.push(null);
        if (entry.state==='done') entry.state='review';
      }
    }
    if (same) for (const [id,text] of Object.entries(comparisons)) {
      requireValue(source.links.includes(id) && valid(text,2000));
      entry.comparisons[id]=text;
    }
    entry.tasks = source.tasks.map(({text,done,finding,report})=>{
      if (finding===undefined) return {text,done};
      requireValue(valid(finding,300) && valid(report,64));
      return {text,done,finding,report};
    });
  }

  // Compare only numbers present in earlier evidence. Do not infer claims from unrelated prose.
  const numbers = s=>Array.from(s.matchAll(/(?<![\d.])\d+(?:\.\d+)?/g),m=>Number(m[0]));
  function warning(item,changes) {
    if (item.confirmed || !/\d/.test(item.reply)) return;
    const unit=/^\s*(?:(?:sites?|samples?|participants?|patients?|datasets?|hours?|days?|months?)\b|[个位例名组天]|小时)/i;
    const claims = Array.from(item.reply.matchAll(/(?<![\d.])\d+(?:\.\d+)?(?:\s*[%％])?/g))
      .filter(m=>/[.%％]/.test(m[0]) || unit.test(item.reply.slice(m.index+m[0].length)))
      .map(m=>m[0]);
    if (!claims.length) return;
    const pairs = item.links.map(id=>[changes.get(id),item.comparisons[id]]);
    item.prior.forEach(ref=>{ if (ref) pairs.push([candidate(ref),ref.after]); });
    for (const [c,previous] of pairs) {
      if (!c?.after) continue;
      const before = new Set(numbers(previous || c.before?.text || '')), after = new Set(numbers(c.after.text));
      const hit = claims.find(s=>before.has(parseFloat(s)) && !after.has(parseFloat(s)));
      if (hit) return {hit,c};
    }
  }
  function needs(item) { return !item.only && !item.links.length; }
  function category(item,changes) {
    if (item.missing.some((_,i)=>!candidate(item.prior[i]))) return '已撤回或未匹配';
    if (item.missing.length || warning(item,changes)) return '依据有变化';
    return item.state==='done' ? '保持有效' : '尚未完成';
  }
  function previous(restore,changes) {
    let id = window.reviewRecords.priorFingerprint;
    const seen = new Set([data.fingerprint]);
    try {
      while (/^[a-f0-9]{64}$/.test(id) && !seen.has(id)) {
        seen.add(id);
        const prior = JSON.parse(localStorage.getItem('latex-review-reader-v1:'+id));
        if (prior?.fingerprint!==id || prior.round?.project!==data.rounds.project ||
            prior.round.baseline!==data.rounds.baseline) break;
        const raw = localStorage.getItem(key(id));
        if (raw) {
          const value=JSON.parse(raw);
          if (value.fingerprint!==id) break;
          return {items:restore(value,changes),id,raw};
        }
        id = prior.round.previous;
      }
    } catch (_) { return {error:'未能读取上一轮回复，请核对备份后手动导入。'}; }
    return {};
  }
  function preview(prior,entries,changes,commentKey,accept) {
    const box = el('div','','round-responses');
    if (prior.error) { box.textContent=prior.error; return box; }
    const seen = new Set(entries.map(commentKey));
    const items = (prior.items || []).filter(e=>!seen.has(commentKey(e)));
    if (!items.length) return;
    const details = el('details'), counts = new Map();
    details.append(el('summary','预览接续结果'));
    for (const item of items) {
      const status=category(item,changes);
      counts.set(status,(counts.get(status)||0)+1);
      details.append(el('p',status+' · '+window.reviewResponses.heading(item)+' · '+item.text.slice(0,120)));
    }
    const status = el('p',[...counts].map(([k,n])=>k+' '+n).join('　'));
    box.append(el('strong','检测到上轮审稿回复 · 可接续 '+items.length+' 条'),status,details,
      button('接续并复核',()=>{
        try {
          if (localStorage.getItem(key(prior.id))!==prior.raw) throw Error();
        } catch (_) { status.textContent='上轮数据已更新或不可用，请刷新后再试。'; return; }
        accept(items);
      }));
    return box;
  }
  function missingRows(item,attached,visit,update) {
    item.missing.forEach((text,i)=>{
      const c=candidate(item.prior[i]);
      const row = el('div','','missing-link');
      const actions = el('div','','revision-bar');
      function remove() {
        item.missing.splice(i,1); item.prior.splice(i,1); update();
      }
      row.append(el('strong',c?'上轮修改已变化':'已撤回或无法唯一定位'),el('span',text));
      if (c) {
        row.append(button('本轮 #'+c.number+' · '+(c.after?.text || c.title).slice(0,500)+' →',()=>visit(c)));
        actions.append(button('确认关联本轮修改',()=>{
          if (!item.links.includes(c.id)) item.links.push(c.id);
          if (item.prior[i].after) item.comparisons[c.id]=item.prior[i].after;
          item.only=false;
          remove();
        }));
      }
      actions.append(button('移除旧关联',remove));
      row.append(actions); attached.append(row);
    });
  }
  window.reviewEvidence=Object.freeze({empty,restore,reference,warning,needs,previous,preview,missingRows});
})();
