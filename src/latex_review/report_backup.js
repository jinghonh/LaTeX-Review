// A private project envelope. Public HTML and Markdown exports never use this path.
(() => {
  'use strict';
  const {data,readonly,el,button,download,install} = window.reviewRevision;
  const opener=document.getElementById('open-backup');
  if (readonly) { if (opener) opener.hidden=true; return; }
  const records=window.reviewRecords, replies=window.reviewResponses, places=window.reviewPlaces;
  const preferences=window.reviewPreferences, archive=window.reviewArchive;
  const format='latex-review-private-project', maxBytes=64*1024*1024;
  const stamp='latex-review-backup-time-v1:'+data.fingerprint;
  const labels={records:'审阅状态与备注',annotations:'批注及回复',checks:'一致性、诊断与交稿核对',
    replies:'审稿意见与作者回复',bookmarks:'阅读书签',preferences:'个人阅读偏好',
    translations:'已有译文（纯文本）',history:'报告快照（正文文本）',team:'协作任务与处理结果'};
  const required=Object.keys(labels).slice(0,6);
  const text=(v,n)=>typeof v==='string' && v.length<=n;
  const object=v=>v && typeof v==='object' && !Array.isArray(v);
  function verify(ok,message='备份内容无效，请检查文件。') { if (!ok) throw Error(message); }
  const checked=()=>({diagnostics:[...records.checkedDiagnostics],findings:[...records.checkedFindings],
    proofs:[...records.checkedProofs],analyzed:records.analyzed});
  const local={
    team:window.reviewTeamData.snapshot, records:records.records, replies:replies.backup, bookmarks:places.bookmarks, checks:checked,
    preferences:preferences.snapshot, translations:archive.translations, history:archive.snapshots,
    annotations:async()=>{
      verify(window.reviewAnnotationDeliveryReady && window.reviewAnnotationDelivery?.validateBundle &&
        !window.reviewAnnotations.isBusy(),'批注尚未就绪或正在保存，请稍后重试。');
      return window.reviewAnnotationDelivery.backup();
    }
  };
  function validateChecks(value) {
    verify(typeof value?.analyzed==='boolean' && Array.isArray(value.diagnostics) && Array.isArray(value.findings));
    verify(value.proofs===undefined || (Array.isArray(value.proofs) && value.proofs.every(k=>text(k,299))));
    const diagnostics=new Set([...document.querySelectorAll('.diagnostic-row')].map(row=>row.dataset.key));
    const findings=value.findings.length && window.reviewConsistency.keys();
    verify(value.diagnostics.every(k=>diagnostics.has(k)) && value.findings.every(k=>findings.has(k)),
      '备份含有当前报告无法识别的核对记录。');
    return value;
  }
  function validateMarks(items) {
    verify(Array.isArray(items));
    return items.map(item=>{
      const node=places.describe(item?.id);
      verify(node && (node.anchor || null)===item.anchor && text(item.title,100) && item.title.trim() &&
        text(item.note,2000),'书签内容或位置无效。');
      return {id:item.id,title:item.title,note:item.note,anchor:item.anchor};
    });
  }
  function rows(part,value) {
    switch (part) {
      case 'team': return window.reviewTeamData.validate(value).map(t=>[t.id,t,t.title]);
      case 'records': return Object.entries(records.validRecords(value)).map(([id,v])=>[id,v,places.describe(id).caption]);
      case 'bookmarks': return validateMarks(value).map(m=>[m.id,m,m.title]);
      case 'replies': return replies.validate(value).map(e=>[replies.key(e),e,replies.heading(e)+' · '+e.text.slice(0,60)]);
      case 'preferences': return [['settings',preferences.validate(value),'主题、排版和快捷键']];
      case 'checks': return [['checks',validateChecks(value),'合并已核对项目']];
      case 'annotations': {
        const delivery=window.reviewAnnotationDelivery;
        verify(delivery?.validateBundle && object(value?.threads) && object(value?.versions),'批注暂不可用或备份格式错误。');
        delivery.validateBundle(value);
        return Object.entries(value.threads).map(([id,t])=>{
          verify(!Object.hasOwn(Object.prototype,id));
          return [id,t,(t.title || t.messages[0]?.body || '批注').slice(0,90)];
        });
      }
      default: return archive.validate(part,value).map(t=>[t.id,t,t.label]);
    }
  }
  function describe(part,v) {
    if (part==='team') return window.reviewTeamData.describe(v)+' · '+v.note;
    if (part==='records') return ({reviewed:'已审阅',pending:'待处理',unreviewed:'未审阅'})[v.state]+' · '+v.note;
    if (part==='replies') return replies.states[v.state]+' · '+(v.reply || '未填写回复')+' · '+v.links.length+' 处修改';
    if (part==='bookmarks') return v.title+' · '+v.note;
    if (part==='preferences') return v.theme+' · '+v.size+' px · 行距 '+v.leading;
    return v.text || v.messages?.[0]?.body || '';
  }
  const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
  async function plan(value) {
    verify(value?.format===format && value.version===1,'请使用受支持的私人项目备份，当前支持版本 1。');
    verify(value.project===data.rounds.project && value.baseline===data.rounds.baseline &&
      value.fingerprint===data.fingerprint,'论文、基线或报告版本不匹配。请在原报告中恢复后再接续新一轮。');
    verify(object(value.parts) && Object.keys(value.parts).length && Object.keys(value.parts).every(k=>Object.hasOwn(labels,k)));
    const groups=[];
    for (const [name,part] of Object.entries(value.parts)) {
      const current=await local[name]();
      const here=new Map(rows(name,current));
      if (name==='checks' && (!part?.analyzed || current.analyzed) && Array.isArray(part?.diagnostics) &&
          Array.isArray(part.findings) && part.diagnostics.every(k=>current.diagnostics.includes(k)) &&
          part.findings.every(k=>current.findings.includes(k)) && (part.proofs===undefined ||
          Array.isArray(part.proofs) && part.proofs.every(k=>current.proofs.includes(k)))) here.set('checks',part);
      const fresh=[], conflicts=[], seen=new Set();
      let identical=0;
      for (const row of rows(name,part)) {
        const [id,v]=row;
        verify(!seen.has(id),'备份中有重复项目。'); seen.add(id);
        if (!here.has(id)) fresh.push(row);
        else if (name==='annotations'?window.reviewAnnotationDelivery.stable(here.get(id))===window.reviewAnnotationDelivery.stable(v):
            same(here.get(id),v)) identical++;
        else if (name==='checks') fresh.push(row);
        else conflicts.push([...row,here.get(id)]);
      }
      groups.push({name,part,current,fresh,conflicts,identical});
    }
    return groups;
  }
  function checkbox(label,checked) {
    const row=el('label'), input=el('input');
    input.type='checkbox'; input.checked=checked;
    row.append(input,el('span',label));
    return {row,input};
  }
  function selection(group) {
    const {name,fresh,identical,conflicts}=group;
    const keep=['annotations','translations','history'].includes(name);
    const card=el('div','','restore-group');
    const {row,input}=checkbox(labels[name],!!fresh.length);
    input.disabled=!fresh.length && (!conflicts.length || keep);
    input.dataset.restore=name;
    card.append(row,el('p','补充或合并 '+fresh.length+' · 相同 '+identical+' · 冲突 '+conflicts.length));
    if (name==='checks') card.append(el('p','已核对一致性提示 '+group.part.findings.length+' 条 · 诊断 '+group.part.diagnostics.length+' 条 · 交稿核对 '+(group.part.proofs?.length || 0)+' 项'));
    if (name==='annotations' && fresh.length)
      card.append(el('p','将写入当前批注库。本机服务下，新批注对其他项目审阅者可见。'));
    if (conflicts.length) {
      const detail=el('details');
      detail.append(el('summary',keep?'同编号内容不同，保留本地版本':'逐项选择要使用的备份版本，默认保留本地'));
      for (const conflict of conflicts) {
        const [,v,label,here]=conflict;
        const choice=checkbox(label,false);
        choice.input.disabled=keep;
        choice.input.onchange=()=>{if (choice.input.checked) input.checked=true;};
        conflict.push(choice.input);
        detail.append(choice.row,el('p','本地 · '+describe(name,here).slice(0,220)),
          el('p','备份 · '+describe(name,v).slice(0,220)));
      }
      card.append(detail);
    }
    group.input=input;
    group.selected=()=>input.checked ? fresh.concat(conflicts.filter(row=>row[4].checked)) : [];
    return card;
  }
  async function apply(groups,completed) {
    const selected={};
    for (const group of groups) {
      const {name,current,part}=group;
      const rows=group.selected();
      if (!rows.length) continue;
      verify(same(current,await local[name]()),labels[name]+'已变化，请重新预览。');
      const values=rows.map(row=>row[1]);
      if (name==='annotations') selected[name]={...part,threads:Object.fromEntries(rows)};
      else if (name==='records') selected[name]=Object.fromEntries(rows);
      else if (['preferences','checks'].includes(name)) selected[name]=values[0];
      else selected[name]=values;
    }
    verify(Object.keys(selected).length,'请勾选要补充的类别，或展开冲突选择要恢复的备份版本。');
    if (selected.annotations) {
      verify(await window.reviewAnnotationDelivery.importBundle(selected.annotations),'批注恢复失败，请查看批注面板中的原因。');
      completed.push('批注');
    }
    if (selected.team) { window.reviewTeamData.merge(selected.team); completed.push('协作任务'); }
    if (selected.replies) { replies.merge(selected.replies); completed.push('意见和回复'); }
    if (selected.records || selected.checks || selected.bookmarks) {
      records.merge(selected.records,selected.checks,selected.bookmarks); completed.push('审阅数据');
    }
    if (selected.preferences) { preferences.importSettings(selected.preferences); completed.push('阅读偏好'); }
    if (selected.translations || selected.history) { archive.merge(selected); completed.push('阅读副本'); }
    document.dispatchEvent(new Event('review-tasks-changed'));
  }
  const reminder=el('span','','backup-reminder');
  reminder.dataset.readerPrivate='';
  opener?.append(reminder);
  function last() {
    try { return Number(localStorage.getItem(stamp)) || 0; } catch (_) { return 0; }
  }
  function remind() {
    const active=window.reviewTeamData.snapshot().length || records.checkedProofs.size || records.checkedFindings.size || records.checkedDiagnostics.size || Object.keys(records.records()).length ||
      replies.snapshot().entries.length || places.bookmarks().length || window.reviewAnnotations?.getSnapshot()?.threads.length;
    reminder.textContent=active && Date.now()-last()>7*86400000?'建议备份':'';
  }
  document.getElementById('report-more').addEventListener('toggle',remind);
  install('backup','项目备份与恢复',
    '<div class="backup-body"><p class="backup-private">私人文件 · 包含所选的审稿意见、备注或批注原文。请妥善保管，勿作为分享报告发送。</p>'+
    '<section><h3>导出私人备份</h3><div class="backup-parts"></div>'+
    '<p>译文和报告快照保存为只读文本。本机工作台可包含同一论文的历史正文，独立报告仅含当前正文和已恢复的副本。</p></section>'+
    '<section><h3>从备份恢复</h3><p>选择同一版本的 JSON 文件，先核对内容再写入。保留未勾选的本地记录。</p>'+
    '<input id="project-file" type="file" accept=".json,application/json" aria-label="选择私人项目备份">'+
    '<div id="restore-preview"></div></section><div id="reading-copies"></div></div>'+
    '<p role="status" class="revision-notice"></p>',({get,dialog})=>{
      dialog.dataset.readerPrivate='';
      const parts=get('.backup-parts'), file=get('#project-file'), preview=get('#restore-preview');
      const progress=get('.revision-progress'), notice=get('[role=status]');
      const choices=new Map();
      let generation=0, busy=false;
      const release=()=>{ generation++; preview.onchange=null; preview.replaceChildren(); };
      dialog.addEventListener('close',()=>{if (!busy) release();});
      for (const [id,label] of Object.entries(labels)) {
        const {row,input}=checkbox(label,required.includes(id));
        input.dataset.part=id; choices.set(id,input); parts.append(row);
      }
      function refresh() {
        choices.get('team').checked=window.reviewTeamData.snapshot().length>0;
        const date=last();
        progress.textContent='版本 1 · 报告 '+data.fingerprint.slice(0,10)+' · '+
          (date?'上次完整导出 '+new Date(date).toLocaleDateString():'尚无完整备份');
        const panel=get('#reading-copies');
        panel.replaceChildren();
        for (const h of archive.snapshots()) {
          const d=el('details');
          d.append(el('summary','只读快照 · '+h.label));
          d.ontoggle=()=>{if (d.open && !d.querySelector('pre')) d.append(el('pre',h.text));};
          panel.append(d);
        }
        remind();
      }
      const save=button('导出私人备份',async()=>{
        const ids=[...choices].filter(([,input])=>input.checked).map(([id])=>id);
        if (!ids.length) { notice.textContent='请至少选择一项。'; return; }
        save.disabled=true;
        notice.textContent='正在整理备份…';
        try {
          const parts={};
          for (const name of ids) parts[name]=await (name==='history'?archive.history():local[name]());
          const payload=JSON.stringify({format,version:1,created:new Date().toISOString(),
            project:data.rounds.project,baseline:data.rounds.baseline,fingerprint:data.fingerprint,parts});
          verify(new Blob([payload]).size<=maxBytes,'文件超过 64 MiB，请分组导出。');
          download('private-review-'+data.fingerprint.slice(0,10)+'.json',payload,'application/json');
          if (required.every(id=>ids.includes(id)) && (ids.includes('team') || !window.reviewTeamData.snapshot().length)) {
            try {localStorage.setItem(stamp,String(Date.now()));} catch (_) { /* file is still usable */ }
          }
          refresh();
          notice.textContent='已请求下载 '+ids.length+' 类数据，请确认私人文件已保存。';
        } catch (e) { notice.textContent='导出失败，'+e.message; }
        finally {save.disabled=false;}
      },'revision-primary');
      parts.parentElement.append(save);
      file.onchange=async()=>{
        const source=file.files[0], token=++generation;
        if (!source) return;
        file.value=''; preview.replaceChildren();
        notice.textContent='正在校验文件…';
        try {
          verify(source.size<=maxBytes,'文件超过 64 MiB。');
          const groups=await plan(JSON.parse(await source.text()));
          if (token!==generation) return;
          notice.textContent='已校验论文和版本，尚未写入。';
          const applyButton=button('确认恢复',async()=>{
            const completed=[];
            busy=file.disabled=save.disabled=applyButton.disabled=true;
            preview.inert=true;
            notice.textContent='正在恢复…';
            try {
              await apply(groups,completed);
              preview.replaceChildren();
              refresh();
              notice.textContent='已恢复'+completed.join('、')+'。未选择的冲突保留本地版本。';
            } catch (e) {
              notice.textContent=(completed.length?'已恢复'+completed.join('、')+'。其余项目未全部恢复。':'')+e.message;
              if (completed.length) preview.replaceChildren();
            } finally {
              busy=file.disabled=save.disabled=preview.inert=false;
              updateChoice();
            }
          },'revision-primary');
          preview.append(el('h4','恢复预览 · '+groups.length+' 类'),
            ...groups.map(selection),applyButton);
          const selectable=groups.some(group=>!group.input.disabled);
          function updateChoice() {
            applyButton.disabled=!groups.some(group=>group.selected().length);
            if (!selectable) notice.textContent='已校验论文和版本，尚未写入。没有可补充或替换的项目。';
          }
          preview.onchange=updateChoice;
          updateChoice();
          preview.scrollIntoView({block:'start'});
        } catch (e) { if (token===generation) notice.textContent='无法恢复，'+e.message; }
      };
      return ()=>{
        if (busy) return;
        release(); notice.textContent='';
        get('.backup-body').scrollTop=0;
        refresh();
      };
    });
})();
