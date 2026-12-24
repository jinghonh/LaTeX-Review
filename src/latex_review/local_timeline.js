// Embedded in the entry dashboard. Snapshot pages have an opaque, read-only origin.
const timeline = (() => {
  const dialog = $('#timeline'), list = $('#timeline-list'), message = $('#timeline-message');
  const from = $('#version-from'), to = $('#version-to'), compare = $('#compare-versions');
  const naming = $('#version-dialog'), form = $('#version-form'), name = $('#version-name');
  const comparison = $('#comparison'), results = $('#comparison-list');
  const kind = $('#history-kind'), search = $('#history-search');
  const kinds = {modified:'修改',added:'新增',removed:'删除',moved:'移动'};
  let paper, editing, pair, output, displayed, generation = 0;
  const versions = () => state.reports.filter(r=>r.paper_id===paper)
    .sort((a,b)=>String(b.created_at).localeCompare(String(a.created_at)));
  const label = r => r.name || dateText(r.created_at);
  const url = id => '/history/'+encodeURIComponent(id)+'/report.html';

  function progress(report) {
    if (!report.reader_fingerprint) return null;
    try {
      const saved = JSON.parse(localStorage.getItem('latex-review-reader-v1:'+report.reader_fingerprint));
      if (saved?.version!==1 || saved.fingerprint!==report.reader_fingerprint) return null;
      const records = Object.values(saved.records);
      return {reviewed:records.filter(r=>r.state==='reviewed').length,
              pending:records.filter(r=>r.state==='pending').length};
    } catch (_) { return null; }
  }

  function renderList() {
    const rows = versions();
    const max = Math.max(1, ...rows.map(r=>r.changes || 0));
    const fragment = document.createDocumentFragment();
    rows.forEach((report,i)=>{
      const id = report.report_id, stats = progress(report);
      const row = node('article',null,'timeline-row');
      const header = node('div',null,'version-heading');
      header.append(node('h3',label(report)));
      if (report.name) header.append(timestamp(report.created_at));
      const metrics = node('div',null,'version-metrics');
      const total = report.changes;
      if (Number.isInteger(total)) {
        metrics.append(node('span',total+' 项主变更'));
        const prior = rows[i+1]?.changes;
        if (report.baseline && rows[i+1]?.baseline && report.baseline!==rows[i+1].baseline) {
          metrics.append(node('span','比较基线已变更','muted'));
        } else if (Number.isInteger(prior)) {
          const delta = total-prior;
          metrics.append(node('span',delta ? (delta>0?'较上版 +':'较上版 ')+delta : '与上版持平','muted'));
        }
        metrics.append(node('span',stats?'已审阅 '+stats.reviewed+' / '+total+' · 待处理 '+stats.pending:'本机暂无审阅记录','version-progress'));
      }
      const track = node('div',null,'version-track'), bar = node('div'), fill = node('div');
      bar.style.width = (100*(total || 0)/max)+'%';
      fill.style.width = (total && stats ? Math.min(100,100*stats.reviewed/total) : 0)+'%';
      bar.append(fill); track.append(bar);
      const actions = node('div',null,'actions');
      actions.append(link('打开快照',url(id)),button('命名版本','name-version',{report:id},'quiet'));
      if (!report.comparable) actions.append(node('span','缺少比较所需的正文','muted'));
      else if (rows[i+1]?.comparable) {
        const against = button('与上版比较','compare-prior');
        against.onclick = () => { from.value=rows[i+1].report_id; to.value=id; run(); };
        actions.append(against);
      }
      row.append(header,metrics,track,actions);
      fragment.append(row);
    });
    list.replaceChildren(fragment);
  }

  function reset() {
    generation++;
    pair = output = null;
    compare.disabled = !from.value || !to.value || from.value===to.value;
    $('#swap-versions').disabled = compare.disabled;
    results.replaceChildren();
    comparison.hidden=true; list.hidden=false;
    message.textContent = from.options.length<2 ? '需要至少两份保留了正文的快照才能比较。' :
      from.value===to.value ? '请选择两个不同的版本。' : '条长表示各报告的主变更数，深色部分表示当前浏览器已审阅的数量。';
    dialog.scrollTop=0;
  }
  function choices(first,second) {
    const rows = versions().filter(r=>r.comparable);
    for (const select of [from,to]) {
      select.replaceChildren(...rows.map((r,i)=>new Option(label(r)+' · 第 '+(rows.length-i)+' 版',r.report_id)));
      select.disabled=rows.length<2;
    }
    if (!rows.length) return;
    to.value = rows.some(r=>r.report_id===second) ? second : rows[0].report_id;
    const prev = rows.findIndex(r=>r.report_id===to.value)+1;
    from.value = rows.some(r=>r.report_id===first) ? first : (rows[prev] || rows[0]).report_id;
  }

  function syncVersions(initial) {
    const rows = versions();
    const key = JSON.stringify(rows.map(r=>[r.report_id,r.name]));
    $('#timeline-paper').textContent=paperName(paperById(paper))+' · '+rows.length+' 份快照';
    if (initial===undefined && displayed===key) return;
    displayed=key;
    const prior=[from.value,to.value];
    choices(initial===undefined ? from.value : null,initial===undefined ? to.value : initial);
    renderList();
    if (initial!==undefined || prior[0]!==from.value || prior[1]!==to.value) reset();
  }

  function renderChanges() {
    const query=search.value.toLowerCase().trim();
    const filtered=output.changes.filter(item=>(!kind.value || item.kind===kind.value) &&
      (!query || item.sides.some(v=>v && (v.section+' '+v.text.map(t=>t[1]).join('')).toLowerCase().includes(query))));
    const fragment=document.createDocumentFragment();
    const caption=node('p', filtered.length+' / '+output.total+' 项主变更 · 新增 '+output.added_words+
      ' 词 · 删除 '+output.removed_words+' 词','history-totals');
    caption.setAttribute('role','status'); fragment.append(caption);
    if (!filtered.length) fragment.append(node('p',output.total?'没有匹配的变更。':'两版正文没有检测到主变更。'));
    for (const item of filtered) {
      const row=node('article',null,'history-change');
      const heading=node('h3');
      heading.append(node('span',kinds[item.kind],'version-name'),
        document.createTextNode(item.sides[1]?.section || item.sides[0]?.section || '正文'));
      row.append(heading);
      const columns=node('div',null,'history-columns');
      item.sides.forEach((side,i)=>{
        const column=node('div',null,'history-side');
        column.append(node('strong',i?'修改后':'修改前'));
        if (!side) column.append(node('p','该侧无内容'));
        else {
          const pos=side.location;
          const source=[pos.file,pos.start_line].filter(Boolean).join(':') || '位置未知';
          if (side.node) column.append(link(source,url(pair[i])+'#new-'+encodeURIComponent(side.node)));
          else column.append(node('span',source,'muted'));
          const text=node('div',null,'history-text');
          for(const [changed,value] of side.text) text.append(changed?node(i?'ins':'del',value):document.createTextNode(value));
          column.append(text);
        }
        columns.append(column);
      });
      row.append(columns);
      if (item.details.length) row.append(node('p',item.details.join(' · '),'history-detail'));
      fragment.append(row);
    }
    results.replaceChildren(fragment);
  }

  async function run() {
    reset();
    if (compare.disabled) return;
    const request = generation;
    const ids = [from.value,to.value];
    compare.disabled=true; message.textContent='正在比较两次快照中的修改后正文…';
    try {
      const data = await api('/api/v1/history/compare',{old:ids[0],new:ids[1]});
      if (request!==generation) return;
      output=data; pair=ids;
      list.hidden=true; comparison.hidden=false;
      message.textContent='比较两份快照各自的修改后正文。点击文件位置可打开对应的只读快照。';
      search.value=kind.value='';
      renderChanges();
    } catch (e) { if (request===generation) message.textContent=e.message; }
    finally { if (request===generation) compare.disabled=false; }
  }
  compare.onclick=run;
  for (const select of [from,to]) select.onchange=reset;
  $('#swap-versions').onclick=()=>{[from.value,to.value]=[to.value,from.value]; reset();};
  $('#back-to-timeline').onclick=reset;
  kind.onchange=renderChanges; search.oninput=renderChanges;
  dialog.onclose=()=>{reset();list.replaceChildren();};
  window.addEventListener('storage',e=>{
    if (dialog.open && e.key?.startsWith('latex-review-reader-v1:')) renderList();
  });
  form.onsubmit=async event=>{
    event.preventDefault();
    const save=form.querySelector('[type=submit]');
    save.disabled=true;
    const id=editing;
    try {
      const updated=await api('/api/v1/history/reports/'+encodeURIComponent(id)+'/rename',{name:name.value.trim()});
      state.reports=state.reports.map(r=>r.report_id===id?updated:r);
      render();
      if (editing===id) naming.close();
    } catch (e) { $('#version-error').textContent=e.message; }
    finally { save.disabled=false; }
  };
  return {
    refresh() { if (dialog.open) syncVersions(); },
    open(id,report) {
      paper=id;
      syncVersions(report || null);
      dialog.showModal();
    },
    rename(id) {
      const report=state.reports.find(r=>r.report_id===id);
      if (!report) return;
      editing=id; name.value=report.name || '';
      $('#version-date').textContent=dateText(report.created_at);
      $('#version-error').textContent='';
      naming.showModal(); name.select();
    }
  };
})();
