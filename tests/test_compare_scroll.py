"""双稿在固定阅读区切换节点对齐、共享滚动与独立滚动。"""
import pytest

from latex_review import compare_projects, parse_project, resolve_sources, write_report
from test_report_reading import browser_page
from test_translation import _content_report


@pytest.fixture
def long_comparison(tmp_path):
    for side in ('old', 'new'):
        source = tmp_path / side
        source.mkdir()
        sections = []
        for section in ('Introduction', 'Results', 'Conclusion'):
            paragraphs = [f'The {side} {section} paragraph {index}. ' +
                          'The model predicts the boundary from its observation history. ' * 20
                          for index in range(4)]
            if side == 'old':
                paragraphs.insert(0, 'Additional context in the old paper. ' * 30)
            sections.append('\\section{' + section + '}\n' + '\n\n'.join(paragraphs))
        (source / 'main.tex').write_text(
            '\\documentclass{article}\n\\begin{document}\n' + '\n'.join(sections) +
            '\n\\end{document}', encoding='utf-8')
    with resolve_sources(entry='main.tex', old_dir=tmp_path / 'old', new_dir=tmp_path / 'new') as pair:
        old, new = parse_project(pair.old.expand()), parse_project(pair.new.expand())
        return write_report(old, new, compare_projects(old, new), tmp_path / 'report', pdf_converter='', single_file=True)


def settle(page):
    page.wait_for_timeout(200)


def position(page):
    return page.evaluate('''() => ({window: scrollY, shared: document.querySelector('main').scrollTop,
      panels: [...document.querySelectorAll('.preview-side')]
      .map(p => ({scroll: p.scrollTop, top: p.getBoundingClientRect().top}))})''')


@pytest.mark.parametrize('pointer', ['old', 'gap', 'new'])
def test_sync_wheel_scrolls_reading_area_everywhere(long_comparison, browser_page, pointer):
    page = browser_page
    page.goto(long_comparison.html.as_uri())
    page.locator('#layout-mode').select_option('compare')
    page.locator('#scroll-mode').select_option('shared')
    settle(page)
    assert page.locator('main').evaluate('p => getComputedStyle(p).overflowY') == 'auto'
    assert page.locator('.report-header').is_hidden()
    assert all(not item.is_visible() for item in page.locator('.report-supplement').all())
    old = page.locator('.preview-side[data-side="old"]').bounding_box()
    new = page.locator('.preview-side[data-side="new"]').bounding_box()
    x = {'old': old['x'] + old['width'] / 2,
         'gap': (old['x'] + old['width'] + new['x']) / 2,
         'new': new['x'] + new['width'] / 2}[pointer]
    before = position(page)
    page.mouse.move(x, 400)
    page.mouse.wheel(0, 240)
    page.wait_for_function('(y) => document.querySelector("main").scrollTop > y + 100', arg=before['shared'])
    settle(page)
    after = position(page)
    delta = after['shared'] - before['shared']
    assert after['window'] == before['window'] == 0
    for index in range(2):
        assert after['panels'][index]['scroll'] == 0
        assert abs(before['panels'][index]['top'] - after['panels'][index]['top'] - delta) < 2

    page.locator('#scroll-mode').select_option('independent')
    page.locator('.preview-side[data-side="new"]').evaluate('p => p.scrollTop = 300')
    settle(page)
    before = position(page)
    new = page.locator('.preview-side[data-side="new"]').bounding_box()
    toolbar = page.locator('.report-controls').bounding_box()
    page.mouse.move(new['x'] + new['width'] / 2, max(new['y'], toolbar['y'] + toolbar['height']) + 80)
    page.mouse.wheel(0, 180)
    page.wait_for_function('''(value) => document.querySelector('.preview-side[data-side="new"]').scrollTop > value + 50''',
                           arg=before['panels'][1]['scroll'])
    after = position(page)
    assert abs(after['window'] - before['window']) < 2
    assert after['panels'][0]['scroll'] == before['panels'][0]['scroll']
    assert page.locator('.report-header').is_hidden()


def assert_visible_below_toolbar(page, locator):
    bounds = locator.bounding_box()
    bar = page.locator('.report-controls').bounding_box()
    assert bounds['y'] >= bar['y'] + bar['height'] - 2
    assert bounds['y'] < 850


def test_sync_navigation_and_reload_use_shared_scroll(long_comparison, browser_page):
    page = browser_page
    page.goto(long_comparison.html.as_uri())
    page.locator('#layout-mode').select_option('compare')
    page.locator('#scroll-mode').select_option('shared')
    settle(page)
    page.locator('#toggle-changes').click()
    page.locator('.change-card .change-jump[data-new]:not([data-new=""])').last.click()
    page.wait_for_function('!reviewMotion.sliding')
    settle(page)
    assert_visible_below_toolbar(page, page.locator('.preview-side[data-side="new"] .is-highlighted').first)
    page.locator('#toggle-sections').click()
    page.locator('.section-jump').filter(has_text='Results').click()
    page.wait_for_function('!reviewMotion.sliding')
    settle(page)
    assert_visible_below_toolbar(page, page.locator('.preview-side[data-side="new"] h2').filter(has_text='Results'))
    assert all(p['scroll'] == 0 for p in position(page)['panels'])
    page.locator('.preview-side[data-side="new"] h2').filter(has_text='Conclusion').evaluate(
        'heading => heading.scrollIntoView({block: "start"})')
    settle(page)
    assert page.locator('.section-jump[aria-current="location"]').inner_text().startswith('3 Conclusion')
    page.evaluate('document.querySelector("main").scrollTop += 240')
    page.wait_for_timeout(350)
    before = position(page)
    page.reload()
    settle(page)
    assert page.locator('#scroll-mode').input_value() == 'shared'
    assert abs(position(page)['shared'] - before['shared']) < 3
    assert position(page)['window'] == 0
    assert page.locator('.preview-side[data-side="new"]').evaluate('p => getComputedStyle(p).overflowY') == 'visible'
    page.locator('main').evaluate('p => p.scrollTop = p.scrollHeight')
    settle(page)
    page.mouse.move(800, 500)
    page.mouse.wheel(0, 500)
    settle(page)
    assert position(page)['window'] == 0
    assert all(not item.is_visible() for item in page.locator('.report-supplement').all())
    page.locator('#layout-mode').select_option('reading')
    assert page.locator('.report-header').is_visible()
    assert page.locator('.report-supplement').first.is_visible()


@pytest.mark.parametrize('target', ['.node-paragraph', '.node-paragraph:visible'], ids=['initial', 'scrolled'])
def test_shared_scroll_resize_keeps_reading_position(long_comparison, browser_page, target):
    page = browser_page
    page.goto(long_comparison.html.as_uri())
    page.locator('#layout-mode').select_option('compare')
    page.locator('#scroll-mode').select_option('shared')
    settle(page)
    # The unfiltered selector can pick a hidden copy inside an inline diff.
    page.locator(f'.preview-side[data-side="new"] {target}').nth(5).evaluate(
        'p => p.scrollIntoView({block: "center"})')
    settle(page)
    if target.endswith(':visible'):
        assert position(page)['shared'] > 0
    # Capture the same character used by the reading-position helper.
    page.evaluate('''() => {
      const main = document.querySelector('main'), paper = document.querySelector('.preview-side[data-side="new"]');
      const r = main.getBoundingClientRect(), p = paper.getBoundingClientRect();
      const y = r.top + r.height * .35, x = p.left + p.width * .4;
      const caret = document.caretPositionFromPoint(x, y);
      const range = document.createRange(); range.setStart(caret.offsetNode, caret.offset);
      range.setEnd(caret.offsetNode, caret.offset + 1);
      window.testRange = range;
      window.testRatio = (range.getBoundingClientRect().top - r.top) / r.height;
    }''')
    for width in (1500, 1024):
        page.set_viewport_size({'width': width, 'height': 900})
        settle(page)
        error = page.evaluate('''() => {
          const r = document.querySelector('main').getBoundingClientRect();
          return Math.abs(testRange.getBoundingClientRect().top - r.top - r.height * testRatio);
        }''')
        # Reflow must keep the same text line, allowing sub-line rounding.
        line_height = page.evaluate('parseFloat(getComputedStyle(testRange.startContainer.parentElement).lineHeight)')
        assert error < line_height / 2
    page.locator('#layout-mode').select_option('reading')
    assert page.locator('.report-header').is_visible()


def test_alignment_switches_driver_and_restores_position(tmp_path, browser_page):
    common = [f'Paragraph {n}. ' + 'A long observation of the system. ' * 20 for n in range(9)]
    original = common[:3] + ['Removed material. ' * 50] + common[3:]
    report = _content_report(tmp_path, '\n\n'.join(original), '\n\n'.join(common))
    page = browser_page
    page.set_viewport_size({'width': 960, 'height': 800})
    page.goto(report.html.as_uri())
    mode = page.get_by_role('combobox', name='滚动方式')
    assert not mode.count()
    page.locator('#layout-mode').select_option('compare')
    assert mode.input_value() == 'aligned'
    assert mode.locator('option').all_text_contents() == ['独立滚动', '共享滚动', '节点对齐']
    old, new = [page.locator(f'.preview-side[data-side="{side}"]') for side in ('old', 'new')]

    def center(panel, text):
        return panel.locator('.node-paragraph').filter(has_text=text).evaluate('''node => {
          const panel = node.closest('.preview-side'), rect = node.getBoundingClientRect();
          return rect.top + rect.height / 2 - panel.getBoundingClientRect().top - panel.clientHeight / 2;
        }''')

    def wheel(panel, delta):
        panel.hover()
        page.mouse.wheel(0, delta)
        settle(page)

    settle(page)
    wheel(new, center(new, 'Paragraph 5.'))
    assert abs(center(new, 'Paragraph 5.')) < 3
    assert abs(center(old, 'Paragraph 5.')) < 3
    assert old.evaluate('p => p.scrollTop') > new.evaluate('p => p.scrollTop') + 200
    mode.select_option('independent')
    wheel(old, center(old, 'Paragraph 7.'))
    assert abs(center(new, 'Paragraph 5.')) < 3
    mode.select_option('aligned')
    settle(page)
    assert abs(center(old, 'Paragraph 7.')) < 3
    assert abs(center(new, 'Paragraph 7.')) < 3
    wheel(old, -80)
    assert abs(center(new, 'Paragraph 7.') - 80) < 3
    page.reload()
    settle(page)
    assert mode.input_value() == 'aligned'
    assert all(abs(center(p, 'Paragraph 7.') - 80) < 3 for p in (old, new))

    # Only the old side has a target. Alignment must not undo the jump or its restoration.
    page.locator('#next-change').click()
    settle(page)
    saved = position(page)['panels']
    assert saved[0]['scroll'] < saved[1]['scroll']
    assert abs(center(new, 'Paragraph 7.') - 80) < 3
    page.reload()
    settle(page)
    for before, after in zip(saved, position(page)['panels']):
        assert abs(before['scroll'] - after['scroll']) < 3
    wheel(new, center(new, 'Paragraph 5.'))
    assert abs(center(old, 'Paragraph 5.')) < 3

    wheel(old, center(old, 'Removed material.'))
    before = new.evaluate('p => p.scrollTop')
    wheel(old, 150)
    assert 0 < new.evaluate('p => p.scrollTop') - before < 50


def test_alignment_without_pairs_leaves_other_side_in_place(tmp_path, browser_page):
    old = '\n\n'.join(f'Site {i}. ' + 'Earlier observations. ' * 8 for i in range(16))
    new = '\n\n'.join(r'\section{Site ' + str(i) + '}' for i in range(45))
    page = browser_page
    page.goto(_content_report(tmp_path, old, new).html.as_uri())
    page.locator('#layout-mode').select_option('compare')
    settle(page)
    assert not page.evaluate('window.reviewNodePairs.length')
    assert page.locator('.change-jump:not([data-old=""]):not([data-new=""])').count() == 0
    page.locator('.preview-side[data-side="old"]').hover()
    page.mouse.wheel(0, 290)
    settle(page)
    old_panel, new_panel = position(page)['panels']
    assert old_panel['scroll'] > 0 and new_panel['scroll'] == 0


def test_stacked_scroll_temporarily_shares_until_user_changes_mode(long_comparison, browser_page):
    page = browser_page
    page.goto(long_comparison.single_html.as_uri())
    page.locator('#layout-mode').select_option('compare')
    mode = page.locator('#scroll-mode')

    def assert_stacked():
        old, new = [p.bounding_box() for p in page.locator('.preview-side').all()]
        assert old['y'] + old['height'] <= new['y']
        assert mode.input_value() == 'shared'
        assert mode.locator('option').all_text_contents() == ['独立滚动', '共享滚动']

    for width in (390, 960, 390):
        page.set_viewport_size({'width': width, 'height': 850})
        settle(page)
        if width == 390:
            assert_stacked()
        else:
            assert mode.input_value() == 'aligned'
        assert not page.evaluate('document.documentElement.scrollWidth > innerWidth')
    page.reload()
    settle(page)
    assert mode.input_value() == 'shared'
    mode.select_option('independent')
    page.set_viewport_size({'width': 1280, 'height': 900})
    settle(page)
    assert mode.input_value() == 'independent'
    mode.select_option('aligned')
    if not page.locator('#sections-side').is_visible():
        page.locator('#toggle-sections').click()
    page.locator('.annotation-overview > summary').click()
    settle(page)
    assert_stacked()
    page.locator('.annotation-panel-heading button').click()
    settle(page)
    assert mode.input_value() == 'aligned'


@pytest.mark.parametrize('sync,expected', [(True, 'shared'), (False, 'independent')])
def test_old_scroll_preference(tmp_path, browser_page, sync, expected):
    page = browser_page
    # Seed before the reader loads. A loaded reader saves its own settings on pagehide.
    path = _content_report(tmp_path, 'Old text.', 'New text.').html
    page.goto(path.as_uri())
    fingerprint = page.evaluate("JSON.parse(document.getElementById('reader-data').textContent).fingerprint")
    page.goto(path.with_name('diff.json').as_uri())
    page.evaluate('''([fingerprint, sync]) => {
      localStorage.setItem('latex-review-reader-v1:' + fingerprint, JSON.stringify({
        version: 1, fingerprint, records: {}, ui: {'layout-mode': 'compare', sync}
      }));
    }''', [fingerprint, sync])
    page.goto(path.as_uri())
    assert page.locator('#layout-mode').input_value() == 'compare'
    assert page.locator('#scroll-mode').input_value() == expected
    page.locator('#scroll-mode').select_option('aligned')
    page.reload()
    assert page.locator('#scroll-mode').input_value() == 'aligned'
