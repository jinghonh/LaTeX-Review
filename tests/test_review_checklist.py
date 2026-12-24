"""Browser acceptance for the shared checklist, diagnostics and search."""
import pytest

from latex_review import compare_projects, parse_project, resolve_sources, write_report
from latex_review.contract import Diagnostic, SourceLocation
from test_report_reading import browser_page, reading_report
from test_report_annotations_browser import annotated_page
from test_reading_features import reading_page

expect = pytest.importorskip('playwright.sync_api').expect


def group(page, name):
    if page.viewport_size['width'] <= 700:
        page.locator('.checklist-body > select').select_option(name)
    else:
        page.locator(f'[data-group="{name}"]').click()


def count(page, name, n):
    expect(page.locator(f'[data-group="{name}"] span')).to_have_text(str(n))


@pytest.mark.parametrize('width', [390, 1280])
def test_checklist_filters_and_deduplicates_changes(browser_page, reading_report, width):
    page = browser_page
    page.set_viewport_size({'width': width, 'height': 840})
    page.goto(reading_report.single_html.as_uri())
    page.wait_for_function('window.reviewAnnotations?.isReady()')
    page.locator('#next-change').click()
    first = page.evaluate('reviewNavigation.selected()')
    page.locator('#pending-next').click()
    page.locator('#review-next').click()
    page.locator('#reader-tools > summary').click()
    page.locator('#review-filter').select_option('unreviewed')
    page.locator('#open-checklist').click()
    group(page, 'pending')
    count(page, 'pending', 1)
    count(page, 'unreviewed', 6)
    assert page.locator('.task-row').count() == 1
    assert page.locator('#review-checklist').evaluate('(d)=>d.scrollWidth<=d.clientWidth')
    page.locator('.task-row > button').click()
    assert page.evaluate('reviewNavigation.selected()') == first
    expect(page.locator('#review-filter')).to_have_value('all')
    page.locator('#undo-review').click()
    page.locator('#report-more>summary').click()
    page.locator('#report-more .open-checklist').click()
    count(page, 'unreviewed', 7)
    page.keyboard.press('Escape')
    expect(page.locator('#review-checklist')).not_to_be_visible()


def test_diagnostic_positions_evidence_and_reversible_check(tmp_path, browser_page):
    for side, key in [('old', 'prior'), ('new', 'current')]:
        folder = tmp_path / side
        folder.mkdir()
        (folder / 'main.tex').write_text(
            '\\begin{document}\nSee \\ref{' + key + '}.\n\nMore \\ref{' + key + '}.\n\\end{document}')
    uncertain = SourceLocation('main.tex', 2, 2, confidence=.4, uncertainty_reason='来自展开的宏')
    with resolve_sources(entry='main.tex', old_dir=tmp_path/'old', new_dir=tmp_path/'new') as pair:
        old, new = parse_project(pair.old.expand()), parse_project(pair.new.expand())
        result = write_report(old, new, compare_projects(old, new), tmp_path/'out',
                              extra_diagnostics=(Diagnostic('uncertain', 'warning', '<script>bad()</script>',
                                                            source_new=uncertain),), single_file=True)
    page = browser_page
    page.goto(result.single_html.as_uri())
    root = page.locator('.report-supplement .diagnostic-row[data-code="uncertain"]')
    assert '来自展开的宏' in root.text_content()
    assert not root.locator('button,script').count()
    page.locator('#open-checklist').click()
    count(page, 'references', 1)
    count(page, 'issues', 2)
    count(page, 'uncertain', 4)
    count(page, 'all', len(result.document.changes) + 2)
    group(page, 'references')
    expect(page.locator('.task-row .diagnostic-jump')).to_have_count(2)
    page.locator('.task-row summary').click()
    expect(page.locator('.task-row details')).to_contain_text('键：current')
    page.locator('.task-row .diagnostic-jump').last.click()
    expect(page.locator('.search-target')).to_be_visible()
    assert 'More' in page.locator('.search-target').evaluate("e=>e.closest('.review-node').textContent")
    page.locator('#open-checklist').click()
    page.locator('.task-row > button').click()
    count(page, 'references', 0)
    page.reload()
    page.locator('#open-checklist').click()
    count(page, 'issues', 1)
    group(page, 'diagnostics')
    page.get_by_role('button', name='撤销核对').click()
    count(page, 'references', 1)
    page.locator('.task-row').filter(has_text='prior').locator('.diagnostic-jump[data-side=old]').first.click()
    expect(page.locator('#layout-mode')).to_have_value('compare')
    expect(page.locator('[data-side=old] .search-target')).to_be_visible()


def test_search_shortcut_scope_highlights_and_wrap(reading_page, browser_page):
    mode, path = reading_page
    page = browser_page
    page.goto(path.as_uri())
    field = page.locator('#live-search' if mode == 'live' else '#report-search')
    results = page.locator('#live-results' if mode == 'live' else '#search-results')
    page.keyboard.press('Control+k')
    expect(field).to_be_focused()
    page.locator('#search-scope').select_option('new')
    field.fill('a')
    matches = results.locator('button').count()
    assert matches > 1
    assert page.evaluate("CSS.highlights.get('review-search').size") >= matches
    assert results.locator('mark').count() >= matches
    field.press('Enter')
    expect(page.locator('.search-float button').first).to_have_text('1 / ' + str(matches))
    page.keyboard.press('Shift+Enter')
    expect(results.locator('button').last).to_have_attribute('aria-current', 'true')
    page.locator('.search-float button').nth(2).click()
    expect(results.locator('button').first).to_have_attribute('aria-current', 'true')
    page.keyboard.press('Meta+k')
    expect(field).to_be_focused()
    page.locator('#search-scope').select_option('citations')
    field.fill('Parent unique')
    assert results.locator('li').count() == 0
    field.fill('hiddenCitationKey')
    assert results.locator('mark').count() > 0
    if mode != 'live':
        page.locator('#search-scope').select_option('old')
        field.fill('Parent unique')
        field.press('Enter')
        expect(page.locator('[data-side=old] .search-target')).to_be_visible()
    field.fill('')
    assert not page.evaluate("CSS.highlights.has('review-search')")


def create_thread(page, text, body, suggestion=None):
    assert page.evaluate("""async ([text,body,suggestion]) => {
      const api=reviewAnnotations,u=api.getContent().units.find(u=>u.kind==='text' && u.text.includes(text));
      const start=u.text.indexOf(text);
      return api.update({operation:'create',selection:{unit_id:u.id,start,end:start+text.length,quote:text},
        body,author:{type:'user',name:'Reviewer'},category:suggestion?'suggestion':'question',tags:['保留'],
        ...(suggestion?{suggested_replacement:{original_chunk:text,replacement_chunk:suggestion}}:{})});
    }""", [text, body, suggestion])


def check_batch(page, tmp_path):
    page.locator('#open-checklist').click()
    group(page, 'comments')
    count(page, 'comments', 2)
    count(page, 'suggestions', 1)
    page.locator('.checklist-batch input').check()
    expect(page.locator('.task-row input:checked')).to_have_count(2)
    page.locator('#batch-mark').click()
    count(page, 'review', 2)
    page.reload()
    page.wait_for_function('window.reviewAnnotations?.isReady()')
    page.locator('#open-checklist').click()
    count(page, 'review', 2)
    group(page, 'suggestions')
    with page.expect_download() as download:
        page.locator('#export-tasks').click()
    path = tmp_path / 'review.md'
    download.value.save_as(path)
    md = path.read_text()
    assert md.count('First comment') == md.count('Second comment') == 1
    assert '待确认源码建议' in md
    page.locator('.task-row>button').click()
    expect(page.locator('.annotation-suggestion[open]')).to_be_visible()
    page.locator('.annotation-panel-heading button').click()
    page.locator('#open-checklist').click()
    group(page, 'review')
    page.locator('.checklist-batch input').check()
    page.once('dialog', lambda d: d.dismiss())
    page.locator('#batch-resolve').click()
    count(page, 'comments', 2)
    page.once('dialog', lambda d: d.accept())
    page.locator('#batch-resolve').click()
    count(page, 'comments', 0)
    threads = page.evaluate('reviewAnnotations.getSnapshot().threads')
    assert all(t['resolved'] and t['tags'] == ['保留'] for t in threads)
    assert next(m['suggested_replacement']['status'] for t in threads for m in t['messages']
                if m.get('suggested_replacement')) == 'pending'


def test_server_review_and_markdown(annotated_page, tmp_path):
    page = annotated_page
    create_thread(page, 'Stable', 'First comment', 'Updated')
    create_thread(page, 'Second', 'Second comment')
    check_batch(page, tmp_path)
    assert 'Stable' in (tmp_path/'new/main.tex').read_text()


def test_portable_review_and_markdown(reading_report, browser_page, tmp_path):
    page = browser_page
    page.goto(reading_report.single_html.as_uri())
    page.wait_for_function('window.reviewAnnotations?.isReady()')
    texts = page.evaluate("reviewAnnotations.getContent().units.filter(u=>u.kind==='text').slice(0,2).map(u=>u.text.slice(0,4))")
    create_thread(page, texts[0], 'First comment', 'Updated')
    create_thread(page, texts[1], 'Second comment')
    check_batch(page, tmp_path)


def test_review_marks_context_change_without_resolving(annotated_page, tmp_path):
    page = annotated_page
    create_thread(page, 'Stable', 'First comment')
    entry = tmp_path/'new/main.tex'
    entry.write_text(entry.read_text().replace('words with', 'text with'))
    with resolve_sources(entry='main.tex', old_dir=tmp_path/'old', new_dir=tmp_path/'new') as pair:
        old, new = parse_project(pair.old.expand()), parse_project(pair.new.expand())
        write_report(old, new, compare_projects(old, new), tmp_path/'report', pdf_converter='')
    page.reload()
    page.wait_for_function('window.reviewAnnotations?.isReady()')
    page.locator('#open-checklist').click()
    group(page, 'changed')
    count(page, 'changed', 1)
    count(page, 'review', 0)
    page.locator('.task-row>button').click()
    expect(page.locator('.annotation-review[open] del')).to_have_text('words')
    expect(page.locator('.annotation-review[open] ins')).to_have_text('text')
    page.get_by_role('button', name='已修改，待复核').click()
    page.get_by_role('button', name='取消待复核').click()
    expect(page.get_by_role('button', name='已修改，待复核')).to_be_visible()
    thread = page.evaluate('reviewAnnotations.getSnapshot().threads[0]')
    assert thread['tags'] == ['保留'] and not thread['resolved']
