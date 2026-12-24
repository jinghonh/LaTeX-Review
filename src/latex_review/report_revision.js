// Shared report navigation and change descriptions for revision tools.
(() => {
  'use strict';
  const data = window.reviewSections.readerData;
  const readonly = document.querySelector('meta[name="latex-review-readonly"]')?.content === 'snapshot';
  let nodes, changes;
  function getNodes() {
    if (!nodes) {
      nodes = new Map();
      for (const item of window.reviewSearch.items) {
        const text = item.original.replace(/\s+/g, ' ').trim();
        const section = item.section.join(' / ') || (item.target.closest('.node-abstract') ? '摘要' : '正文前置内容');
        nodes.set(item.side + '-' + item.id, {...item, text, section});
      }
    }
    return nodes;
  }
  function getChanges() {
    const nodes = getNodes();
    if (!changes) changes = Array.from(document.querySelectorAll('.change-card'), (card, i) => {
      const jump = card.querySelector('.change-jump'), target = jump.dataset;
      const before = nodes.get('old-' + target.old), after = nodes.get('new-' + target.new);
      const title = jump.querySelector('strong').textContent.trim();
      const excerpt = document.getElementById('inline-' + card.id)?.querySelector('.change-excerpt');
      const identity = data.rounds.changes[card.id];
      return {
        id:card.id, number:i+1, before, after, title, section:(after || before)?.section || '其他',
        source:card.dataset.source, uncertain:!!card.querySelector('[data-uncertain="1"]'),
        location:target.new ? target.newLocation : target.oldLocation,
        operation:card.dataset.kind, kind:jump.querySelector('.kind').textContent.trim(), detail:excerpt?.textContent.trim() || '',
        ...identity, reliable:identity.reliable && !card.querySelector('[data-uncertain="1"]')
      };
    });
    return changes;
  }
  function el(tag, text, cls) {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    if (cls) node.className = cls;
    return node;
  }
  // Figure nodes also contain local asset names and source locations. Never share those as prose.
  function excerpt(node) {
    if (!node) return '';
    if (node.type==='figure') return node.caption || '';
    if (node.type==='table' && node.rows?.length)
      return [node.caption,...node.rows.map(row=>row.join(' | '))].filter(Boolean).join('\n');
    return node.text;
  }
  function button(label, handler, cls) {
    const b = el('button', label, cls);
    b.type = 'button'; b.onclick = handler;
    return b;
  }
  function download(name, text, type) {
    const link = el('a');
    link.href = URL.createObjectURL(new Blob([text], {type:type+';charset=utf-8'}));
    link.download = name; link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  }
  const back = el('div', '', 'revision-return');
  const resume = button('', null);
  const dismiss = button('×', () => { back.hidden = true; });
  dismiss.setAttribute('aria-label', '关闭返回提示');
  back.hidden = true;
  back.append(resume,dismiss); document.body.append(back);

  function install(name, label, body, initialize) {
    const dialog = el('dialog', '', 'revision-dialog');
    dialog.id = name;
    dialog.setAttribute('aria-labelledby', name+'-title');
    dialog.innerHTML = '<div class="revision-heading"><div><h2 id="'+name+'-title">'+label+'</h2>' +
      '<p class="revision-progress"></p></div><div class="revision-tools"></div></div>' + body;
    const get = selector => dialog.querySelector(selector);
    const close = button('×', () => dialog.close(), 'revision-close');
    close.setAttribute('aria-label','关闭'+label);
    get('.revision-heading').append(close);
    document.body.append(dialog);
    let refresh;
    function prepare() {
      if (!refresh) refresh = initialize({dialog,get,visit});
      return refresh;
    }
    function open(target) {
      back.hidden = true;
      const update = prepare();
      update(target);
      dialog.showModal();
      if (target) get('[data-located]')?.scrollIntoView({block:'nearest'});
    }
    dialog.addEventListener('close', () => document.dispatchEvent(new Event('review-tasks-changed')));
    function visit({side,id,thread,quote}) {
      dialog.close();
      window.reviewWorkspace?.collapse();
      if (matchMedia('(max-width:1099px)').matches) {
        window.reviewSections.close();
        if (document.body.classList.contains('directory-open')) document.getElementById('close-changes').click();
      }
      const notes = document.getElementById('annotation-overview');
      if (notes) notes.open = false;
      if (thread) window.reviewAnnotations.reveal(thread);
      else if (side) window.reviewNavigation.node(side,id);
      else window.reviewNavigation.revisit(id);
      if (quote) window.reviewLinks?.highlight(id,quote);
      resume.textContent = '← 返回' + label;
      resume.onclick = () => open();
      back.hidden = false;
    }
    for (const opener of document.querySelectorAll('.open-'+name)) opener.onclick = () => open();
    return {open, prepare};
  }
  window.reviewRevision = Object.freeze({data, readonly, getNodes, getChanges, excerpt, el, button, download, install});
})();
