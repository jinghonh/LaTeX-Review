(() => {
  'use strict';
  const entries = JSON.parse(document.getElementById('reference-data').textContent);
  const popup = document.createElement('div');
  popup.id = 'reference-preview';
  popup.setAttribute('role', 'region');
  popup.setAttribute('aria-label', '引用预览');
  popup.hidden = true;
  const content = document.createElement('div');
  content.setAttribute('aria-live', 'polite');
  const jump = document.createElement('button');
  jump.type = 'button';
  jump.textContent = '跳转到原文';
  popup.append(content, jump);
  document.body.append(popup);

  let active, target, openTimer, closeTimer;
  let placement = null;
  let pinned = false;

  // Copy only the reading content. Keep rendered math and images, but never
  // register a second search, annotation, navigation or translation target.
  function copyContent(source) {
    window.reviewMath?.prioritize?.(source);
    const copy = source.cloneNode(true);
    copy.querySelectorAll('.change-anchor,.inline-change,.translation-block,.translation-item-controls,' +
      '.live-translation-cell,.deletion-marker,.annotation-card,button,input,select,textarea').forEach(el => el.remove());
    copy.querySelectorAll('a,.annotation-mark,.change-trigger').forEach(el => el.replaceWith(...el.childNodes));
    for (const el of [copy, ...copy.querySelectorAll('*')]) {
      // Keep the source for copying without creating a second annotation target.
      if (el.matches('.math-tex[data-annotation-latex]')) el.dataset.copyLatex = el.dataset.annotationLatex;
      if (el.getAttribute('aria-controls') === popup.id) {
        el.removeAttribute('aria-controls');
        el.removeAttribute('role');
      }
      el.classList.remove('review-node', 'context-hidden', 'is-highlighted', 'search-target',
        'live-bilingual-pair', 'sentence-changed', 'sentence-linked', 'sentence-pinned', 'math-tex');
      for (const attr of el.getAttributeNames()) {
        if (/^(id$|tabindex$|title$|data-(node-id|side|annotation-|ref-key|cite-key)|aria-expanded$)/.test(attr))
          el.removeAttribute(attr);
      }
    }
    content.append(copy);
  }

  // MathJax keeps display equations on one line. Shrink only an equation that
  // is wider than the popup so its complete result remains visible without a
  // second horizontal scrolling surface.
  function fitEquations() {
    popup.querySelectorAll('.node-equation').forEach(box => {
      const math = box.firstElementChild;
      if (!math) return;
      math.style.zoom = '';
      const available = box.clientWidth;
      const width = math.scrollWidth;
      if (available > 0 && width > available + 1)
        math.style.zoom = String(available / width);
    });
  }

  function render(link) {
    content.replaceChildren();
    const panel = link.closest('.preview-side');
    const key = link.dataset.citeKey;
    target = link.hash && document.getElementById(link.hash.slice(1));
    if (target && panel.contains(target)) {
      if (target.matches('.node-part,.node-chapter,.node-section,.node-subsection,.node-subsubsection')) {
        const heading = target.querySelector(':scope > :is(h1,h2,h3,h4)');
        const paragraph = target.querySelector(':scope > .node-paragraph > p');
        if (heading) copyContent(heading);
        if (paragraph) copyContent(paragraph);
      } else {
        copyContent(target);
      }
    } else if (key !== undefined) {
      const data = entries[panel.dataset.side];
      const entry = Object.hasOwn(data, key) ? data[key] : null;
      const title = document.createElement('strong');
      title.textContent = entry?.title || key;
      content.append(title);
      const byline = [entry?.author, entry?.year].filter(Boolean).join(' · ');
      if (byline || !entry?.title) {
        const detail = document.createElement('div');
        detail.textContent = byline || (entry ? '文献缺少可预览的字段' : '未找到对应文献');
        content.append(detail);
      }
      target = panel.querySelector('.node-bibliography [data-bib-key="' + CSS.escape(key) + '"]');
    } else {
      target = null;
      content.textContent = link.dataset.refKey + ' · ' + (link.matches('.external-ref')
        ? '引用来自另一篇论文，当前报告没有原文' : '未找到引用目标');
    }
    popup.classList.toggle('reference-wide', Boolean(content.querySelector('.node-equation,.node-table')));
    jump.hidden = !target;
    requestAnimationFrame(() => {
      if (active) {
        fitEquations();
        position();
      }
    });
  }

  function close() {
    window.reviewMotion?.stop('reference');
    clearTimeout(openTimer);
    clearTimeout(closeTimer);
    active?.setAttribute('aria-expanded', 'false');
    active = target = null;
    placement = null;
    pinned = false;
    popup.hidden = true;
    content.replaceChildren();
    visibility.disconnect();
  }

  const visibility = new IntersectionObserver(records => {
    for (const record of records)
      if (record.target === active && !record.isIntersecting) close();
  });

  function position() {
    if (!active) return;
    const rect = active.getBoundingClientRect();
    const toolbarBottom = document.querySelector('.report-controls')?.getBoundingClientRect().bottom || 0;
    const top = Math.max(8, toolbarBottom + 8);
    const bottom = Math.max(top, innerHeight - 8);
    if (!rect.width || rect.bottom <= 0 || rect.top >= innerHeight) return close();
    const below = Math.max(0, bottom - Math.max(rect.bottom + 8, top));
    const above = Math.max(0, Math.min(rect.top - 8, bottom) - top);
    // Pick a side only once. Re-evaluating this on every scroll made a tall
    // image jump from below the citation to above it as available space changed.
    if (!placement) placement = below >= above ? 'below' : 'above';
    popup.dataset.placement = placement;
    const available = placement === 'below' ? below : above;
    const maximum = Math.max(64, bottom - top);
    popup.style.maxHeight = Math.min(maximum, Math.max(64, available)) + 'px';
    const height = popup.getBoundingClientRect().height;
    const preferred = placement === 'below' ? Math.max(rect.bottom + 8, top) : rect.top - height - 8;
    const maxTop = Math.max(top, bottom - height);
    const y = Math.min(Math.max(preferred, top), maxTop);
    const x = Math.min(Math.max(8, rect.left), Math.max(8, document.documentElement.clientWidth - popup.offsetWidth - 8));
    popup.style.top = y + 'px';
    popup.style.left = x + 'px';
  }

  function show(link, pin = false) {
    clearTimeout(openTimer);
    clearTimeout(closeTimer);
    if (link !== active) {
      close();
      active = link;
      render(link);
      link.setAttribute('aria-expanded', 'true');
      popup.hidden = false;
      popup.scrollTop = 0;
      placement = null;
      visibility.observe(link);
      window.reviewMotion?.reference(popup);
    }
    pinned = pin;
    position();
  }

  function leave() {
    clearTimeout(openTimer);
    if (!pinned) {
      clearTimeout(closeTimer);
      closeTimer = setTimeout(close, 150);
    }
  }

  const links = new WeakSet();
  function bind(link) {
    if (links.has(link) || link.closest('.change-anchor,.inline-change,button')) return;
    links.add(link);
    link.title = ''; // Suppress the surrounding sentence tooltip.
    link.tabIndex = 0;
    link.setAttribute('role', 'button');
    link.setAttribute('aria-controls', popup.id);
    link.setAttribute('aria-expanded', 'false');
  }
  function onLink(type, handle) {
    document.addEventListener(type, event => {
      const link = event.target.closest?.(selector);
      if (!links.has(link) || (event.relatedTarget instanceof Node && link.contains(event.relatedTarget))) return;
      handle(link, event);
    });
  }
  onLink('pointerover', (link, event) => {
    if (pinned || event.pointerType === 'touch') return;
    clearTimeout(closeTimer);
    clearTimeout(openTimer);
    if (link !== active) openTimer = setTimeout(() => show(link), 200);
  });
  onLink('pointerout', leave);
  onLink('focusin', link => {
    if (!pinned && link.matches(':focus-visible')) show(link);
  });
  onLink('focusout', leave);
  onLink('keydown', (link, event) => {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      show(link, true);
    } else if (event.key === 'Tab' && !event.shiftKey && active === link && !jump.hidden) {
      event.preventDefault();
      jump.focus({preventScroll:true});
    }
  });
  const selector = ':is([data-ref-key],[data-cite-key])';
  document.querySelectorAll('.preview-side ' + selector).forEach(bind);
  document.addEventListener('review-translations-updated', () => {
    document.querySelectorAll('.preview-side .translation-block ' + selector).forEach(bind);
  });
  // A selection inside the preview is for copying, never for annotation.
  popup.addEventListener('mouseup', event => event.stopPropagation());
  popup.addEventListener('click', event => event.stopPropagation());
  popup.addEventListener('pointerenter', () => {
    clearTimeout(openTimer);
    clearTimeout(closeTimer);
  });
  popup.addEventListener('pointerleave', leave);
  jump.addEventListener('focus', () => clearTimeout(closeTimer));
  jump.addEventListener('blur', leave);
  jump.addEventListener('keydown', event => {
    if (event.key === 'Tab' && active) {
      active.focus({preventScroll:true});
      if (event.shiftKey) event.preventDefault();
    }
  });
  jump.addEventListener('click', () => {
    const destination = target;
    close();
    const slide = window.reviewMotion?.beforeJump();
    const node = destination.closest('.review-node');
    if (window.reviewNavigation && node) {
      window.reviewNavigation.node(node.dataset.side, node.dataset.nodeId, false, true);
      if (destination === node) return slide?.();
    }
    for (let el = destination.parentElement; el; el = el.parentElement)
      if (el.tagName === 'DETAILS') el.open = true;
    destination.scrollIntoView({block:'center'});
    slide?.();
    destination.tabIndex = -1;
    destination.focus({preventScroll:true});
  });
  // Handle references before the report's anchor expansion and sentence navigation.
  window.addEventListener('click', event => {
    const link = event.target.closest(selector);
    if (links.has(link)) {
      event.preventDefault();
      event.stopPropagation();
      show(link, true);
    } else if (!popup.contains(event.target) && !event.target.closest('button,a,input,select,summary,textarea')) {
      close();
    }
  }, true);
  window.addEventListener('keydown', event => {
    if (event.key !== 'Escape' || !active) return;
    event.stopPropagation();
    if (popup.contains(document.activeElement)) active?.focus({preventScroll:true});
    close();
  }, true);
  window.addEventListener('pagehide', close);
  window.addEventListener('scroll', position, true);
  window.addEventListener('resize', position);
  new ResizeObserver(position).observe(popup);
  window.addEventListener('review-math-ready', () => {
    if (active && target?.querySelector('.math-tex')) render(active);
  });
})();
