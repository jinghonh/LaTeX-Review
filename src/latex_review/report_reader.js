(function () {
  'use strict';
  const readonly = document.querySelector('meta[name="latex-review-readonly"]')?.content === 'snapshot';
  const data = JSON.parse(document.getElementById('reader-data').textContent);
  const cards = Array.from(document.querySelectorAll('.change-card'));
  const ids = new Set(cards.map(card => card.id));
  const key = 'latex-review-reader-v1:' + data.fingerprint;
  const storageStatus = document.getElementById('review-storage-status');
  const progress = document.getElementById('review-progress');
  const stateInput = document.getElementById('review-state');
  const noteInput = document.getElementById('review-note');
  const reviewFilter = document.getElementById('review-filter');
  const stateLabels = {unreviewed: '未审阅', reviewed: '已审阅', pending: '待处理'};
  const navigation = window.reviewNavigation;
  const actions = document.getElementById('review-actions');
  const reviewedNext = document.getElementById('review-next');
  const pendingNext = document.getElementById('pending-next');
  const undoButton = document.getElementById('undo-review');
  const undoStack = [];
  let beforeFocus = null, savedReview = null, rounds = null;
  let records = Object.create(null), current = null, ui = {}, restoring = true;
  function validRecords(value) {
    if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('审阅记录格式无效。');
    const result = Object.create(null);
    for (const [id, record] of Object.entries(value)) {
      if (!ids.has(id) || !record || !Object.hasOwn(stateLabels, record.state) ||
          typeof record.note !== 'string' || record.note.length > 10000) throw new Error('审阅记录包含无效变更或备注。');
      result[id] = {state: record.state, note: record.note};
    }
    return result;
  }
  function readEnvelope(value) {
    if (!value || value.version !== 1 || (value.fingerprint !== data.fingerprint &&
        !(data.rounds?.legacy && value.fingerprint === data.rounds.legacy)))
      throw new Error('备份不属于当前报告，或备份版本不受支持。');
    return validRecords(value.records);
  }
  try {
    const saved = readonly ? null : localStorage.getItem(key) ||
      (data.rounds?.legacy && localStorage.getItem('latex-review-reader-v1:' + data.rounds.legacy));
    if (saved) {
      const value = JSON.parse(saved);
      records = readEnvelope(value);
      savedReview = value;
      ui = value.ui && typeof value.ui === 'object' ? value.ui : {};
    }
  } catch (error) {
    storageStatus.textContent = '无法恢复浏览器记录：' + error.message + ' 本次仍可审阅并导出备份。';
  }
  function snapshot() {
    const fields = ['kind-filter', 'category-filter', 'reading-mode', 'layout-mode', 'translation-mode', 'review-filter', 'section-filter'];
    const values = Object.fromEntries(fields.map(id => [id, document.getElementById(id).value]));
    return {...values, scrollMode: navigation.scrollMode, sync: navigation.scrollMode === 'shared',
      selected: navigation.selected(), resumeAfter: navigation.resumeAfter, scrollY: window.scrollY,
      compareScrollTop: document.querySelector('main').scrollTop,
      desk:window.reviewWorkspace?.snapshot(), bookmarks:window.reviewPlaces?.bookmarks() || ui.bookmarks || [], analyzed,
      checkedDiagnostics:[...checkedDiagnostics], checkedFindings:[...checkedFindings], checkedProofs:[...checkedProofs],
      searchScope: document.getElementById('search-scope')?.value,
      readerOpen: document.getElementById('reader-tools').open, query: document.getElementById('report-search').value,
      sections: beforeFocus?.sections || window.reviewSections.snapshot(),
      directoryOpen: beforeFocus?.directoryOpen ?? document.body.classList.contains('directory-open'),
      panels: Object.fromEntries(['old', 'new'].map(side => [side,
        document.querySelector('.preview-side[data-side="' + side + '"]').scrollTop]))};
  }
  function envelope() { return {version: 1, fingerprint: data.fingerprint, records, ui: snapshot()}; }
  function persist() {
    if (readonly || restoring) return;
    try { localStorage.setItem(key, JSON.stringify({...envelope(),round:rounds?.round})); return true; }
    catch (error) { storageStatus.textContent = '浏览器无法保存记录；请导出 JSON 备份。'; return false; }
  }
  const checkedDiagnostics = new Set(Array.isArray(ui.checkedDiagnostics) ? ui.checkedDiagnostics : []);
  const checkedProofs = new Set(Array.isArray(ui.checkedProofs) ? ui.checkedProofs : []);
  const checkedFindings = new Set(Array.isArray(ui.checkedFindings) ? ui.checkedFindings : []);
  let analyzed = ui.analyzed === true || !!checkedFindings.size;
  window.reviewRecords = Object.freeze({
    get analyzed() { return analyzed; },
    markAnalyzed() { if (!analyzed) { analyzed = true; persist(); } },
    get desk() { return ui.desk; },
    get savedTranslation() { return ui['translation-mode']; },
    get bookmarks() { return ui.bookmarks; },
    get priorFingerprint() { return rounds?.round.previous; },
    get previous() { return !savedReview && rounds?.round.previous; },
    note(id) { return records[id]?.note || ''; },
    records:()=>structuredClone(records), validRecords,
    merge(incoming,checks,marks) {
      if (readonly) return;
      if (incoming) {
        Object.assign(records,validRecords(incoming));
        undoStack.length=0;
        undoButton.disabled=true;
      }
      if (checks) {
        checks.diagnostics.forEach(k=>checkedDiagnostics.add(k));
        checks.findings.forEach(k=>checkedFindings.add(k));
        checks.proofs?.forEach(k=>checkedProofs.add(k));
        analyzed ||= checks.analyzed || !!checkedFindings.size;
      }
      if (marks) window.reviewPlaces.merge(marks,false,true);
      renderProgress(); select(current); navigation.filter({keepPosition:true});
      if (!persist()) throw Error('审阅数据仅在本页生效，请重新导出。');
      document.dispatchEvent(new Event('review-checks-updated'));
    },
    checkedDiagnostics, checkedFindings, checkedProofs, persist
  });
  if (!readonly && data.rounds && window.installReviewRounds) {
    try { rounds = window.installReviewRounds(data,cards,savedReview,records,persist); }
    catch (_) { storageStatus.textContent = '无法接续上一轮审阅，请核对本轮变更。'; }
  }
  const editors = new Map();
  function renderProgress(changedId) {
    let reviewed = 0, pending = 0;
    cards.forEach(card => {
      const state = records[card.id]?.state || 'unreviewed';
      if (state === 'reviewed') reviewed++;
      if (state === 'pending') pending++;
      if (changedId && changedId !== card.id) return;
      card.dataset.reviewState = state;
      let badge = card.querySelector('.review-badge');
      if (!badge) { badge = document.createElement('span'); badge.className = 'review-badge'; card.append(badge); }
      badge.textContent = stateLabels[state];
      const inlineState = document.getElementById('inline-' + card.id)?.querySelector('.inline-state');
      if (inlineState) {
        inlineState.textContent = state === 'unreviewed' ? '' : stateLabels[state];
        inlineState.dataset.state = state;
      }
      (editors.get(card.id) || []).forEach(editor => {
        editor.state.value = state;
        editor.note.value = records[card.id]?.note || '';
      });
    });
    window.reviewSections.counts();
    document.dispatchEvent(new Event('review-tasks-changed'));
    progress.textContent = '已审阅 ' + reviewed + ' / ' + cards.length + ' · 待处理 ' + pending;
  }
  function select(id) {
    current = ids.has(id) ? id : null;
    stateInput.disabled = noteInput.disabled = readonly || !current;
    if (actions) reviewedNext.disabled = pendingNext.disabled = readonly || !current;
    stateInput.value = records[current]?.state || 'unreviewed';
    noteInput.value = records[current]?.note || '';
    document.getElementById('review-current').textContent = current ?
      '当前：第 ' + (cards.findIndex(card => card.id === current) + 1) + ' 项主变更' : '先选择一项主变更。';
  }
  document.addEventListener('review-selection', event => { select(event.detail); persist(); });
  function setState(id, state, advance = false) {
    if (readonly || !id) return;
    const previous = records[id]?.state || 'unreviewed';
    if (previous !== state) {
      undoStack.push({id, previous, existed: Object.hasOwn(records, id)});
      undoButton.disabled = false;
      records[id] = {state, note: records[id]?.note || ''};
      renderProgress(id);
      select(current);
      if (reviewFilter.value !== 'all') navigation.filter({keepPosition: true});
    }
    if (advance) {
      const moved = navigation.advance();
      const number = cards.findIndex(card => card.id === id) + 1;
      const end = cards.some(card => !card.hidden) ? '已到最后一处' : '当前筛选已无变更';
      navigation.notify('第 ' + number + ' 项 · ' + stateLabels[state] + (moved ? '' : ' · ' + end));
    }
    persist();
  }
  function undo() {
    const last = undoStack.pop();
    if (!last) return;
    const {id, previous, existed} = last;
    if (!existed && !records[id].note) delete records[id];
    else records[id].state = previous;
    undoButton.disabled = !undoStack.length;
    renderProgress(id);
    navigation.filter();
    navigation.revisit(id);
    navigation.notify('已撤销 · 恢复为' + stateLabels[previous]);
    persist();
  }
  function editNote(id, note) {
    if (readonly || !id) return;
    records[id] = {state: records[id]?.state || 'unreviewed', note};
    for (const editor of editors.get(id) || []) editor.note.value = note;
    if (current === id) noteInput.value = note;
    persist();
  }
  if (actions && !readonly) {
    actions.hidden = !cards.length;
    undoButton.disabled = true;
    document.getElementById('review-feedback').textContent = '';
    select(null);
    reviewedNext.addEventListener('click', () => setState(current, 'reviewed', true));
    pendingNext.addEventListener('click', () => setState(current, 'pending', true));
    undoButton.addEventListener('click', undo);
    document.addEventListener('keydown', event => {
      const target = event.target;
      if (window.reviewPreferences || !event.altKey || event.ctrlKey || event.metaKey || event.defaultPrevented ||
          event.isComposing || event.repeat || target.isContentEditable ||
          target.closest('input, textarea, select, dialog, .annotation-overview, #report-more')) return;
      if (event.key === 'Enter' && current) {
        event.preventDefault();
        setState(current, event.shiftKey ? 'pending' : 'reviewed', true);
      } else if (!event.shiftKey && event.code === 'KeyZ' && undoStack.length) {
        event.preventDefault();
        undo();
      }
    });
  }
  stateInput.addEventListener('change', () => setState(current, stateInput.value));
  noteInput.addEventListener('input', () => editNote(current, noteInput.value));
  reviewFilter.addEventListener('change', () => { navigation.filter(); persist(); });
  cards.forEach((card, index) => {
    if (readonly) return;
    const controls = [];
    for (const container of [card, document.getElementById('inline-' + card.id)]) {
      if (!container) continue;
      const editor = document.createElement('div'); editor.className = 'change-review-editor';
      const state = document.createElement('select');
      state.setAttribute('aria-label', '第 ' + (index + 1) + ' 项主变更审阅状态');
      for (const [value, label] of Object.entries(stateLabels)) {
        const option = document.createElement('option'); option.value = value; option.textContent = label; state.append(option);
      }
      const note = document.createElement('textarea'); note.rows = 2; note.maxLength = 10000;
      note.placeholder = '记录审阅备注'; note.setAttribute('aria-label', '第 ' + (index + 1) + ' 项主变更备注');
      editor.append(state, note); container.append(editor); controls.push({state, note});
      state.addEventListener('change', () => setState(card.id, state.value));
      note.addEventListener('input', () => editNote(card.id, note.value));
    }
    editors.set(card.id, controls);
  });
  document.getElementById('review-export').addEventListener('click', () => {
    const blob = new Blob([JSON.stringify(envelope(), null, 2)], {type: 'application/json'});
    const url = URL.createObjectURL(blob), link = document.createElement('a');
    link.href = url; link.download = 'review-' + data.fingerprint.slice(0, 12) + '.json'; link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
  document.getElementById('review-import').disabled = readonly;
  document.getElementById('review-import').addEventListener('change', async event => {
    if (readonly) return;
    const file = event.target.files[0];
    if (!file) return;
    try {
      if (file.size > 5 * 1024 * 1024) throw new Error('备份超过 5 MiB。');
      const backup = JSON.parse(await file.text());
      const incoming = readEnvelope(backup);
      if (Array.isArray(backup.ui?.checkedDiagnostics)) {
        const known = new Set([...document.querySelectorAll('.diagnostic-row')].map(row=>row.dataset.key));
        for (const key of backup.ui.checkedDiagnostics) if (known.has(key)) checkedDiagnostics.add(key);
      }
      if (Array.isArray(backup.ui?.checkedFindings)) {
        for (const key of backup.ui.checkedFindings)
          if (typeof key === 'string' && key.length < 300) checkedFindings.add(key);
      }
      if (Array.isArray(backup.ui?.checkedProofs)) {
        for (const key of backup.ui.checkedProofs)
          if (typeof key==='string' && key.length<300) checkedProofs.add(key);
      }
      window.reviewPlaces?.merge(backup.ui?.bookmarks);
      if (backup.ui?.analyzed === true || checkedFindings.size) analyzed = true;
      let added = 0, retained = 0;
      for (const [id, record] of Object.entries(incoming)) {
        if (Object.hasOwn(records, id)) retained++;
        else { records[id] = record; added++; }
      }
      renderProgress(); select(current); navigation.filter();
      const saved = persist();
      storageStatus.textContent = '导入完成：补充 ' + added + ' 项，保留本地 ' + retained + ' 项。' +
        (saved ? '' : ' 浏览器无法保存记录；请导出 JSON 备份。');
    } catch (error) { storageStatus.textContent = '导入失败：' + error.message; }
    event.target.value = '';
  });

  const searchItems = window.reviewSearch.items;
  const searchInput = document.getElementById('report-search');
  const sectionFilter = document.getElementById('section-filter');
  const searchStatus = document.getElementById('search-status');
  const results = document.getElementById('search-results');
  const sections = new Map();
  searchItems.forEach(item => {
    sections.set(item.sectionKey, item.section.join(' / ') || '正文前置内容');
  });
  for (const [value, label] of sections) {
    const option = document.createElement('option'); option.value = value; option.textContent = label; sectionFilter.append(option);
  }
  const search = window.reviewSearch.connect({
    input:searchInput, section:sectionFilter, panel:document.getElementById('reader-tools'),
    results, status:searchStatus, save:persist, savedScope:ui.searchScope,
    visit(item) {
      const slide = window.reviewMotion?.beforeJump();
      navigation.node(item.side, item.id, item.translated);
      slide?.();
      persist();
    }
  });
  document.addEventListener('review-translations-updated', search);

  // Older read-only snapshots keep their original toolbar.
  const more = document.getElementById('report-more');
  if (more) {
    const focus = document.getElementById('focus-reading');
    const exitFocus = document.getElementById('exit-focus');
    const toggleChanges = document.getElementById('toggle-changes');
    const menuButton = more.querySelector('summary');
    more.open = false;
    document.body.classList.remove('focus-reading');
    exitFocus.hidden = true;
    focus.setAttribute('aria-pressed', 'false');
    if (readonly) more.querySelector('.review-keys').hidden = true;
    function focusReading(enabled) {
      const main = document.querySelector('main');
      const top = main.getBoundingClientRect().top;
      const width = main.clientWidth;
      const scrolled = window.scrollY > 0;
      more.open = false;
      document.body.classList.toggle('focus-reading', enabled);
      exitFocus.hidden = !enabled;
      focus.setAttribute('aria-pressed', String(enabled));
      if (enabled) {
        beforeFocus = {sections: window.reviewSections.snapshot(),
          directoryOpen: document.body.classList.contains('directory-open')};
        if (beforeFocus.directoryOpen) toggleChanges.click();
        window.reviewSections.close();
        exitFocus.focus({preventScroll: true});
      } else {
        const saved = beforeFocus;
        beforeFocus = null;
        window.reviewSections.restore(saved.sections);
        if (saved.directoryOpen) toggleChanges.click();
        menuButton.focus({preventScroll: true});
      }
      navigation.arrangeInlineChanges();
      // Width changes are handled by reading_position.js. With a closed rail,
      // compensate for just the header and toolbar changing height.
      if (scrolled && document.body.classList.contains('reading-view') && main.clientWidth === width)
        window.scrollBy(0, main.getBoundingClientRect().top - top);
    }
    focus.addEventListener('click', () => focusReading(true));
    exitFocus.addEventListener('click', () => focusReading(false));
    document.addEventListener('click', event => {
      if (more.open && (!more.contains(event.target) || event.target.closest('button'))) more.open = false;
    });
    document.addEventListener('keydown', event => {
      if (event.key === 'Escape' && more.open) {
        event.stopImmediatePropagation();
        more.open = false;
        menuButton.focus({preventScroll: true});
      }
    }, true);
  }

  window.reviewSections.restore(ui.sections);
  document.addEventListener('review-sections-changed', persist);
  renderProgress();
  for (const id of ['kind-filter', 'category-filter', 'reading-mode', 'layout-mode', 'translation-mode', 'review-filter', 'section-filter']) {
    const field = document.getElementById(id);
    if (Array.from(field.options).some(option => option.value === ui[id])) field.value = ui[id];
    field.addEventListener('change', persist);
  }
  document.getElementById('reader-tools').open = ui.readerOpen === true;
  if (typeof ui.query === 'string') searchInput.value = ui.query;
  search();
  document.getElementById('reader-tools').addEventListener('toggle', persist);
  for (const id of ['toggle-changes', 'close-changes'])
    document.getElementById(id).addEventListener('click', persist);
  if (ui.directoryOpen === true && (ui.sections?.narrow || !matchMedia('(max-width:1099px)').matches))
    document.getElementById('toggle-changes').click();
  const scrollMode = document.getElementById('scroll-mode');
  if (scrollMode) {
    if (Array.from(scrollMode.options).some(option => option.value === ui.scrollMode))
      scrollMode.value = ui.scrollMode;
    else if (typeof ui.sync === 'boolean') scrollMode.value = ui.sync ? 'shared' : 'independent';
    scrollMode.addEventListener('change', persist);
  } else {
    // Older snapshots retain their original controls and navigation script.
    const checkbox = document.getElementById('sync-scroll');
    if (checkbox) checkbox.checked = ui.sync === true;
  }
  document.getElementById('layout-mode').dispatchEvent(new Event('change'));
  document.getElementById('reading-mode').dispatchEvent(new Event('change'));
  navigation.filter();
  if (typeof ui.selected === 'string') navigation.select(ui.selected);
  else if (typeof ui.resumeAfter === 'string') navigation.restoreCursor?.(ui.resumeAfter);
  function restorePosition() {
    for (const side of ['old', 'new']) {
      const value = ui.panels?.[side];
      if (Number.isFinite(value) && value >= 0) document.querySelector('.preview-side[data-side="' + side + '"]').scrollTop = value;
    }
    if (Number.isFinite(ui.scrollY) && ui.scrollY >= 0) window.scrollTo(0, ui.scrollY);
    if (Number.isFinite(ui.compareScrollTop) && ui.compareScrollTop >= 0)
      document.querySelector('main').scrollTop = ui.compareScrollTop;
    if (readonly && location.hash.startsWith('#new-')) {
      const target = document.getElementById(location.hash.slice(1));
      if (target?.classList.contains('review-node')) navigation.node('new', target.dataset.nodeId);
    }
    if (ui.panels) navigation.holdPosition?.();
    if (ui.panels || Number.isFinite(ui.scrollY)) window.reviewReadingPosition?.acceptPosition?.();
    restoring = false;
    window.reviewPlaces?.start();
    if (rounds && persist()) {
      try { rounds.register(); } catch (_) { storageStatus.textContent = '无法保存增量审阅索引，请导出备份。'; }
    }
  }
  if (document.readyState === 'complete') requestAnimationFrame(restorePosition);
  else window.addEventListener('load', () => requestAnimationFrame(restorePosition), {once: true});
  let timer;
  function scheduleSave() { clearTimeout(timer); timer = setTimeout(persist, 200); }
  window.addEventListener('scroll', scheduleSave, {passive: true});
  document.querySelector('main').addEventListener('scroll', scheduleSave, {passive: true});
  document.querySelectorAll('.preview-side').forEach(panel => panel.addEventListener('scroll', scheduleSave, {passive: true}));
  window.addEventListener('pagehide', persist);
})();
