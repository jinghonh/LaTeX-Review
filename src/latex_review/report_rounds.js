(() => {
  'use strict';
  const labels = {added:'本轮新增', revised:'再次修改', uncertain:'需确认', same:'内容未变'};
  const key = fingerprint => 'latex-review-reader-v1:' + fingerprint;
  const validId = value => typeof value === 'string' && /^[a-f0-9]{64}$/.test(value);

  function index(entries, field='anchor') {
    const byAnchor = new Map();
    for (const entry of entries) {
      if (!entry || typeof entry.anchor !== 'string' || typeof entry.content !== 'string' ||
          typeof entry.id !== 'string' || typeof entry.title !== 'string') throw Error('上一轮索引无效');
      const value = entry[field];
      if (value) byAnchor.set(value, byAnchor.has(value) ? null : entry);
    }
    return byAnchor;
  }

  function compare(entries, previous, records) {
    const old = index(previous.round.entries), current = index(entries);
    const oldGaps = index(previous.round.entries,'gap'), newGaps = index(entries,'gap');
    const revised = new Set();
    for (const entry of entries) {
      const prior = old.get(entry.anchor);
      if (!entry.reliable || !current.get(entry.anchor) || prior === null || (prior && !prior.reliable)) {
        entry.status = 'uncertain';
      } else if (!prior) {
        const candidate = entry.gap && newGaps.get(entry.gap) && oldGaps.get(entry.gap);
        if (candidate?.reliable && !current.has(candidate.anchor)) {
          entry.status = 'revised';
          revised.add(candidate.anchor);
        } else entry.status = 'added';
      } else if (prior.content !== entry.content) {
        entry.status = 'revised';
      } else {
        entry.status = 'same';
        const record = previous.records[prior.id];
        if (!record || Object.hasOwn(records, entry.id)) continue;
        if (!['reviewed','pending','unreviewed'].includes(record.state) ||
            typeof record.note !== 'string' || record.note.length > 10000) continue;
        records[entry.id] = {state:record.state, note:record.note};
        entry.inherited = record.state;
      }
    }
    const withdrawn = previous.round.entries.filter(entry => !current.has(entry.anchor) && !revised.has(entry.anchor)).map(entry => ({
      title:entry.title, uncertain:!entry.reliable || !old.get(entry.anchor),
      pending:previous.records[entry.id]?.state === 'pending'
    }));
    return {previous:previous.fingerprint, withdrawn};
  }

  function mount(round, cards, persist) {
    const bar = document.createElement('div');
    bar.id = 'round-summary';
    bar.innerHTML = '<div class="round-overview"><strong>增量审阅</strong><span></span></div>' +
      '<div class="round-actions"><select id="round-filter" aria-label="本轮筛选"></select>' +
      '<button type="button" id="start-round">开始审阅本轮变化</button></div>';
    const byId = new Map(round.entries.map(e=>[e.id,e]));
    const count = fn => round.entries.filter(fn).length;
    const delta = count(e=>e.status !== 'same');
    const reviewed = count(e=>e.inherited === 'reviewed'), pending = count(e=>e.inherited === 'pending');
    const summary = bar.querySelector('.round-overview span');
    summary.textContent = '沿用已审阅 ' + reviewed + ' · 沿用待处理 ' + pending + ' · 本轮新增 ' +
      count(e=>e.status==='added') + ' · 再次修改 ' + count(e=>e.status==='revised') +
      (count(e=>e.status==='uncertain') ? ' · 需确认 ' + count(e=>e.status==='uncertain') : '');
    const filter = bar.querySelector('select');
    filter.append(new Option('全部变更 · ' + cards.length,'all'),new Option('只看本轮变化 · ' + delta,'delta'));
    filter.options[1].disabled = !delta;
    for (const [value,label] of Object.entries(labels)) {
      const n = count(e=>e.status===value);
      if (n) filter.append(new Option(label+' · '+n,value));
    }
    if ([...filter.options].some(o=>!o.disabled && o.value===round.filter)) filter.value=round.filter;
    const action = bar.querySelector('#start-round');
    const quick = document.createElement('button');
    quick.id='quick-round'; quick.type='button';
    document.querySelector('#report-more .more-panel')?.prepend(quick);
    function sync() {
      round.filter = filter.value;
      quick.textContent = filter.value==='all' ? '只看本轮变化 · '+delta : '取消本轮筛选';
      quick.disabled = filter.value==='all' && !delta;
      action.textContent = !delta ? '本轮无新增改动' : filter.value==='delta' ? '继续审阅本轮变化' : '开始审阅本轮变化';
    }
    for (const card of cards) {
      const entry = byId.get(card.id);
      card.dataset.round = entry.status;
      const badge = document.createElement('span');
      badge.className = 'round-label';
      badge.textContent = labels[entry.status];
      if (entry.inherited) badge.title = '内容未变，已沿用上轮的审阅记录';
      badge.dataset.round = entry.status;
      card.querySelector('.card-meta')?.append(badge);
      document.getElementById('inline-'+card.id)?.querySelector('.change-label')?.append(badge.cloneNode(true));
    }
    if (round.withdrawn.length) {
      const detail = document.createElement('details'), title = document.createElement('summary');
      detail.className='round-withdrawn';
      title.textContent='上轮变更中已撤回或未匹配的项目 · '+round.withdrawn.length;
      const list = document.createElement('ul');
      for (const item of round.withdrawn) {
        const li = document.createElement('li');
        li.textContent = (item.uncertain ? '未匹配' : '已撤回') + (item.pending ? ' · 上轮待处理' : '') + ' · ' + item.title;
        list.append(li);
      }
      detail.append(title,list); bar.append(detail);
    }
    document.querySelector('.reader-tools').append(bar);
    sync();
    filter.onchange=()=>{ sync(); window.reviewNavigation.filter(); persist(); };
    function start() {
      window.reviewPlaces?.checkpoint();
      filter.value='delta'; sync();
      const target = cards.find(card=>card.dataset.round!=='same' && card.dataset.reviewState!=='reviewed') ||
        cards.find(card=>card.dataset.round!=='same');
      window.reviewNavigation.filter();
      if (target) window.reviewNavigation.revisit(target.id);
      persist();
    }
    action.disabled=!delta;
    action.onclick=start;
    quick.onclick=()=>{ if(filter.value==='all') start(); else { filter.value='all'; filter.onchange(); } };
    document.addEventListener('review-round-revealed',()=>{sync(); persist();});
  }

  window.installReviewRounds = function(data,cards,saved,records,persist) {
    const config = data.rounds;
    if (!config || !validId(config.project) || !validId(config.baseline)) return null;
    const pointer = 'latex-review-round-v1:' + config.baseline;
    const entries = cards.map(card=>{
      const item=config.changes[card.id];
      return {
        id:card.id, ...item,
        reliable:item.reliable && !card.querySelector('.card-meta[data-uncertain="1"]'),
        title:card.querySelector('.change-jump strong').textContent.trim().slice(0,100)
      };
    });
    const round = {project:config.project,baseline:config.baseline,entries};
    const existing = saved?.round;
    if (existing && existing.baseline===config.baseline && existing.project===config.project &&
        Array.isArray(existing.entries) && existing.entries.length===entries.length) {
      if (existing.previous) {
        const byId = new Map(existing.entries.map(entry=>[entry.id,entry]));
        if (entries.every(e=>Object.hasOwn(labels,byId.get(e.id)?.status)) && Array.isArray(existing.withdrawn)) {
          for (const entry of entries) {
            const prior=byId.get(entry.id);
            entry.status=prior.status; entry.inherited=prior.inherited;
          }
          Object.assign(round,{previous:existing.previous,withdrawn:existing.withdrawn,filter:existing.filter});
        }
      }
    } else {
      const fingerprint = localStorage.getItem(pointer);
      if (validId(fingerprint) && fingerprint!==data.fingerprint) {
        const previous = JSON.parse(localStorage.getItem(key(fingerprint)));
        if (previous?.version===1 && previous.fingerprint===fingerprint && previous.round?.baseline===config.baseline &&
            previous.round.project===config.project && Array.isArray(previous.round.entries) && previous.records) {
          Object.assign(round,compare(entries,previous,records));
        }
      }
    }
    if (round.previous) mount(round,cards,persist);
    return {round,register() {
      // A late pagehide or revisiting an older report must not move the pointer backwards.
      if (!existing || !localStorage.getItem(pointer)) localStorage.setItem(pointer,data.fingerprint);
    }};
  };
})();
