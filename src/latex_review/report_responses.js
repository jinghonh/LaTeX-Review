// Private drafts, independent of the report's annotation and review records.
(() => {
  'use strict';
  const {data, getChanges, el, button, install, download, readonly} = window.reviewRevision;
  if (readonly) {
    document.querySelectorAll('.open-responses').forEach(b=>b.hidden=true);
    return;
  }
  const evidence = window.reviewEvidence;
  const states = {pending:'待回复',review:'待复核',done:'已完成'};
  const storageKey = 'latex-review-responses-v1:'+data.fingerprint;
  const limit = 5 * 1024 * 1024;
  const format = 'latex-review-responses-v1';
  const heading = entry => entry.reviewer+' · Comment '+entry.number;
  const normalize = s => s.replace(/\s+/g,' ').trim().toLowerCase();
  const summary = c => c.section+' · '+c.kind+' · '+c.title+(c.detail ? ' · '+c.detail : '');
  const newEntry = (reviewer,number,text) => ({...evidence.empty(),reviewer,number,text,reply:'',links:[],missing:[],tasks:[],state:'pending'});

  // Preserve multiline comments and the reviewer's own numbering.
  function parse(text) {
    const entries = [];
    let reviewer = 'Reviewer 1', number = '', lines = [], count = 0;
    function flush() {
      const value = lines.join('\n').trim();
      if (value) entries.push(newEntry(reviewer,number || String(count+1),value));
      if (value) count++;
      number = ''; lines = [];
    }
    for (const raw of text.split(/\r?\n/)) {
      let line = raw.trim().replace(/^#{1,6}\s*/, '').replaceAll('**','');
      const group = line.match(/^((?:reviewer|审稿人|评审人)\s*#?\s*(?:\d+|[一二三四五六七八九十]+|[A-Z])|editor|编辑)(?=$|[\s,:：·–—-])[\s,:：·–—-]*/i);
      if (group) {
        flush();
        reviewer = group[1].replace('#','').replace(/\s+/g,' '); count = 0;
        line = line.slice(group[0].length);
        if (!line) continue;
      }
      const label = line.match(/^(?:(?:comment|point|question|意见|建议|问题|评论)\s*#?\s*(\d+(?:\.\d+)*)(?=$|[\s.:：)、–—-])[\s.:：)、–—-]*|[(（]?(\d+)(?:\.(?!\d)|[、)）:：])\s*)/i);
      const bullet = /^[-*•]\s+/.exec(line);
      if (label || bullet) {
        flush();
        if (label) number = label[1] || label[2];
        lines.push(line.slice((label || bullet)[0].length));
      } else lines.push(group ? line : raw.trim());
    }
    flush();
    return entries;
  }

  function listText(text) {
    return text.split(/\r?\n/).map(line=>line.replaceAll('&','&amp;').replaceAll('<','&lt;')
      .replaceAll('>','&gt;').replace(/[\\*_[\]!~|#\x60]/g,'\\$&')).join('  \n');
  }
  function markdown(entries, changes) {
    const groups = new Map();
    for (const item of entries) {
      if (!groups.has(item.reviewer)) groups.set(item.reviewer,[]);
      groups.get(item.reviewer).push(item);
    }
    const draft = entries.some(item=>item.state!=='done');
    const lines = ['# Response to Reviewers',''];
    if (draft) lines.push('**Draft — includes unfinished responses.**','');
    for (const [reviewer,items] of groups) {
      lines.push('## '+listText(reviewer),'');
      for (const item of items) {
        lines.push('### Comment '+listText(item.number),'');
        if (draft) lines.push('**Status** · '+({pending:'Pending',review:'In review',done:'Completed'})[item.state],'');
        lines.push('> '+listText(item.text).replaceAll('\n','\n> '),'',
          '**Response**','',listText(item.reply.trim()) || '[Response pending]','');
        if (item.links.length) lines.push('**Changes in the manuscript**','');
        for (const id of item.links) {
          const c = changes.get(id);
          const kind = {added:'Added',removed:'Removed',modified:'Modified',moved:'Moved'}[c.operation];
          const section = c.section==='摘要' ? 'Abstract' : c.section==='正文前置内容' ? 'Front matter' : c.section;
          const where = c.source ? ' · '+(c.uncertain?'approx. ':'')+listText(c.source) : '';
          lines.push('- **'+listText(section)+'** · '+kind+where);
          const left = c.before?.text, right = c.after?.text;
          if (left && left!==right) lines.push('  - Before — '+listText(left));
          if (right && left!==right) lines.push('  - After — '+listText(right));
          if (left===right || (!left && !right)) lines.push('  - '+listText(c.detail || c.title));
        }
        if (item.missing.length) lines.push('', '**Previous changes to recheck**', '',
          ...item.missing.map(v=>'- '+listText(v)));
        lines.push('');
      }
    }
    return lines.join('\n')+'\n';
  }

  function serialize(entries, changes) {
    const links = new Set(entries.flatMap(item=>item.links));
    const targets = {};
    for (const id of links) {
      const c = changes.get(id);
      targets[id] = {after:c.after?.text.slice(0,2000) || '',anchor:c.anchor,content:c.content,reliable:c.reliable,summary:summary(c).slice(0,500)};
    }
    return JSON.stringify({format, fingerprint:data.fingerprint, baseline:data.rounds.baseline, project:data.rounds.project, entries, targets});
  }
  function validate(entries) {
    const valid = (s,max) => typeof s==='string' && s.length<=max;
    if (!Array.isArray(entries) || entries.some(e=>!e || !valid(e.reviewer,80) || !e.reviewer.trim() ||
        !valid(e.number,24) || !e.number.trim() || /[\r\n]/.test(e.reviewer+e.number) ||
        !valid(e.text,20000) || !e.text.trim() || !valid(e.reply,50000) ||
        !Array.isArray(e.tasks) || !e.tasks.every(t=>t && valid(t.text,500) && t.text.trim() && typeof t.done==='boolean') ||
        (e.state==='done' && e.tasks.some(t=>!t.done)) ||
        typeof e.state!=='string' || !Object.hasOwn(states,e.state) || (e.state==='done' && (!e.reply.trim() || e.missing?.length)) ||
        !Array.isArray(e.links) || !e.links.every(id=>valid(id,120)) || new Set(e.links).size!==e.links.length ||
        !Array.isArray(e.missing) || !e.missing.every(s=>valid(s,500))))
      throw Error('意见或备份格式无效。每条意见限 2 万字，回复限 5 万字。');
  }
  function restore(value, changes, local=false) {
    if (!value || (value.project!==undefined && value.project!==data.rounds.project) || value.format!==format || value.baseline!==data.rounds.baseline ||
        !/^[0-9a-f]{64}$/.test(value.fingerprint) || (local && value.fingerprint!==data.fingerprint))
      throw Error('备份与当前论文或比较基线不一致。');
    validate(value.entries);
    const current = new Map(), seen = new Set();
    for (const c of changes.values()) current.set(c.anchor,current.has(c.anchor) ? null : c);
    return value.entries.map(item=>{
      const {reviewer,number,text,reply,state,missing} = item;
      const identity=normalize(reviewer)+'\n'+normalize(text);
      if (seen.has(identity)) throw Error('备份包含重复意见。');
      seen.add(identity);
      const entry = {reviewer,number,text,reply,state,missing:[...missing],links:[]};
      evidence.restore(entry,item,value.fingerprint===data.fingerprint);
      for (const id of item.links) {
        const ref = value.targets?.[id];
        if (!ref || typeof ref.summary!=='string' || ref.summary.length>500) throw Error('备份缺少关联信息。');
        const c = value.fingerprint===data.fingerprint ? changes.get(id) : current.get(ref.anchor);
        if (c && c.anchor===ref.anchor && c.content===ref.content &&
            (value.fingerprint===data.fingerprint || (c.reliable && ref.reliable===true))) entry.links.push(c.id);
        else if (value.fingerprint===data.fingerprint) throw Error('备份包含无效关联。');
        else {
          entry.missing.push(ref.summary);
          entry.prior.push(evidence.reference(ref));
          if (entry.state==='done') entry.state='review';
        }
      }
      if (entry.links.length!==new Set(entry.links).size) throw Error('备份包含重复关联。');
      if (entry.state==='done' && evidence.warning(entry,changes)) entry.state='review';
      return entry;
    });
  }

  const tool = install('responses','审稿回复工作台',
    '<p class="revision-notice" role="status"></p><div class="revision-body"><aside>' +
    '<div class="response-filters"><input type="search" placeholder="搜索意见、回复或审稿人" aria-label="搜索审稿意见">' +
    '<select aria-label="回复进度"><option value="all">全部进度</option></select>' +
    '<button type="button" id="new-comment">＋ 新建</button></div>' +
    '<nav aria-label="审稿意见列表"></nav><select aria-label="选择审稿意见" class="revision-compact"></select></aside>' +
    '<section id="response-sheet"></section></div>',
    ({get,visit}) => {
      const changes = new Map(getChanges().map(c=>[c.id,c]));
      const nav = get('nav'), compact = get('aside .revision-compact'), sheet = get('#response-sheet');
      const filter = get('.response-filters select'), search = get('.response-filters input');
      const tools = get('.revision-tools'), notice = get('.revision-notice');
      let entries = [], selected, loaded = null, storageError = '', view = '';
      try {
        loaded = localStorage.getItem(storageKey);
        if (loaded) entries = restore(JSON.parse(loaded),changes,true);
      } catch (_) { storageError = '无法读取本地记录。新内容仅在本页有效，请导出备份。'; }
      const prior = evidence.previous(restore,changes);
      const available = () => {
        const seen = new Set(entries.map(commentKey));
        return (prior.items || []).filter(e=>!seen.has(commentKey(e))).length;
      };
      selected = entries[0];
      function message(text='') {
        notice.textContent = [text,storageError].filter(Boolean).join(' ');
      }
      function save(updateList=true) {
        message();
        if (!storageError) {
          try {
            const current = serialize(entries,changes);
            if (localStorage.getItem(storageKey)!==loaded) {
              storageError = '其他页面已更新回复。本页暂未保存，请先备份，再刷新核对。';
            } else {
              localStorage.setItem(storageKey,current);
              loaded = current;
            }
          } catch (_) { storageError = '浏览器无法保存本次修改，请导出备份。'; }
          message();
        }
        if (updateList) {
          sidebar();
          document.dispatchEvent(new Event('review-replies-updated'));
        }
        else if (storageError) get('.revision-progress').textContent='本次回复未保存';
      }
      const backup = button('导出备份',()=>download('reviewer-responses.json',serialize(entries,changes),'application/json'));
      const exportFile = button('导出回复稿',()=>{
        download('response-to-reviewers.md',markdown(entries,changes),'text/markdown');
        message(entries.some(item=>item.state!=='done') ? '已导出 Markdown 草稿，包含未完成的回复。' : '已导出完整回复稿。');
      },'revision-primary');
      tools.append(button('导入意见',importer),backup,exportFile);
      for (const [value,label] of Object.entries({...states,needs:'缺少修改依据',only:'仅回复',stale:'需核对依据'})) filter.add(new Option(label,value));
      function matching() {
        const query = normalize(search.value);
        return entries.filter(item=>(filter.value==='all' || filter.value===item.state ||
          (filter.value==='needs' && evidence.needs(item)) || (filter.value==='only' && item.only) ||
          (filter.value==='stale' && (item.missing.length || evidence.warning(item,changes)))) &&
          normalize([heading(item),item.text,item.reply,...item.tasks.map(t=>t.text)].join(' ')).includes(query));
      }
      function sidebar() {
        const complete = entries.filter(e=>e.state==='done').length;
        get('.revision-progress').textContent = '已完成 '+complete+' / '+entries.length+' 条'+
          (storageError ? ' · 未保存' : ' · 当前浏览器自动保存')+
          (available() ? ' · 可接续上轮 '+available()+' 条' : '');
        backup.disabled = exportFile.disabled = !entries.length;
        const matches = matching();
        nav.replaceChildren(); compact.replaceChildren();
        for (const [i,item] of matches.entries()) {
          const b = button('',()=>show(item));
          const pending = item.tasks.filter(t=>!t.done).length;
          b.append(el('strong',heading(item)),el('span',item.text,'comment-short'),
            el('span',states[item.state]+' · '+(item.only?'仅回复':item.links.length?item.links.length+' 处修改':'缺少修改依据')+
            (item.missing.length || evidence.warning(item,changes)?' · 请核对':'')+(pending ? ' · 待补 '+pending : ''),'comment-state '+item.state));
          b.setAttribute('aria-pressed',String(item===selected));
          nav.append(b);
          compact.add(new Option(heading(item)+' · '+item.text.slice(0,30),String(i)));
        }
        if (!matches.length) {
          const text = entries.length ? '没有符合条件的意见' : '尚未导入审稿意见';
          nav.append(el('p',text,'revision-empty')); compact.add(new Option(text,''));
        } else {
          if (!matches.includes(selected)) compact.add(new Option('当前意见不在筛选范围内',''),0);
          compact.selectedIndex = Math.max(0,matches.indexOf(selected));
        }
        compact.disabled = !matches.length;
      }
      compact.onchange = () => { if (compact.value) show(matching()[Number(compact.value)]); };
      search.oninput = filter.onchange = () => {
        const items = matching();
        show(items.includes(selected) ? selected : items[0]);
      };
      function reset() { filter.value = 'all'; search.value = ''; }
      function commentKey(item) {
        return normalize(item.reviewer)+'\n'+normalize(item.text);
      }
      function importer() {
        view = 'import';
        message();
        sheet.innerHTML = '<h3>导入审稿意见</h3><p>粘贴意见，或选择 TXT、Markdown、工作台 JSON 备份。按审稿人和编号拆分，保留多行内容。</p>' +
          '<textarea id="comment-source" aria-label="粘贴审稿意见" rows="9" placeholder="Reviewer 1&#10;1. Please clarify the sampling method.&#10;2. Add an ablation study.&#10;&#10;Reviewer 2&#10;Comment 1: Explain the loss function."></textarea>' +
          '<input type="file" id="comment-file" aria-label="选择审稿意见或备份" accept=".md,.txt,.json">' +
          '<p id="import-count" role="status"></p><div class="revision-bar"></div>';
        const carry = evidence.preview(prior,entries,changes,commentKey,items=>{
          entries = entries.concat(items);
          reset(); save();
          show(items.find(e=>e.missing.length || evidence.warning(e,changes)) || items.find(e=>e.state!=='done') || items[0]);
          message('已接续 '+items.length+' 条意见。仅沿用可唯一匹配的修改，其他依据请逐条核对。');
        });
        if (carry) sheet.prepend(carry);
        const source = get('#comment-source'), file = get('#comment-file'), count = get('#import-count');
        let incoming;
        const add = button('确认导入',()=>{
          entries = entries.concat(incoming);
          reset(); save(); show(incoming[0]);
          message('已导入 '+incoming.length+' 条意见。');
        },'revision-primary');
        const cancel = button('取消',()=>show(selected || entries[0]));
        cancel.hidden = !entries.length;
        get('#response-sheet .revision-bar').append(add,cancel);
        function preview() {
          const raw = source.value.trim();
          incoming = [];
          try {
            const backup = raw.startsWith('{');
            if (new Blob([raw]).size>(backup ? 4*limit : limit)) throw Error('导入内容超过限制。');
            const items = backup ? restore(JSON.parse(raw),changes) : parse(raw);
            validate(items);
            if (!backup && items.length>2000) throw Error('单次最多导入 2000 条意见。');
            const seen = new Set(entries.map(commentKey));
            for (const entry of items) {
              const key = commentKey(entry);
              if (!seen.has(key)) { incoming.push(entry); seen.add(key); }
            }
            const skipped = items.length-incoming.length, missing = incoming.filter(e=>e.missing.length).length;
            count.textContent = raw ? '可导入 '+incoming.length+' 条意见 · '+new Set(incoming.map(e=>e.reviewer)).size+' 位审稿人' +
              (skipped ? ' · 跳过重复 '+skipped+' 条，保留原回复' : '')+(missing ? ' · '+missing+' 条需重新关联' : '') : '';
          } catch (error) {
            incoming = [];
            count.textContent = '导入失败，'+error.message;
          }
          add.disabled = !incoming.length;
        }
        source.oninput = preview; preview();
        file.onchange = async () => {
          const f = file.files[0];
          if (!f) return;
          add.disabled = true;
          try {
            if (f.size>4*limit) throw Error('文件超过 20 MiB。');
            const raw = await f.text();
            if (f.name.toLowerCase().endsWith('.json') && !raw.trim().startsWith('{')) throw Error('无效的 JSON 备份。');
            source.value = raw; preview();
          } catch (error) { count.textContent = error.message; }
          file.value = '';
        };
      }

      function edit(item) {
        view = 'edit'; message();
        const reviewer = item?.reviewer || selected?.reviewer || 'Reviewer 1';
        sheet.innerHTML = '<h3>'+(item ? '编辑意见' : '新建审稿意见')+'</h3>' +
          '<div class="revision-bar"><label>审稿人<input maxlength="80"></label><label>意见编号<input maxlength="24"></label></div>' +
          '<label>审稿意见<textarea rows="8" maxlength="20000"></textarea></label><div class="edit-actions"></div>';
        const name = get('#response-sheet input'), number = get('#response-sheet label:nth-child(2) input');
        const text = get('#response-sheet textarea');
        name.value = reviewer;
        number.value = item?.number || String(entries.filter(e=>e.reviewer===reviewer).length+1);
        text.value = item?.text || '';
        const actions = get('.edit-actions');
        actions.append(button('保存意见',()=>{
          const fresh = newEntry(name.value.trim(),number.value.trim(),text.value.trim());
          if (!fresh.reviewer || !fresh.number || !fresh.text) return message('请填写审稿人、编号和意见。');
          if (entries.some(e=>e!==item && commentKey(e)===commentKey(fresh))) return message('该审稿人已有相同意见。');
          if (item) {
            if (item.text!==fresh.text && item.state==='done') item.state = 'review';
            Object.assign(item,{reviewer:fresh.reviewer,number:fresh.number,text:fresh.text});
          } else entries.push(fresh);
          reset(); save(); show(item || fresh);
        },'revision-primary'),button('取消',()=>entries.length ? show(selected || entries[0]) : importer()));
        if (item) actions.append(button('删除意见',()=>{
          if (!confirm('删除此条意见及对应回复？')) return;
          entries.splice(entries.indexOf(item),1); reset(); save(); show(entries[0]);
        },'revision-delete'));
        text.focus();
      }
      get('#new-comment').onclick = () => edit(null);

      function show(item) {
        selected = item; view = 'comment';
        sidebar(); message(); sheet.replaceChildren(); sheet.scrollTop = 0;
        if (!entries.length) return importer();
        if (!item) {
          sheet.append(el('p','请调整搜索词或进度筛选。','revision-empty'));
          return;
        }
        const state = el('select');
        state.setAttribute('aria-label','回复状态');
        for (const [value,label] of Object.entries(states)) state.add(new Option(label,value));
        state.value = item.state;
        const header = el('div','','revision-bar');
        header.append(el('h3',heading(item)),button('编辑意见',()=>edit(item)),state);
        sheet.append(header,el('blockquote',item.text));
        const top = el('div','','revision-bar');
        const title = el('h4'), attached = el('div','','response-links');
        const picker = el('div','','response-picker');
        picker.hidden = true;
        const query = el('input');
        query.type = 'search'; query.placeholder = '搜索章节、修改内容或文件名';
        query.setAttribute('aria-label','搜索主变更');
        const options = el('div');
        picker.append(query,options);
        const open = button('＋ 关联修改',()=>{
          picker.hidden = !picker.hidden;
          open.textContent = picker.hidden ? '＋ 关联修改' : '收起选择';
          open.setAttribute('aria-expanded',String(!picker.hidden));
          if (!picker.hidden) { choices(); query.focus(); }
        });
        const only = button('仅回复，无需修改',()=>{
          item.only=!item.only;
          if (item.only) picker.hidden=true;
          updateLinks();
        },'response-only');
        top.append(title,open,only);
        const label = el('label','作者回复','response-label');
        const reply = el('textarea');
        reply.rows = 5; reply.id = 'author-response'; reply.maxLength = 50000;
        reply.placeholder = '撰写给审稿人的回复…'; reply.value = item.reply;
        label.htmlFor = reply.id;
        const footer = el('div','','revision-bar');
        const finish = button('',()=>setState(item.state==='done' ? 'review' : 'done'),'revision-primary');
        const next = button('下一条意见',()=>{
          const items = matching();
          show(items[(items.indexOf(item)+1)%items.length]);
        });
        footer.append(finish,next,button('AI 辅助',()=>{
          get('.revision-close').click();
          window.reviewAssist.open({opinion:item});
        }));
        const tasks = el('details','','response-tasks');
        const taskTitle = el('summary');
        const form = el('form');
        const input = el('input'), rows = el('div');
        input.placeholder = '如：附录 B 补充参数设置';
        input.setAttribute('aria-label','待补修改');
        input.maxLength = 500;
        const add = el('button','添加');
        add.type = 'submit';
        form.append(input,add);
        tasks.append(taskTitle,rows,form,el('p','仅随工作台备份保存，不写入回复稿。'));
        tasks.open = item.tasks.some(t=>!t.done);
        form.onsubmit = event => {
          event.preventDefault();
          if (!input.value.trim()) return;
          item.tasks.push({text:input.value.trim(),done:false});
          input.value = '';
          updateLinks(); input.focus();
        };
        const caution=el('div','','response-warning');
        const extra=el('div','','response-evidence');
        sheet.append(top,attached,picker,extra,tasks,label,reply,caution,footer);
        function warn() {
          const risk = evidence.warning(item,changes);
          caution.hidden=!risk;
          if (!risk) return;
          const {hit,c}=risk;
          caution.replaceChildren(el('strong','回复可能已过期 · '+hit+' 未出现在本轮依据中'),
            button('核对 #'+c.number+' · '+c.after.text.slice(0,500)+' →',()=>visit(c)),
            button('已核对，保留原回复',()=>{item.confirmed=true; save(); warn();}));
        }

        function status() {
          warn();
          state.value = item.state;
          finish.textContent = item.state==='done' ? '重新复核' : '标记完成';
          next.disabled = !matching().some(e=>e!==item);
        }
        function setState(value) {
          state.value = item.state;
          if (value==='done') {
            if (!item.reply.trim()) { message('请先填写作者回复。'); reply.focus(); return; }
            if (item.tasks.some(t=>!t.done)) {
              tasks.open = true; message('请先处理待补修改。');
              rows.querySelector('input:not(:checked)').focus(); return;
            }
            if (item.missing.length) { message('请先核对上轮失效的关联。'); return; }
            if (evidence.warning(item,changes)) { message('请修改过期数值或确认保留。'); caution.scrollIntoView({block:'nearest'}); return; }
          }
          item.state = value; save(); status();
        }
        state.onchange = () => setState(state.value);
        reply.oninput = () => {
          item.reply = reply.value; item.confirmed=false; warn();
          if (item.state==='done') setState('review');
          else save(!!search.value || filter.value==='stale');
        };
        function updateLinks() {
          item.confirmed=false;
          if (item.state==='done') item.state='review';
          save(); status(); linked();
          if (!picker.hidden) choices();
        }
        function linked() {
          taskTitle.textContent = '待补修改'+(item.tasks.length ?
            ' · 已处理 '+item.tasks.filter(t=>t.done).length+' / '+item.tasks.length : '');
          rows.replaceChildren();
          for (const task of item.tasks) {
            const row = el('div'), check = el('input'), label = el('label');
            check.type = 'checkbox'; check.checked = task.done;
            check.onchange = () => { task.done = check.checked; updateLinks(); };
            label.append(check,el('span',task.text));
            const remove = button('×',()=>{
              item.tasks.splice(item.tasks.indexOf(task),1); updateLinks();
            });
            remove.setAttribute('aria-label','删除待补修改 '+task.text);
            row.append(label);
            if (task.finding && task.report===data.fingerprint) row.append(button('核对提示',()=>{
              const finding=window.reviewConsistency.find(task.finding);
              if (finding) { get('.revision-close').click(); window.reviewConsistency.open(finding); }
              else message('本轮未找到该提示，请重新运行一致性检查。');
            }));
            row.append(remove); rows.append(row);
          }
          title.textContent = '关联修改 · '+item.links.length;
          attached.replaceChildren();
          only.disabled=!!(item.links.length || item.missing.length);
          only.setAttribute('aria-pressed',String(item.only));
          only.title=only.disabled?'先解除关联修改并核对失效依据':'';
          open.disabled=item.only;
          if (picker.hidden) { open.textContent='＋ 关联修改'; open.setAttribute('aria-expanded','false'); }
          if (!item.links.length && !item.missing.length)
            attached.append(el('p',item.only?'已明确无需修改正文。':'缺少修改依据。可关联主变更，或选择仅回复。'));
          evidence.missingRows(item,attached,visit,updateLinks);
          window.reviewLinks.evidenceRows(item,extra,visit,updateLinks);
          for (const id of item.links) {
            const c = changes.get(id), row = el('div');
            const jump = button('',()=>visit(c),'response-jump');
            jump.append(el('strong',c.section+' · '+c.kind+' #'+c.number+' ↗'),
              el('span',c.title+(c.detail ? ' · '+c.detail : '')));
            jump.title = c.location;
            const unlink = button('×',()=>{ item.links.splice(item.links.indexOf(id),1); delete item.comparisons[id]; updateLinks(); });
            unlink.setAttribute('aria-label','解除关联第 '+c.number+' 项修改');
            row.append(jump,unlink); attached.append(row);
          }
        }
        function choices() {
          const scroll = options.scrollTop, active = window.reviewNavigation.selected();
          const items = [...changes.values()].filter(c=>!item.links.includes(c.id) &&
            normalize([summary(c),c.location,c.number,c.before?.text,c.after?.text].join(' ')).includes(normalize(query.value)));
          const current = items.find(c=>c.id===active);
          if (current) items.unshift(...items.splice(items.indexOf(current),1));
          options.replaceChildren();
          for (const c of items) {
            const add = button('',()=>{ item.links.push(c.id); updateLinks(); });
            add.append(el('strong',(c===current ? '当前 · ' : '')+'#'+c.number+' · '+c.section+' · '+c.kind),
              el('span',c.title+(c.detail ? ' · '+c.detail : '')));
            options.append(add);
          }
          if (!items.length) options.append(el('p',!changes.size?'报告中没有主变更。':'没有其他匹配的修改。'));
          options.scrollTop = scroll;
        }
        query.oninput = () => { choices(); options.scrollTop = 0; };
        linked(); status();
        nav.querySelector('[aria-pressed=true]')?.scrollIntoView({block:'nearest'});
      }
      function refresh(target) {
        if (target && entries.includes(target)) {
          filter.value = 'all'; search.value = '';
          show(target);
          nav.querySelector('[aria-pressed=true]')?.setAttribute('data-located','');
        } else if (!view || view==='comment') show(selected);
      }
      refresh.snapshot = () => ({entries, storageError,prior:available()});
      refresh.update = item=>{
        if (item.state==='done') item.state='review';
        item.confirmed=false;
        save();
      };
      refresh.backup = () => JSON.parse(serialize(entries,changes));
      refresh.validate = value=>restore(value,changes,true);
      refresh.merge = items=>{
        if (storageError || localStorage.getItem(storageKey)!==loaded) throw Error('本地回复未保存或已更新，请先导出，刷新后再试。');
        const map = new Map(entries.map(e=>[commentKey(e),e]));
        for (const item of items) map.set(commentKey(item),item);
        entries=[...map.values()];
        reset(); selected=entries[0]; view=''; save();
        if (storageError) throw Error(storageError);
      };
      refresh.key=commentKey;
      return refresh;
    });
  window.reviewResponses = Object.freeze({heading, states, open:tool.open,
    snapshot:() => tool.prepare().snapshot(), update:item=>tool.prepare().update(item),
    backup:()=>tool.prepare().backup(), validate:value=>tool.prepare().validate(value),
    merge:items=>tool.prepare().merge(items),key:item=>tool.prepare().key(item)});
})();
