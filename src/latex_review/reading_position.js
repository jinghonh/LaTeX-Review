/* Preserve a visible character across width changes, including long paragraphs. */
(() => {
  'use strict';
  const papers = [...document.querySelectorAll('.preview-side')];
  if (!papers.length) return;
  const main = document.querySelector('main');
  const content = '.node-paragraph p,.node-figure figcaption,.table-caption,.table-preview td,.node-equation,h1,h2,h3,h4,h5,h6,.translation-block';
  const excluded = '.annotation-card,.annotation-editor,.translation-item-controls,.inline-change,.old-excerpt,button';
  let anchors = [], dimensions = '', frame = 0, restoring = false, settleFrame = 0, stableFrames = 0;
  const mode = () => document.getElementById('layout-mode')?.value || 'reading';
  let readingMode = mode();
  const expectedScroll = new Map();
  const nativeAnchoring = new Map([document.documentElement, main, ...papers].map(node => [node, node.style.overflowAnchor]));
  function enableNativeAnchoring(enabled) {
    for (const [node, original] of nativeAnchoring) node.style.overflowAnchor = enabled ? original : 'none';
  }
  function signature() {
    return [innerWidth, innerHeight, document.body.classList.contains('compare-view') ? main.clientHeight : 0, ...papers.flatMap(p => [p.clientWidth,
      getComputedStyle(p).overflowY])].join(':');
  }
  function scroller(paper) {
    for (let node = paper; node && node !== document.body; node = node.parentElement)
      if (/auto|scroll/.test(getComputedStyle(node).overflowY) && node.scrollHeight > node.clientHeight) return node;
    return window;
  }
  function viewport(paper, scroll) {
    if (scroll !== window) {
      const rect = scroll.getBoundingClientRect();
      return {top: Math.max(0, rect.top + scroll.clientTop), bottom: Math.min(innerHeight, rect.bottom)};
    }
    const toolbar = document.querySelector('.report-controls');
    const bar = toolbar?.getBoundingClientRect();
    const top = bar && getComputedStyle(toolbar).position === 'sticky' ? Math.max(0, bar.bottom) : 0;
    return {top, bottom: innerHeight};
  }
  function textRange(element, x, y) {
    const caret = document.caretPositionFromPoint?.(x, y);
    let range;
    if (caret) {
      // A caret in a floating form control reports a value offset, not a DOM
      // child index. Let capture() find the nearest manuscript text instead.
      if (caret.offsetNode.nodeType !== Node.TEXT_NODE || !element.contains(caret.offsetNode)) return null;
      range = document.createRange(); range.setStart(caret.offsetNode, caret.offset); range.collapse(true);
    } else range = document.caretRangeFromPoint?.(x, y);
    if (!range || range.startContainer.nodeType !== Node.TEXT_NODE || !element.contains(range.startContainer)) return null;
    const parent = range.startContainer.parentElement;
    if (parent.closest(excluded) || !parent.closest(content)) return null;
    // A one-character range has a stable line box after wrapping changes.
    const offset = Math.min(range.startOffset, range.startContainer.length - 1);
    if (offset < 0) return null;
    range.setStart(range.startContainer, offset); range.setEnd(range.startContainer, offset + 1);
    return range;
  }
  function nearestTextRange(element, y) {
    const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
    let text, best = null, distance = Infinity;
    while ((text = walker.nextNode())) {
      if (!text.textContent.trim() || text.parentElement.closest(excluded + ',mjx-container')) continue;
      const range = document.createRange(); range.selectNodeContents(text);
      if (!range.getClientRects().length) continue;
      const bounds = range.getBoundingClientRect();
      const gap = Math.max(bounds.top - y, y - bounds.bottom, 0);
      if (gap > distance) continue;
      let left = 0, right = text.length - 1;
      while (left < right) {
        const middle = Math.floor((left + right) / 2);
        range.setStart(text, middle); range.setEnd(text, middle + 1);
        if (range.getBoundingClientRect().bottom < y) left = middle + 1;
        else right = middle;
      }
      range.setStart(text, left); range.setEnd(text, left + 1);
      const rect = range.getBoundingClientRect();
      const delta = Math.max(rect.top - y, y - rect.bottom, 0);
      if (delta < distance) { best = range; distance = delta; }
      if (distance === 0) break;
    }
    return best;
  }
  // Keep the full fallback for first paint, jumps and hidden comparison panels.
  const nearby = new Set();
  if (typeof IntersectionObserver !== 'undefined') {
    const visible = new IntersectionObserver(records=>{
      for(const item of records) {
        if(item.isIntersecting)nearby.add(item.target);
        else nearby.delete(item.target);
      }
    }, {rootMargin:'300px 0px'});
    function observe() {
      visible.disconnect();
      nearby.clear();
      for (const p of papers) for (const node of p.querySelectorAll(content)) visible.observe(node);
    }
    observe();
    document.addEventListener('review-translations-updated', observe);
  }
  function capture(paper) {
    if (!paper.getClientRects().length) return null;
    const scroll = scroller(paper), view = viewport(paper, scroll), rect = paper.getBoundingClientRect();
    if (view.bottom <= view.top || rect.bottom < view.top || rect.top > view.bottom) return null;
    // Opening a rail on startup must not scroll the title off the top.
    if (scroll === window && window.scrollY === 0) return null;
    const y = view.top + (view.bottom - view.top) * .35;
    const x = Math.max(1, Math.min(innerWidth - 1, rect.left + rect.width * .4));
    let range = textRange(paper, x, y);
    let element = range?.startContainer.parentElement.closest(content);
    if (!element) {
      let distance = Infinity;
      function nearest(nodes) {
        for (const node of nodes) {
          if (!paper.contains(node) || node.closest(excluded) || !node.getClientRects().length) continue;
          const bounds = node.getBoundingClientRect();
          const delta = Math.max(bounds.top - y, y - bounds.bottom, 0);
          if (delta < distance) { distance = delta; element = node; }
        }
      }
      nearest(nearby);
      if(distance>0)nearest(paper.querySelectorAll(content));
    }
    if (!element) return null;
    if (!range) range = nearestTextRange(element, y);
    const bounds = range?.getBoundingClientRect() || element.getBoundingClientRect();
    return {paper, scroll, range, element, ratio: (bounds.top - view.top) / (view.bottom - view.top)};
  }
  function remember(currentDimensions = signature()) {
    readingMode = mode();
    dimensions = currentDimensions;
    anchors = papers.map(capture).filter(Boolean);
    // Only one paper controls each shared scroller; prefer the new paper.
    anchors = [...new Map(anchors.map(anchor => [anchor.scroll, anchor])).values()];
  }
  function restore() {
    restoring = true;
    enableNativeAnchoring(false);
    stableFrames = 0;
    const current = new Map(anchors.map(anchor => [scroller(anchor.paper), anchor]));
    for (const anchor of current.values()) {
      if (!anchor.element.isConnected || !anchor.paper.getClientRects().length) continue;
      const scroll = scroller(anchor.paper), view = viewport(anchor.paper, scroll);
      const rect = anchor.range?.startContainer.isConnected ? anchor.range.getBoundingClientRect() : anchor.element.getBoundingClientRect();
      const delta = rect.top - (view.top + anchor.ratio * (view.bottom - view.top));
      if (scroll === window) {
        window.scrollBy({top: delta, behavior: 'instant'});
        // Coming from comparison, the first scroll can pin the toolbar above
        // the paper. Account for the newly visible part of the viewport.
        if (anchor.scroll !== window) {
          const insetChange = view.top - viewport(anchor.paper, scroll).top;
          if (insetChange) window.scrollBy({top: insetChange * (1 - anchor.ratio), behavior: 'instant'});
        }
      } else scroll.scrollTop += delta;
      expectedScroll.set(scroll, scroll === window ? window.scrollY : scroll.scrollTop);
    }
    dimensions = signature();
    if (!settleFrame) settleFrame = requestAnimationFrame(settle);
  }
  function settle() {
    settleFrame = 0;
    if (signature() !== dimensions) restore();
    else if (++stableFrames < 2) settleFrame = requestAnimationFrame(settle);
    else { restoring = false; enableNativeAnchoring(true); }
  }
  // A completed jump or an explicit reload position supersedes any anchor
  // captured while the toolbar and reading columns were still changing size.
  function acceptPosition() {
    cancelAnimationFrame(settleFrame); settleFrame = 0; restoring = false;
    enableNativeAnchoring(true); expectedScroll.clear(); remember();
  }
  function layout() {
    if (window.reviewMotion?.sliding) return;
    if (mode() !== readingMode) return acceptPosition();
    if (signature() !== dimensions && anchors.length) restore();
    else if (!restoring && !anchors.length) remember();
  }
  function schedule() {
    if (frame) return;
    frame = requestAnimationFrame(() => { frame = 0; layout(); });
  }
  function scroll(event) {
    if (window.reviewMotion?.sliding) return;
    const target = event.currentTarget;
    const position = target === window ? window.scrollY : target.scrollTop;
    if (expectedScroll.has(target) && Math.abs(position - expectedScroll.get(target)) < 1) return;
    if (signature() !== dimensions) schedule();
    else {
      if (restoring) {
        cancelAnimationFrame(settleFrame); settleFrame = 0; restoring = false;
        enableNativeAnchoring(true);
      }
      expectedScroll.delete(target);
      remember(dimensions);
    }
  }
  // Capture before changing the paper widths or inserting translations. A mode
  // switch can also move the same character to a different scrolling container.
  function beforeModeChange() {
    if (document.readyState === 'loading') return;
    remember();
    const visible = anchors.filter(a => a.scroll === window || a.scroll.scrollTop > 0);
    return () => {
      anchors = visible.filter(a => a.paper.getClientRects().length);
      for (const anchor of anchors) {
        if (!anchor.element.getClientRects().length) {
          // Hiding a translation leaves its original paragraph in place.
          anchor.element = anchor.element.closest('.review-node') || anchor.element;
          anchor.range = null;
        }
      }
      if (anchors.length) restore();
      else remember();
    };
  }
  window.reviewReadingPosition = Object.freeze({
    beforeModeChange, acceptPosition,
    isResizing: () => mode() === readingMode && (restoring || signature() !== dimensions),
  });
  papers.forEach(paper => paper.addEventListener('scroll', scroll, {passive: true}));
  main.addEventListener('scroll', scroll, {passive: true});
  window.addEventListener('scroll', scroll, {passive: true});
  window.addEventListener('resize', event => {
    // A rapid resize can return to the initial width within one frame. Chrome
    // still adjusts scrollTop for the intermediate reflow. Restore before the
    // resulting scroll event can replace the saved character.
    if (event.isTrusted && anchors.length && !restoring && !window.reviewMotion?.sliding &&
        mode() === readingMode && signature() === dimensions) restore();
    else schedule();
  }, {passive: true});
  document.addEventListener('review-jump-end', acceptPosition);
  if (typeof ResizeObserver !== 'undefined') {
    const observer = new ResizeObserver(schedule);
    papers.forEach(paper => observer.observe(paper));
  }
  window.addEventListener('load', () => { if (!restoring) remember(); });
  window.addEventListener('review-math-ready', schedule);
  document.addEventListener('review-translations-updated', schedule);
  remember();
  requestAnimationFrame(() => {
    // A delayed first frame must not replace the pre-resize reading anchor.
    if (!restoring && signature() === dimensions) remember();
    else schedule();
  });
})();
