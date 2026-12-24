// Opt in per request. Never include private records, file paths, or an unselected context window.
(() => {
  'use strict';
  const {readonly,install,el,button,download,getChanges,getNodes,excerpt}=window.reviewRevision;
  if (readonly) {
    document.getElementById('open-assist').hidden=true;
    return;
  }
  const modes={summary:'修改摘要',intent:'修改意图分析',language:'学术语言检查',tasks:'审稿意见拆解',
    match:'修改关联推荐',draft:'回复草稿',check:'回复核查',bilingual:'中英文一致性'};
  const local=location.protocol==='http:' && location.hostname==='127.0.0.1' &&
    document.querySelector('meta[name="latex-review-publication"]')?.content!=='static' &&
    document.querySelector('meta[name="latex-review-annotation-storage"]')?.content!=='browser';
  const responses=window.reviewResponses;
  const changes=getChanges();
  const tool=install('assist','AI 辅助审阅',
    '<div class="assist-layout"><aside><label class="team-field">审阅方式<select id="assist-mode"></select></label>'+
    '<label class="team-field">审稿意见<select id="assist-opinion"></select></label>'+
    '<div class="assist-picker"><div class="assist-actions"><strong>选择主变更</strong><button type="button">全选</button></div>'+
    '<input type="search" aria-label="查找待分析修改" placeholder="查找章节或修改">'+
    '<div class="assist-list"></div></div><p class="assist-tip"></p></aside>'+
    '<section class="assist-main"><div class="assist-results"></div><div class="assist-preview"></div></section></div>'+
    '<div class="assist-footer"><div><p id="assist-destination"></p>'+
    '<label><input type="checkbox" id="assist-enable"> 我已核对范围，同意本次发送</label></div>'+
    '<button type="button" id="assist-send" class="revision-primary" disabled>确认发送</button>'+
    '<button type="button" id="assist-stop" hidden>停止等待</button></div>'+
    '<p role="status" class="revision-notice"></p>',({dialog,get,visit})=>{
      const mode=get('#assist-mode'), opinion=get('#assist-opinion'), picker=get('.assist-picker');
      const search=get('input[type=search]'), list=get('.assist-list'), all=get('.assist-actions button');
      const enable=get('#assist-enable'), send=get('#assist-send'), stop=get('#assist-stop');
      const status=get('[role=status]'), target=get('#assist-destination'), info=get('.revision-progress');
      const preview=get('.assist-preview'), results=get('.assist-results');
      const choices=new Set();
      let service, entries, sources, passage, issue, request, revision=0, returning=false;
      const isOpinion=()=>['tasks','match','draft','check'].includes(mode.value);
      const current=()=>isOpinion()?entries[opinion.selectedIndex]:null;
      const restricted=()=>mode.value==='draft' || mode.value==='check';
      const usesPassage=()=>mode.value==='language' && !!passage;
      for (const [value,label] of Object.entries(modes)) mode.add(new Option(label,value));
      function controls() {
        enable.disabled=!!issue || !service?.enabled || !!request;
        send.disabled=enable.disabled || !enable.checked;
        send.hidden=!!request; stop.hidden=!request;
        get('aside').inert=!!request;
      }
      async function configure() {
        const step=++revision;
        service=null; controls();
        if (!local) {
          target.textContent='当前为静态报告，可预览范围。发送需要已配置模型的本机报告服务。';return;
        }
        target.textContent='正在读取本机模型设置…';
        try {
          const response=await fetch('api/translation/review-status',{cache:'no-store'});
          if (!response.ok) throw Error();
          const config=await response.json();
          if (step!==revision) return;
          service=config;
          target.textContent=config.enabled?'发送至 '+config.origin+' · '+config.model:'尚未配置模型。请先设置本机翻译接口与模型。';
        } catch {
          if (step===revision) target.textContent='无法读取本机模型设置，未发送审阅内容。';
        }
        controls();
      }
      function applicable() {
        const item=current();
        return changes.filter(c=>(!restricted() || (item?.links.includes(c.id) && !item.only)) &&
          (!['bilingual','language'].includes(mode.value) || c.after));
      }
      function candidates() {
        const q=search.value.trim().toLowerCase();
        return applicable().filter(c=>!q || [c.section,c.title,c.number,c.before?.text,c.after?.text].join(' ').toLowerCase().includes(q));
      }
      function renderPicker() {
        const rows=candidates();
        list.replaceChildren();
        const selected=rows.length && rows.every(c=>choices.has(c.id));
        all.textContent=selected?'清空':'全选';
        all.disabled=!rows.length;
        for (const c of rows) {
          const row=el('label'), box=el('input'), label=el('span');
          box.type='checkbox'; box.value=c.id; box.checked=choices.has(c.id);
          label.append(el('strong','#'+c.number+' · '+c.section),el('small',c.title));
          box.onchange=()=>{
            if (box.checked) choices.add(c.id); else choices.delete(c.id);
            all.textContent=rows.every(r=>choices.has(r.id))?'清空':'全选';
            render();
          };
          row.append(box,label); list.append(row);
        }
        if (!rows.length) list.append(el('p',restricted()?'请先在审稿回复中关联修改。':'没有匹配的主变更。'));
      }
      all.onclick=()=>{
        const rows=candidates(), clear=rows.every(c=>choices.has(c.id));
        for (const c of rows) if (clear) choices.delete(c.id); else choices.add(c.id);
        renderPicker(); render();
      };
      search.oninput=renderPicker;
      function reset() {
        search.value=''; choices.clear();
        opinion.parentElement.hidden=!isOpinion();
        picker.hidden=mode.value==='tasks' || usesPassage();
        const options=applicable(), item=current();
        if (restricted()) {
          for (const c of options) choices.add(c.id);
        } else if (!picker.hidden) {
          const selected=window.reviewNavigation.selected();
          const c=options.find(c=>c.id===selected) || options[0];
          if (c) choices.add(c.id);
        }
        get('.assist-tip').textContent=usesPassage()?'仅发送本次选中的新稿文字。':
          isOpinion() && !item?'请先在审稿回复工作台录入意见。':
          restricted()?'只可使用本条意见已关联的修改，请核对每处依据。':
          mode.value==='tasks'?'只发送意见原文，不包含已有回复。':
          mode.value==='bilingual'?'使用当前报告已有的中译文。':'仅发送已勾选的原文，最多 12 处修改。';
        renderPicker(); render();
      }
      mode.onchange=opinion.onchange=reset;
      function render() {
        enable.checked=false; results.replaceChildren(); preview.replaceChildren();
        get('.revision-tools').replaceChildren(); get('.assist-main').scrollTop=0;
        const item=current(), purpose=mode.value;
        sources=new Map(); issue='';
        function add(id,label,text,node,change) {
          if (!text?.trim()) {issue='所选材料缺少可用文字，请调整范围。';return;}
          sources.set(id,{id,label,text,node,change});
        }
        if (isOpinion()) {
          if (!item) issue='请先选择一条审稿意见。';
          else {
            add('Q','审稿意见',item.text);
            if (purpose==='check') {
              if (item.reply.trim()) add('R','作者回复',item.reply);
              else issue='请先填写需要核查的回复。';
            }
          }
        }
        if (usesPassage()) {
          const node=getNodes().get('new-'+passage.id);
          if (node) add('P1','新稿选文',passage.text,node);
          else issue='没有找到可核对的选文，请重新选择。';
        } else if (!picker.hidden) {
          if (!choices.size || choices.size>12) issue='请选择 1 至 12 处主变更。';
          const translations=purpose==='bilingual'?new Map(window.reviewArchive.translations().map(t=>[t.id,t.text])):null;
          for (const c of applicable().filter(c=>choices.has(c.id)).slice(0,12)) {
            if (!['language','bilingual'].includes(purpose) && c.before)
              add('O'+c.number,'修改前 #'+c.number,excerpt(c.before),c.before,c);
            if (c.after) add('N'+c.number,'修改后 #'+c.number,excerpt(c.after),c.after,c);
            if (translations) {
              const text=translations.get('new-'+c.after.id);
              if (!text) issue='修改 #'+c.number+' 没有可用译文，请先完成翻译或取消选择。';
              else add('T'+c.number,'现有译文 #'+c.number,text,c.after,c);
            }
          }
        }
        const rows=[...sources.values()], length=rows.reduce((n,r)=>n+r.text.length,0);
        if (!rows.length && !issue) issue='没有可用的原文材料，请重新选择。';
        if (length>28000 || rows.some(r=>r.text.length>20000) || new Blob([JSON.stringify(rows.map(r=>r.text))]).size>125*1024) issue='材料过长，请减少选项。单份最多 2 万字，合计最多 2.8 万字。';
        info.textContent=modes[purpose]+' · '+rows.length+' 份材料 · '+length+' 字符';
        preview.append(el('h3','发送内容预览'),el('p','仅下列编号及文字和本次任务指令会发送给模型。请检查敏感信息，服务商可能保存输入并计费。'));
        for (const row of rows) {
          const article=el('article');
          article.append(el('strong',row.id+' · '+row.label),el('div',row.text));
          preview.append(article);
        }
        status.textContent=issue;
        controls();
      }
      function show(items) {
        const item=current(), text=[];
        results.append(el('h3','审阅建议 · '+items.length),el('p','引文已逐字匹配。请对照原文判断建议是否合理。关闭后不保留本次输出。'));
        for (const result of items) {
          text.push(result.title,result.text);
          const row=el('article'), actions=el('div','','assist-actions'), linked=new Set();
          row.append(el('strong',result.title),el('div',result.text,'assist-text'));
          for (const e of result.evidence) {
            const source=sources.get(e.id);
            const b=button(source.label+' →　“'+e.quote+'”',()=>{
              if (source.node) {
                returning=true;
                visit({...source.node,quote:source.node.side==='new' && !e.id.startsWith('T')?e.quote:''});
              } else {dialog.close();responses.open(item);}
            },'assist-cite');
            text.push(source.label+'　'+e.quote);
            if (source.change) linked.add(source.change);
            row.append(b);
          }
          const first=[...linked][0];
          actions.append(button('转为协作任务',()=>{
            dialog.close(); window.reviewTeam.create({title:result.title.slice(0,180),note:result.text.slice(0,5000),change:first?.id || ''});
          }));
          function apply(label,fn) {
            actions.append(button(label,()=>{
              const snapshot=responses.snapshot();
              if (snapshot.storageError || !snapshot.entries.includes(item)) {
                status.textContent='回复记录不可用，请先检查本机草稿。';return;
              }
              fn(); responses.update(item); dialog.close(); responses.open(item);
            }));
          }
          if (mode.value==='match' && !item.only) for (const c of linked) {
            if (!item.links.includes(c.id)) apply('关联修改 #'+c.number,()=>item.links.push(c.id));
          }
          if (mode.value==='tasks' && result.text.length<=500 && item.tasks.length<100)
            apply('加入待补修改',()=>item.tasks.push({text:result.text,done:false}));
          if (mode.value==='draft' && item.reply.length+result.text.length+2<=50000)
            apply(item.reply?'追加到回复草稿':'填入回复草稿',()=>{item.reply+=(item.reply?'\n\n':'')+result.text;});
          row.append(actions); results.append(row); text.push('');
        }
        if (text.length) get('.revision-tools').append(button('下载建议',()=>download('review-assistance.txt',text.join('\n'),'text/plain')));
        get('.assist-main').scrollTop=0;
      }
      function abort() {
        request?.abort(); request=null; controls();
      }
      stop.onclick=()=>{
        abort(); status.textContent='已停止等待。模型服务可能仍在处理已发出的材料。';
      };
      enable.onchange=controls;
      send.onclick=async()=>{
        if (!enable.checked || enable.disabled || issue || !service?.enabled || request) return;
        const controller=request=new AbortController();
        enable.checked=false; results.replaceChildren(); get('.revision-tools').replaceChildren();
        status.textContent='正在请求模型并核对引文…'; controls();
        try {
          const response=await fetch('api/translation/review',{method:'POST',redirect:'error',signal:controller.signal,
            headers:{'Content-Type':'application/json','X-LaTeX-Review-Token':service.token},
            body:JSON.stringify({confirmed:true,target:service.target,mode:mode.value,
              sources:[...sources.values()].map(({id,text})=>({id,text}))})});
          const result=await response.json();
          if (request!==controller) return;
          if (!response.ok) throw Error(result.message || '请求失败，请检查模型设置。');
          show(result.items);
          status.textContent=result.items.length?'':'模型未提供有依据的建议。';
        } catch(e) {
          if (request===controller) status.textContent=e.message;
        } finally { if (request===controller) {request=null; controls();} }
      };
      dialog.addEventListener('close',()=>{
        revision++; abort(); enable.checked=false; service=null;
        if (!returning) {
          sources.clear(); results.replaceChildren(); preview.replaceChildren(); get('.revision-tools').replaceChildren();
        }
      });
      return input=>{
        const resume=returning && !input; returning=false;
        if (!resume) {
          passage=input?.passage;
          entries=responses.snapshot().entries;
          opinion.replaceChildren();
          for (const [i,item] of entries.entries()) opinion.add(new Option(responses.heading(item)+' · '+item.text.slice(0,52),i));
          if (input?.opinion) opinion.selectedIndex=entries.indexOf(input.opinion);
          mode.value=passage?'language':input?.opinion?'tasks':'summary';
          reset();
        }
        configure();
      };
    });
  window.reviewAssist=Object.freeze({open:tool.open});
})();
