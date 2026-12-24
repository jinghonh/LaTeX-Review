// Read the same queues as the workbench. A missing input must remain visible.
(() => {
  'use strict';
  const {readonly,el,button,install,download,getNodes,getChanges}=window.reviewRevision;
  if (readonly) {
    document.getElementById('open-preflight').hidden=true;
    return;
  }
  const records=window.reviewRecords, inspect=window.reviewInspect;
  const states={action:'需处理',review:'待核对',unknown:'未检查',done:'已检查'};
  const manual=[
    ['identity','署名与匿名信息','核实作者、致谢、文件名及 PDF 属性符合匿名要求。'],
    ['format','投稿格式与可读性','核对页数、版心、字号、图像清晰度和颜色区分。'],
    ['files','交稿文件与版本','确认正文、补充材料、回复稿及提交系统中的文件版本一致。']
  ];
  const changes=new Map(getChanges().map(c=>[c.id,c]));
  const current=[...getNodes().values()].filter(n=>n.side==='new');
  const missing=current.filter(n=>n.missingAsset);
  const placeholders=current.filter(n=>/\b(?:TODO|FIXME|TBD|XXX)\b|待补充|待确认|待填写/i.test(n.text));
  const report=document.querySelector('.rendered-pages');
  const status=report?.querySelector('[data-compile][data-side=new]');
  const warnings=[...report?.querySelectorAll('.layout-warning[data-side=new]') || []];
  function scan(visit) {
    const rows=[];
    let section='编译与版面';
    function add(id,title,state,note,go,label,targets) {
      rows.push({id,title,state,note,section,go,label,targets});
    }
    const tasks=window.reviewChecklist.collect();
    const queue=name=>tasks.filter(t=>t.groups.includes(name));
    const openPages=()=>inspect.open({group:'pages',fromChecks:true});
    const compiled=status?.dataset.compile;
    const failed=['failed','sandbox_rejected'].includes(compiled);
    const success=compiled==='success';
    const count=inspect.catalog.pages.filter(item=>item.new).length;
    add('compile','新稿编译',success?'done':failed?'action':'unknown',
      success?'编译成功'+(count?' · '+count+' 页预览':'，未生成页面预览'):
      failed?'新稿编译失败或被安全限制阻止，请查看本机日志。':'没有新稿编译结果。仅对可信项目启用 --compile。',
      count && openPages,'查看页面');
    add('layout','新稿排版与引用警告',warnings.length?'action':status?.dataset.log==='1'?'done':'unknown',
      warnings.length?warnings.length+' 条编译提示，请核对原始日志。':
      status?.dataset.log==='1'?'日志摘要未检出溢出或引用异常。':'没有可检查的新稿编译日志。',
      null,null,warnings.map(w=>({text:w.textContent})));
    for (const [group,title] of Object.entries({pages:'编译页变化',figure:'插图变化',table:'表格变化'})) {
      const items=inspect.catalog[group], available=group!=='pages' || items.some(i=>i.kind!=='unpaired');
      const changed=items.filter(i=>i.kind!=='unpaired' && i.kind!=='unchanged');
      const todo=changed.filter(i=>!records.checkedProofs.has(i.key));
      add(group,title,!available?'unknown':todo.length?'review':'done',
        !available?'缺少可比较的双侧页面。':changed.length?
        '已核对 '+(changed.length-todo.length)+' / '+changed.length+' 项变化':'未识别到变化。',
        items.length && (()=>inspect.open({group,item:todo[0],fromChecks:true})),todo.length?'继续对照':'查看对照');
    }
    section='正文与依据';
    for (const [id,title,hits,description] of [
      ['assets','新稿图像资源',missing,'处缺失或无法预览'],
      ['placeholders','新稿占位文字',placeholders,'处可能含有待替换的文字']
    ]) {
      add(id,title,hits.length?(id==='assets'?'action':'review'):'done',
        hits.length?hits.length+' '+description:'当前正文预览未发现异常。',null,null,
        hits.map(node=>({node,text:node.section+' · '+node.text.slice(0,100)})));
    }
    const issues=queue('issues'), refs=queue('references');
    add('issues','待核对诊断',refs.length?'action':issues.length?'review':'done',
      issues.length+' 条待核对，含 '+refs.length+' 条新增引用异常。',
      issues.length && (()=>window.reviewChecklist.visit(refs[0] || issues[0])),'查看诊断');
    const consistency=window.reviewConsistency, findings=consistency.findings();
    const unchecked=findings?.filter(f=>!records.checkedFindings.has(f.key));
    add('consistency','全文一致性',!findings?'unknown':unchecked.length?'review':'done',
      !findings?'尚未运行一致性检查。':unchecked.length+' / '+findings.length+' 条提示尚未核对。',
      ()=>consistency.open(unchecked?.[0]),findings?'核对提示':'运行检查');

    section='审阅与回复';
    const cards=tasks.filter(t=>t.card), pending=queue('pending');
    add('changes','主变更审阅',pending.length?'action':cards.length?'review':'done',
      (changes.size-cards.length)+' / '+changes.size+' 项已审阅，'+pending.length+' 项待处理。',
      cards.length && (()=>visit({id:(pending[0] || cards[0]).card.id})),'继续审阅');
    const ready=window.reviewAnnotations?.isReady();
    const notes=queue('comments'), suggestions=window.reviewPatch?.pending();
    add('notes','批注复核',!ready?'unknown':notes.length?'review':'done',
      ready?notes.length+' 条未解决，含 '+queue('review').length+' 条待复核。':'批注尚未就绪，请稍后重新检查。',
      ready && notes.length && (()=>visit({thread:notes[0].thread.id})),'定位批注');
    add('patch','源码建议',!ready || !suggestions?'unknown':suggestions.length?'review':'done',
      ready && suggestions?suggestions.length+' 条待确认建议。':'源码建议暂不可用。',
      ready && suggestions?.length && window.reviewPatch.open,window.reviewAnnotationDelivery?.hasSourceService()?'批量预览':'查看建议');
    const replies=window.reviewResponses, {entries,storageError}=replies.snapshot(), evidence=window.reviewEvidence;
    const incomplete=entries.filter(i=>i.state!=='done' || !i.reply.trim() || i.missing.length ||
      i.tasks.some(t=>!t.done) || evidence.needs(i) || evidence.warning(i,changes));
    add('replies','审稿回复与依据',storageError || !entries.length?'unknown':incomplete.length?'review':'done',
      storageError?'本地回复读取或保存异常，请检查回复稿。':!entries.length?'尚未录入审稿意见。无回复要求时可略过。':
      incomplete.length+' / '+entries.length+' 条回复未完成或依据需复核。',
      ()=>replies.open(incomplete[0]),'查看回复');
    const team=window.reviewTeamData.snapshot();
    if (team.length) {
      const todo=team.filter(t=>t.state!=='done'), late=todo.filter(window.reviewTeamData.overdue);
      add('team','协作审阅',late.length?'action':todo.length?'review':'done',
        todo.length+' / '+team.length+' 项未完成，'+late.length+' 项逾期。',()=>window.reviewTeam.open({id:(late[0] || todo[0])?.id}),'查看任务');
    }
    section='人工确认';
    for (const [key,title,note] of manual) {
      const id='manual-'+key;
      add(id,title,records.checkedProofs.has(id)?'done':'review',note);
    }
    return rows;
  }
  const tool=install('preflight','提交前检查',
    '<nav aria-label="按检查状态筛选"></nav><p class="revision-notice" role="status"></p>'+
    '<div class="flight-list"></div><p class="flight-foot">检查基于当前报告和本机记录。编译与正文结果以报告生成时为准，改稿后请重新生成报告。</p>',
    ({get,dialog,visit})=>{
      const nav=get('nav'), list=get('.flight-list'), notice=get('.revision-notice');
      let filter='all';
      function render() {
        const rows=scan(visit);
        const count=key=>rows.filter(r=>key==='all' || r.state===key).length;
        get('.revision-progress').textContent='已检查 '+count('done')+' / '+rows.length+' 项 · '+count('unknown')+' 项未检查';
        for (const b of nav.children) {
          const key=b.dataset.filter;
          b.textContent=(states[key] || '全部')+' '+count(key);
          b.setAttribute('aria-pressed',String(key===filter));
        }
        const top=list.scrollTop;
        list.replaceChildren();
        let section;
        for (const row of rows) {
          if (filter!=='all' && row.state!==filter) continue;
          if (section!==row.section) list.append(el('h3',section=row.section));
          const line=el('div','','flight-row'), info=el('div');
          line.dataset.preflight=row.id; line.dataset.state=row.state;
          info.append(el('strong',row.title),el('p',row.note));
          if (row.targets?.length) {
            const details=el('details');
            details.append(el('summary','查看明细 · '+row.targets.length));
            for (const target of row.targets) details.append(target.node?
              button(target.text,()=>visit(target.node)):el('p',target.text));
            info.append(details);
          }
          line.append(el('span',states[row.state]),info);
          if (row.go) line.append(button(row.label,()=>{
            dialog.close(); window.reviewWorkspace.collapse(); row.go();
          }));
          if (row.id.startsWith('manual-')) {
            const label=el('label'), input=el('input');
            input.type='checkbox'; input.checked=row.state==='done';
            input.setAttribute('aria-label','确认'+row.title);
            input.onchange=()=>{
              if (input.checked) records.checkedProofs.add(row.id);
              else records.checkedProofs.delete(row.id);
              notice.textContent=records.persist()?'':'无法保存到浏览器，请导出审阅备份。';
              render();
              (get('[data-preflight="'+row.id+'"] input') || get('nav [aria-pressed=true]')).focus({preventScroll:true});
            };
            label.append(input,' 已确认'); line.append(label);
          }
          list.append(line);
        }
        if (!list.children.length) list.append(el('p','此状态下没有检查项。'));
        list.scrollTop=top;
      }
      for (const key of ['all',...Object.keys(states)]) {
        const b=button('',()=>{filter=key; list.scrollTop=0; render();});
        b.dataset.filter=key; nav.append(b);
      }
      get('.revision-tools').append(button('重新检查',()=>{
        render(); notice.textContent='已更新当前报告的检查结果。';
      }),button('导出清单',()=>{
        const lines=['# 提交前检查','',new Date().toISOString(),'','基于当前报告和本机记录，仅列检查状态与摘要。',''];
        let section;
        for (const row of scan(visit)) {
          if (section!==row.section) lines.push('','## '+(section=row.section),'');
          lines.push('- ['+(row.state==='done'?'x':' ')+'] '+row.title+' · '+states[row.state]+' · '+row.note);
        }
        download('preflight.md',lines.join('\n')+'\n','text/markdown');
      },'revision-primary'));
      return ()=>{notice.textContent=''; render();};
    });
  window.reviewPreflight=Object.freeze({open:tool.open});
})();
