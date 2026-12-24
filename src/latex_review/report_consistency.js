// Explicit, local evidence checks. A finding is a prompt to review, never a paper diagnostic.
(() => {
  'use strict';
  const {getNodes, getChanges, el, button, install, readonly} = window.reviewRevision;
  const categories = {numbers:'数值差异', terms:'术语写法', acronyms:'缩写首现',
    symbols:'符号定义', orphan:'孤立内容', impact:'修改影响'};
  const prose = n => ['paragraph','caption','item','abstract','title'].includes(n.type);
  const closing = n => /conclusions?|summary|总结|结论|结语/i.test(n.section);
  function append(map, key, value) {
    if (!map.has(key)) map.set(key, []);
    map.get(key).push(value);
  }
  function cite(node, term = '', index = -1) {
    if (index < 0) index = Math.max(0,node.text.indexOf(term));
    const start = Math.max(0,index - 65), end = index + Math.max(term.length, 12) + 100;
    return {node, term, text:(start ? '…' : '') + node.text.slice(start,end) + (end < node.text.length ? '…' : '')};
  }

  const metrics = [
    ['Accuracy',/\baccuracy\b|准确率|正确率/i], ['Precision',/\bprecision\b|精确率|查准率/i],
    ['Recall',/\brecall\b|召回率|查全率/i], ['F1',/\bf1(?:[- ]score)?\b|F1值/i],
    ['AUC',/\b(?:roc[- ]?)?auc\b/i], ['Error rate',/\berror rate\b|错误率/i],
    ['Success rate',/\bsuccess rate\b|成功率/i]
  ];
  function metric(text) {
    const hits = metrics.filter(([,pattern]) => pattern.test(text));
    return hits.length === 1 ? hits[0][0] : null;
  }
  function quantities(node) {
    const result = [];
    function add(name, match, index) {
      result.push({name, value:Number(match[1]), evidence:cite(node,match[0],index)});
    }
    if (node.rows?.length) {
      const headers = node.rows[0];
      for (const row of node.rows.slice(1)) {
        row.forEach((cell,j) => {
          const m = cell.match(/^(\d+(?:\.\d+)?)\s*%?$/);
          if (!m) return;
          const context = (headers[j] || '') + ' ' + row[0];
          const name = metric(context);
          if (cell.includes('%') || context.includes('%') || (name && Number(m[1]) > 1 && Number(m[1]) <= 100))
            add(name,m,-1);
        });
      }
    } else if (prose(node) || node.type==='table') {
      let last = 0;
      for (const match of node.text.matchAll(/(\d+(?:\.\d+)?)\s*[%％]/g)) {
        const prefix = node.text.slice(Math.max(last,match.index-50), match.index).split(/[.;。；]/).pop();
        const suffix = node.text.slice(match.index + match[0].length).match(/^\s*(\w+|[\u4e00-\u9fa5]{2,3})/);
        add(metric(prefix) || metric(suffix?.[1] || ''), match, match.index);
        last = match.index + match[0].length;
      }
    }
    return result;
  }
  function checkNumbers(all, changed, report) {
    const current = new Map(), supported = new Set(), removed = new Map(), claims = new Map();
    for (const node of all) {
      if (node.side !== 'new') continue;
      const claim = closing(node) || node.section === '摘要' || /^abstract$/i.test(node.section);
      for (const q of quantities(node)) {
        if (q.name) append(current,q.name,q);
        if (claim) append(claims,q.value,q.evidence);
        else supported.add(q.value);
      }
    }
    const flagged = new Set();
    for (const [name,items] of current) {
      // A table may contain several models. Do not flag a claim matching any row.
      const tables = items.filter(q=>q.evidence.node.type==='table');
      const values = new Set(tables.map(q=>q.value));
      const unmatched = items.filter(q=>q.evidence.node.type!=='table' && !values.has(q.value));
      if (!unmatched.length) continue;
      const evidence = [...unmatched,...tables];
      const unique = new Set(evidence.map(q=>q.value));
      if (unique.size < 2 || new Set(evidence.map(q=>q.evidence.node.section)).size < 2 && !tables.length) continue;
      for (const q of unmatched) flagged.add(q.evidence);
      report('numbers',name+' · '+[...unique].map(n=>n+'%').join(' / '),
        '同名指标的百分比不同。请核对数据集、模型与统计口径。', evidence.map(q=>q.evidence));
    }
    for (const {before} of changed) {
      if (!before || closing(before) || before.section==='摘要') continue;
      for (const q of quantities(before))
        if (!supported.has(q.value) && claims.has(q.value)) append(removed,q.value,q.evidence);
    }
    for (const [value,items] of removed) {
      const stale = claims.get(value).filter(e=>!flagged.has(e));
      if (stale.length) report('orphan',value+'% · 结果依据可能已移除',
        '旧稿中的数值已从正文或表格消失，摘要或结论仍提到它。请确认还有对应依据。',[...items,...stale]);
    }
  }

  function checkLanguage(all, report) {
    const first = new Set(), terms = new Map(), variants = new Map(), symbols = new Map();
    const ignored = new Set(['FIG','TABLE','AND','THE','FOR','USA','UK','EU','PDF','URL','DOI','ISBN','IEEE','ACM']);
    for (const node of all) {
      if (node.side!=='new' || !prose(node)) continue;
      const text = node.text;
      for (const match of text.matchAll(/\b[A-Z][A-Z0-9]{1,9}\b/g)) {
        const key = match[0];
        if (ignored.has(key) || !/[A-Z].*[A-Z]/.test(key)) continue;
        const prefix = text.slice(Math.max(0,match.index-130),match.index);
        const suffix = text.slice(match.index+key.length, match.index+key.length+130);
        let expansion;
        if (/[(（]\s*$/.test(prefix) && /^\s*[)）]/.test(suffix)) {
          const words = prefix.slice(0,-1).match(/[A-Za-z]+/g) || [];
          expansion = words.slice(-key.length);
        } else {
          const full = suffix.match(/^\s*[(（]([A-Za-z -]+)[)）]/);
          if (full) expansion = full[1].match(/[A-Za-z]+/g);
        }
        const defined = expansion?.map(word=>word[0].toUpperCase()).join('')===key;
        const evidence = cite(node,key,match.index);
        if (!first.has(key)) {
          first.add(key);
          const chinese = /[\u4e00-\u9fa5]{2,}\s*[(（]\s*$/.test(prefix);
          if (!defined && !chinese && !/^\s*[(（][\u4e00-\u9fa5]{2,}[)）]/.test(suffix))
            report('acronyms',key+' · 首次出现未识别到全称','请确认是否需要在首次使用时给出完整名称。',[evidence]);
        }
        if (defined) {
          const phrase = expansion.join(' ').toLowerCase();
          if (!terms.has(key)) terms.set(key,new Map());
          if (!terms.get(key).has(phrase)) terms.get(key).set(phrase,evidence);
        }
      }
      for (const match of text.matchAll(/\b([a-zA-Z]{2,24})[‐‑-]([a-zA-Z]{2,24})\b/g)) {
        const phrase = (match[1] + ' ' + match[2]).toLowerCase();
        if (!variants.has(phrase)) variants.set(phrase,cite(node,match[0],match.index));
      }
      const definition = /(?:^|[^\p{L}\d_]|令|设)(\\[a-zA-Z]+|[A-Za-zα-ωΑ-Ω](?:_\w+)?)\s*(?:(?:denotes?|represents?|stands for|is defined as)\s+|(?:表示|代表|定义为)\s*)([^,.;:，。；：]{2,90})/gu;
      for (const match of text.matchAll(definition)) {
        const key = match[1], meaning = match[2].toLowerCase().replace(/^(the|a|an) /,'').trim();
        if (!symbols.has(key)) symbols.set(key,new Map());
        if (!symbols.get(key).has(meaning)) symbols.get(key).set(meaning,cite(node,key,match.index));
      }
    }
    for (const [key,map] of terms)
      if (map.size>1) report('terms',key+' · 多个英文全称','同一缩写对应不同名称，请核对是否指同一概念。',[...map.values()]);
    for (const node of all) {
      if (node.side!=='new' || !prose(node)) continue;
      for (const m of node.text.matchAll(/\b([A-Za-z]{2,24}) (?=([A-Za-z]{2,24})\b)/g)) {
        const phrase = m[1]+' '+m[2], key = phrase.toLowerCase();
        if (!variants.has(key)) continue;
        const a = variants.get(key);
        report('terms',a.term+' / '+phrase,'连字符用法有差异，请结合词性判断是否统一。',[a,cite(node,phrase,m.index)]);
        variants.delete(key);
      }
    }
    for (const [key,map] of symbols) {
      const definitions = [...map.values()];
      if (new Set(definitions.map(e=>e.node.section)).size>1)
        report('symbols',key+' · 跨章节定义不同','请确认符号的含义及适用范围。',definitions);
    }
  }

  function checkReferences(all, changed, report) {
    const refs = new Map(), labels = new Set();
    for (const node of all) if (node.side==='new') {
      for (const label of node.labels || []) labels.add(label);
      for (const key of new Set(node.references)) append(refs,key,cite(node));
    }
    for (const {before,after} of changed) {
      for (const key of before?.labels || []) if (!labels.has(key) && refs.has(key))
        report('orphan',key+' · 旧标签仍被引用','标签已移除或更名，请检查以下引用。',[cite(before),...refs.get(key)]);
      for (const key of after?.labels || []) if (refs.has(key))
        report('impact',key+' · '+refs.get(key).length+' 处引用',
          '首项为已改动的目标，后续为新稿中直接引用它的审阅节点。',[cite(after),...refs.get(key)]);
    }
  }
  function analyze() {
    const findings = [];
    function report(group,title,hint,evidence) {
      findings.push({group,title,hint,evidence,key:[group,evidence[0].node.id,title.slice(0,180)].join('|')});
    }
    const all = [...getNodes().values()], changed = getChanges();
    checkNumbers(all,changed,report);
    checkLanguage(all,report);
    checkReferences(all,changed,report);
    return findings;
  }

  let results;
  const tool = install('consistency','论文一致性检查',
    '<div class="revision-body"><aside><nav aria-label="检查类别"></nav>' +
    '<select aria-label="检查类别" class="revision-compact"></select>' +
    '<p>在浏览器本地检查。结果仅供核对，不修改论文或审阅状态。</p></aside>' +
    '<section><div class="revision-bar"><h3></h3><select aria-label="核对状态">' +
    '<option value="all">全部状态</option><option value="open">待核对</option><option value="done">已核对</option>' +
    '</select></div><p class="revision-notice" role="status"></p><div class="finding-list"></div></section></div>',
    ({get,visit}) => {
      const findings = results = analyze();
      if (!readonly) {
        window.reviewRecords.markAnalyzed();
        document.dispatchEvent(new Event('review-checks-updated'));
      }
      const nav = get('nav'), select = get('aside select'), state = get('section select');
      const list = get('.finding-list');
      const checked = window.reviewRecords.checkedFindings;
      const expanded = new Set();
      let active = 'all';
      const names = {all:'全部提示',...categories};
      const done = item => checked.has(item.key);
      function choose(value) {
        active = select.value = value;
        list.scrollTop = 0; render();
      }
      for (const [group,label] of Object.entries(names)) {
        const tab = button(label,()=>choose(group));
        tab.dataset.category = group;
        tab.append(el('span')); nav.append(tab);
        select.add(new Option(label,group));
      }
      select.onchange = () => choose(select.value);
      state.onchange = () => choose(active);
      if (readonly) state.hidden = true;
      function row(item,rowIndex) {
        const card = el('article','','finding');
        card.dataset.group = item.group;
        const heading = el('div','','finding-heading');
        heading.append(el('span',categories[item.group],'revision-tag'),el('strong',item.title));
        const check = button(done(item) ? '撤销核对' : '标为已核对', () => {
          if (readonly) return;
          if (done(item)) checked.delete(item.key); else checked.add(item.key);
          get('.revision-notice').textContent = window.reviewRecords.persist() ? '' : '无法保存到浏览器，请导出审阅备份。';
          render();
          list.querySelectorAll('.finding-heading button')[Math.min(rowIndex,list.children.length-1)]?.focus({preventScroll:true});
        });
        check.hidden = readonly;
        check.setAttribute('aria-pressed',String(done(item)));
        heading.append(check);
        card.append(heading,el('p',item.hint));
        for (const [index,e] of item.evidence.entries()) {
          const link = button('',()=>visit(e.node),'finding-link');
          link.append(el('span',(e.node.side==='old'?'修改前':'修改后')+' · '+e.node.section+'  ↗'));
          const quote = el('div');
          const pos = e.term ? e.text.indexOf(e.term) : -1;
          if (pos<0) quote.textContent = e.text;
          else quote.append(e.text.slice(0,pos),el('mark',e.term),e.text.slice(pos+e.term.length));
          link.append(quote);
          if (index===3) {
            const more = el('details');
            more.open = expanded.has(item);
            more.ontoggle = () => {
              if (more.open) expanded.add(item); else expanded.delete(item);
            };
            more.append(el('summary','其余 '+(item.evidence.length-3)+' 处证据')); card.append(more);
          }
          (index>=3 ? card.lastElementChild : card).append(link);
        }
        if (!readonly) card.append(button('转为待补修改',()=>window.reviewLinks.choose({finding:item}),'finding-task'));
        return card;
      }
      function render() {
        const confirmed = findings.filter(done).length;
        get('.revision-progress').textContent = '本地检查 · '+findings.length+' 条提示' +
          (readonly ? ' · 历史快照只读' : ' · 已核对 '+confirmed+' 条');
        const matches = findings.filter(item=>state.value==='all' || done(item)===(state.value==='done'));
        for (const [i,tab] of Array.from(nav.children).entries()) {
          const group = tab.dataset.category;
          const count = group==='all' ? matches.length : matches.filter(item=>item.group===group).length;
          tab.setAttribute('aria-pressed',String(group===active));
          tab.lastElementChild.textContent = count;
          select.options[i].text = names[group]+' · '+count;
        }
        const visible = matches.filter(item=>active==='all' || item.group===active);
        get('h3').textContent = names[active]+' · '+visible.length;
        const scroll = list.scrollTop;
        list.replaceChildren(...visible.map(row));
        list.scrollTop = scroll;
        if (!visible.length) list.append(el('p',findings.length ? '此筛选下没有提示。' :
          '当前规则未发现需要核对的线索。请继续人工确认语义与数据。','revision-empty'));
      }
      return target => {
        if (!target) return render();
        state.value = 'all';
        choose(target.group);
        const index = findings.filter(f=>f.group===target.group).indexOf(target);
        list.children[index]?.setAttribute('data-located','');
      };
    });
  window.reviewConsistency = Object.freeze({categories, open:tool.open,
    keys() { return new Set((results || analyze()).map(item=>item.key)); },
    find(key) { tool.prepare(); return results.find(f=>f.key===key); },
    findings() {
      if (window.reviewRecords.analyzed) tool.prepare();
      return results;
    }
  });
})();
