"""Report motion must leave the final reading state independent of timing."""
import json
import re

import pytest

from test_report_annotations_browser import annotated_page, create
from test_report_reading import browser_page, sentence_report
from test_report_references import references


def test_directories_slide_and_release_input_immediately(sentence_report, browser_page):
    page = browser_page
    page.goto(sentence_report.html.as_uri())
    assert page.evaluate('''() => {
      const panel = document.getElementById('changes-side');
      const slide = () => panel.getAnimations().find(a => a.transitionProperty === 'transform');
      document.getElementById('toggle-changes').click();
      const opening = slide();
      if (opening?.effect.getTiming().duration !== 220 || panel.inert) return false;
      panel.getAnimations().forEach(a => a.finish());
      document.getElementById('close-changes').click();
      const closing = slide();
      return closing && closing !== opening && panel.inert &&
        document.activeElement === document.getElementById('toggle-changes');
    }''')
    page.locator('#changes-side').wait_for(state='hidden')


@pytest.mark.parametrize('width', [1280, 390])
def test_inline_cards_open_switch_and_close_together(sentence_report, browser_page, width):
    page = browser_page
    page.set_viewport_size({'width': width, 'height': 950})
    page.goto(sentence_report.single_html.as_uri())
    page.wait_for_function('!reviewReadingPosition.isResizing()')
    frames = page.evaluate('''async () => {
      const [first, second] = document.querySelectorAll('.inline-change');
      const header = node => node.querySelector('summary');
      const heights = () => [first.offsetHeight, second.offsetHeight];
      const frames = [heights()];
      const gaps = [];
      // Sample after the margin layout has placed both cards, before paint.
      const observer = new ResizeObserver(() => {
        gaps.push(second.getBoundingClientRect().top - first.getBoundingClientRect().bottom);
      });
      observer.observe(first);
      observer.observe(second);
      for (const button of [header(first), header(second), second.querySelector('.inline-close')]) {
        button.click();
        const folds = document.getAnimations().filter(a => a.id === 'fold');
        for (const a of folds) { a.pause(); a.currentTime = a.effect.getTiming().duration / 2; }
        await new Promise(requestAnimationFrame);
        frames.push(heights());
        for (const a of folds) a.finish();
        await new Promise(requestAnimationFrame);
        frames.push(heights());
      }
      observer.disconnect();
      return {frames, gap: Math.min(...gaps), focused: document.activeElement === header(second)};
    }''')
    closed, opening, first, switching, second, closing, done = frames['frames']
    assert closed[0] < opening[0] < first[0]
    assert closed[0] < switching[0] < first[0]
    assert closed[1] < switching[1] < second[1]
    assert closed[1] < closing[1] < second[1]
    assert done == closed
    assert frames['gap'] >= 10 and frames['focused']
    assert page.locator('.inline-change[open]').count() == 0


@pytest.mark.parametrize('width', [1280, 390])
def test_sentence_and_step_navigation_switch_the_same_cards(sentence_report, browser_page, width):
    page = browser_page
    page.set_viewport_size({'width': width, 'height': 900})
    page.goto(sentence_report.single_html.as_uri())
    page.wait_for_function('!reviewReadingPosition.isResizing()')
    steps = page.evaluate('''async () => {
      const cards = [...document.querySelectorAll('.inline-change')];
      const triggers = cards.map(card => document.querySelector('.change-trigger[aria-controls="' + card.id + '"]'));
      const steps = [];
      for (const button of [document.getElementById('next-change'), triggers[0], triggers[1],
                            document.getElementById('previous-change'), document.getElementById('next-change')]) {
        button.click();
        const folds = document.getAnimations().filter(a => a.id === 'fold' && !a.effect.pseudoElement);
        const targets = folds.map(a => {
          const node = a.effect.target;
          return node.matches('.inline-specific-changes') ? 'edits' :
            (node.open ? 'open' : 'close') + cards.indexOf(node);
        });
        steps.push(targets.sort());
        await Promise.all(folds.map(a => a.finished));
        while (reviewMotion.sliding) await new Promise(requestAnimationFrame);
      }
      return steps;
    }''')
    assert steps == [['open0'], ['edits'], ['close0', 'open1'], ['close1', 'open0'], ['close0', 'open1']]
    assert page.locator('.inline-change[open]').count() == 1
    assert page.locator('.inline-change').nth(1).evaluate('el => el.open')
    page.reload()
    assert not page.evaluate("document.getAnimations().some(a => a.id === 'fold')")


@pytest.mark.parametrize('width', [1440, 920, 390])
def test_change_directory_switches_cards_during_navigation(sentence_report, browser_page, width):
    page = browser_page
    page.set_viewport_size({'width': width, 'height': 900})
    page.goto(sentence_report.single_html.as_uri())
    page.locator('#next-change').click()
    page.wait_for_function("!reviewMotion.sliding && !document.getAnimations().some(a => a.id === 'fold')")
    page.locator('#toggle-changes').click()
    page.wait_for_function("getComputedStyle(document.getElementById('changes-side')).transform === 'none'")
    assert page.evaluate("document.body.classList.contains('margin-notes')") == (width >= 800)
    before, during, after = page.evaluate('''async () => {
      const cards = [...document.querySelectorAll('.inline-change')];
      const heights = () => cards.map(card => card.offsetHeight);
      const before = heights();
      document.querySelectorAll('#changes-side .change-jump')[1].click();
      const folds = document.getAnimations().filter(a => a.id === 'fold');
      for (const a of folds) { a.pause(); a.currentTime = a.effect.getTiming().duration / 2; }
      const during = heights();
      for (const a of folds) a.finish();
      while (reviewMotion.sliding) await new Promise(requestAnimationFrame);
      return [before, during, heights()];
    }''')
    assert before[0] > during[0] > after[0]
    assert before[1] < during[1] < after[1]
    assert page.locator('.inline-change[open]').count() == 1
    assert page.locator('.inline-change').nth(1).evaluate('el => el.open')
    assert page.locator('#toggle-changes').get_attribute('aria-expanded') == ('true' if width >= 1100 else 'false')


def test_inline_reversal_nested_details_and_reduced_motion(sentence_report, browser_page):
    page = browser_page
    page.goto(sentence_report.html.as_uri())
    assert page.evaluate('''() => {
      const note = document.querySelector('.inline-change');
      const toggle = () => note.querySelector('summary').click();
      const folds = () => document.getAnimations().filter(a => a.id === 'fold');
      toggle();
      for (const a of folds()) { a.pause(); a.currentTime = 100; }
      const height = note.offsetHeight;
      toggle();
      if (note.open || note.offsetHeight !== height) return false;
      toggle();
      if (!note.open || note.offsetHeight !== height) return false;
      folds().forEach(a => a.finish());
      const nested = note.querySelector('.inline-full-context');
      nested.querySelector('summary').click();
      return nested.open && folds().some(a => a.effect.target === nested);
    }''')
    page.emulate_media(reduced_motion='reduce')
    page.wait_for_function("!document.getAnimations().some(a => a.id === 'fold')")
    page.locator('.inline-change[open] > summary').press('Enter')
    assert page.locator('.inline-change[open]').count() == 0
    assert not page.evaluate("document.getAnimations().some(a => a.id === 'fold')")


def test_change_navigation_interrupts_previous_highlight(sentence_report, browser_page):
    page = browser_page
    page.goto(sentence_report.single_html.as_uri())
    assert page.evaluate('''() => {
      const layout = document.getElementById('layout-mode');
      layout.value = 'compare';
      layout.dispatchEvent(new Event('change'));
      const old = document.querySelector('.preview-side[data-side=old]');
      return old.getAnimations().some(a => a.id === 'mode' && a.effect.getTiming().duration === 180);
    }''')
    page.locator('#next-change').click()
    page.evaluate('''() => {
      window.previousPulses = document.getAnimations().filter(a => a.id === 'change');
      previousPulses.forEach(a => a.pause());
    }''')
    page.keyboard.press('Alt+ArrowDown')
    assert page.evaluate('''() => {
      const current = document.getAnimations().filter(a => a.id === 'change');
      return previousPulses.length === 2 && previousPulses.every(a => a.playState === 'idle') &&
        current.length === 2 && current.every(a => a.effect.target.matches('.is-highlighted') &&
          ['transparent', 'rgba(0, 0, 0, 0)'].includes(a.effect.getKeyframes()[0].backgroundColor) &&
          a.effect.getTiming().duration === 680) &&
        new Set(current.map(a => a.effect.getKeyframes()[1].backgroundColor)).size === 2;
    }''')
    page.evaluate("document.getAnimations().filter(a => a.id === 'change').forEach(a => a.finish())")
    assert page.locator('.is-highlighted:visible').count() == 2
    page.reload()
    assert page.locator('#current-change').inner_text().startswith('第 2 /')
    assert not page.evaluate("document.getAnimations().some(a => a.id)")


def test_annotation_pulse_uses_exact_text_range(annotated_page):
    page = annotated_page
    assert create(page, start=0, end=6)
    result = page.evaluate('''() => {
      document.querySelector('.annotation-mark').click();
      const [range] = CSS.highlights.get('annotation-active');
      const color = () => getComputedStyle(range.startContainer.parentElement,
        '::highlight(annotation-active)').backgroundColor;
      const pulses = document.getAnimations().filter(a => a.id === 'annotation');
      const start = color();
      const card = pulses.some(a => a.effect.target.matches('.annotation-card.is-active'));
      pulses.forEach(a => a.finish());
      return [range.toString(), card, start !== color(), CSS.highlights.get('annotation-active').size];
    }''')
    assert result == ['Stable', True, True, 1]
    page.locator('#toggle-changes').click()
    page.emulate_media(media='print')
    assert page.locator('#annotation-overview').is_hidden()
    assert page.locator('#changes-side').is_hidden()


@pytest.mark.parametrize('mode', ['reading', 'aligned', 'shared', 'independent'])
def test_change_jump_glides_to_original_destination(sentence_report, browser_page, mode):
    page = browser_page
    page.goto(sentence_report.single_html.as_uri())
    # Give both changes enough room for a full scroll in either layout.
    page.add_style_tag(content='.review-node.node-paragraph { margin-bottom: 90vh; }')
    if mode != 'reading':
        page.locator('#layout-mode').select_option('compare')
        page.locator('#scroll-mode').select_option(mode)
    page.wait_for_function('!reviewReadingPosition.isResizing()')
    frames = page.evaluate('''async mode => {
      const areas = mode === 'reading' ? [document.scrollingElement] :
        mode === 'shared' ? [document.querySelector('main')] : [...document.querySelectorAll('.preview-side')];
      const read = () => areas.map(el => el.scrollTop);
      const frames = [read()];
      document.getElementById('previous-change').click(); // From no selection to last change.
      frames.push(read());
      while (reviewMotion.sliding) {
        await new Promise(requestAnimationFrame);
        frames.push(read());
      }
      return frames;
    }''', mode)
    assert frames[0] == frames[1]
    for positions in zip(*frames):
        assert positions[-1] > positions[0] + 100
        assert len(set(positions)) > 2
        assert list(positions) == sorted(positions)
    page.emulate_media(reduced_motion='reduce')
    immediate = page.evaluate('''mode => {
      document.getElementById('previous-change').click();
      document.getElementById('next-change').click();
      if (reviewMotion.sliding) return null;
      if (mode === 'reading') return [scrollY];
      if (mode === 'shared') return [document.querySelector('main').scrollTop];
      return [...document.querySelectorAll('.preview-side')].map(el => el.scrollTop);
    }''', mode)
    assert immediate == pytest.approx(frames[-1], abs=1)


def test_repeated_jump_retargets_from_current_frame(sentence_report, browser_page):
    page = browser_page
    page.goto(sentence_report.html.as_uri())
    page.add_style_tag(content='.review-node.node-paragraph { margin-bottom: 90vh; }')
    page.wait_for_function('!reviewReadingPosition.isResizing()')
    before, after, final = page.evaluate('''async () => {
      const previous = document.getElementById('previous-change');
      const initial = scrollY;
      previous.click(); // Last change
      while (reviewMotion.sliding && scrollY === initial) await new Promise(requestAnimationFrame);
      const before = scrollY;
      previous.click(); // Redirect to the first change while still moving
      const after = scrollY;
      while (reviewMotion.sliding) await new Promise(requestAnimationFrame);
      return [before, after, scrollY];
    }''')
    assert before == after > 0
    assert page.locator('#current-change').inner_text().startswith('第 1 /')
    page.emulate_media(reduced_motion='reduce')
    page.locator('#next-change').click()
    page.locator('#previous-change').click()
    assert page.evaluate('scrollY') == pytest.approx(final, abs=1)


def test_wheel_interrupts_a_jump_without_snapping_back(sentence_report, browser_page):
    page = browser_page
    page.goto(sentence_report.html.as_uri())
    page.add_style_tag(content='.review-node.node-paragraph { margin-bottom: 90vh; }')
    initial, interrupted, after = page.evaluate('''async () => {
      const initial = scrollY;
      document.getElementById('previous-change').click();
      while (reviewMotion.sliding && scrollY === initial) await new Promise(requestAnimationFrame);
      const interrupted = scrollY;
      window.dispatchEvent(new WheelEvent('wheel', {deltaY: 1}));
      if (reviewMotion.sliding) throw new Error('Jump kept control after wheel input');
      await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      return [initial, interrupted, scrollY];
    }''')
    assert initial < interrupted == after


def test_reference_fades_only_on_open(references):
    page = references
    assert page.evaluate('''() => {
      const link = document.querySelector('.preview-side[data-side=new] [data-cite-key=alpha]');
      link.click();
      const popup = document.getElementById('reference-preview');
      const [animation] = popup.getAnimations();
      link.click();
      return animation?.id === 'reference' && animation.effect.getTiming().duration === 150 &&
        popup.getAnimations()[0] === animation;
    }''')
    page.keyboard.press('Escape')
    assert page.locator('#reference-preview').is_hidden()


def test_visible_translation_fades_on_mode_switch(sentence_report, browser_page):
    page = browser_page
    path = sentence_report.single_html
    html = path.read_text()
    units = json.loads(re.search(r'id="translation-units">(.*?)</script>', html)[1])
    unit = next(u for u in units if u['side'] == 'new')
    saved = {unit['id']: dict(unit, sentences=[{'number': 1, 'html': '示例译文'}])}
    path.write_text(html.replace('id="translation-results">{}', 'id="translation-results">' + json.dumps(saved)))
    page.goto(path.as_uri())
    page.locator('#translation-mode').select_option('original')
    assert page.evaluate('''() => {
      const mode = document.getElementById('translation-mode');
      mode.value = 'bilingual';
      mode.dispatchEvent(new Event('change'));
      return document.getAnimations().some(a => a.id === 'mode' &&
        a.effect.target.matches('.translation-block') && a.effect.getTiming().duration === 180);
    }''')


def test_reduced_motion_keeps_navigation_and_cancels_running_effects(sentence_report, browser_page):
    page = browser_page
    page.goto(sentence_report.html.as_uri())
    page.locator('#next-change').click()
    page.emulate_media(reduced_motion='reduce')
    page.wait_for_function("!document.getAnimations().some(a => a.id === 'change')")
    page.locator('#toggle-changes').click()
    assert page.locator('#changes-side').bounding_box()['x'] == 0
    page.keyboard.press('Escape')
    assert page.locator('#changes-side').is_hidden()
    page.locator('#layout-mode').select_option('compare')
    page.keyboard.press('Alt+ArrowDown')
    assert page.locator('.is-highlighted:visible').count() == 2
    assert not page.evaluate('document.getAnimations().length')
