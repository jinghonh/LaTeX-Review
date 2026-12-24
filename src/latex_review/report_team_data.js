// One board per comparison. Only explicit task records cross the file boundary.
(() => {
  'use strict';
  const {data,readonly,getChanges}=window.reviewRevision;
  if (readonly) return;
  const format='latex-review-team', key=format+'-v1:'+data.fingerprint;
  const identity={format,version:1,fingerprint:data.fingerprint,project:data.rounds.project,baseline:data.rounds.baseline};
  const changes=new Map(getChanges().map(c=>[c.id,c]));
  const states={pending:'待处理',review:'待复核',done:'已完成'};
  const priorities={high:'高',normal:'普通',low:'低'};
  const empty={title:'',owner:'',priority:'normal',state:'pending',due:'',note:'',change:'',thread:''};
  const limit=1000;
  function check(ok,message='协作任务格式无效，请检查文件。') { if (!ok) throw Error(message); }
  function validText(s,n) { return typeof s==='string' && s.length<=n && !s.includes('\0'); }
  function validate(items) {
    check(Array.isArray(items) && items.length<=limit,'每份报告最多保存 1000 条协作任务。');
    const ids=new Set();
    return items.map(item=>{
      check(item && typeof item==='object');
      const {id,title,owner,priority,state,due,note,change,thread,updated,by}=item;
      check(validText(id,36) && /^[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12}$/i.test(id) && !ids.has(id),
        '任务编号无效或重复。');
      ids.add(id);
      check(validText(title,180) && title.trim() && validText(owner,50) && validText(by,50) && validText(note,5000));
      check(typeof state==='string' && Object.hasOwn(states,state) && typeof priority==='string' && Object.hasOwn(priorities,priority));
      check(change==='' || changes.has(change),'任务关联了本报告中不存在的主变更。');
      check(validText(thread,128) && /^[\w-]*$/.test(thread));
      check(due==='' || validText(due,10) && /^\d{4}-\d{2}-\d{2}$/.test(due) &&
        Number.isFinite(Date.parse(due)) && new Date(due).toISOString().slice(0,10)===due);
      check(validText(updated,24) && Number.isFinite(Date.parse(updated)) && new Date(updated).toISOString()===updated);
      return {id,title,owner,priority,state,due,note,change,thread,updated,by};
    });
  }
  function bundle(items) { return {...identity,tasks:validate(items)}; }
  function unpack(value) {
    check(value?.format===format && value.version===1,'请选择协作包 JSON，私人备份请在“项目备份与恢复”中打开。');
    check(Object.entries(identity).every(([k,v])=>value[k]===v),'论文或比较版本不匹配，请打开生成协作包时的报告。');
    return validate(value.tasks);
  }
  let dataText=null, tasks=[], name='', warning='', blocked=false, temporary=false;
  function load() {
    let raw;
    try { raw=localStorage.getItem(key); }
    catch {
      temporary=true; warning='浏览器存储不可用，任务仅本页有效。请在离开前导出协作包。'; return;
    }
    try {
      const saved=raw===null ? {tasks:[],name:''} : JSON.parse(raw);
      check(validText(saved.name,50));
      tasks=validate(saved.tasks); name=saved.name; dataText=raw;
      blocked=false; temporary=false; warning='';
    } catch {
      blocked=true; warning='本机协作记录无法读取，已停止写入以保护原记录。';
    }
  }
  load();
  function save(items,author=name) {
    check(!blocked,warning);
    const next=validate(items);
    check(validText(author,50),'名称不能超过 50 个字符。');
    if (!temporary) {
      const raw=JSON.stringify({tasks:next,name:author});
      check(localStorage.getItem(key)===dataText,'另一窗口已更新协作记录。请关闭后重新打开，核对新版后再保存。');
      try {localStorage.setItem(key,raw);}
      catch {throw Error('浏览器未能保存，原记录未改动。请检查存储空间。');}
      dataText=raw;
    }
    tasks=next; name=author;
    document.dispatchEvent(new Event('review-tasks-changed'));
  }
  function merge(items,author=name) {
    const merged=new Map(tasks.map(t=>[t.id,t]));
    for (const t of validate(items)) merged.set(t.id,t);
    save([...merged.values()],author);
  }
  function stamp(item,by=name) {
    return {...empty,...item,id:item.id || crypto.randomUUID(),by,updated:new Date().toISOString()};
  }
  function today() {
    const d=new Date();
    return new Date(+d-d.getTimezoneOffset()*60000).toISOString().slice(0,10);
  }
  const overdue=t=>!!t.due && t.state!=='done' && t.due<today();
  const describe=t=>[t.owner || '未分配',states[t.state],priorities[t.priority]+'优先级',
    t.due && (overdue(t)?'已逾期 ':'截止 ')+t.due,t.change && '修改 #'+changes.get(t.change).number].filter(Boolean).join(' · ');
  function plan(packs) {
    const rows=new Map();
    let identical=0;
    for (const {name,value} of packs) for (const t of unpack(value)) {
      if (!rows.has(t.id)) {
        const local=tasks.find(i=>i.id===t.id);
        rows.set(t.id,{id:t.id,local,options:local?[{label:'本地',task:local}]:[]});
      }
      const row=rows.get(t.id);
      if (row.options.some(o=>Object.keys(empty).every(k=>o.task[k]===t[k]))) identical++;
      else row.options.push({label:name,task:t});
    }
    check(rows.size<=limit,'合并任务过多，请分批导入。');
    const groups=[...rows.values()];
    return {fresh:groups.filter(r=>!r.local && r.options.length===1),
      conflicts:groups.filter(r=>r.options.length>1),identical};
  }
  window.addEventListener('storage',e=>{
    if (e.key!==null && e.key!==key) return;
    if (document.getElementById('team')?.open) {
      document.dispatchEvent(new Event('review-team-stale'));
    } else {
      load(); document.dispatchEvent(new Event('review-tasks-changed'));
    }
  });
  window.reviewTeamData=Object.freeze({states,priorities,changes,empty,overdue,describe,stamp,validate,
    plan,bundle,merge,save,load,check,snapshot:()=>structuredClone(tasks),get name(){return name;},
    get warning(){return warning;},get blocked(){return blocked;}});
})();
