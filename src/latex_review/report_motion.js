// Only animate explicit reading actions. Restoring a report is synchronous at startup.
(() => {
  'use strict';
  const media = matchMedia('screen and (prefers-reduced-motion: no-preference)');
  const running = new Set();
  document.addEventListener('DOMContentLoaded', () => document.body.classList.add('motion-ready'));

  function stop(id) {
    for (const animation of running) {
      if (!id || animation.id === id) {
        animation.cancel();
        running.delete(animation);
      }
    }
  }
  let slide = null;
  function endSlide(finish = false) {
    if (!slide) return;
    cancelAnimationFrame(slide.frame);
    if (finish) slide.move(1);
    slide = null;
    document.dispatchEvent(new Event('review-jump-end'));
  }
  media.addEventListener?.('change', () => {
    if (!media.matches) { endSlide(true); stop(); }
  });
  window.addEventListener('pagehide', () => endSlide(true));
  for (const event of ['wheel', 'touchstart', 'pointerdown', 'keydown', 'change', 'resize'])
    window.addEventListener(event, () => endSlide(), {capture: true, passive: true});

  // Let the browser resolve scroll margins, nested details and clamped endpoints
  // synchronously. Interpolate only the reading areas, on one clock for both papers.
  function beforeJump() {
    endSlide();
    if (!media.matches || document.readyState === 'loading') return;
    const areas = [document.scrollingElement, ...document.querySelectorAll('main, .preview-side')];
    const positions = areas.map(area => ({area, from: area.scrollTop}));
    return () => {
      const paths = positions.map(p => ({...p, to: p.area.scrollTop}))
        .filter(p => Math.abs(p.to - p.from) > 2);
      if (!paths.length) return;
      const distance = Math.max(...paths.map(p => Math.abs(p.to - p.from)));
      const duration = Math.min(460, 155 + 7 * Math.sqrt(distance));
      const start = performance.now();
      function move(progress) {
        for (const {area, from, to} of paths) area.scrollTop = from + (to - from) * progress;
        window.reviewNavigation?.holdPosition();
      }
      function tick(now) {
        const t = Math.max(0, (now - start) / duration);
        if (t >= 1) return endSlide(true);
        // Gentle acceleration followed by a longer, gradual stop.
        move(1 - (1 - t) ** 3 * (1 + 3 * t));
        slide.frame = requestAnimationFrame(tick);
      }
      move(0);
      slide = {move, duration, frame: requestAnimationFrame(tick)};
    };
  }

  function start(id) {
    stop(id);
    return media.matches && document.readyState !== 'loading' && Element.prototype.animate;
  }
  // An empty last keyframe always returns to the current stylesheet, including
  // a persistent selection or a hover state that changed during the animation.
  function play(id, element, from, duration, options = {}) {
    const animation = element.animate(Array.isArray(from) ? from : [from, {}], {
      id, duration, easing: 'cubic-bezier(.2, 0, 0, 1)', ...options,
    });
    running.add(animation);
    animation.onfinish = animation.oncancel = () => running.delete(animation);
  }
  // Read the current frame before reversing a fold. The native open state
  // changes immediately, so keyboard navigation and aria-expanded stay in sync.
  function beforeFold(detail, previous) {
    if (!media.matches || document.readyState === 'loading' || !Element.prototype.animate) return;
    const notes = new Set([detail]);
    if (previous) notes.add(previous);
    for (const animation of running) {
      // A finished animation may still be waiting for its finish event.
      if (animation.id === 'fold' && animation.playState !== 'finished') notes.add(animation.effect.target);
    }
    const canFade = CSS.supports('selector(details::details-content)') && 'pseudoElement' in KeyframeEffect.prototype;
    function box(node) {
      const style = getComputedStyle(node);
      // In the mobile layout the card's spacing also changes when opened.
      return {height: node.getBoundingClientRect().height + 'px', overflow: 'clip',
        marginBlock: style.marginBlock, paddingBlock: style.paddingBlock};
    }
    const states = [...notes].filter(node => node.getClientRects().length).map(node => {
      const content = canFade && getComputedStyle(node, '::details-content');
      return {node, from: box(node),
        opacity: content && content.contentVisibility === 'visible' ? content.opacity : 0};
    });
    stop('fold');
    return () => {
      // Measure every destination before applying any animated height.
      const destinations = states.map(({node}) => box(node));
      states.forEach(({node, from, opacity}, index) => {
        const to = destinations[index];
        if (to.height === '0px' || from.height === to.height) return;
        const duration = 260;
        play('fold', node, [from, to], duration, {easing: 'cubic-bezier(.25, .1, .25, 1)'});
        if (!canFade) return;
        // Keep the outgoing text visible inside the shrinking clip, but inert.
        play('fold', node, [
          {contentVisibility: 'visible', opacity},
          {contentVisibility: 'visible', opacity: node.open ? 1 : 0},
        ], duration, {pseudoElement: '::details-content', easing: node.open ? 'ease-out' : 'ease-in-out'});
      });
    };
  }
  function change() {
    if (!start('change')) return;
    const targets = document.querySelectorAll('.preview-side :is(.is-highlighted,.is-cell-highlighted,.deletion-marker.is-active-change)');
    for (const target of targets) {
      if (target.closest('details:not([open])') || !target.getClientRects().length ||
          target.querySelector('.is-cell-highlighted')) continue;
      const old = target.closest('[data-side="old"],.old-excerpt,.deletion-marker');
      const heading = target.querySelector(':scope > :is(h1,h2,h3,h4,h5,h6)');
      play('change', heading || target, [
        {backgroundColor: 'transparent', easing: 'ease-in-out'},
        {backgroundColor: old ? '#fbe9e9' : '#e2f2e8', offset: .36, easing: 'ease-in-out'},
        {},
      ], 680, {easing: 'linear', delay: (slide?.duration || 0) * .55, fill: 'backwards'});
    }
  }
  function annotation(card, root, kind) {
    if (!start('annotation') || !card) return;
    play('annotation', card, {backgroundColor: '#c5e8db'}, 600);
    if (!root) return;
    if (kind === 'formula') play('annotation', root, {backgroundColor: '#ffcf49'}, 600);
    // The active text is a Range. Animate its highlight color without inserting
    // wrappers into the text used for annotations and sentence matching.
    if (kind === 'text' && CSS.registerProperty)
      play('annotation', root, {'--annotation-focus': '#ffcf49'}, 600);
  }
  function mode(value) {
    if (!start('mode')) return;
    const selector = value === 'compare' ? '.preview-side[data-side="old"]' :
      value === 'bilingual' ? '.preview-side .live-translation-cell,.preview-side .translation-block:not(.live-translation-cell *,.inline-translation *)' :
      '.preview-side';
    const opacity = value === 'compare' || value === 'bilingual' ? 0 : .75;
    for (const element of document.querySelectorAll(selector)) {
      const rect = element.getBoundingClientRect();
      if (rect.height && rect.bottom > 0 && rect.top < innerHeight)
        play('mode', element, {opacity}, 180);
    }
  }
  function reference(popup) {
    if (start('reference')) play('reference', popup, {opacity: 0, transform: 'translateY(4px)'}, 150);
  }
  window.reviewMotion = Object.freeze({
    beforeJump, beforeFold, get sliding() { return !!slide; }, change, annotation, mode, reference, stop,
  });
})();
