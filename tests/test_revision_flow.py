"""Revision handoff, private evidence and selective recovery in a real browser."""
import json

import pytest

from latex_review.local_history import _readonly_html
from test_report_reading import browser_page
from test_review_checklist import create_thread
from test_revision_tools import build, PAPER, OLD, add_comment, open_tool, download
from test_review_rounds import generate, manuscript

expect = pytest.importorskip('playwright.sync_api').expect


@pytest.fixture
def page(browser_page):
    errors = []
    browser_page.set_default_timeout(5000)
    browser_page.on("pageerror", lambda error: errors.append(str(error)))
    yield browser_page
    assert not errors


def click(page, label):
    page.get_by_role('button', name=label, exact=True).click()


def upload(page, value):
    page.locator('#project-file').set_input_files(
        dict(name='private.json', mimeType='application/json', buffer=json.dumps(value).encode()))


def wait_ready(page):
    page.wait_for_function('window.reviewAnnotationDeliveryReady === true && !reviewAnnotations.isBusy()')


@pytest.mark.parametrize('width', [390, 1280])
def test_change_to_responses_and_back(page, build, width):
    page.set_viewport_size({'width': width, 'height': 844})
    page.goto(build().single_html.as_uri())
    open_tool(page, 'responses')
    add_comment(page, 'Reviewer 1\n1. Please define the loss.\n2. Explain the method.\n3. No change.')
    click(page, '仅回复，无需修改')
    expect(page.locator('#response-sheet h4 + button')).to_be_disabled()
    scope = page.locator('[aria-label="回复进度"]')
    scope.select_option('needs')
    expect(page.locator('#response-sheet blockquote')).to_contain_text('Explain')
    page.keyboard.press('Escape')
    page.locator('#next-change').click()
    box = page.locator('.inline-change[open] .opinion-links')
    box.locator('button').first.click()
    rows = page.locator('.opinion-row')
    expect(rows.first.locator('.link-toggle')).to_be_disabled()
    for i in [1, 2]:
        rows.nth(i).locator('.link-toggle').click()
    expect(page.locator('#link-opinion [role=status]')).to_contain_text('已关联')
    page.keyboard.press('Escape')
    expect(box.locator('.linked-opinion')).to_have_count(2)
    box.locator('.linked-opinion').first.click()
    expect(page.locator('.response-jump')).to_have_count(1)
    expect(page.locator('#response-sheet blockquote')).to_contain_text('Explain')
    page.locator('.response-jump').click()
    page.locator('.revision-return button').first.click()
    page.locator('.response-links [aria-label^=解除关联]').click()
    page.keyboard.press('Escape')
    expect(box.locator('.linked-opinion')).to_have_count(1)
    page.reload()
    open_tool(page, 'responses')
    scope.select_option('only')
    expect(page.locator('#response-sheet blockquote')).to_contain_text('define the loss')
    assert page.locator('#response-sheet').evaluate('el=>el.clientWidth>=el.scrollWidth')


def test_selection_annotation_finding_and_share_isolation(page, build):
    page.goto(build().single_html.as_uri())
    wait_ready(page)
    open_tool(page, 'responses')
    add_comment(page, 'Reviewer 9\n1. PRIVATE-COMMENT')
    page.keyboard.press('Escape')
    page.evaluate("""() => {
      const u=reviewAnnotations.getContent().units.find(u=>u.kind==='text' && u.text.includes('held-out'));
      const root=document.querySelector(u.selector);
      const range=reviewAnnotations.coordinates(root).range(0,8);
      getSelection().removeAllRanges(); getSelection().addRange(range);
      root.dispatchEvent(new MouseEvent('mouseup',{bubbles:true}));
    }""")
    click(page, '关联审稿意见')
    click(page, '关联')
    click(page, '查看回复')
    expect(page.locator('.response-evidence')).to_contain_text('Accuracy')
    page.locator('.response-evidence button').first.click()
    expect(page.locator('.search-target')).to_contain_text('held-out')
    assert page.evaluate("!CSS.highlights || CSS.highlights.has('response-quote')")
    create_thread(page, 'held-out', 'Check test split')
    page.evaluate('reviewAnnotations.reveal(reviewAnnotations.getSnapshot().threads[0].id)')
    page.locator('.annotation-card .opinion-links button').first.click()
    click(page, '关联')
    click(page, '查看回复')
    expect(page.locator('.response-evidence')).to_contain_text('Check test split')
    page.locator('.response-evidence button').filter(has_text='批注').click()
    expect(page.locator('.annotation-card[open]')).to_be_visible()
    page.locator('.revision-return button').first.click()
    page.keyboard.press('Escape')
    open_tool(page, 'consistency')
    page.locator('[data-category=numbers]').click()
    click(page, '转为待补修改')
    click(page, '添加待补')
    expect(page.locator('.link-toggle')).to_be_disabled()
    click(page, '查看回复')
    expect(page.locator('.response-tasks')).to_contain_text('数值差异')
    click(page, '核对提示')
    expect(page.locator('.finding[data-group=numbers]')).to_contain_text('94.8')
    page.keyboard.press('Escape')
    page.reload()
    wait_ready(page)
    open_tool(page, 'responses')
    expect(page.locator('.response-evidence>div')).to_have_count(2)
    assert 'Check test split' not in download(page, '导出回复稿')
    assert 'PRIVATE-COMMENT' not in page.evaluate('reviewAnnotationDelivery.exportHTML()')


@pytest.mark.parametrize('width', [390, 1280])
def test_round_preview_numeric_recheck_and_retention(page, build, width):
    page.set_viewport_size({'width': width, 'height': 844})
    page.goto(build().single_html.as_uri())
    open_tool(page, 'responses')
    add_comment(page, '1. Update results.')
    click(page, '＋ 关联修改')
    page.locator('.response-picker button').filter(has_text='Scores').click()
    page.locator('#author-response').fill('The new accuracy is 94.8%.')
    click(page, '标记完成')
    page.keyboard.press('Escape')
    page.wait_for_function('localStorage.getItem("latex-review-round-v1:"+reviewRevision.data.rounds.baseline)')
    page.goto(build(OLD, PAPER.replace('94.8','93.2')).html.as_uri())
    open_tool(page, 'responses')
    expect(page.locator('.round-responses')).to_contain_text('依据有变化')
    page.locator('.round-responses summary').click()
    assert not page.evaluate('localStorage.getItem("latex-review-responses-v1:"+reviewRevision.data.fingerprint)')
    click(page, '接续并复核')
    expect(page.locator('[aria-label="回复状态"]')).to_have_value('review')
    expect(page.locator('.missing-link')).to_contain_text('93.2')
    expect(page.locator('.response-warning')).to_contain_text('94.8%')
    click(page, '确认关联本轮修改')
    click(page, '标记完成')
    expect(page.locator('#responses .revision-notice')).to_contain_text('过期数值')
    page.reload()
    open_tool(page, 'responses')
    expect(page.locator('.response-warning')).to_contain_text('93.2')
    click(page, '已核对，保留原回复')
    click(page, '标记完成')
    expect(page.locator('[aria-label="回复状态"]')).to_have_value('done')
    page.locator('#author-response').fill('We obtained 93.2%.')
    expect(page.locator('.response-warning')).not_to_be_visible()
    click(page, '标记完成')
    page.reload()
    open_tool(page, 'responses')
    expect(page.locator('.round-responses')).to_have_count(0)
    expect(page.locator('[aria-label="回复状态"]')).to_have_value('done')
    expect(page.locator('#author-response')).to_have_value('We obtained 93.2%.')


def test_cross_round_unmodified_and_withdrawn(page, generate):
    first, second = (generate('v'+str(i), manuscript(i)) for i in [1, 2])
    page.goto(first.html.as_uri())
    open_tool(page, 'responses')
    add_comment(page, '1. How many models?\n2. What time of day?')
    for i, keyword in enumerate(['multiscale', 'evening']):
        page.locator('#responses nav button').nth(i).click()
        click(page, '＋ 关联修改')
        page.locator('.response-picker button').filter(has_text=keyword).click()
        page.locator('#author-response').fill('See manuscript.')
        click(page, '标记完成')
    page.goto(second.html.as_uri())
    open_tool(page, 'responses')
    expect(page.locator('.round-responses')).to_contain_text('已撤回或未匹配 1')
    expect(page.locator('.round-responses')).to_contain_text('保持有效 1')
    click(page, '接续并复核')
    expect(page.locator('.missing-link')).to_contain_text('evening')
    expect(page.locator('.response-jump')).to_have_count(0)
    page.locator('[aria-label="回复进度"]').select_option('done')
    expect(page.locator('.response-jump')).to_contain_text('multiscale')



def test_project_backup_roundtrip_to_clean_browser(page, build):
    from test_workspace import mark
    url = build().single_html.as_uri()
    page.goto(url)
    wait_ready(page)
    page.locator('#next-change').click()
    page.locator('.inline-change[open] textarea').fill('Private note')
    page.locator('#next-change').focus()
    mark(page, 'Loss function', 'Bookmark note')
    page.locator('#review-next').click()
    create_thread(page, 'held-out', 'Please verify')
    open_tool(page, 'consistency')
    page.locator('[data-category=numbers]').click()
    click(page, '标为已核对')
    page.keyboard.press('Escape')
    open_tool(page, 'responses')
    add_comment(page, '1. Clarify.')
    page.locator('#author-response').fill('Private answer')
    page.keyboard.press('Escape')
    page.locator('#report-more>summary').click()
    page.locator('#open-preferences').click()
    page.locator('#pref-theme').select_option('warm')
    page.keyboard.press('Escape')
    open_tool(page, 'backup')
    page.locator('[data-part=history]').check()
    backup = json.loads(download(page, '导出私人备份'))
    assert 'Private answer' in str(backup) and len(backup['parts']) == 7
    assert len(backup['parts']['annotations']['threads']) == 1
    assert len(backup['parts']['checks']['findings']) == 1
    assert 'Private answer' not in page.evaluate('reviewAnnotationDelivery.exportHTML()')
    with page.context.browser.new_context(viewport={'width': 390, 'height': 844}) as context:
        clean = context.new_page()
        clean.set_default_timeout(5000)
        clean.route('https://**', lambda route: route.abort())
        clean.goto(url)
        wait_ready(clean)
        open_tool(clean, 'backup')
        upload(clean, backup)
        expect(clean.locator('#backup [role=status]')).to_contain_text('尚未写入')
        assert not clean.evaluate('reviewResponses.snapshot().entries.length')
        assert not clean.evaluate('reviewAnnotations.getSnapshot().threads.length')
        clean.locator('#restore-preview details summary').click()
        clean.locator('#restore-preview details input').check()
        click(clean, '确认恢复')
        expect(clean.locator('#backup [role=status]')).to_contain_text('已恢复')
        expect(clean.locator('html')).to_have_attribute('data-theme', 'warm')
        clean.locator('#reading-copies summary').click()
        expect(clean.locator('#reading-copies pre')).to_contain_text('94.8')
        assert clean.locator('.backup-body').evaluate('el=>el.scrollWidth<=el.clientWidth')
        clean.reload()
        wait_ready(clean)
        assert clean.evaluate('reviewAnnotations.getSnapshot().threads[0].messages[0].body') == 'Please verify'
        assert clean.evaluate('reviewRecords.checkedFindings.size') == 1
        assert clean.evaluate('reviewPlaces.bookmarks()[0].note') == 'Bookmark note'
        expect(clean.locator('#review-progress')).to_contain_text('已审阅 1 /')
        expect(clean.locator('.change-card textarea').first).to_have_value('Private note')
        open_tool(clean, 'responses')
        expect(clean.locator('#author-response')).to_have_value('Private answer')


def test_project_backup_validate_before_writes_and_merge_conflicts(page, build):
    page.goto(build().single_html.as_uri())
    wait_ready(page)
    page.locator('#next-change').click()
    page.locator('.inline-change[open] textarea').fill('Local note')
    open_tool(page, 'responses')
    add_comment(page, '1. Test question')
    page.locator('#author-response').fill('Keep this')
    page.keyboard.press('Escape')
    open_tool(page, 'backup')
    value = json.loads(download(page, '导出私人备份'))
    upload(page, value)
    expect(page.locator('#restore-preview button')).to_be_disabled()
    for field, bad, message in [('version', 7, '版本'), ('fingerprint', '0'*64, '不匹配'),
                                ('project','1'*64, '不匹配'), ('baseline','2'*64, '不匹配')]:
        upload(page, {**value, field: bad})
        expect(page.locator('#backup [role=status]')).to_contain_text(message)
        expect(page.locator('#restore-preview button')).to_have_count(0)
    parts = value['parts']
    parts['records']['change-000001']['note'] = 'Backup note'
    parts['replies']['entries'][0]['reply'] = 'Do not replace'
    upload(page,{**value,'parts':{**parts,'bookmarks':[{'id':'other'}]}})
    expect(page.locator('#backup [role=status]')).to_contain_text('书签')
    expect(page.locator('#restore-preview button')).to_have_count(0)
    expect(page.locator('.change-card textarea').first).to_have_value('Local note')
    upload(page, value)
    record = page.locator('.restore-group').filter(has=page.locator('[data-restore=records]'))
    record.locator('summary').click()
    record.locator('details input').check()
    click(page, '确认恢复')
    expect(page.locator('#backup [role=status]')).to_contain_text('已恢复')
    page.reload()
    expect(page.locator('.change-card textarea').first).to_have_value('Backup note')
    open_tool(page, 'responses')
    expect(page.locator('#author-response')).to_have_value('Keep this')


def test_imported_reading_copy_inert_and_readonly_snapshot(page, build, tmp_path):
    report = build()
    page.goto(report.single_html.as_uri())
    wait_ready(page)
    open_tool(page, 'backup')
    value = json.loads(download(page, '导出私人备份'))
    target = page.evaluate("[...reviewRevision.getNodes().keys()].find(id=>id.startsWith('new-paragraph'))")
    payload = '<img src=/missing onerror="window.injected=true"> PRIVATE-COPY'
    value['parts'] = {'translations':[{'id':target,'label':'translation','text':payload}]}
    upload(page, value)
    click(page, '确认恢复')
    expect(page.locator('.recovered-translation')).to_contain_text(payload)
    expect(page.locator('.recovered-translation img')).to_have_count(0)
    assert 'PRIVATE-COPY' not in page.evaluate('reviewAnnotationDelivery.exportHTML()')
    page.reload()
    expect(page.locator('.recovered-translation')).to_contain_text(payload)
    assert not page.evaluate('window.injected')
    frozen = tmp_path/'snapshot.html'
    frozen.write_text(_readonly_html(report.html.read_text()))
    page.goto(frozen.as_uri())
    expect(page.locator('.recovered-translation,#backup,#link-opinion,.opinion-links')).to_have_count(0)
    expect(page.locator('#open-backup')).to_be_hidden()



def test_automatic_preview_and_text_snapshots_in_managed_workbench(page, generate, tmp_path):
    from latex_review import local_client
    from latex_review.identity import identity_hash, paper_identity

    for i in (1, 2):
        report = generate(f'round{i}', manuscript(i))
        identity = paper_identity(tmp_path / 'paper', 'main.tex')
        served = local_client.ensure({**identity, 'kind':'diff', 'directory':str(report.directory),
                                     'port':0, 'config':str(tmp_path/'empty.toml'), 'config_explicit':False,
                                     'cache':str(tmp_path/'cache'), 'configuration_fingerprint':identity_hash({})})
        page.goto(served['url'])
        frame = page.frame_locator('iframe')
        open_tool(frame, 'responses')
        if i == 1:
            add_comment(frame, '1. PRIVATE-QUESTION')
            click(frame, '仅回复，无需修改')
            frame.locator('#author-response').fill('PRIVATE-RESPONSE')
            click(frame, '标记完成')
        else:
            expect(frame.locator('.round-responses')).to_contain_text('保持有效 1')
            click(frame, '接续并复核')
            expect(frame.locator('#author-response')).to_have_value('PRIVATE-RESPONSE')
        frame.locator('#responses .revision-close').click()
    open_tool(frame, 'backup')
    frame.locator('[data-part=history]').check()
    with page.expect_download(timeout=8000) as pending:
        click(frame, '导出私人备份')
    snapshots = json.loads(pending.value.path().read_text())['parts']['history']
    assert any('ten independent' in s['text'] for s in snapshots)
    assert any('twelve independent' in s['text'] for s in snapshots)
    assert 'PRIVATE-' not in str(snapshots) and '<script>' not in str(snapshots)



def test_annotation_conflict_is_protected_while_other_parts_merge(page, build):
    page.goto(build().single_html.as_uri())
    wait_ready(page)
    create_thread(page, 'held-out', 'Original annotation')
    open_tool(page, 'backup')
    value = json.loads(download(page, '导出私人备份'))
    page.keyboard.press('Escape')
    assert page.evaluate("""() => reviewAnnotations.update({
        operation:'reply',thread_id:reviewAnnotations.getSnapshot().threads[0].id,body:'Newer reply',
        author:{name:'Reader',type:'user'},category:'note'})""")
    value['parts']['records']['change-000001'] = {'state':'reviewed', 'note':'Recovered note'}
    open_tool(page, 'backup')
    upload(page, value)
    expect(page.locator('[data-restore=annotations]')).to_be_disabled()
    expect(page.locator('#restore-preview')).to_contain_text('同编号内容不同')
    click(page, '确认恢复')
    expect(page.locator('#backup [role=status]')).to_contain_text('已恢复')
    expect(page.locator('.change-card textarea').first).to_have_value('Recovered note')
    assert page.evaluate('reviewAnnotations.getSnapshot().threads[0].messages.at(-1).body') == 'Newer reply'


def test_legacy_reply_backup_and_ambiguous_match_require_manual_relink(page, generate):
    first, second = (generate('v'+str(i), manuscript(i)) for i in [1, 2])
    page.goto(first.html.as_uri())
    open_tool(page, 'responses')
    add_comment(page, '1. Explain forecasting.')
    click(page, '＋ 关联修改')
    page.locator('.response-picker button').filter(has_text='multiscale').click()
    page.locator('#author-response').fill('The model is multiscale.')
    click(page, '标记完成')
    legacy = json.loads(download(page, '导出备份'))
    del legacy['project']
    for key in ('only','threads','passages','prior','comparisons','confirmed'):
        del legacy['entries'][0][key]
    for ref in legacy['targets'].values():
        ref.pop('after')
        ref['reliable'] = False
    page.goto(second.html.as_uri())
    open_tool(page, 'responses')
    page.locator('#comment-source').fill(json.dumps(legacy))
    click(page, '确认导入')
    expect(page.locator('.response-jump')).to_have_count(0)
    expect(page.locator('.missing-link')).to_contain_text('无法唯一定位')
    expect(page.locator('[aria-label="回复状态"]')).to_have_value('review')
    expect(page.locator('.missing-link button')).to_have_count(1)
    expect(page.locator('#author-response')).to_have_value('The model is multiscale.')
