(() => {
  'use strict';
  const data = window.reviewSections?.readerData || JSON.parse(document.getElementById('reader-data').textContent);
  // Detached clones in the live document can fetch every lazy image.
  const inert = document.implementation.createHTMLDocument('');
  const normalize = text => text.toLocaleLowerCase();
  const items = [];
  data.nodes.forEach(item => {
    const target = document.getElementById(item.side + '-' + item.id);
    if (!target?.classList.contains('review-node')) return;
    const copy = inert.importNode(target,true);
    copy.querySelectorAll('.review-node,.change-anchor,.inline-change,.change-review-editor,.translation-block,.deletion-marker,.change-trigger,.annotation-card,.annotation-toolbar,.annotation-mark,.translation-item-controls,button,input,select,textarea').forEach(node => {
      if (node.classList.contains('change-trigger') || node.classList.contains('annotation-mark'))
        node.replaceWith(...node.childNodes);
      else node.remove();
    });
    // Keep the table grid before math layout and annotations can change cell text.
    const grids = !data.live && item.type === 'table' ? [...copy.querySelectorAll('table.table-preview')] : [];
    // Preserve shapes for proofing, without treating merged or nested cells as a rectangular data set.
    const complex = grids.length > 1 || grids[0]?.querySelector('[colspan],[rowspan]');
    const rows = grids.length && !complex ? Array.from(grids[0].rows,
      row => Array.from(row.cells, cell => cell.textContent.trim())) : undefined;
    const tables = complex ? grids.map(grid => Array.from(grid.rows, row => Array.from(row.cells,
      cell => ({value:cell.textContent.trim(), width:cell.colSpan, height:cell.rowSpan})))) : undefined;
    const caption = copy.querySelector('figcaption,.table-caption')?.textContent.trim();
    const missingAsset = !!copy.querySelector('.asset-missing');
    const original = copy.textContent || '';
    items.push({...item, rows, tables, caption, missingAsset, target, original, sectionKey: JSON.stringify(item.section),
      text: original + ' ' + (item.citations || []).join(' ')});
  });
  function find(query, sectionKey = 'all', scope = 'all') {
    query = normalize(query.trim());
    return items.flatMap(item => {
      if (sectionKey !== 'all' && sectionKey !== item.sectionKey) return [];
      if (['old','new'].includes(scope) && item.side !== scope) return [];
      const keys = (item.citations || []).join(' ');
      let text = scope === 'citations' ? keys : item.text;
      if (['old','new'].includes(scope) && keys) text = text.slice(0,-keys.length);
      if (!text && scope === 'citations') return [];
      const translated = scope === 'translation' || (query && !normalize(text).includes(query));
      if (translated) {
        if (scope !== 'all' && scope !== 'translation') return [];
        text = Array.from(item.target.querySelectorAll('.translation-block'))
          .filter(block => block.closest('.review-node') === item.target)
          .map(block => {
            const copy = inert.importNode(block,true);
            copy.querySelectorAll('.translation-label,.annotation-card,.review-node,button,input,select,textarea')
              .forEach(node => node.remove());
            return copy.textContent;
          }).join(' ');
        if (!text || !normalize(text).includes(query)) return [];
      }
      const start = Math.max(0, normalize(text).indexOf(query) - 35);
      return [{...item, translated: !!translated, snippet: text.slice(start, start + Math.max(160, query.length + 35)).trim()}];
    });
  }

  function highlight(matches, query) {
    if (!window.CSS?.highlights || !window.Highlight) return;
    CSS.highlights.delete('review-search');
    if (!query) return;
    const ranges = new Highlight();
    // Use DOM ranges across inline markup. Wrapping the text would invalidate annotation offsets.
    for (const {target, translated} of matches) {
      const walker = document.createTreeWalker(target, NodeFilter.SHOW_TEXT);
      let text = '';
      const nodes = [];
      while (walker.nextNode()) {
        const node = walker.currentNode, parent = node.parentElement;
        if (parent.closest('.review-node') !== target ||
            !!parent.closest('.translation-block') !== translated ||
            parent.closest('.translation-label,.annotation-mark,.change-anchor,.inline-change,.annotation-card,.translation-item-controls,.deletion-marker,button:not(.change-trigger),input,textarea,select')) continue;
        nodes.push({node, start:text.length});
        text += node.data;
      }
      let first = 0;
      for (const match of text.matchAll(query)) {
        const end = match.index + match[0].length;
        while (nodes[first+1]?.start <= match.index) first++;
        let last = first;
        while (nodes[last+1]?.start < end) last++;
        const range = new Range();
        range.setStart(nodes[first].node, match.index - nodes[first].start);
        range.setEnd(nodes[last].node, end - nodes[last].start);
        ranges.add(range);
      }
    }
    CSS.highlights.set('review-search', ranges);
  }

  function connect({input, panel, results, status, section, visit, save, savedScope}) {
    const live = data.live || panel.id === 'live-navigation';
    const scope = document.createElement('select');
    scope.id = 'search-scope';
    scope.setAttribute('aria-label', '搜索范围');
    scope.append(new Option('全部内容', 'all'));
    if (!live) scope.append(new Option('修改后原文', 'new'), new Option('修改前原文', 'old'));
    else scope.append(new Option('当前原文', 'new'));
    scope.append(new Option('仅已有译文', 'translation'), new Option('仅引用键', 'citations'));
    if ([...scope.options].some(o => o.value === savedScope)) scope.value = savedScope;
    const filters = document.createElement('div');
    filters.className = 'search-filters'; filters.append(scope);
    input.after(filters);
    if (section) {
      section.setAttribute('aria-label', '章节');
      filters.append(section);
    }
    const bar = document.createElement('div'), navigator = document.createElement('div');
    bar.className = 'search-steps'; navigator.className = 'search-float'; navigator.hidden = true;
    status.before(bar); bar.append(status); document.body.append(navigator);
    const button = (parent, label, handler) => {
      const b = document.createElement('button');
      b.type = 'button'; b.textContent = label; b.onclick = handler; parent.append(b); return b;
    };
    let matches = [], cursor = -1;
    function open() {
      document.getElementById('review-checklist')?.close();
      if (document.body.classList.contains('focus-reading')) document.getElementById('exit-focus')?.click();
      window.reviewWorkspace?.collapse();
      if (matchMedia('(max-width:1099px)').matches) {
        window.reviewSections?.close();
        if (document.body.classList.contains('directory-open')) document.getElementById('close-changes').click();
      }
      const annotations = document.getElementById('annotation-overview');
      if (annotations?.open) annotations.open = false;
      panel.open = true; navigator.hidden = true;
      if (matches.length && !CSS.highlights?.has('review-search')) refresh();
      input.focus({preventScroll:true}); input.select();
      if (!live) input.scrollIntoView({block:'center'});
    }
    const back = button(navigator, '', open);
    back.title = '返回搜索结果';
    const step = delta => go(cursor < 0 && delta < 0 ? matches.length - 1 : cursor + delta);
    for (const parent of [bar, navigator]) {
      button(parent, '上一条', () => step(-1)).title = '上一条搜索结果（Shift + Enter）';
      button(parent, '下一条', () => step(1)).title = '下一条搜索结果（Enter）';
    }
    const dismiss = button(navigator, '×', () => {
      navigator.hidden = true;
      CSS.highlights?.delete('review-search');
      document.querySelector('.search-target')?.classList.remove('search-target');
    });
    dismiss.setAttribute('aria-label','关闭搜索导航');
    function position(index) {
      if (!matches.length) return;
      cursor = (index + matches.length) % matches.length;
      results.querySelector('[aria-current]')?.removeAttribute('aria-current');
      const active = results.children[cursor].firstElementChild;
      active.setAttribute('aria-current','true');
      back.textContent = (cursor + 1) + ' / ' + matches.length;
      status.textContent = '第 ' + (cursor + 1) + ' 条，共 ' + matches.length + ' 条';
      navigator.hidden = false;
    }
    function go(index) {
      if (!matches.length) return;
      position(index);
      if (live) panel.open = false;
      visit(matches[cursor]);
    }
    function refresh(keepPosition = true) {
      const previous = matches[cursor];
      const text = input.value.trim();
      const query = text && new RegExp(text.replace(/[.*+?^$(){}|[\]\\]/g, '\\$&'), 'gi');
      const empty = !text && (!section || section.value === 'all');
      matches = empty ? [] : find(text, section?.value, scope.value);
      // Changing translation mode may synchronously refresh results during a jump.
      const retained = previous && keepPosition && !navigator.hidden ?
        matches.findIndex(m => m.target === previous.target && m.translated === previous.translated) : -1;
      if (retained < 0 && previous) {
        previous.target.classList.remove('search-target');
        if (live && !navigator.hidden && keepPosition) panel.open = true;
      }
      cursor = -1; navigator.hidden = true; results.replaceChildren();
      highlight(matches, scope.value === 'citations' ? '' : query);
      bar.querySelectorAll('button').forEach(b => b.disabled = !matches.length);
      matches.forEach((item, index) => {
        const li = document.createElement('li');
        const prefix = live ? '' : (item.side === 'old' ? '修改前' : '修改后') + ' · ' + (item.section.join(' / ') || '正文前置内容') + ' · ';
        const b = button(li, prefix + (item.translated ? '中文译文 · ' : ''), () => go(index));
        let start = 0;
        if (query) for (const match of item.snippet.matchAll(query)) {
          const mark = document.createElement('mark'); mark.textContent = match[0];
          b.append(item.snippet.slice(start, match.index), mark);
          start = match.index + match[0].length;
        }
        b.append(item.snippet.slice(start)); results.append(li);
      });
      status.textContent = empty ? (live ? '输入文字搜索当前论文。' : '输入文字，或选择章节。') :
        matches.length ? '找到 ' + matches.length + ' 处内容。' : '没有匹配内容。';
      if (retained >= 0) position(retained);
    }
    const changed = () => { refresh(false); save?.(); };
    input.addEventListener('input', changed);
    for (const field of [section,scope]) field?.addEventListener('change', changed);
    document.getElementById('open-search')?.addEventListener('click', open);
    input.setAttribute('aria-keyshortcuts', 'Control+k Meta+k');
    document.addEventListener('keydown', e => {
      if (e.defaultPrevented || e.isComposing || e.altKey || e.target.closest('dialog:not(#review-checklist)')) return;
      if ((e.ctrlKey || e.metaKey) && !e.shiftKey && e.key.toLowerCase() === 'k') {
        e.preventDefault(); open(); return;
      }
      if (!matches.length || e.ctrlKey || e.metaKey || e.target.closest('dialog')) return;
      const inSearch = e.target === input;
      const onHit = !navigator.hidden && e.target === matches[cursor]?.target;
      if (onHit && e.key === 'Escape') {
        e.preventDefault(); e.stopPropagation(); dismiss.click(); return;
      }
      if ((inSearch || onHit) && ['Enter','ArrowUp','ArrowDown'].includes(e.key)) {
        e.preventDefault(); step(e.shiftKey || e.key === 'ArrowUp' ? -1 : 1);
      }
    }, true);
    return () => refresh();
  }
  window.reviewSearch = Object.freeze({items, find, connect});
})();
