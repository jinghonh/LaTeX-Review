(function () {
  'use strict';
  const readonly = document.querySelector('meta[name="latex-review-readonly"]')?.content === 'snapshot';
  const manifest = document.getElementById('translation-units');
  if (!manifest && !readonly) return;
  let units;
  try { units = JSON.parse(manifest ? manifest.textContent : 'null'); }
  catch (error) { if (!readonly) throw error; }
  const mode = document.getElementById('translation-mode');
  const status = document.getElementById('translation-status');
  const all = document.getElementById('translate-all');
  const cancel = document.getElementById('translation-cancel');
  const exportButton = document.getElementById('translation-export');
  let results = JSON.parse(document.getElementById('translation-results').textContent);
  const readableUnit = unit => unit && ['id', 'node_id', 'change_id', 'kind'].every(key => typeof unit[key] === 'string') &&
    ['old', 'new'].includes(unit.side);
  const legacyManifest = readonly && (!Array.isArray(units) || !units.every(readableUnit));
  if (legacyManifest) {
    // These are display identifiers from saved results, never a replacement source manifest.
    units = Object.values(results).filter(result => readableUnit(result) &&
      document.getElementById(result.side + '-' + result.node_id));
  }
  const blockedStates = Object.fromEntries(units.filter(unit => unit.error)
    .map(unit => [unit.id, {state: 'blocked', message: unit.error}]));
  let states = {...blockedStates}, token = '', active = false, polling = false, available = true;
  const installed = new Set();
  const live = document.body.classList.contains('live-view');
  const published = document.querySelector('meta[name="latex-review-publication"]')?.content === 'static';
  const localService = !readonly && !published && location.protocol === 'http:' && location.hostname === '127.0.0.1';
  const more = document.getElementById('more-translation');
  const toolbar = document.querySelector('.report-controls');
  if (more) {
    more.append(exportButton);
    if (!localService && !readonly) status.textContent = '使用本机预览服务可翻译变更和导出译文。';
  }
  function positionTranslation(configured) {
    if (!more || readonly) return;
    if (configured) {
      if (more.contains(all)) cancel.before(all);
      if (more.contains(status)) toolbar.append(status);
    } else {
      more.prepend(all);
      more.append(status);
    }
  }
  positionTranslation(false);
  const labels = {pending: '等待翻译', running: '正在翻译', ready: '译文已完成', failed: '翻译失败，可重试', cancelled: '已停止，可重试', blocked: '此段无法翻译'};
  let pinnedSentence = '', hoveredSentence = '';
  const sentenceCopies = new Map();
  const paintedSentences = new Set(document.querySelectorAll('.sentence-linked,.sentence-pinned'));
  const liveCells = new Map();
  let savedTranslations;

  function unalignedTranslations() {
    if (!savedTranslations) {
      savedTranslations = document.createElement('section');
      savedTranslations.className = 'history-saved-translations';
      savedTranslations.setAttribute('aria-label', '已保存译文（只读，未关联原文）');
      const title = document.createElement('h2'); title.textContent = '已保存译文 · 只读';
      const explanation = document.createElement('p');
      explanation.textContent = '以下译文无法关联到当前报告的原文节点，仅展示保存时的内容，不提供原文跳转。';
      savedTranslations.append(title, explanation);
      document.body.append(savedTranslations);
    }
    return savedTranslations;
  }

  function readingAnchor() {
    if (!live) return null;
    const nodes = Array.from(document.querySelectorAll('.preview-side .review-node'));
    const node = nodes.find(node => {
      const rect = node.getBoundingClientRect();
      return rect.bottom > 120 && rect.top <= 120 && !node.querySelector('.review-node');
    }) || nodes.find(node => node.getBoundingClientRect().top > 120);
    return node ? {node, top: node.getBoundingClientRect().top} : null;
  }

  // Index translations and margin excerpts when they change, not on every pointer move.
  function indexSentenceCopies() {
    sentenceCopies.clear();
    document.querySelectorAll('.review-sentence[data-original-id],.translated-sentence[data-original-sentence]:not([data-unmatched])').forEach(node => {
      const id = node.dataset.originalId || node.dataset.originalSentence;
      if (!sentenceCopies.has(id)) sentenceCopies.set(id, []);
      sentenceCopies.get(id).push(node);
    });
  }

  function paintSentences() {
    for (const node of paintedSentences) node.classList.remove('sentence-linked', 'sentence-pinned');
    paintedSentences.clear();
    if (live && mode.value !== 'bilingual') return;
    for (const id of new Set([hoveredSentence, pinnedSentence].filter(Boolean))) {
      const original = document.getElementById(id);
      const copies = sentenceCopies.get(id) || [];
      if (!original || (live && !copies.length)) continue;
      for (const node of [original, ...copies]) {
        paintedSentences.add(node);
        node.classList.add('sentence-linked');
        node.classList.toggle('sentence-pinned', id === pinnedSentence);
      }
    }
  }

  function sentenceId(target) {
    if ((live && (!installed.size || mode.value !== 'bilingual')) || target.closest('a,button,input,select,textarea,[data-annotation-latex]')) return '';
    const sentence = target.closest('.review-sentence,.translated-sentence');
    if (!sentence || sentence.dataset.unmatched) return '';
    const id = sentence.dataset.originalSentence || sentence.dataset.originalId || sentence.id;
    return document.getElementById(id) && (!live || sentenceCopies.has(id)) ? id : '';
  }
  function hoverSentence(target) {
    const id = target instanceof Element ? sentenceId(target) : '';
    if (id === hoveredSentence) return;
    hoveredSentence = id;
    paintSentences();
  }
  document.addEventListener('pointerover', event => hoverSentence(event.target));
  document.addEventListener('pointerout', event => hoverSentence(event.relatedTarget));
  document.addEventListener('click', event => {
    if (!getSelection().isCollapsed) return;
    const id = sentenceId(event.target);
    if (id) { pinnedSentence = pinnedSentence === id ? '' : id; hoveredSentence = ''; paintSentences(); }
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape') { pinnedSentence = ''; hoveredSentence = ''; paintSentences(); }
  });

  function showStatus(message) {
    if (more?.contains(status)) toolbar.append(status);
    status.textContent = message;
    status.hidden = false;
  }

  function applyResults() {
    const anchor = readingAnchor();
    Object.values(results).forEach(result => {
      if (installed.has(result.id)) return;
      const target = document.getElementById(result.side + '-' + result.node_id);
      if (!target && !readonly) return;
      const block = document.createElement('div');
      block.className = 'translation-block'; block.lang = 'zh-CN';
      block.dataset.translationUnit = result.id;
      const label = document.createElement('span'); label.className = 'translation-label'; label.textContent = '中文译文';
      block.append(label);
      result.sentences.forEach(sentence => {
        const span = document.createElement('span');
        const originalId = result.side + '-' + result.node_id + '-sentence-' + sentence.number;
        const aligned = !readonly || Boolean(target && Number.isInteger(sentence.number) && sentence.number > 0 &&
          target.contains(document.getElementById(originalId)) &&
          result.sentences.filter(item => item.number === sentence.number).length === 1);
        span.className = 'translated-sentence' + (sentence.changed && aligned ? ' sentence-changed' : '');
        if (aligned) span.dataset.originalSentence = originalId;
        else span.dataset.unmatched = 'true';
        // HTML is escaped by the server; protected fragments come from the existing safe preview renderer.
        span.innerHTML = sentence.html;
        block.append(span, document.createTextNode(' '));
      });
      if (!target) {
        block.style.display = 'block';
        unalignedTranslations().append(block);
        installed.add(result.id);
        return;
      }
      if (live && liveCells.has(result.id)) {
        const cell = liveCells.get(result.id);
        const originalIds = Array.from(cell.original.querySelectorAll('.review-sentence')).map(sentence => sentence.id);
        const translatedIds = result.sentences.map(sentence => result.side + '-' + result.node_id + '-sentence-' + sentence.number);
        const incomplete = originalIds.length > 0 && (originalIds.length !== translatedIds.length || new Set(translatedIds).size !== translatedIds.length ||
          translatedIds.some(id => !originalIds.includes(id)));
        cell.incomplete = incomplete;
        block.querySelectorAll('.translated-sentence').forEach(sentence => {
          const id = sentence.dataset.originalSentence;
          if (originalIds.length > 0 && (!originalIds.includes(id) || translatedIds.filter(value => value === id).length !== 1)) sentence.dataset.unmatched = 'true';
        });
      }
      function insert(container, translation) {
        if (live) {
          const cell = liveCells.get(result.id);
          if (cell) { cell.translation.prepend(translation); return; }
        }
        if (result.kind === 'paragraph') {
          const paragraph = Array.from(container.children).find(child => child.tagName === 'P');
          if (paragraph) paragraph.after(translation); else container.append(translation);
        } else if (result.kind === 'figure') {
          const caption = container.querySelector('figcaption');
          if (caption) caption.after(translation); else container.append(translation);
        } else {
          const heading = Array.from(container.children).find(child => /^H[1-6]$/.test(child.tagName));
          if (heading) heading.after(translation); else container.prepend(translation);
        }
      }
      insert(target, block);
      document.querySelectorAll('[data-translation-node="' + CSS.escape(result.id) + '"]').forEach(copy => {
        const translation = block.cloneNode(true);
        if (copy.dataset.originalSentences !== undefined) {
          const ids = new Set(copy.dataset.originalSentences.split(' ').filter(Boolean));
          const sentences = Array.from(translation.querySelectorAll('.translated-sentence'))
            .filter(sentence => ids.has(sentence.dataset.originalSentence));
          translation.replaceChildren(translation.querySelector('.translation-label'));
          sentences.forEach(sentence => translation.append(sentence, document.createTextNode(' ')));
        }
        copy.append(translation);
      });
      installed.add(result.id);
    });
    document.body.classList.toggle('bilingual-view', mode.value === 'bilingual');
    renderTranslatedMath();
    window.dispatchEvent(new Event('resize'));
    document.dispatchEvent(new Event('review-translations-updated'));
    indexSentenceCopies();
    paintSentences();
    if (anchor) window.scrollBy(0, anchor.node.getBoundingClientRect().top - anchor.top);
  }

  function renderTranslatedMath() {
    window.reviewMath?.enqueue();
  }
  window.addEventListener('review-math-ready', renderTranslatedMath);

  function refreshButtons() {
    document.querySelectorAll('[data-translate-change]').forEach(button => {
      if (readonly) { button.hidden = true; button.disabled = true; return; }
      const selected = units.filter(unit => unit.change_id === button.dataset.translateChange);
      const running = selected.some(unit => states[unit.id]?.state === 'running');
      const queued = selected.some(unit => states[unit.id]?.state === 'pending');
      const complete = selected.length > 0 && selected.every(unit => results[unit.id]);
      const incomplete = selected.some(unit => liveCells.get(unit.id)?.incomplete);
      const blocked = selected.every(unit => unit.error);
      button.disabled = running || blocked || (!available && !complete);
      button.hidden = complete && !incomplete;
      button.textContent = blocked ? '此段无法翻译' : running ? '正在翻译…' : queued ? '优先翻译' : incomplete ? '重试翻译' : '翻译此处';
      const text = button.parentElement.querySelector('.translation-item-status');
      if (text) text.textContent = selected.map(unit => {
        const state = states[unit.id] || (results[unit.id] ? {state: 'ready'} : {});
        return (live ? '' : unit.side === 'old' ? '修改前：' : '修改后：') + (liveCells.get(unit.id)?.incomplete ? '对应关系不完整' : labels[state.state] || '尚未翻译') +
          (state.message ? ' · ' + state.message : '');
      }).join('；');
      if (live && text) {
        text.hidden = complete && !incomplete && selected.every(unit => {
          const state = states[unit.id] || {state: 'ready'};
          return state.state === 'ready' && !state.message;
        });
        button.parentElement.hidden = button.hidden && text.hidden;
      }
    });
    document.querySelectorAll('.group-translation-side[data-translation-node],.inline-translation-side[data-translation-node]').forEach(side => {
      const id = side.dataset.translationNode;
      const placeholder = side.querySelector('.translation-placeholder');
      placeholder.hidden = readonly ? Boolean(side.querySelector('.translated-sentence')) : Boolean(results[id]);
      const state = states[id] || {};
      placeholder.textContent = labels[state.state] || '尚未翻译';
      if (state.message) placeholder.textContent += ' · ' + state.message;
    });
    cancel.disabled = !active;
    cancel.hidden = !active;
    const remaining = units.some(unit => !unit.error && !results[unit.id]);
    all.hidden = !remaining;
    all.disabled = active || !available || !remaining;
    const count = units.filter(unit => results[unit.id]).length;
    status.hidden = units.length > 0 && count === units.length && !active;
    const overview = document.getElementById('overview-translation');
    if (overview) {
      overview.textContent = legacyManifest ? '已保存译文 · ' + Object.keys(results).length + ' 段（旧清单不兼容）' :
        !units.length ? '无待翻译内容' : count === units.length ? '译文已完成 · ' + count + ' 段' :
        '译文 ' + count + ' / ' + units.length + ' 段' + (active ? ' · 翻译中' : '');
      overview.dataset.complete = String(!legacyManifest && units.length > 0 && count === units.length);
    }
    document.querySelectorAll('.group-translation,.inline-translation').forEach(section => {
      const hasResults = readonly ? Boolean(section.querySelector('.translated-sentence')) :
        Array.from(section.querySelectorAll('[data-translation-node]')).some(side => results[side.dataset.translationNode]);
      if (hasResults && !section.dataset.cachedTranslationOpened) {
        section.open = true;
        section.dataset.cachedTranslationOpened = 'true';
      }
    });
    if (readonly) {
      all.hidden = cancel.hidden = exportButton.hidden = true;
      all.disabled = cancel.disabled = exportButton.disabled = true;
      status.hidden = false;
    }
  }

  async function api(path, body) {
    if (!localService) throw new Error('请通过本机预览服务打开报告后继续翻译；已有译文仍可阅读。');
    const response = await fetch('api/translation/' + path, body === undefined ? {} : {
      method: 'POST', headers: {'Content-Type': 'application/json', 'X-LaTeX-Review-Token': token},
      body: JSON.stringify(body)
    });
    if (!response.headers.get('content-type')?.includes('application/json'))
      throw new Error('翻译服务不可用，请通过本机预览服务打开报告。');
    const data = await response.json();
    if (!response.ok) throw new Error(data.message || '本机翻译服务请求失败');
    if (data.token) token = data.token;
    return data;
  }

  function installTerms() {
    if (document.getElementById('translation-terms')) return;
    const button = document.createElement('button');
    button.id = 'translation-terms';
    button.type = 'button';
    button.textContent = '专业术语';
    exportButton.before(button);
    const dialog = document.createElement('dialog');
    dialog.className = 'paper-terms';
    dialog.setAttribute('aria-label', '论文专业术语');
    dialog.innerHTML = `
      <header><strong>论文专业术语</strong><button data-action="close">关闭</button></header>
      <p>提取会将当前报告中可翻译的原文发送给所选模型。候选词保存后生效，已有译文可单独修复。</p>
      <nav><button data-action="extract">提取候选术语</button><button data-action="add">添加术语</button>
        <button data-action="save">保存并检查</button><button data-action="repair">修复强制术语异常</button></nav>
      <output role="status"></output>
      <section></section>
      <footer>按最长术语匹配。命中数 / 已译出现次数。推荐译法只提示，批量修复不包含推荐项。</footer>`;
    document.body.append(dialog);
    const area = dialog.querySelector('section');
    const note = dialog.querySelector('output');
    const repair = dialog.querySelector('[data-action=repair]');
    let saved = [], busy = false;
    function values() {
      return Array.from(area.querySelectorAll('.term-row'), row =>
        Array.from(row.querySelectorAll('input,select'), field => field.value.trim()));
    }
    function edited() {
      repair.disabled = true;
      area.querySelectorAll('details,.term-score').forEach(node => node.remove());
      note.textContent = '有未保存的更改。保存后重新检查已有译文。';
    }
    function add([source, target, mode], stat) {
      const row = document.createElement('div');
      row.className = 'term-row';
      row.innerHTML = `<input aria-label="英文术语" placeholder="英文术语"><input aria-label="中文译法" placeholder="中文译法">
        <select aria-label="处理方式"><option value="lock">强制</option><option value="prefer">推荐</option>
        <option value="keep">保留原文</option></select><span class="term-score"></span><button>删除</button>`;
      const [src, dst] = row.querySelectorAll('input');
      const select = row.querySelector('select');
      src.value = source;
      dst.value = target;
      select.value = mode;
      dst.disabled = mode === 'keep';
      row.oninput = () => {
        dst.disabled = select.value === 'keep';
        if (dst.disabled) dst.value = src.value;
        edited();
      };
      row.querySelector('button').onclick = () => { row.remove(); edited(); };
      area.append(row);
      if (!stat) return;
      row.querySelector('.term-score').textContent = stat.checked ? stat.hits + ' / ' + stat.checked :
        stat.total ? '待译' : '未出现';
      if (!stat.issues.length) return;
      const details = document.createElement('details');
      const summary = document.createElement('summary');
      summary.textContent = source + ' · ' + stat.issues.length + ' 句不一致';
      details.append(summary);
      const fix = document.createElement('button');
      fix.textContent = '仅修复此术语相关段落';
      fix.onclick = () => run('repair', source);
      details.append(fix);
      for (const issue of stat.issues) {
        const jump = document.createElement('button');
        jump.textContent = '定位原文';
        jump.onclick = () => {
          const node = document.getElementById(issue.id + '-sentence-' + issue.sentence) ||
            document.getElementById(issue.id);
          if (!node) { note.textContent = '当前视图无法定位此句。'; return; }
          dialog.close();
          const slide = window.reviewMotion?.beforeJump();
          node.scrollIntoView({block: 'center'});
          slide?.();
        };
        const text = document.createElement('p');
        text.textContent = issue.original + '\n' + issue.translation;
        details.append(text, jump);
      }
      row.append(details);
    }
    function show(data) {
      saved = data.terms;
      area.replaceChildren();
      saved.forEach((entry, i) => add(entry, data.report[i]));
      const sum = key => data.report.reduce((n, item) => n + item[key], 0);
      note.textContent = saved.length ? '共 ' + saved.length + ' 条术语 · 已译命中 ' + sum('hits') +
        ' / ' + sum('checked') + ' · 待译 ' + (sum('total') - sum('checked')) : '尚未配置术语，可自动提取或手动添加。';
      repair.disabled = !data.report.some(item => item.mode !== 'prefer' && item.issues.length);
    }
    async function run(action, source) {
      if (busy) return;
      busy = true;
      dialog.setAttribute('aria-busy', 'true');
      note.textContent = action === 'extract' ? '正在提取候选术语…' : '处理中…';
      try {
        const data = await api('terms', {action, source, ...(action === 'save' ? {terms: values(), previous: saved} : {})});
        if (action === 'repair') {
          dialog.close();
          mode.value = 'bilingual';
          accept(data);
          poll();
        } else if (action === 'extract') {
          const existing = new Set(values().map(row => row[0].toLowerCase()));
          const fresh = data.terms.filter(row => !existing.has(row[0].toLowerCase()));
          fresh.forEach(row => add(row));
          edited();
          note.textContent = '新增 ' + fresh.length + ' 条候选 · ' + data.seconds.toFixed(1) + ' 秒。请核对后保存。';
        } else show(data);
      } catch (error) { note.textContent = error.message; }
      finally { dialog.removeAttribute('aria-busy'); busy = false; }
    }
    dialog.onclick = event => {
      const action = event.target.dataset.action;
      if (!action || busy) return;
      if (action === 'close') dialog.close();
      else if (action === 'add') {
        add(['', '', 'lock']);
        edited();
        area.lastElementChild.querySelector('input').focus();
      } else run(action);
    };
    button.onclick = () => { area.replaceChildren(); dialog.showModal(); run('list'); };
  }

  function installSettings() {
    if (document.getElementById('translation-settings')) return;
    const button = document.createElement('button');
    button.id = 'translation-settings';
    button.type = 'button';
    button.textContent = '翻译设置';
    exportButton.before(button);
    const dialog = document.createElement('dialog');
    dialog.className = 'translation-preferences';
    dialog.setAttribute('aria-label', '翻译设置');
    dialog.innerHTML = `
      <form autocomplete="off">
        <strong>翻译设置</strong>
        <div class="service-picker">
          <label>服务配置<select name="profile_id"></select></label>
          <button type="button" class="add-profile">新增服务</button>
        </div>
        <label>服务名称<input name="profile_name" maxlength="64" placeholder="选填，默认使用主机名"></label>
        <label>Base URL<input name="base_url" type="url" placeholder="https://api.example.com/v1" required></label>
        <label>API Key<input name="api_key" type="password" autocomplete="new-password"></label>
        <div><button type="button" class="fetch-models">获取模型</button>
          <select aria-label="可用模型" hidden></select></div>
        <div class="model-settings">
          <label>翻译模型<input name="model" placeholder="从列表选择或手动输入" required></label>
          <label>思考强度<select name="reasoning_effort">
            <option value="">模型默认</option><option value="none">关闭 · none</option>
            <option value="minimal">最低 · minimal</option><option value="low">低 · low</option>
            <option value="medium">中 · medium</option><option value="high">高 · high</option>
            <option value="xhigh">极高 · xhigh</option></select></label>
        </div>
        <small>密钥按服务保存在 macOS 钥匙串。保存会停止当前翻译，并将所选服务用于当前和新启动的本地预览。</small>
        <output role="status"></output>
        <div><button type="button" class="dismiss">取消</button><button type="submit">保存并应用</button></div>
      </form>`;
    document.body.append(dialog);
    const form = dialog.querySelector('form');
    const {profile_id: picker, profile_name: name, base_url: address, api_key: key, model, reasoning_effort: effort} = form.elements;
    const add = dialog.querySelector('.add-profile');
    const list = dialog.querySelector('[aria-label="可用模型"]');
    const output = dialog.querySelector('output');
    const load = dialog.querySelector('.fetch-models');
    let profiles = [];
    function clearList() {
      list.hidden = true;
      list.replaceChildren();
      output.textContent = '';
    }
    function selectProfile(profile = {}) {
      clearList();
      key.value = '';
      name.value = profile.profile_name || '';
      address.value = profile.base_url || '';
      model.value = profile.model || '';
      effort.value = profile.reasoning_effort || '';
      key.placeholder = profile.profile_id ? '留空使用此服务已保存的密钥' : '请输入此服务的密钥';
      add.hidden = !profile.profile_id;
    }
    add.onclick = () => {
      picker.value = '';
      selectProfile();
      name.focus();
    };
    picker.onchange = () => selectProfile(profiles.find(profile => profile.profile_id === picker.value));
    address.oninput = () => {
      key.value = model.value = effort.value = '';
      key.placeholder = '请输入此地址的密钥';
      clearList();
    };
    key.oninput = clearList;
    list.onchange = () => { model.value = list.value; effort.value = ''; };
    model.oninput = () => { list.selectedIndex = 0; effort.value = ''; };
    button.onclick = async () => {
      try {
        const data = await api('settings');
        profiles = data.profiles;
        picker.replaceChildren(...profiles.map(profile => new Option(
          profile.profile_name + ' · ' + profile.model + (profile.profile_id === data.active_profile ? '（当前）' : ''),
          profile.profile_id
        )), new Option('新服务', ''));
        const current = profiles.find(profile => profile.profile_id === data.active_profile);
        picker.value = current?.profile_id || '';
        selectProfile(current || data.settings);
        dialog.showModal();
      } catch (error) { showStatus(error.message); }
    };
    dialog.querySelector('.dismiss').onclick = () => dialog.close();
    dialog.onclose = () => { key.value = ''; };
    dialog.oncancel = event => { if (load.disabled) event.preventDefault(); };
    async function request(save) {
      const body = Object.fromEntries(new FormData(form));
      for (const field of form.elements) field.disabled = true;
      output.textContent = save ? '正在保存…' : '正在获取模型…';
      try {
        if (save) {
          accept(await api('settings', body));
          dialog.close();
        } else {
          const {models} = await api('models', body);
          list.replaceChildren(new Option('选择模型', ''), ...models.map(id => new Option(id, id)));
          list.value = models.includes(model.value) ? model.value : '';
          list.hidden = false;
          output.textContent = '已获取 ' + models.length + ' 个模型';
        }
      } catch (error) { output.textContent = error.message; }
      finally { for (const field of form.elements) field.disabled = false; }
    }
    load.onclick = () => { if (address.reportValidity()) request(false); };
    form.onsubmit = event => { event.preventDefault(); request(true); };
  }

  function accept(data) {
    if (data.settings && localService) installSettings();
    if (data.terminology && localService) installTerms();
    // A served export may use different translation settings: use the active service's cache only.
    const incoming = data.enabled ? data.results || {} : results;
    installed.forEach(id => {
      if (JSON.stringify(results[id]) !== JSON.stringify(incoming[id])) {
        document.querySelectorAll('[data-translation-unit="' + CSS.escape(id) + '"]').forEach(block => block.remove());
        installed.delete(id);
        if (liveCells.has(id)) liveCells.get(id).incomplete = false;
      }
    });
    document.getElementById('translation-results').textContent=JSON.stringify(incoming);
    results = incoming; states = {...blockedStates, ...(data.states || {})};
    available = Boolean(data.enabled) && data.available !== false;
    positionTranslation(data.enabled);
    active = Object.values(states).some(state => ['pending', 'running'].includes(state.state));
    const count = Object.keys(results).length;
    const failed = Object.values(states).filter(state => state.state === 'failed').length;
    const blocked = Object.values(blockedStates).length;
    status.textContent = data.enabled ? '译文 ' + count + ' / ' + units.length + ' 段' +
      (active ? ' · 正在处理' : '') + (failed ? ' · ' + failed + ' 段失败，可逐项重试' : '') +
      (blocked ? ' · ' + blocked + ' 段无法翻译，请查看逐项说明' : '') +
      (!available && data.message ? ' · ' + data.message : '') :
      (count ? '已保存 ' + count + ' / ' + units.length + ' 段译文；' +
        (count === units.length ? '全部译文可直接阅读。' : (data.message || '继续翻译需配置本机翻译服务。')) :
        (data.message || '请在项目配置中设置翻译接口后重新启动本机服务。'));
    const usage = data.usage;
    if (data.enabled && usage && usage.requests) {
      status.textContent += usage.cache_hit_rate === null ? ' · 本次接口缓存用量未提供' :
        ' · 本次接口输入缓存 ' + (usage.cache_hit_rate * 100).toFixed(1) + '%';
      if (usage.cache_reports && usage.cache_reports < usage.requests)
        status.textContent += '（' + usage.cache_reports + '/' + usage.requests + ' 次有缓存统计）';
      if (usage.retries) status.textContent += ' · 自动重试 ' + usage.retries + ' 次';
      if (usage.message) status.textContent += ' · ' + usage.message;
    }
    applyResults(); refreshButtons();
  }

  async function poll() {
    if (polling) return;
    polling = true;
    try {
      do {
        accept(await api('status'));
        if (active) await new Promise(resolve => setTimeout(resolve, 600));
      } while (active);
    } catch (error) { active = false; refreshButtons(); showStatus(error.message); }
    finally { polling = false; }
  }

  let translating = false;
  async function translate(ids, retry = false) {
    if (readonly) return;
    mode.value = 'bilingual'; applyResults();
    const remaining = ids.filter(id => (retry || !results[id]) && !blockedStates[id]);
    if (!remaining.length) return;
    translating = true;
    try {
      const configuration = await api('status');
      accept(configuration);
      if (!available) throw new Error(configuration.message);
      accept(await api('start', {units: remaining, retry}));
      await poll();
    } catch (error) { showStatus(error.message); }
    finally { translating = false; }
  }

  if (live) units.forEach(unit => {
    const node = document.getElementById(unit.id);
    if (!node) return;
    const controls = document.createElement('div'); controls.className = 'translation-item-controls';
    const button = document.createElement('button'); button.type = 'button'; button.dataset.translateChange = unit.change_id;
    const text = document.createElement('span'); text.className = 'translation-item-status'; text.setAttribute('role', 'status');
    controls.append(button, text);
    const original = unit.kind === 'paragraph' ? Array.from(node.children).find(child => child.tagName === 'P') :
      unit.kind === 'figure' ? node.querySelector('figcaption') : null;
    if (original) {
      const translation = document.createElement('div'); translation.className = 'live-translation-cell';
      node.classList.add('live-bilingual-pair');
      original.after(translation); translation.append(controls);
      original.lang = 'en';
      liveCells.set(unit.id, {original, translation, incomplete: false});
    } else {
      const heading = Array.from(node.children).find(child => /^H[1-6]$/.test(child.tagName));
      if (heading) heading.after(controls); else node.append(controls);
    }
  });
  document.querySelectorAll('.change-card').forEach(card => {
    if (!units.some(unit => unit.change_id === card.id)) return;
    const controls = document.createElement('div'); controls.className = 'translation-item-controls';
    const button = document.createElement('button'); button.type = 'button'; button.dataset.translateChange = card.id;
    const text = document.createElement('span'); text.className = 'translation-item-status'; text.setAttribute('role', 'status');
    controls.append(button, text); card.append(controls);
    const inline = document.getElementById('inline-' + card.id);
    if (inline) {
      inline.querySelectorAll('.compact-diff .diff-group').forEach(group => {
        const jump = group.querySelector('.detail-jump');
        if (!jump) return;
        const translation = document.createElement('details'); translation.className = 'group-translation';
        const summary = document.createElement('summary'); summary.textContent = '本处中文译文';
        const groupControls = document.createElement('div'); groupControls.className = 'translation-item-controls';
        groupControls.append(button.cloneNode(true));
        translation.append(summary, groupControls);
        const columns = document.createElement('div'); columns.className = 'comparison-columns'; translation.append(columns);
        for (const [sideName, label] of [['old', '修改前译文'], ['new', '修改后译文']]) {
          const ids = (jump.dataset[sideName + 'Sentences'] || '').split(' ').filter(Boolean);
          const side = document.createElement('div'); side.className = 'group-translation-side';
          side.dataset.side = sideName;
          const caption = document.createElement('p'); caption.className = 'inline-heading'; caption.textContent = label;
          const placeholder = document.createElement('p'); placeholder.className = 'translation-placeholder';
          const unit = units.find(unit => unit.change_id === card.id && unit.side === sideName);
          if (ids.length && unit) {
            side.dataset.translationNode = unit.id;
            side.dataset.originalSentences = ids.map(id => sideName + '-' + id).join(' ');
            placeholder.textContent = '尚未翻译';
          } else placeholder.textContent = '该侧无对应内容';
          side.append(caption, placeholder); columns.append(side);
        }
        translation.addEventListener('toggle', () => window.dispatchEvent(new Event('resize')));
        group.append(translation);
      });
      const translation = document.createElement('details'); translation.className = 'inline-translation';
      const summary = document.createElement('summary'); summary.textContent = '整段中文译文';
      translation.append(summary, controls.cloneNode(true));
      const columns = document.createElement('div'); columns.className = 'comparison-columns'; translation.append(columns);
      ['old', 'new'].forEach(sideName => {
        const unit = units.find(unit => unit.change_id === card.id && unit.side === sideName);
        const side = document.createElement('div'); side.className = 'inline-translation-side';
        if (unit) side.dataset.translationNode = unit.id;
        side.dataset.side = sideName;
        const label = document.createElement('p'); label.className = 'inline-heading';
        label.textContent = sideName === 'old' ? '修改前译文' : '修改后译文';
        const placeholder = document.createElement('p'); placeholder.className = 'translation-placeholder';
        placeholder.textContent = unit ? '尚未翻译' : '该侧无对应内容';
        side.append(label, placeholder); columns.append(side);
      });
      translation.addEventListener('toggle', () => window.dispatchEvent(new Event('resize')));
      inline.querySelector(':scope > summary').after(translation);
    }
  });
  document.addEventListener('click', event => {
    const sentence = event.target.closest('.translated-sentence.sentence-changed');
    if (sentence && !event.target.closest('a')) {
      window.reviewNavigation.sentence(sentence.dataset.originalSentence);
    }
    const button = event.target.closest('[data-translate-change]');
    if (!button) return;
    event.preventDefault();
    const inline = document.getElementById('inline-' + button.dataset.translateChange);
    const translation = button.closest('.group-translation') || (inline && inline.querySelector('.inline-translation'));
    if (translation) translation.open = true;
    const ids = units.filter(unit => unit.change_id === button.dataset.translateChange).map(unit => unit.id);
    translate(ids, ids.some(id => liveCells.get(id)?.incomplete));
  });
  all.addEventListener('click', () => translate(units.map(unit => unit.id)));
  cancel.addEventListener('click', async () => {
    try { accept(await api('cancel', {})); await poll(); } catch (error) { showStatus(error.message); }
  });
  mode.addEventListener('change', () => {
    const changed = document.body.classList.contains('bilingual-view') !== (mode.value === 'bilingual');
    const restore = changed && !live ? window.reviewReadingPosition?.beforeModeChange?.() : null;
    applyResults();
    restore?.();
    if (changed) window.reviewMotion?.mode(mode.value);
  });
  exportButton.addEventListener('click', async () => {
    if (!localService) { showStatus('请通过本机服务导出含图片等阅读资源的译文报告。'); return; }
    try {
      const response = await fetch('api/translation/export');
      if (!response.ok) throw new Error('导出失败，请检查报告资源是否完整。');
      const url = URL.createObjectURL(await response.blob());
      const anchor = document.createElement('a'); anchor.href = url; anchor.download = 'report-translated.html';
      anchor.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (error) { showStatus(error.message); }
  });
  if (Object.keys(results).length) mode.value = 'bilingual';
  applyResults(); refreshButtons();
  if (!localService && Object.keys(results).length) {
    const count = units.filter(unit => results[unit.id]).length;
    status.textContent = count === units.length ? '已保存全部 ' + count + ' 段译文，可直接阅读。' :
      '已保存 ' + count + ' / ' + units.length + ' 段译文；继续翻译需启动本机服务。';
  }
  if (readonly) status.textContent = '历史快照只读 · 已保存 ' + Object.keys(results).length + ' 段译文';
  if (localService && live) window.reviewRefreshTranslationUnit = (oldId,newId) => {
    if (active || polling || translating || installed.size) return false;
    if (!oldId) return true;
    const from='new-'+oldId, to='new-'+newId;
    const unit=units.find(u=>u.id===from), cell=liveCells.get(from);
    if (!unit || !cell || states[from] || unit.error || unit.change_id!==from) return false;
    cell.translation.querySelector('[data-translate-change]').dataset.translateChange=to;
    liveCells.delete(from); liveCells.set(to,cell);
    Object.assign(unit,{id:to, node_id:newId, change_id:to});
    manifest.textContent=manifest.textContent.replaceAll(oldId,newId);
    return true;
  };
  if (localService) poll();
})();
