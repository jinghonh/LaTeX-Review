// Side-by-side proofing uses the report's existing page pairs, structural matches and table edits.
(() => {
  'use strict';
  const {getChanges,getNodes,button,el,install,readonly}=window.reviewRevision;
  const checked=window.reviewRecords.checkedProofs;
  const groups={pages:'编译页',figure:'插图',table:'表格'};
  const types={changed:'有变化',modified:'修改',moved:'移动',unchanged:'内容未变',unpaired:'单侧预览',added:'新增',removed:'删除'};
  const byId=id=>document.getElementById(id);
  const sides=['old','new'], sideLabel={old:'修改前',new:'修改后'};
  const changes=new Map(getChanges().map(c=>[c.id,c]));
  const catalog={pages:[],figure:[],table:[]};
  const nodes=getNodes();
  const paired=new Map((window.reviewNodePairs || []).map(([a,b])=>[b,a]));
  const related=new Map();
  for (const change of changes.values()) {
    if (change.before) related.set(change.before,change);
    if (change.after) related.set(change.after,change);
  }
  const claimed=new Set();
  function structure(old,current) {
    const node=current || old;
    const group=node.type;
    const change=related.get(node) || related.get(old);
    const index=catalog[group].length+1;
    const title=node.caption || groups[group]+' '+index+' · '+node.section;
    const kind=change?.operation || (old && current?'unchanged':old?'removed':'added');
    catalog[group].push({group,old,new:current,kind,title,change,section:node.section,
      key:group+'-'+(old?.id || '')+'-'+(current?.id || '')});
  }
  for (const node of nodes.values()) if (node.side==='new' && ['figure','table'].includes(node.type)) {
    const prior=nodes.get('old-'+paired.get(node.id));
    const old=prior?.type===node.type ? prior : undefined;
    if (old) claimed.add(old);
    structure(old,node);
  }
  for (const node of nodes.values()) if (node.side==='old' && ['figure','table'].includes(node.type) && !claimed.has(node))
    structure(node,null);
  const pagesByChange=new Map();
  for (const pair of document.querySelectorAll('.page-pair')) {
    const old=pair.querySelector('[id^=page-old-]'), current=pair.querySelector('[id^=page-new-]');
    const number=n=>n?.id.split('-').pop() || '—';
    const key=n=>n ? number(n)+'-'+n.dataset.pageKey : '';
    const links=[...new Set([...pair.querySelectorAll('a[href^="#change-"]')].map(a=>changes.get(a.hash.slice(1))).filter(Boolean))];
    const entry={group:'pages',old,new:current,title:'第 '+number(old)+' 页  →  第 '+number(current)+' 页',
      kind:pair.dataset.kind,links,diff:pair.querySelector('figure:not([id]) img'),key:'pages-'+key(old)+'-'+key(current)};
    catalog.pages.push(entry);
    for (const c of links) {
      if (!pagesByChange.has(c.id)) pagesByChange.set(c.id,[]);
      pagesByChange.get(c.id).push(entry);
    }
  }
  function assets(node) {
    if (!node) return [];
    return [...node.target.querySelectorAll('.asset-card')].filter(a=>!a.closest('.inline-change') &&
      a.closest('.review-node')===node.target).map(a=>({image:a.querySelector('img'),
        label:a.querySelector('a,strong')?.textContent || '文件无预览'}));
  }
  function number(text) {
    const m=String(text).trim().match(/^([+-]?(?:\d+\.?\d*|\.\d+))\s*([%％]?)$/);
    return m && Number.isFinite(Number(m[1])) ? {value:Number(m[1]),percent:!!m[2]} : null;
  }
  function delta(a,b,percent) {
    const x=number(a), y=number(b);
    if (!x || !y || x.percent!==y.percent) return '';
    const d=Number((y.value-x.value).toPrecision(10));
    return !d || !Number.isFinite(d) ? '' : (d>0?'+':'')+d+(percent || x.percent?' 个百分点':'');
  }
  function cellEdits(item) {
    if (!item.change || !item.old?.rows?.length || !item.new?.rows?.length) return [];
    const edits=[];
    for (const b of byId(item.change.id).querySelectorAll('.detail-jump[data-detail-category="table"]')) {
      const {oldRow,oldColumn,newRow,newColumn}=b.dataset;
      const edit={old:[+oldRow,+oldColumn],new:[+newRow,+newColumn]};
      if (![+oldRow,+oldColumn,+newRow,+newColumn].some(Boolean)) continue;
      for (const side of sides) {
        const [r,c]=edit[side], grid=item[side].rows;
        if ((r && !grid[r-1]) || (c && grid.some(row=>c>row.length))) return [];
      }
      edits.push(edit);
    }
    return edits;
  }
  function tableView(item,area) {
    const edits=cellEdits(item), wrap=el('div','','proof-tables');
    const details=el('div','','proof-values');
    const cells=new Map();
    const touched=([r,c],row,col)=>(r || c) && (!r || row===r) && (!c || col===c);
    function select(edit,control) {
      for (const btn of details.children) btn.setAttribute('aria-pressed',String(btn===control));
      for (const [cell,targets] of cells) cell.classList.toggle('proof-active',targets.includes(edit));
      // A wide table can have a different horizontal scroll position on each side.
      for (const frame of wrap.querySelectorAll('.proof-grid')) {
        const cell=frame.querySelector('.proof-active');
        if (cell) frame.scrollLeft=cell.getBoundingClientRect().left-frame.getBoundingClientRect().left+
          frame.scrollLeft-(frame.clientWidth-cell.offsetWidth)/2;
      }
      wrap.querySelector('.proof-active')?.scrollIntoView({block:'nearest',inline:'nearest'});
    }
    for (const edit of edits) {
      const [i,j]=edit.old, [r,c]=edit.new;
      const ctl=button('',()=>select(edit,ctl));
      if (i && j && r && c) {
        const a=item.old.rows[i-1][j-1], b=item.new.rows[r-1][c-1];
        const column=item.new.rows[0][c-1];
        const row=item.new.rows[r-1][0];
        const percent=/[%％]/.test(column);
        const priorPercent=/[%％]/.test(item.old.rows[0][j-1]);
        const diff=percent===priorPercent ? delta(a,b,percent) : '';
        ctl.append(el('strong',row+' · '+column),el('span',a+' → '+b));
        if (diff) ctl.append(el('b',diff));
      } else ctl.textContent=(r || c?'新增':'删除')+'第 '+(r||i||c||j)+(r||i?' 行':' 列');
      details.append(ctl);
    }
    for (const side of sides) {
      const node=item[side], panel=el('section');
      panel.append(el('strong',sideLabel[side]),el('p',node?.caption || (node?'未提供表题':'没有对应表格')));
      if (node?.tables) {
        for (const rows of node.tables) {
          const frame=el('div','','proof-grid'), grid=el('table');
          for (const row of rows) {
            const tr=grid.insertRow();
            for (const {value,width,height} of row) {
              const td=tr.insertCell();
              td.textContent=value; td.colSpan=width; td.rowSpan=height;
            }
          }
          frame.append(grid); panel.append(frame);
        }
      } else if (node?.rows?.length) {
        const frame=el('div','','proof-grid');
        const grid=el('table'); grid.setAttribute('aria-label',sideLabel[side]+'表格');
        for (const [r,row] of node.rows.entries()) {
          const tr=el('tr');
          for (const [c,value] of row.entries()) {
            const cell=el(r===0?'th':'td',value);
            const matches=edits.filter(edit=>touched(edit[side],r+1,c+1));
            if (matches.length) {
              cells.set(cell,matches);
              cell.className=side;
              const index=edits.indexOf(matches[0]);
              const jump=button(value || '空',()=>select(matches[0],details.children[index]));
              jump.title='第 '+(r+1)+' 行 · 第 '+(c+1)+' 列';
              cell.replaceChildren(jump);
            }
            tr.append(cell);
          }
          grid.append(tr);
        }
        frame.append(grid); panel.append(frame);
      } else if (node) {
        const image=node.target.querySelector('img.compiled-fragment');
        if (image) panel.append(image.cloneNode());
        else panel.append(el('p','表格无法拆分，请打开原文核对。'));
      }
      wrap.append(panel);
    }
    area.append(wrap);
    if (edits.length) area.append(el('h4','行列与单元格变化 · '+edits.length),details,
      el('p','差值按修改后减修改前计算。点击明细可高亮两侧对应位置。'));
    else if (item.kind!=='unchanged') area.append(el('p','没有可靠的单元格对齐明细。请核对表题、格式和两侧原文。','proof-hint'));
  }

  // Pixel comparisons stay in the browser. A cross-origin or differently sized bitmap is never stretched.
  async function pixelDiff(old,current,host) {
    try {
      const images=await Promise.all([old,current].map(async image=>{
        const copy=new Image(); copy.src=image.getAttribute('src'); await copy.decode(); return copy;
      }));
      const {naturalWidth:w,naturalHeight:h}=images[0];
      if (w!==images[1].naturalWidth || h!==images[1].naturalHeight)
        throw Error('两侧像素尺寸不同，无法逐像素比较。请使用并排或滑动对照。');
      if (!w || !h || w*h>6000000) throw Error('图像过大或无可用像素，请使用并排对照。');
      const canvas=el('canvas'); canvas.width=w; canvas.height=h;
      const ctx=canvas.getContext('2d',{willReadFrequently:true});
      const [a,b]=images.map(img=>{
        ctx.fillStyle='white'; ctx.fillRect(0,0,w,h); ctx.drawImage(img,0,0);
        return ctx.getImageData(0,0,w,h);
      });
      let count=0;
      for (let i=0;i<a.data.length;i+=4) {
        const d=Math.max(Math.abs(a.data[i]-b.data[i]),Math.abs(a.data[i+1]-b.data[i+1]),
          Math.abs(a.data[i+2]-b.data[i+2]));
        if (d) count++;
        a.data[i]=255; a.data[i+1]=a.data[i+2]=255-3*d;
      }
      ctx.putImageData(a,0,0);
      host.replaceChildren(el('p','差异像素占比 '+(count*100/w/h).toFixed(2)+'% · 红色越深，像素变化越大'),canvas);
    } catch (error) {
      host.replaceChildren(el('p',error instanceof DOMException?
        '浏览器无法读取这两张图片的像素。可用单文件报告或本机服务重试。':error.message,'proof-hint'));
    }
  }
  function visualView(item,area) {
    const pages=item.group==='pages';
    const files={};
    for (const side of sides) files[side]=pages ?
      [{image:item[side]?.querySelector('img'),label:item[side]?.querySelector('img')?.alt || '无对应页面'}] : assets(item[side]);
    const count=Math.max(files.old.length,files.new.length);
    const toolbar=el('div','','proof-controls'), modes=el('div','','proof-modes');
    const zoom=el('select'), part=el('select');
    zoom.setAttribute('aria-label','对照缩放'); part.setAttribute('aria-label','插图文件');
    for (const n of [100,125,150,200,300]) zoom.add(new Option(n+'%',n));
    for (let i=0;i<count;i++) part.add(new Option('文件 '+(i+1)+' / '+count,i));
    const range=el('input'); range.type='range'; range.value=50;
    range.setAttribute('aria-label','对照分界或新稿透明度');
    const view=el('div','','proof-scroll'), surface=el('div','','proof-surface');
    const info=el('p','','proof-hint');
    const names={split:'并排',wipe:'滑动',overlay:'叠加',diff:'差异图'};
    let mode='split';
    for (const [key,name] of Object.entries(names)) {
      const b=button(name,()=>{mode=key; draw();}); b.dataset.proofMode=key; modes.append(b);
    }
    if (count>1) toolbar.append(part);
    toolbar.append(modes,zoom,range); view.append(surface);
    area.append(toolbar,view,info);
    function position() {
      surface.style.width=zoom.value+'%';
      surface.style.setProperty('--split',range.value+'%');
      surface.style.setProperty('--opacity',range.value/100);
    }
    function draw() {
      const old=files.old[part.selectedIndex], current=files.new[part.selectedIndex];
      const both=!!(old?.image && current?.image);
      if (!both) mode='split';
      range.hidden=!['wipe','overlay'].includes(mode);
      for (const b of modes.children) {
        b.disabled=!both && b.dataset.proofMode!=='split';
        b.setAttribute('aria-pressed',String(mode===b.dataset.proofMode));
      }
      surface.dataset.mode=mode; surface.replaceChildren();
      info.textContent=pages?'页面配对依据版式相似度。像素差异可能来自分页或重排。':
        '按图中资源出现顺序对照。'+(count>1?'多图可能换序，请核对文件名。':'');
      if (mode==='diff') {
        if (item.diff) surface.append(item.diff.cloneNode());
        else {
          const host=el('div','正在比较像素…');
          surface.append(host); pixelDiff(old.image,current.image,host);
        }
      } else {
        for (const [side,file] of [['old',old],['new',current]]) {
          const frame=el('figure'), image=file?.image;
          const title=el('figcaption',pages?file.label:sideLabel[side]+' · '+(file?.label || '无对应文件'));
          if (item[side]?.caption) title.append(el('span',item[side].caption));
          frame.append(title);
          if (!image) frame.append(el('p','当前侧无可用预览。'));
          else {
            const copy=image.cloneNode();
            copy.loading='eager';
            copy.onerror=()=>copy.replaceWith(el('p','图片加载失败，请检查报告资源。'));
            copy.onload=()=>{if (!pages) title.append(el('small',copy.naturalWidth+' × '+copy.naturalHeight+' px'));};
            frame.append(copy);
          }
          surface.append(frame);
        }
        if (mode==='wipe') surface.append(el('i'));
        if (range.hidden===false) info.textContent=(mode==='wipe'?'左侧为修改后，右侧为修改前。':'调整修改后图像的透明度。')+' 按相同宽度显示，原始比例保持不变。';
      }
      position();
    }
    zoom.onchange=range.oninput=position; part.onchange=draw; draw();
  }

  const inspect=install('inspect','图表与编译页对照',
    '<div class="proof-layout"><aside><input type="search" aria-label="搜索图表与编译页" placeholder="搜索标题、标签或章节">'+
    '<select aria-label="对照筛选"><option value="all">全部项目</option><option value="changed">仅看变化</option>'+
    '<option value="todo">待核对的变化</option></select><nav aria-label="对照项目"></nav>'+
    '<select class="proof-small" aria-label="选择对照项目"></select></aside>'+
    '<div class="proof-content"><div class="proof-heading"></div><div class="proof-area"></div></div></div>'+
    '<footer class="proof-footer"></footer>',({get,visit,dialog})=>{
      let group=catalog.pages.length?'pages':catalog.figure.length?'figure':'table', current, matches, fromChecks;
      const search=get('input'), filter=get('aside select'), nav=get('nav'), small=get('.proof-small');
      const heading=get('.proof-heading'), area=get('.proof-area'), footer=get('footer');
      const tabs=get('.revision-tools');
      for (const [id,title] of Object.entries(groups)) {
        const b=button(title+' '+catalog[id].length,()=>choose(id));
        b.dataset.inspectGroup=id; tabs.append(b);
      }
      if (readonly) filter.querySelector('[value=todo]').remove();
      function choose(id,target) {
        group=id; search.value=''; filter.value='all'; current=target;
        render();
      }
      function render() {
        for (const b of tabs.children) b.setAttribute('aria-pressed',String(b.dataset.inspectGroup===group));
        const all=catalog[group], changed=all.filter(i=>i.kind!=='unchanged' && i.kind!=='unpaired');
        get('.revision-progress').textContent=groups[group]+' · '+all.length+' 项'+
          (changed.length?' · '+changed.length+' 项变化'+(readonly?'':' · 已核对 '+changed.filter(i=>checked.has(i.key)).length+' 项'):'');
        const word=search.value.trim().toLowerCase();
        matches=all.filter(i=>(filter.value==='all' || (changed.includes(i) &&
          (filter.value!=='todo' || !checked.has(i.key)))) && (!word ||
          [i.title,i.section,i.old?.text,i.new?.text,i.old?.labels,i.new?.labels,
            ...(i.links || []).map(c=>c.section+' '+c.title)].join(' ').toLowerCase().includes(word)));
        if (!matches.includes(current)) current=matches[0];
        nav.replaceChildren(); small.replaceChildren(); area.replaceChildren(); heading.replaceChildren(); footer.replaceChildren();
        get('.proof-content').scrollTop=0;
        const navigate=i=>{current=matches[i]; render();};
        for (const [i,item] of matches.entries()) {
          const b=button('',()=>navigate(i));
          const tag=(checked.has(item.key)?'已核对 · ':'')+types[item.kind];
          b.append(el('strong',item.title),el('span',tag+(item.section?' · '+item.section:'')));
          b.setAttribute('aria-pressed',String(current===item));
          if (item===current) b.dataset.located='';
          nav.append(b); small.add(new Option(tag+' · '+item.title,i));
        }
        small.selectedIndex=matches.indexOf(current);
        small.disabled=!current;
        const links=el('div','','proof-links');
        if (fromChecks) links.append(button('← 返回提交前检查',()=>{
          dialog.close();
          window.reviewPreflight.open();
        }));
        footer.append(links);
        if (!current) {
          const msg=all.length?'没有匹配的项目。':group==='pages'?
            '本报告没有可预览的编译页。请对可信项目使用 --compile 生成双侧报告，并检查编译状态及 Poppler 工具。':
            '本报告没有可识别的'+groups[group]+'。';
          area.append(el('p',msg,'proof-hint')); return;
        }
        nav.querySelector('[data-located]')?.scrollIntoView({block:'nearest'});
        const item=current;
        heading.append(el('h3',item.title));
        if (!readonly) heading.append(button(checked.has(item.key)?'撤销核对':'标为已核对',()=>{
          if (checked.has(item.key)) checked.delete(item.key); else checked.add(item.key);
          const ok=window.reviewRecords.persist();
          render();
          if (!ok) get('.revision-progress').textContent='本次核对仅在本页生效，请导出备份。';
        },'proof-mark'));
        if (group==='pages') {
          for (const c of item.links) links.append(button('修改 #'+c.number+' · '+c.section+' →',()=>visit(c)));
          if (!item.links.length) links.append(el('p','没有可唯一定位到此页的主变更。'));
        } else {
          for (const side of sides) if (item[side]) links.append(button('定位'+sideLabel[side],()=>visit(item[side])));
          if (item.change) {
            links.append(button('查看主变更 #'+item.change.number,()=>visit(item.change)));
            for (const page of pagesByChange.get(item.change.id) || [])
              links.append(button('查看编译页',()=>choose('pages',page)));
          }
          const labels=item.new?.labels || item.old?.labels;
          if (labels?.length) links.append(el('code',labels.join(' · ')));
        }
        if (group==='table') tableView(item,area); else visualView(item,area);
        const index=matches.indexOf(item);
        const prev=button('上一项',()=>navigate(index-1)), next=button('下一项',()=>navigate(index+1));
        prev.disabled=!index; next.disabled=index===matches.length-1;
        footer.append(prev,el('span',(index+1)+' / '+matches.length),next);
      }
      small.onchange=()=>{current=matches[+small.value]; render();};
      filter.onchange=search.oninput=render;
      return target=>{
        fromChecks=target?.fromChecks;
        if (target?.group) choose(target.group,target.item);
        else render();
      };
    });
  function openItem(item) { inspect.open({group:item.group,item}); }
  for (const group of ['figure','table']) for (const item of catalog[group]) {
    if (!item.change) continue;
    for (const id of [item.change.id,'inline-'+item.change.id]) {
      const parent=byId(id);
      if (!parent) continue;
      const b=button('打开'+groups[group]+'对照',()=>openItem(item),'proof-direct');
      b.dataset.readerPrivate='';
      parent.insertBefore(b,parent.querySelector('.change-review-editor'));
    }
  }
  for (const [id,pages] of pagesByChange) {
    for (const parent of [byId(id),byId('inline-'+id)]) {
      const meta=parent?.querySelector('.card-pages');
      if (!meta) continue;
      const b=button('对照编译页',()=>openItem(pages[0]),'proof-direct');
      b.dataset.readerPrivate=''; meta.append(b);
    }
  }
  const pageOpener=document.querySelector('.open-inspect[data-pages]');
  if (pageOpener) pageOpener.onclick=()=>inspect.open({group:'pages'});
  window.reviewInspect=Object.freeze({catalog,open:inspect.open,openItem});
})();
