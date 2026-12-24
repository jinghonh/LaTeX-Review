"""Real browser hand-off, task merge, privacy and offline fallbacks."""
from copy import deepcopy
import json
import pytest

from latex_review.local_history import _readonly_html
from test_report_reading import browser_page
from test_revision_flow import upload, wait_ready
from test_revision_tools import build, open_tool, download
from test_review_checklist import create_thread

expect = pytest.importorskip('playwright.sync_api').expect


def click(page, label):
    page.get_by_role('button', name=label, exact=True).click()


def form(page, title='Verify method', owner='Dr Huang', note='FOR TEAM ONLY'):
    team = page.locator('#team')
    team.get_by_label('任务标题', exact=True).fill(title)
    team.get_by_label('负责人', exact=True).fill(owner)
    team.get_by_label('优先级', exact=True).select_option('high')
    team.get_by_label('截止日期', exact=True).fill('2021-01-10')
    team.get_by_label('关联主变更', exact=True).select_option(index=1)
    team.get_by_label('任务说明与处理结果').fill(note)
    team.get_by_label('我的署名').fill('Lead')
    click(page, '保存任务')
    expect(team.locator('.team-task').first).to_be_visible()


def create(page, **opts):
    click(page, '＋ 新建任务')
    form(page, **opts)


def export(page):
    click(page, '导出与分享')
    result = json.loads(download(page, '导出协作包 JSON'))
    click(page, '← 返回任务')
    return result


def preview(page, *values):
    page.locator('#team input[type=file]').set_input_files([
        dict(name=f'collaborator-{i}.json', mimeType='application/json', buffer=json.dumps(v).encode())
        for i, v in enumerate(values)
    ])


@pytest.fixture(autouse=True)
def monitor(browser_page):
    errors = []
    browser_page.on('pageerror', lambda error: errors.append(str(error)))
    browser_page.set_default_timeout(4600)
    yield
    assert not errors


@pytest.mark.parametrize('width', [390, 1360])
def test_assign_review_filter_share_and_private_backup(browser_page, build, width):
    p = browser_page
    p.set_viewport_size(dict(width=width, height=844))
    p.goto(build().single_html.as_uri())
    wait_ready(p)
    create_thread(p, 'Accuracy', 'NEVER_SHARE_COMMENT')
    original = p.locator('#review-progress').inner_text()
    open_tool(p, 'team')
    create(p, title='<img src=x> Verify numbers')
    create(p, title='Other task', owner='Second', note='NEVER_SHARE_RESULT')
    team = p.locator('#team')
    expect(team.locator('.team-late')).to_have_count(2)
    assert team.evaluate('e=>e.scrollWidth<=e.clientWidth')
    if width == 390:
        team.get_by_label('筛选负责人').select_option(label='Dr Huang · 1')
    else:
        team.locator('nav button').filter(has_text='Dr Huang').click()
    expect(team.locator('.team-task')).to_have_count(1)
    click(p, '提交复核')
    click(p, '导出与分享')
    task = download(p, '导出待办 Markdown · 1')
    assert 'Dr Huang' in task and 'Second' not in task and 'FOR TEAM ONLY' in task
    brief = download(p, '下载分享简报 HTML')
    for private in ('<img', '<script', 'Dr Huang', 'FOR TEAM ONLY', 'NEVER_SHARE', 'Reviewer', 'Lead', 'paper.tex'):
        assert private not in brief
    assert '&lt;img' in brief and '待复核' in brief
    team.get_by_label('包含说明和处理结果').check()
    assert 'FOR TEAM ONLY' in download(p, '下载分享简报 HTML')
    click(p, '← 返回任务')
    click(p, '确认完成')
    expect(team.locator('.team-late')).to_have_count(0)
    team.locator('.team-link').click()
    expect(p.locator('.revision-return')).to_be_visible()
    assert p.locator('#review-progress').inner_text() == original
    p.reload()
    wait_ready(p)
    open_tool(p, 'preflight')
    expect(p.locator('[data-preflight=team]')).to_contain_text('1 / 2 项未完成')
    p.locator('[data-preflight=team] button').click()
    expect(team.locator('[data-located]')).to_contain_text('Other task')
    shared = p.evaluate('reviewAnnotationDelivery.exportHTML()')
    assert 'FOR TEAM ONLY' not in shared and 'Dr Huang' not in shared
    p.keyboard.press('Escape')
    open_tool(p, 'backup')
    private = json.loads(download(p, '导出私人备份'))
    assert len(private['parts']['team']) == 2
    with p.context.browser.new_context() as ctx:
        other = ctx.new_page()
        other.route('https://**', lambda r: r.abort())
        other.goto(p.url)
        wait_ready(other)
        open_tool(other, 'backup')
        upload(other, private)
        click(other, '确认恢复')
        expect(other.locator('#backup [role=status]')).to_contain_text('已恢复')
        other.keyboard.press('Escape')
        open_tool(other, 'team')
        expect(other.locator('.team-task')).to_have_count(2)


def test_multiple_reviewers_conflict_validation_and_merge(browser_page, build):
    p = browser_page
    p.goto(build().single_html.as_uri())
    open_tool(p, 'team')
    create(p)
    baseline = export(p)
    with p.context.browser.new_context() as ctx:
        other = ctx.new_page()
        other.set_default_timeout(5000)
        other.route('https://**', lambda r: r.abort())
        other.goto(p.url)
        open_tool(other, 'team')
        click(other, '导入合并')
        preview(other, baseline)
        click(other, '确认合并')
        click(other, '编辑')
        form(other, owner='Student', note='Added justification')
        click(other, '提交复核')
        create(other, title='Additional experiment', owner='Student')
        changed = export(other)
    click(p, '导入合并')
    preview(p, changed, {**baseline, 'fingerprint': 'other'})
    expect(p.locator('#team [role=status]')).to_contain_text('不匹配')
    assert p.evaluate('reviewTeamData.snapshot().length') == 1
    invalid = deepcopy(changed)
    invalid['tasks'][0]['due'] = '2025-02-31'
    preview(p, invalid)
    expect(p.locator('#team [role=status]')).to_contain_text('格式无效')
    assert p.locator('.team-conflict').count() == 0
    preview(p, baseline, changed, changed)
    expect(p.locator('.team-import>h4')).to_have_text('新增 1 项 · 冲突 1 项 · 重复 3 项')
    assert p.evaluate('reviewTeamData.snapshot().length') == 1
    p.locator('.team-conflict select').first.select_option('manual')
    combined = p.get_by_label('任务说明与处理结果')
    assert 'Added justification' in combined.input_value() and 'FOR TEAM ONLY' in combined.input_value()
    combined.fill('Joint decision')
    click(p, '确认合并')
    expect(p.locator('.team-task')).to_have_count(2)
    expect(p.locator('.team-list')).to_contain_text('Joint decision')
    click(p, '导入合并')
    preview(p, changed)
    p.locator('.team-conflict select').first.select_option('1')
    click(p, '确认合并')
    expect(p.locator('.team-list')).to_contain_text('Added justification')
    assert p.evaluate('reviewTeamData.snapshot().length') == 2


def test_team_rejects_stale_edits_and_readonly(browser_page, build, tmp_path):
    p = browser_page
    report = build()
    p.goto(report.single_html.as_uri())
    open_tool(p, 'team')
    create(p)
    click(p, '编辑')
    other = p.context.new_page()
    other.goto(p.url)
    open_tool(other, 'team')
    click(other, '提交复核')
    expect(p.locator('#team [role=status]')).to_contain_text('另一窗口')
    click(p, '保存任务')
    expect(p.locator('#team [role=status]')).to_contain_text('重新打开')
    p.keyboard.press('Escape')
    open_tool(p, 'team')
    expect(p.locator('.team-task .team-tag')).to_have_text('待复核')
    other.close()
    frozen = tmp_path/'readonly.html'
    frozen.write_text(_readonly_html(report.single_html.read_text()))
    p.goto(frozen.as_uri())
    expect(p.locator('#open-team')).to_be_hidden()
    expect(p.locator('#open-assist')).to_be_hidden()
    assert not p.evaluate('window.reviewTeamData || window.reviewAssist')


def test_bulk_assignment_keeps_notes_private_until_selected(browser_page, build):
    p = browser_page
    p.goto(build().single_html.as_uri())
    p.locator('#next-change').click()
    p.locator('.inline-change[open] textarea').fill('PRIVATE-BULK-NOTE')
    p.locator('#review-next').click()
    original = p.locator('#review-progress').inner_text()
    open_tool(p, 'team')
    click(p, '批量分配')
    p.get_by_label('批量负责人').fill('Editor')
    click(p, '全选当前结果')
    p.get_by_label('搜索待分配修改').fill('not-matching-any-change')
    expect(p.get_by_role('button', name='创建任务')).to_be_disabled()
    p.get_by_label('搜索待分配修改').fill('')
    click(p, '创建任务')
    package = export(p)
    assert 'PRIVATE-BULK-NOTE' not in str(package)
    assert len(package['tasks']) == p.locator('.change-card').count()
    click(p, '批量分配')
    p.get_by_label('批量负责人').fill('Coauthor')
    p.get_by_label('按审阅进度筛选').select_option('reviewed')
    click(p, '全选当前结果')
    p.locator('.team-share-check input').check()
    expect(p.locator('.team-picks')).to_contain_text('PRIVATE-BULK-NOTE')
    click(p, '创建任务')
    p.locator('#team nav button', has_text='Coauthor').click()
    selected = export(p)['tasks']
    assert len(selected) == 1 and selected[0]['state'] == 'review'
    assert selected[0]['note'] == 'PRIVATE-BULK-NOTE'
    assert p.locator('#review-progress').inner_text() == original


def test_assignment_from_annotation_and_workspace(browser_page, build):
    p = browser_page
    p.goto(build().single_html.as_uri())
    wait_ready(p)
    create_thread(p, 'held-out', 'PRIVATE-THREAD')
    p.evaluate('reviewAnnotations.reveal(reviewAnnotations.getSnapshot().threads[0].id)')
    p.locator('.annotation-card:visible .annotation-card-actions button', has_text='分配任务').first.click()
    click(p, '保存任务')
    tasks = export(p)
    assert tasks['tasks'][0]['thread'] and 'PRIVATE-THREAD' not in str(tasks)
    p.keyboard.press('Escape')
    p.locator('#toggle-workspace').click()
    p.locator('[data-queue=team]').click()
    p.locator('.desk-group:has([data-queue=team]) .desk-mini').last.click()
    p.locator('#team .team-link').click()
    expect(p.locator('.revision-return')).to_be_visible()
