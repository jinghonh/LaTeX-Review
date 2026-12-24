// Team tasks are independent of private review states, annotation threads and author replies.
(() => {
  'use strict';
  const {readonly,install,el,button,download,excerpt}=window.reviewRevision;
  if (readonly) {
    document.getElementById('open-team').hidden=true;
    return;
  }
  const db=window.reviewTeamData;
  const {states,priorities,changes,empty,overdue,describe,check}=db;
  const person=t=>t.owner || '未分配';
  const order={high:0,normal:1,low:2};
  const updated=(a,b)=>b.updated.localeCompare(a.updated);
  const compare=(a,b)=>Number(a.state==='done')-Number(b.state==='done') || Number(overdue(b))-Number(overdue(a)) ||
    order[a.priority]-order[b.priority] || (a.due || '∞').localeCompare(b.due || '∞') || updated(a,b);
  const threads=()=>window.reviewAnnotations?.getSnapshot()?.threads || [];
  const today=t=>new Date(t.updated).toLocaleString('zh-CN',{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'});
  function select(label,options) {
    const s=el('select'); s.setAttribute('aria-label',label);
    for (const [id,title] of Object.entries(options)) s.add(new Option(title,id));
    return s;
  }
  function input(label,limit,value='') {
    const n=el('input'); n.maxLength=limit; n.value=value; n.setAttribute('aria-label',label);
    return n;
  }
  function field(label,control) {
    const row=el('label',label,'team-field');
    row.append(control); return row;
  }
  function taskFields(item) {
    const form=el('div','','team-fields');
    const owner=input('负责人',50,item.owner);
    owner.setAttribute('list','team-authors');
    owner.placeholder='未分配';
    const title=input('任务标题',180,item.title);
    title.placeholder='例如，复核表 1 与摘要中的样本量';
    const priority=select('优先级',priorities), state=select('任务状态',states);
    const due=input('截止日期',10,item.due); due.type='date';
    priority.value=item.priority; state.value=item.state;
    const note=el('textarea'); note.value=item.note; note.maxLength=5000; note.rows=4;
    note.placeholder='记录核对要求、处理结果或需要讨论的问题。协作包会包含这些文字。';
    const change=select('关联主变更',{'':'无关联主变更'});
    for (const c of changes.values()) change.add(new Option('#'+c.number+' · '+c.section+' · '+c.title,c.id));
    change.value=item.change;
    const thread=select('关联批注',{'':'无关联批注'});
    for (const t of threads()) thread.add(new Option((t.title || t.messages.find(m=>!m.deleted_at)?.body || '批注').slice(0,100),t.id));
    if (item.thread && !threads().some(t=>t.id===item.thread)) thread.add(new Option('本机缺少关联批注',item.thread));
    thread.value=item.thread;
    form.append(field('任务标题',title),field('负责人',owner),field('优先级',priority),
      field('截止日期',due),field('任务状态',state),field('关联主变更',change),field('关联批注',thread),
      field('任务说明与处理结果',note));
    return {form,title,read(){
      check(title.value.trim(),'请填写任务标题。');
      return {...item,title:title.value.trim(),owner:owner.value.trim(),priority:priority.value,state:state.value,
        due:due.value,note:note.value.trim(),change:change.value,thread:thread.value};
    }};
  }
  function markdown(tasks) {
    const plain=s=>s.replace(/\s+/g,' ').replace(/[\\*_[\]<>!~|#\x60]/g,'\\$&');
    const lines=['# 协作待办',''];
    for (const owner of new Set(tasks.map(t=>t.owner))) {
      lines.push('## '+plain(owner || '未分配'),'');
      for (const t of tasks.filter(t=>t.owner===owner)) {
        lines.push('- [ ] '+plain(t.title),'  - '+plain(describe(t)));
        if (t.note) lines.push('  - '+plain(t.note));
      }
      lines.push('');
    }
    return lines.join('\n');
  }
  // Build a fresh, script-free document. No live DOM, metadata, backup or full manuscript is copied.
  function brief(tasks,options) {
    const body=el('main');
    body.append(el('h1','协作审阅简报'),el('p',tasks.length+' 项任务 · 已完成 '+tasks.filter(t=>t.state==='done').length+' 项'));
    for (const t of tasks) {
      const entry=el('article'), c=changes.get(t.change);
      entry.append(el('h2',t.title),el('p',[states[t.state],options.names && person(t),
        priorities[t.priority]+'优先级',t.due && '截止 '+t.due,c && '修改 #'+c.number].filter(Boolean).join(' · ')));
      if (options.notes && t.note) entry.append(el('div',t.note));
      if (options.excerpts && c) for (const [label,node] of [['修改前',c.before],['修改后',c.after]]) {
        const text=excerpt(node);
        if (text) entry.append(el('strong',label),el('blockquote',text.slice(0,600)+(text.length>600?'…':'')));
      }
      body.append(entry);
    }
    return body;
  }
  const team=install('team','协作审阅',
    '<datalist id="team-authors"></datalist><p role="status" class="revision-notice"></p><div class="team-page"></div>',
    ({get,dialog,visit})=>{
      const page=get('.team-page'), notice=get('[role=status]'), tools=get('.revision-tools');
      const progress=get('.revision-progress');
      let tasks=[], owner=null, state='', priority='', query='', sort='priority', generation=0, stale=false;
      const say=msg=>{notice.textContent=msg || db.warning;};
      function run(action) {
        try { check(!stale,'其他窗口已更新任务，请关闭后重新打开并核对。'); action(); }
        catch (e) {say(e.message);}
      }
      function clearFilters() { owner=null; priority=query=state=''; }
      function visible() {
        const q=query.trim().toLowerCase();
        return tasks.filter(t=>(owner===null || owner===t.owner) && (!state || (state==='late'?overdue(t):state===t.state)) &&
          (!priority || priority===t.priority) && (!q || [t.title,t.owner,t.note,changes.get(t.change)?.section].join(' ').toLowerCase().includes(q)))
          .sort(sort==='priority'?compare:updated);
      }
      function section(title,subtitle) {
        generation++;
        page.replaceChildren(); page.scrollTop=0; page.className='team-page team-sub';
        tools.replaceChildren(button('← 返回任务',()=>board()));
        progress.textContent=tasks.length+' 项任务 · '+(db.name?'当前署名 '+db.name:'未设置署名');
        say('');
        page.append(el('h3',title),el('p',subtitle));
      }
      function authorField() {
        const by=input('我的署名',50,db.name);
        by.placeholder='填写处理人姓名（可选）'; by.setAttribute('list','team-authors');
        return by;
      }
      function save(fields,by) {
        db.merge([db.stamp(fields,by)],by);
        clearFilters(); board('已保存任务。');
      }
      function edit(item) {
        section(item.id?'编辑任务':'新建任务','关联位置用于返回报告。保存任务不会更改主变更状态或解决批注。');
        const fields=taskFields({...empty,...item}), by=authorField();
        const actions=el('div','','team-actions');
        actions.append(button('保存任务',()=>run(()=>save(fields.read(),by.value.trim())),'revision-primary'),
          button('取消',()=>board()));
        if (item.id) actions.append(button('删除任务',()=>run(()=>{
          if (!confirm('仅删除本机的这项任务？已导出的协作包仍会保留它。')) return;
          db.save(tasks.filter(t=>t.id!==item.id)); board('本机任务已删除。');
        }),'team-remove'));
        page.append(fields.form,field('我的署名',by),actions);
      }
      function bulk() {
        section('按主变更批量分配','每处选中的修改创建一项独立任务。已有任务和个人审阅记录保持不变。');
        const fields=el('div','','team-fields team-bulk'), by=authorField(), person=input('批量负责人',50);
        person.placeholder='填写姓名'; person.setAttribute('list','team-authors');
        const level=select('批量优先级',priorities), due=input('批量截止日期',10);
        level.value='normal'; due.type='date';
        fields.append(field('负责人',person),field('优先级',level),field('截止日期',due),field('我的署名',by));
        const filter=input('搜索待分配修改',300), scope=select('按审阅进度筛选',
          {'':'全部进度',unreviewed:'未审阅',pending:'待处理',reviewed:'已审阅'});
        filter.type='search'; filter.placeholder='按章节或修改内容筛选';
        const bar=el('div','','team-filters'), list=el('div','','team-picks'), selected=new Set();
        const records=window.reviewRecords.records();
        const share=el('label','','team-share-check'), include=el('input');
        include.type='checkbox';
        share.append(include,'带入所选修改的个人备注。已审阅项会进入待复核，备注会随协作包分享。');
        const count=el('p'), add=button('创建任务',()=>run(()=>{
          check(person.value.trim(),'请填写负责人姓名。');
          const rows=[...selected].map(c=>{
            const record=records[c.id];
            return db.stamp({...empty,title:'复核主变更 #'+c.number,change:c.id,owner:person.value.trim(),
              priority:level.value,due:due.value,note:include.checked?record?.note || '':'',
              state:include.checked && record?.state==='reviewed'?'review':'pending'},by.value.trim());
          });
          check(!rows.some(t=>t.note.length>5000),'有个人备注超过 5000 字，请取消带入或单独整理。');
          db.merge(rows,by.value.trim()); clearFilters(); board('已创建 '+rows.length+' 项任务。');
        }),'revision-primary');
        const toggle=button('全选当前结果',()=>{
          const clear=matches.every(c=>selected.has(c));
          for (const c of matches) if (clear) selected.delete(c); else selected.add(c);
          render();
        });
        const progress={unreviewed:'未审阅',pending:'待处理',reviewed:'已审阅'};
        let matches;
        function update() {
          toggle.disabled=!matches.length;
          toggle.textContent=matches.length && matches.every(c=>selected.has(c))?'取消当前全选':'全选当前结果';
          const hidden=selected.size-matches.filter(c=>selected.has(c)).length;
          count.textContent='已选 '+selected.size+' 项'+(hidden?' · '+hidden+' 项在筛选范围外，清除筛选后可提交':'');
          add.disabled=!selected.size || !!hidden;
        }
        function render() {
          list.replaceChildren();
          const query=filter.value.trim().toLowerCase();
          matches=[...changes.values()].filter(c=>(!scope.value || scope.value===(records[c.id]?.state || 'unreviewed')) &&
            (!query || [c.section,c.title,c.number,c.before?.text,c.after?.text].join(' ').toLowerCase().includes(query)));
          for (const c of matches) {
            const label=el('label'), box=el('input'), body=el('span'), record=records[c.id];
            box.type='checkbox'; box.checked=selected.has(c);
            box.onchange=()=>{if (box.checked) selected.add(c); else selected.delete(c);update();};
            body.append(el('strong','#'+c.number+' · '+c.section+' · '+progress[record?.state || 'unreviewed']),el('p',c.title));
            if (include.checked && record?.note) body.append(el('p',record.note,'team-note'));
            label.append(box,body); list.append(label);
          }
          if (!matches.length) list.append(el('p','未找到匹配的修改。'));
          update();
        }
        filter.oninput=scope.onchange=include.onchange=render;
        bar.append(filter,scope,toggle);
        const footer=el('div','','team-actions');
        footer.append(count,button('清空选择',()=>{selected.clear();render();}),add);
        page.append(fields,bar,list,share,footer); render();
      }
      function taskCard(t) {
        const row=el('article','','team-task');
        row.dataset.id=t.id; row.dataset.priority=t.priority;
        const line=el('div','','team-line'), tag=el('span',states[t.state],'team-tag');
        tag.dataset.state=t.state;
        line.append(tag,el('strong',t.title));
        const meta=el('div','','team-meta');
        meta.append(el('span',person(t)),el('span',priorities[t.priority]+'优先级','team-priority'));
        if (t.due) meta.append(el('span',(overdue(t)?'已逾期 ':'截止 ')+t.due,overdue(t)?'team-late':''));
        meta.append(el('span',(t.by || '未署名')+' · '+today(t)+' 更新','team-time'));
        row.append(line,meta);
        if (t.note) row.append(el('p',t.note,'team-note'));
        const actions=el('div','','team-actions');
        const c=changes.get(t.change);
        if (c) actions.append(button('修改 #'+c.number+' · '+c.section+' →',()=>visit(c),'team-link'));
        if (t.thread) {
          const b=button('定位批注 →',()=>visit({thread:t.thread}),'team-link');
          if (!threads().some(th=>th.id===t.thread)) {b.disabled=true; b.textContent='本机缺少关联批注';}
          actions.append(b);
        }
        const next={pending:['提交复核','review'],review:['确认完成','done'],done:['重新打开','pending']}[t.state];
        actions.append(button('编辑',()=>edit(t),'team-edit'),button(next[0],()=>run(()=>{
          db.merge([db.stamp({...t,state:next[1]})]);
          board('已更新为“'+states[next[1]]+'”。',t.id);
        }),'team-next'));
        row.append(actions);
        return row;
      }
      function board(message='',focus='') {
        generation++;
        tasks=db.snapshot();
        const done=tasks.filter(t=>t.state==='done').length;
        const people=[...new Set(tasks.map(t=>t.owner))].sort((a,b)=>a.localeCompare(b,'zh-CN'));
        if (!people.includes(owner)) owner=null;
        get('datalist').replaceChildren(...people.filter(Boolean).map(s=>new Option(s,s)));
        progress.textContent='已完成 '+done+' / '+tasks.length+' 项 · '+people.filter(Boolean).length+' 位负责人 · '+tasks.filter(overdue).length+' 项逾期';
        tools.replaceChildren(button('导入合并',imports),button('导出与分享',exports),
          button('＋ 新建任务',()=>edit({}),'revision-primary'));
        say(message);
        page.replaceChildren(); page.className='team-page team-board';
        const aside=el('aside'), main=el('section','','team-main');
        const by=authorField();
        const set=button('保存署名',()=>run(()=>{db.save(tasks,by.value.trim()); board('署名已保存，后续更新将使用此名称。');}));
        const mine=el('div','','team-mine'); mine.append(field('我的署名',by),set);
        const nav=el('nav'); nav.setAttribute('aria-label','按负责人筛选');
        const compact=select('筛选负责人',{});
        const meter=el('progress'); meter.max=tasks.length || 1; meter.value=done;
        meter.setAttribute('aria-label','协作完成进度');
        aside.append(meter,el('h3','负责人'),nav,compact,mine,el('p','任务保存在本机。用协作包交换更新，署名由填写人自行提供。'));
        for (const [index,name] of [null,...people].entries()) {
          const rows=tasks.filter(t=>name===null || t.owner===name);
          const label=name===null?'全部人员':name || '未分配';
          const todo=rows.filter(t=>t.state==='pending').length, review=rows.filter(t=>t.state==='review').length;
          const b=button('',()=>{owner=name;board();});
          b.append(el('strong',label),el('span',todo+' 待处理 · '+review+' 待复核 · '+(rows.length-todo-review)+' 完成'));
          b.setAttribute('aria-pressed',String(owner===name)); nav.append(b);
          compact.add(new Option(label+' · '+rows.length,index,false,owner===name));
        }
        compact.onchange=()=>{owner=[null,...people][+compact.value];board();};
        const filters=el('div','','team-filters'), search=input('搜索协作任务',300,query);
        search.type='search'; search.placeholder='搜索任务、章节或处理结果';
        const level=select('筛选优先级',{'':'全部优先级',...priorities});
        const sequence=select('任务排序',{priority:'优先处理',recent:'最近更新'});
        level.value=priority; sequence.value=sort;
        filters.append(search,level,sequence);
        const tabs=el('div','','team-tabs'), list=el('div','','team-list');
        const status={'':'全部',...states,late:'已逾期'};
        const render=()=>{
          tabs.replaceChildren(); list.replaceChildren();
          for (const [id,label] of Object.entries(status)) {
            const b=button(label,()=>{state=id;render();});
            b.dataset.teamState=id; b.setAttribute('aria-pressed',String(state===id)); tabs.append(b);
          }
          const rows=visible();
          tabs.append(el('span',rows.length+' 项'));
          if (changes.size) tabs.append(button('批量分配',bulk,'team-bulk-open'));
          let pos=0;
          const more=button('加载更多任务',()=>batch(40));
          function batch(n) {
            more.remove();
            for (const t of rows.slice(pos,pos+n)) list.append(taskCard(t));
            pos+=n;
            if (pos<rows.length) list.append(more);
          }
          batch(Math.max(40,rows.findIndex(t=>t.id===focus)+1));
          if (!rows.length) {
            const blank=el('div','','team-empty');
            blank.append(el('h3',tasks.length?'没有匹配的任务':'开始分配审阅任务'),
              el('p',tasks.length?'可清除人员、状态和搜索条件。':'选择一处修改，指定负责人、优先级和截止日期，或导入合作者发来的协作包。'),
              tasks.length?button('清除筛选',()=>{clearFilters();board();}):button('新建第一项任务',()=>edit({})));
            list.append(blank);
          }
          list.scrollTop=0;
        };
        search.oninput=()=>{query=search.value;render();};
        level.onchange=()=>{priority=level.value;render();};
        sequence.onchange=()=>{sort=sequence.value;render();};
        main.append(filters,tabs,list); page.append(aside,main); render();
        if (focus) {
          const row=[...list.children].find(r=>r.dataset.id===focus);
          if (row) { row.dataset.located=''; row.querySelector('.team-next').focus({preventScroll:true}); row.scrollIntoView({block:'nearest'}); }
        }
      }

      function imports() {
        section('导入合并','可同时选择多位合作者从同一报告导出的协作包。先比较，再确认写入。相同内容会自动去重。');
        const file=el('input'), preview=el('div','','team-import');
        file.type='file'; file.accept='.json,application/json'; file.multiple=true;
        file.setAttribute('aria-label','选择协作包');
        page.append(file,preview);
        file.onchange=async()=>{
          const token=++generation;
          preview.replaceChildren(); say('');
          try {
            const files=[...file.files];
            if (!files.length) return;
            check(files.length<=20 && files.reduce((n,f)=>n+f.size,0)<=16*1024*1024,'每次最多 20 个文件，合计 16 MiB。');
            const packs=await Promise.all(files.map(async f=>({name:f.name,value:JSON.parse(await f.text())})));
            if (token!==generation) return;
            const {fresh,conflicts,identical}=db.plan(packs);
            preview.append(el('h4','新增 '+fresh.length+' 项 · 冲突 '+conflicts.length+' 项 · 重复 '+identical+' 项'));
            const choices=[];
            for (const group of conflicts) {
              const block=el('section','','team-conflict');
              const options=el('div','','team-comparisons');
              const choice=select('冲突处理方式',{'':group.local?'保留本地版本':'跳过此项'});
              const fields=el('div');
              for (const [i,{label,task}] of group.options.entries()) {
                const card=el('div');
                const c=changes.get(task.change);
                card.append(el('small',label+' · '+(task.by || '未署名')+' · '+today(task)),
                  el('strong',task.title),el('p',describe(task)),el('div',task.note || '无处理结果'));
                if (c) card.append(el('p',c.section+' · '+c.title));
                if (task.thread) card.append(el('p','批注 '+task.thread));
                options.append(card);
                if (task!==group.local) choice.add(new Option('采用 '+label,i));
              }
              choice.add(new Option('手动合并','manual'));
              let editor;
              choice.onchange=()=>{
                fields.replaceChildren();
                if (choice.value==='manual') {
                  const note=[...new Set(group.options.map(o=>o.task.note).filter(Boolean))].join('\n\n');
                  editor ||= taskFields({...group.options[0].task,note});
                  fields.append(editor.form);
                }
              };
              choices.push(()=>choice.value===''?null:choice.value==='manual'?
                db.stamp(editor.read()):group.options[+choice.value].task);
              block.append(el('h4','任务版本冲突'),options,field('处理方式',choice),fields);
              preview.append(block);
            }
            if (fresh.length) {
              const list=el('details'); list.open=fresh.length<=5;
              list.append(el('summary','选择新增任务 · '+fresh.length));
              for (const {options} of fresh) {
                const {task,label}=options[0], row=el('label'), box=el('input');
                box.type='checkbox'; box.checked=true;
                row.append(box,el('span',task.title+' · '+describe(task)+' · '+label));
                list.append(row);
                if (task.note) list.append(el('p',task.note,'team-note'));
                choices.push(()=>box.checked?task:null);
              }
              preview.append(list);
            }
            if (choices.length) preview.append(button('确认合并',()=>run(()=>{
              const selected=choices.map(read=>read()).filter(Boolean);
              check(selected.length,'没有选中需要写入的版本，本机记录保持不变。');
              db.merge(selected); clearFilters(); board('已合并 '+selected.length+' 项任务。');
            }),'revision-primary'));
            say('预览完成，尚未写入。');
          } catch (e) {
            if (token===generation) say(e instanceof SyntaxError?'文件不是有效的 JSON，未写入。':e.message);
          }
        };
      }
      function exports() {
        const rows=visible(), todo=rows.filter(t=>t.state!=='done');
        section('导出与分享','当前范围 · '+(owner===null?'全部人员':owner || '未分配')+' · '+rows.length+' 项任务。范围沿用列表筛选，可返回按负责人筛选。');
        if (!rows.length) {say('当前没有可导出的任务。');return;}
        const actions=el('div','','team-actions');
        const md=button('导出待办 Markdown · '+todo.length,()=>download('team-todo.md',markdown(todo),'text/markdown'));
        md.disabled=!todo.length;
        actions.append(button('导出协作包 JSON',()=>download('review-team.json',JSON.stringify(db.bundle(rows),null,2),'application/json'),'revision-primary'),md);
        page.append(el('p','协作包含所选任务的负责人、署名、关联编号和处理结果。待办含负责人和未完成任务的处理结果。'),actions,
          el('h3','隐私筛选与简报预览'),el('p','默认只含任务标题、状态、优先级、日期和修改编号。请检查自由填写的内容，移除敏感信息。'));
        const preview=el('div','','team-brief'), options={}, flags=el('div','','team-flags');
        function render() {preview.replaceChildren(brief(rows,options));}
        for (const [id,label] of Object.entries({names:'显示负责人',notes:'包含说明和处理结果',excerpts:'包含关联原文节选'})) {
          const row=el('label'), box=el('input'); box.type='checkbox';
          box.onchange=()=>{options[id]=box.checked;render();};
          row.append(box,label);flags.append(row);
        }
        page.append(flags,preview,button('下载分享简报 HTML',()=>{
          const header='<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'+
            '<meta name="viewport" content="width=device-width,initial-scale=1">'+
            '<meta http-equiv="Content-Security-Policy" content="default-src \'none\';style-src \'unsafe-inline\'">'+
            '<title>协作审阅简报</title><style>body{margin:4% auto;max-width:760px;padding:0 20px;color:#1a2f29;font:16px/1.7 system-ui;overflow-wrap:anywhere}'+
            'article{border-top:1px solid #d5e2de;padding:12px 0;break-inside:avoid}h1{font-size:26px}h2{font-size:18px}p{color:#126854}'+
            'article div,blockquote{white-space:pre-wrap;margin:10px 0}blockquote{background:#f3f7f6;padding:12px}</style></head><body>';
          download('review-brief.html',header+preview.firstChild.outerHTML+'</body></html>','text/html');
        },'revision-primary'));
        render();
      }
      document.addEventListener('review-team-stale',()=>{stale=true; say('另一窗口已更新协作记录。请关闭后重新打开，保存前核对差异。');});
      dialog.addEventListener('close',()=>{generation++; if (stale) db.load();});
      return target=>{
        db.load(); stale=false;
        if (target?.id || target?.create) clearFilters();
        board('',target?.id);
        if (target?.create) edit(target.create);
      };
    });
  window.reviewTeam=Object.freeze({open:team.open,create:item=>team.open({create:item})});
  for (const c of changes.values()) {
    const card=document.getElementById(c.id);
    const b=button('分配任务',()=>team.open({create:{change:c.id,title:'复核主变更 #'+c.number}}),'team-assign');
    b.dataset.readerPrivate='';card.append(b);
  }
})();
