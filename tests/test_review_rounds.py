"""Round-to-round identity, frozen comparisons and the local timeline."""
import json
import re
import shutil

import pytest

from latex_review import compare_projects, local_client, parse_project, resolve_sources, write_report
from latex_review.history_compare import SOURCE_FILE
from latex_review.identity import identity_hash, paper_identity
from latex_review.local_history import History
from latex_review.local_protocol import LocalError
from test_report_reading import browser_page


def manuscript(version):
    def pick(*options):
        return options[version]

    return '\n\n'.join([
        'Most published benchmarks use ' + pick('daily', 'daily', 'hourly', 'hourly') +
        ' measurements. We cover periods of rapid growth and abrupt changes in weather.',
        'Long-range forecasts help operators balance supply and demand. We evaluate a ' +
        pick('single', 'multiscale', 'multiscale', 'multiscale') + ' model for short-term load forecasting.',
        'We evaluate the model on ' + pick('eight', 'ten', 'twelve', 'sixteen') +
        ' independent test sites. We hold out the last month to measure performance on unseen data.',
        'The prediction horizon is fixed at ' + pick('12', '24', '24', '24') +
        ' hours. We report the mean absolute error for each horizon and average the results across sites.',
        'The largest gains occur during the ' + pick('morning', 'evening', 'morning', 'morning') +
        ' peak. These differences are consistent across the sites in the test set.',
    ])


@pytest.fixture
def generate(tmp_path):
    def build(name, after, *, before=None, paper='paper'):
        base, root = tmp_path / 'base', tmp_path / paper
        for directory, text in ((base, before or manuscript(0)), (root, after)):
            directory.mkdir(exist_ok=True)
            (directory / 'main.tex').write_text(
                '\\documentclass{article}\n\\begin{document}\n\\section{Results}\n' + text + '\n\\end{document}')
        with resolve_sources(entry='main.tex', old_dir=base, new_dir=root) as pair:
            old, new = parse_project(pair.old.expand()), parse_project(pair.new.expand())
            return write_report(old, new, compare_projects(old, new), tmp_path / name, pdf_converter='', single_file=True)
    return build


def reader(report):
    return json.loads(re.search(r'id="reader-data">(.*?)</script>', report.html.read_text(), re.S)[1])


def test_carry_only_identical_changes_and_revisit_older_round(generate, browser_page):
    from playwright.sync_api import expect
    page = browser_page
    first, second, third = [generate(f'v{i}', manuscript(i)) for i in (1, 2, 3)]
    page.goto(first.single_html.as_uri())
    page.locator('#next-change').click()
    page.locator('.inline-change[open] textarea').fill('保留本条备注')
    page.locator('#review-next').click()
    page.locator('.inline-change[open] textarea').fill('过期的结论')
    page.locator('#review-next').click()
    page.locator('#pending-next').click()
    page.locator('#review-next').click()
    page.goto(second.html.as_uri())
    expect(page.locator('#review-progress')).to_have_text('已审阅 1 / 4 · 待处理 1')
    expect(page.locator('.round-overview')).to_contain_text('本轮新增 1 · 再次修改 1')
    expect(page.locator('.round-withdrawn li')).to_contain_text('evening')
    expect(page.locator('.change-card[data-round=same] textarea').first).to_have_value('保留本条备注')
    expect(page.locator('.change-card[data-round=revised] textarea')).to_have_value('')
    page.locator('#start-round').click()
    expect(page.locator('#current-change')).to_have_text('本轮变化 1 / 2')
    expect(page.locator('.change-card:not([hidden])')).to_have_count(2)
    page.locator('#review-next').click()
    expect(page.locator('#current-change')).to_have_text('本轮变化 2 / 2')
    page.reload()
    expect(page.locator('#round-filter')).to_have_value('delta')
    expect(page.locator('#review-progress')).to_have_text('已审阅 2 / 4 · 待处理 1')
    page.locator('#report-more summary').first.click()
    page.locator('#quick-round').click()
    expect(page.locator('.change-card:not([hidden])')).to_have_count(4)
    page.goto(first.html.as_uri())
    expect(page.locator('#round-summary')).to_have_count(0)
    page.goto(third.html.as_uri())
    expect(page.locator('.round-overview')).to_contain_text('本轮新增 0 · 再次修改 1')
    expect(page.locator('#review-progress')).to_have_text('已审阅 2 / 4 · 待处理 1')
    page.set_viewport_size({'width': 390, 'height': 844})
    expect(page.locator('#sections-side')).to_be_hidden()
    page.locator('#start-round').click()
    expect(page.locator('#current-change')).to_have_text('本轮变化 1 / 1')
    page.locator('#round-filter').select_option('revised')
    expect(page.locator('.change-card:not([hidden])')).to_have_count(1)
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')


def test_other_paper_or_other_baseline_starts_clean(generate, browser_page):
    from playwright.sync_api import expect
    page = browser_page
    first = generate('first', manuscript(1))
    page.goto(first.html.as_uri())
    page.locator('#next-change').click()
    page.locator('#review-next').click()
    for report in (generate('copy', manuscript(1), paper='elsewhere'),
                   generate('rebased', manuscript(2), before=manuscript(0) + '\n\nA separate baseline.')):
        page.goto(report.html.as_uri())
        expect(page.locator('#round-summary')).to_have_count(0)
        expect(page.locator('#review-progress')).to_contain_text('已审阅 0 /')


def test_duplicate_or_rewritten_additions_are_not_inherited(generate, browser_page):
    from playwright.sync_api import expect
    page = browser_page
    extra = '\n\nNew observations were recorded in winter.'
    first = generate('v1', manuscript(0) + extra)
    changed = generate('v2', manuscript(0) + extra.replace('winter', 'summer'))
    repeated = generate('v3', manuscript(0) + extra * 2)
    page.goto(first.html.as_uri())
    page.locator('#next-change').click()
    page.locator('#review-next').click()
    page.goto(changed.html.as_uri())
    expect(page.locator('.change-card[data-round=revised]')).to_have_count(1)
    expect(page.locator('#review-progress')).to_contain_text('已审阅 0 /')
    page.locator('#next-change').click()
    page.locator('#review-next').click()
    page.goto(repeated.html.as_uri())
    expect(page.locator('.change-card[data-round=uncertain]')).to_have_count(2)
    expect(page.locator('#review-progress')).to_contain_text('已审阅 0 /')


def test_same_filename_changed_graphic_is_a_revision_even_after_disk_cleanup(generate, tmp_path):
    history = History(tmp_path / 'state')
    content = r'\begin{figure}\includegraphics{chart.png}\caption{Growth}\end{figure}'
    for subdir in ['base', 'paper']:
        (tmp_path / subdir).mkdir()
    (tmp_path / 'base/chart.png').write_bytes(b'\x89PNG\r\n\x1a\nold')
    items, versions = [], []
    for name in ('one', 'two'):
        (tmp_path / 'paper/chart.png').write_bytes(b'\x89PNG\r\n\x1a\n' + name.encode())
        report = generate(name, content, before=content)
        items.append(next(iter(reader(report)['rounds']['changes'].values())))
        versions.append(history.capture('paper', report.directory, {}, 'update')['report_id'])
    assert items[0]['anchor'] == items[1]['anchor']
    assert items[0]['content'] != items[1]['content']
    (tmp_path / 'paper/chart.png').unlink()
    result = history.compare_reports(*versions)
    assert result['total'] == 1
    assert '图资源内容变化' in str(result['changes'][0]['details'])


def test_names_are_metadata_and_comparison_uses_private_frozen_input(tmp_path, generate):
    history = History(tmp_path / 'state')
    first, second = [generate(f'v{i}', manuscript(i)) for i in (1, 3)]
    a, b = [history.capture('paper', r.directory, {}, 'update') for r in (first, second)]
    old, new = a['report_id'], b['report_id']
    assert a['changes'] == 4 and b['comparable']
    assert a['reader_fingerprint'] == reader(first)['fingerprint']
    original = history.report_file(old, 'report.html').read_bytes()
    history.rename_report(old, '  导师修改版  ')
    assert History(tmp_path / 'state').reports()[-1]['name'] == '导师修改版'
    assert history.report_file(old, 'report.html').read_bytes() == original
    assert history.rename_report(old, '')['name'] == ''
    with pytest.raises(LocalError):
        history.rename_report(old, 'x'*81)
    with pytest.raises(LocalError):
        history.report_file(old, SOURCE_FILE)
    with pytest.raises(LocalError):
        history.compare_reports(old, old)
    with pytest.raises(LocalError):
        history.compare_reports(old, '../file')
    other = history.capture('other', first.directory, {}, 'update')
    with pytest.raises(LocalError, match='同一篇'):
        history.compare_reports(old, other['report_id'])
    for directory in (first.directory, second.directory, tmp_path / 'paper', tmp_path / 'base'):
        shutil.rmtree(directory)
    result = history.compare_reports(old, new)
    assert result['total'] == 3
    assert 'sixteen' in str(result['changes'])
    assert 'multiscale' not in str(result['changes'])
    assert history.compare_reports(new, old)['added_words'] == result['removed_words']
    (history.snapshots / new / SOURCE_FILE).write_bytes(b'corrupt')
    with pytest.raises(LocalError, match='无法读取'):
        history.compare_reports(old, new)


@pytest.mark.parametrize('missing', [False, True])
def test_missing_or_mismatched_diff_keeps_readable_snapshot(tmp_path, generate, missing):
    history = History(tmp_path / 'state')
    first, second = [generate(f'v{i}', manuscript(i)) for i in (1, 2)]
    good = history.capture('paper', first.directory, {}, 'update')
    diff = second.directory / 'diff.json'
    if missing:
        diff.unlink()
    else:
        shutil.copyfile(first.directory / 'diff.json', diff)
    snapshot = history.capture('paper', second.directory, {}, 'update')
    assert not snapshot['comparable']
    assert history.report_file(snapshot['report_id'], 'report.html').is_file()
    with pytest.raises(LocalError, match='没有保存'):
        history.compare_reports(good['report_id'], snapshot['report_id'])


def test_timeline_in_managed_workbench(tmp_path, generate, browser_page):
    from playwright.sync_api import expect
    page = browser_page
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    for i in (1, 2, 3):
        report = generate(f'v{i}', manuscript(i))
        identity = paper_identity(tmp_path / 'paper', 'main.tex')
        served = local_client.ensure({**identity, 'kind': 'diff', 'directory': str(report.directory),
                                     'port': 0, 'config': str(tmp_path / 'empty.toml'), 'config_explicit': False,
                                     'cache': str(tmp_path / 'cache'), 'configuration_fingerprint': identity_hash({})})
        page.goto(served['url'])
        frame = page.frame_locator('iframe')
        frame.locator('#next-change').click()
        if i == 1:
            frame.locator('#review-next').click()
            expect(frame.locator('#review-progress')).to_contain_text('已审阅 1 / 4')
        else:
            expect(frame.locator('.round-overview')).to_contain_text('沿用已审阅 1')
    page.goto(served['url'].split('/papers/')[0] + '/')
    page.locator('[data-view=reports]').click()
    page.locator('#papers [data-action=timeline]').first.click()
    expect(page.locator('.timeline-row')).to_have_count(3)
    expect(page.locator('.version-progress').first).to_contain_text('已审阅 1 / 4')
    page.locator('#timeline [data-action=name-version]').last.click()
    page.locator('#version-name').fill('导师修改版')
    page.locator('#version-form button[type=submit]').click()
    expect(page.locator('.version-heading').last).to_contain_text('导师修改版')
    page.locator('#version-from').select_option(index=0)
    expect(page.locator('#compare-versions')).to_be_disabled()
    page.locator('#version-from').select_option(index=2)
    page.locator('#compare-versions').click()
    expect(page.locator('.history-change')).to_have_count(3)
    page.locator('#history-search').fill('sixteen')
    expect(page.locator('.history-change')).to_have_count(1)
    page.set_viewport_size({'width': 390, 'height': 844})
    assert page.locator('#timeline').evaluate('el => el.scrollWidth <= el.clientWidth')
    with page.expect_popup() as popup:
        page.locator('.history-change .history-side').last.locator('a').click()
    frozen = popup.value
    expect(frozen.locator('.search-target').first).to_contain_text('sixteen')
    expect(frozen.locator('#round-summary')).to_have_count(0)
    expect(frozen.locator('.history-readonly-banner')).to_be_visible()
    frozen.close()
    page.locator('#swap-versions').click()
    page.locator('#compare-versions').click()
    expect(page.locator('.history-side del').filter(has_text='sixteen')).to_have_count(1)
    page.locator('#history-kind').select_option('removed')
    expect(page.locator('#comparison-list')).to_contain_text('没有匹配')
    page.locator('#back-to-timeline').click()
    page.locator('#timeline [data-action=compare-prior]').first.click()
    expect(page.locator('.history-change')).to_have_count(1)
    assert not errors


def test_all_changes_withdrawn_and_no_new_changes_are_readable(generate, browser_page):
    from playwright.sync_api import expect
    page = browser_page
    first = generate('first', manuscript(1))
    same = generate('space', '\n\n' + manuscript(1))
    reverted = generate('revert', manuscript(0))
    page.goto(first.html.as_uri())
    page.locator('#next-change').click()
    page.locator('#pending-next').click()
    page.goto(same.html.as_uri())
    expect(page.locator('#start-round')).to_be_disabled()
    expect(page.locator('#review-progress')).to_contain_text('待处理 1')
    page.locator('#round-filter').select_option('same')
    page.locator('#report-more summary').first.click()
    page.locator('#quick-round').click()
    expect(page.locator('#round-filter')).to_have_value('all')
    page.goto(reverted.html.as_uri())
    expect(page.locator('#start-round')).to_be_disabled()
    page.locator('.round-withdrawn summary').click()
    expect(page.locator('.round-withdrawn li')).to_have_count(4)
    expect(page.locator('.round-withdrawn li').first).to_contain_text('上轮待处理')
    expect(page.locator('#review-progress')).to_have_text('已审阅 0 / 0 · 待处理 0')


def test_migrates_existing_record_and_keeps_portable_html_clean(generate, browser_page, tmp_path):
    from playwright.sync_api import expect
    page = browser_page
    first = generate('legacy', manuscript(1))
    data = reader(first)
    key = data['rounds']['legacy']
    identifier = first.document.changes[0].id
    record = dict(version=1, fingerprint=key, records={identifier: dict(state='reviewed', note='PRIVATE-ROUND-NOTE')})
    page.add_init_script("localStorage.setItem('latex-review-reader-v1:" + key + "',JSON.stringify(" +
                         json.dumps(record) + "))")
    page.goto(first.single_html.as_uri())
    expect(page.locator('#review-progress')).to_contain_text('已审阅 1 /')
    page.wait_for_function("Object.keys(localStorage).some(k=>k.startsWith('latex-review-round-v1:'))")
    second = generate('next', manuscript(2))
    page.goto(second.single_html.as_uri())
    expect(page.locator('.round-overview')).to_contain_text('沿用已审阅 1')
    page.locator('#start-round').click()
    page.wait_for_function('window.reviewAnnotationDeliveryReady===true')
    html = page.evaluate('reviewAnnotationDelivery.exportHTML()')
    assert 'PRIVATE-ROUND-NOTE' not in html and 'id="round-summary"' not in html
    path = tmp_path / 'export.html'
    path.write_text(html)
    with page.context.browser.new_context() as other:
        reader_page = other.new_page()
        reader_page.route('https://**', lambda r: r.abort())
        reader_page.goto(path.as_uri())
        expect(reader_page.locator('#round-summary')).to_have_count(0)
        expect(reader_page.locator('.change-card .change-review-editor')).to_have_count(4)
        expect(reader_page.locator('#review-progress')).to_have_text('已审阅 0 / 4 · 待处理 0')


def test_existing_snapshot_gets_timeline_counts_without_rewriting_files(generate, tmp_path):
    report = generate('original', manuscript(1))
    history = History(tmp_path / 'state')
    meta = history.capture('paper', report.directory, {}, 'snapshot')
    identifier = meta['report_id']
    frozen = history.report_file(identifier, 'report.html')
    original = frozen.read_bytes()
    for key in ('reader_fingerprint', 'changes', 'comparable', 'baseline'):
        meta.pop(key)
    (history.snapshots / identifier / SOURCE_FILE).unlink()
    with history._db() as db:
        db.execute('UPDATE reports SET data=? WHERE id=?', (json.dumps(meta), identifier))
    row = history.reports()[0]
    assert row['reader_fingerprint'] == reader(report)['fingerprint']
    assert row['changes'] == 4 and not row['comparable']
    assert history.rename_report(identifier, '初稿')['changes'] == 4
    assert frozen.read_bytes() == original
