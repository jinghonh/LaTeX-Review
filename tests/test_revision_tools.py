"""Exercise local consistency checks and private reviewer responses in Chromium."""
import json

import pytest

from latex_review import compare_projects, parse_project, resolve_sources, write_report
from latex_review.local_history import _readonly_html
from test_report_reading import browser_page
from test_review_rounds import generate, manuscript

expect = pytest.importorskip('playwright.sync_api').expect

PAPER = r"""\documentclass{article}
\begin{document}
\begin{abstract}
Accuracy is 95.2\% on held-out data.
\end{abstract}
\section{Methods}
We use a CNN and a graph neural network (GNN). Let $T$ denote the window size.
See Eq.~\eqref{eq:loss}.
\begin{equation}\label{eq:loss}L=x^2\end{equation}
\section{Experiments}
Here $T$ denotes the sample size. A graph neighborhood network (GNN) uses Eq.~\eqref{eq:loss}.

\begin{table}
\caption{Scores}\label{tab:scores}
\begin{tabular}{lc}
Method & Accuracy (\%)\\
Ours & 94.8\\
\end{tabular}
\end{table}

\section{Conclusion}
We report a gain of 4.7\% from smoothing. We refer to Eq.~\ref{eq:loss}.
\end{document}"""
OLD = PAPER.replace('94.8', '95.2').replace('L=x^2', 'L=x').replace(
    r'\section{Conclusion}', 'Smoothing increased performance by 4.7\\%.\n\n\\section{Conclusion}')
COMMENTS = """## Reviewer #1
Comment 1: Why use this model?
Please include the loss function.
2. Discuss data availability.

**审稿人 2**
意见 3：请核对实验数值。
意见 4：补充局限性。"""


@pytest.fixture
def build(tmp_path):
    def make(before=OLD, after=PAPER):
        for side, text in [('base', before), ('current', after)]:
            folder = tmp_path / side
            folder.mkdir(exist_ok=True)
            (folder / 'paper.tex').write_text(text)
        with resolve_sources(entry='paper.tex', old_dir=tmp_path/'base', new_dir=tmp_path/'current') as pair:
            a, b = parse_project(pair.old.expand()), parse_project(pair.new.expand())
            return write_report(a, b, compare_projects(a, b), tmp_path/'out', pdf_converter='', single_file=True)
    return make


def open_tool(page, name):
    page.locator('#report-more>summary').click()
    page.locator('#report-more .open-' + name).click()


def download(page, label):
    with page.expect_download() as file:
        page.get_by_role('button', name=label, exact=True).click()
    return file.value.path().read_text()


def add_comment(page, text):
    page.locator('#comment-source').fill(text)
    page.get_by_role('button', name='确认导入').click()


def test_six_checks_and_direct_evidence_navigation(build, browser_page):
    page = browser_page
    page.goto(build().single_html.as_uri())
    assert not page.locator('.finding').count()
    open_tool(page, 'consistency')
    for category, expected in [
        ('numbers', '95.2% / 94.8%'), ('acronyms', 'CNN'), ('terms', 'GNN'),
        ('symbols', '跨章节'), ('orphan', '4.7%'), ('impact', 'eq:loss · 3 处引用')
    ]:
        page.locator(f'[data-category={category}]').click()
        expect(page.locator('.finding')).to_have_count(1)
        expect(page.locator('.finding')).to_contain_text(expected)
    expect(page.locator('.finding-link')).to_have_count(4)
    page.locator('.finding summary').click()
    page.locator('.finding-link').last.click()
    expect(page.locator('.search-target')).to_contain_text('smoothing')
    page.locator('.revision-return button').first.click()
    expect(page.locator('.finding-link').last).to_be_visible()
    page.locator('[data-category=orphan]').click()
    page.locator('.finding-link').first.click()
    expect(page.locator('#layout-mode')).to_have_value('compare')
    expect(page.locator('.search-target')).to_contain_text('increased performance')
    page.locator('.revision-return button').first.click()
    page.get_by_role('button', name='标为已核对').click()
    page.keyboard.press('Escape')
    page.reload()
    open_tool(page,'consistency')
    page.locator('[aria-label="核对状态"]').select_option('done')
    expect(page.locator('.finding')).to_have_count(1)
    page.get_by_role('button', name='撤销核对').click()
    expect(page.locator('.finding')).to_have_count(0)
    assert '已审阅 0 /' in page.locator('#review-progress').text_content()


def test_no_false_positives_for_defined_terms_or_multirow_table(build, browser_page):
    corrected = PAPER.replace('CNN', 'convolutional neural network (CNN)').replace(
        'graph neighborhood', 'graph neural').replace('the sample size', 'the window size').replace(
        'Ours & 94.8', 'Model B & 95.2\\\\\nOurs & 94.8')
    page = browser_page
    page.goto(build(corrected,corrected).html.as_uri())
    open_tool(page,'consistency')
    expect(page.locator('.finding')).to_have_count(0)
    expect(page.locator('.finding-list')).to_contain_text('未发现')
    page.keyboard.press('Escape')
    open_tool(page,'responses')
    add_comment(page, '1. Need an explanation.')
    page.get_by_role('button', name='＋ 关联修改').click()
    expect(page.locator('.response-picker')).to_contain_text('没有主变更')


def test_stale_reference_and_chinese_symbol_checks(build, browser_page):
    old = PAPER.replace('Let $T$ denote the window size.', '设 $T$ 表示窗口长度。').replace(
        'Here $T$ denotes the sample size.', '令 $T$ 表示样本数量。')
    new = old.replace(r'\label{eq:loss}',r'\label{eq:new}')
    page = browser_page
    page.goto(build(old,new).html.as_uri())
    open_tool(page, 'consistency')
    expect(page.locator('.finding[data-group=orphan]')).to_contain_text('eq:loss')
    expect(page.locator('.finding[data-group=symbols]')).to_contain_text('样本数量')


@pytest.mark.parametrize('width', [390,1280])
def test_link_revisit_complete_and_export(build, browser_page, width):
    page = browser_page
    page.set_viewport_size({'width':width,'height':844})
    page.goto(build().single_html.as_uri())
    page.locator('#category-filter').select_option('figure',force=True)
    open_tool(page,'responses')
    add_comment(page,COMMENTS)
    expect(page.locator('#responses .revision-progress')).to_contain_text('0 / 4')
    expect(page.locator('#response-sheet blockquote')).to_contain_text('Please include')
    page.get_by_role('button', name='标记完成').click()
    expect(page.locator('#responses [role=status]')).to_contain_text('请先填写')
    page.get_by_role('button', name='＋ 关联修改').click()
    search = page.locator('.response-picker input')
    for keyword in ['Methods','Scores']:
        search.fill(keyword)
        expect(page.locator('.response-picker button')).to_have_count(1)
        page.locator('.response-picker button').first.click()
    page.locator('#author-response').fill('We revised the loss and included numerical results.')
    page.get_by_role('button', name='标记完成').click()
    page.locator('.response-jump').first.click()
    expect(page.locator('#category-filter')).to_have_value('all')
    expect(page.locator('#current-change')).to_contain_text('第 1 /')
    page.locator('.revision-return button').first.click()
    expect(page.locator('.response-jump')).to_have_count(2)
    page.locator('#author-response').fill('Here is the updated loss.')
    expect(page.locator('[aria-label="回复状态"]')).to_have_value('review')
    page.get_by_role('button', name='标记完成').click()
    page.reload()
    open_tool(page,'responses')
    expect(page.locator('#author-response')).to_have_value('Here is the updated loss.')
    expect(page.locator('.response-jump')).to_have_count(2)
    page.locator('[aria-label="搜索审稿意见"]').fill('核对')
    expect(page.locator('#response-sheet h3')).to_contain_text('审稿人 2 · Comment 3')
    page.locator('[aria-label="搜索审稿意见"]').fill('')
    page.locator('[aria-label="回复进度"]').select_option('done')
    expect(page.locator('#response-sheet blockquote')).to_contain_text('Why use')
    md = download(page,'导出回复稿')
    for token in ['Draft', '## Reviewer 1', '## 审稿人 2', '### Comment 4', 'Here is the updated loss.',
                  '**Methods**', '**Experiments**', 'paper.tex:', 'Before', 'After', '94.8']:
        assert token in md
    assert page.locator('#response-sheet').evaluate('el=>el.clientWidth>=el.scrollWidth')


def test_private_drafts_and_readonly_history(build, tmp_path, browser_page):
    page = browser_page
    report = build()
    page.goto(report.single_html.as_uri())
    page.wait_for_function('window.reviewAnnotationDeliveryReady===true')
    open_tool(page,'responses')
    add_comment(page,'Reviewer 2\nComment 3: PRIVATE-REVIEWER <img src=x onerror="window.bad=true">')
    expect(page.locator('#responses img')).to_have_count(0)
    page.locator('#author-response').fill('PRIVATE-REPLY')
    page.get_by_role('button',name='标记完成').click()
    md = download(page,'导出回复稿')
    assert 'Draft' not in md and '<img' not in md and 'PRIVATE-REPLY' in md
    page.keyboard.press('Escape')
    page.locator('#reader-tools>summary').click()
    assert 'PRIVATE-REPLY' not in download(page,'导出审阅备份')
    html = page.evaluate('reviewAnnotationDelivery.exportHTML()')
    assert 'PRIVATE-REVIEWER' not in html and 'PRIVATE-REPLY' not in html
    frozen = tmp_path/'snapshot.html'
    frozen.write_text(_readonly_html(report.html.read_text()))
    page.goto(frozen.as_uri())
    expect(page.locator('#responses')).to_have_count(0)
    expect(page.locator('.revision-actions .open-responses')).to_be_hidden()
    open_tool(page,'consistency')
    expect(page.locator('.finding').first).to_be_visible()
    expect(page.locator('.finding-heading button').first).to_be_hidden()


def test_cross_round_links_follow_verified_content_only(generate, browser_page):
    page = browser_page
    one = generate('one',manuscript(1))
    two = generate('two',manuscript(2))
    elsewhere = generate('other',manuscript(2),paper='elsewhere')
    page.goto(one.html.as_uri())
    open_tool(page,'responses')
    add_comment(page,'Reviewer 2 · Comment 3: Please specify the test sites.')
    page.get_by_role('button', name='＋ 关联修改').click()
    for _ in range(2):
        page.locator('.response-picker button').first.click()
    page.locator('#author-response').fill('We now use ten sites.')
    page.get_by_role('button',name='标记完成').click()
    backup = download(page,'导出备份')
    assert len(json.loads(backup)['targets'])==2
    for where in (elsewhere,two):
        page.goto(where.html.as_uri())
        open_tool(page,'responses')
        page.locator('#comment-file').set_input_files(
            dict(name='backup.json', mimeType='application/json', buffer=backup.encode()))
        if where==elsewhere:
            expect(page.locator('#import-count')).to_contain_text('基线不一致')
            expect(page.get_by_role('button',name='确认导入')).to_be_disabled()
            continue
        expect(page.locator('#import-count')).to_contain_text('1 条需重新关联')
        page.get_by_role('button',name='确认导入').click()
        expect(page.locator('.response-jump')).to_have_count(1)
        expect(page.locator('.response-jump')).to_contain_text('multiscale')
        expect(page.locator('.missing-link')).to_contain_text('ten')
        expect(page.locator('[aria-label="回复状态"]')).to_have_value('review')
        page.get_by_role('button',name='标记完成').click()
        expect(page.locator('#responses [role=status]')).to_contain_text('失效')
        page.get_by_role('button',name='移除旧关联').click()
        page.get_by_role('button',name='标记完成').click()
        expect(page.locator('[aria-label="回复状态"]')).to_have_value('done')
        page.get_by_role('button',name='导入意见').click()
        page.locator('#comment-source').fill(backup)
        expect(page.locator('#import-count')).to_contain_text('跳过重复')
        expect(page.get_by_role('button',name='确认导入')).to_be_disabled()


def test_planned_changes_and_manual_comment_lifecycle(build, browser_page):
    page = browser_page
    page.goto(build().single_html.as_uri())
    open_tool(page,'responses')
    page.locator('#new-comment').click()
    page.locator('#response-sheet textarea').fill('Explain the input variables.')
    page.get_by_role('button',name='保存意见').click()
    page.get_by_role('button',name='编辑意见').click()
    page.locator('#response-sheet textarea').fill('Explain the model inputs.')
    page.get_by_role('button',name='保存意见').click()
    page.locator('#author-response').fill('We added the list of variables.')
    page.locator('.response-tasks summary').click()
    page.locator('[aria-label="待补修改"]').fill('PRIVATE-CHECK-APPENDIX')
    page.get_by_role('button',name='添加',exact=True).click()
    page.reload()
    open_tool(page,'responses')
    expect(page.locator('#response-sheet blockquote')).to_contain_text('model inputs')
    page.get_by_role('button',name='标记完成').click()
    expect(page.locator('#responses [role=status]')).to_contain_text('处理待补修改')
    page.locator('.response-tasks input[type=checkbox]').check()
    page.get_by_role('button',name='标记完成').click()
    expect(page.locator('[aria-label="回复状态"]')).to_have_value('done')
    assert 'PRIVATE-CHECK-APPENDIX' in download(page,'导出备份')
    assert 'PRIVATE-CHECK-APPENDIX' not in download(page,'导出回复稿')
    page.get_by_role('button',name='编辑意见').click()
    page.once('dialog',lambda dialog:dialog.accept())
    page.get_by_role('button',name='删除意见').click()
    expect(page.locator('#comment-source')).to_be_visible()


def test_unavailable_storage_and_invalid_import_are_recoverable(build, browser_page):
    page = browser_page
    page.add_init_script('Storage.prototype.setItem=()=>{throw Error("storage full")}')
    page.goto(build().single_html.as_uri())
    open_tool(page,'responses')
    page.locator('#comment-file').set_input_files(
        dict(name='bad.json',mimeType='application/json',buffer=b'{bad}'))
    expect(page.locator('#import-count')).to_contain_text('导入失败')
    expect(page.get_by_role('button',name='确认导入')).to_be_disabled()
    add_comment(page, 'Reviewer 1\n1) Please include the data.')
    page.locator('#author-response').fill('The supplement contains all data.')
    expect(page.locator('#responses [role=status]')).to_contain_text('请导出备份')
    assert 'supplement' in download(page,'导出备份')


def test_concurrent_tabs_do_not_overwrite_responses(build, browser_page):
    page = browser_page
    page.goto(build().single_html.as_uri())
    open_tool(page,'responses')
    add_comment(page, 'What about the test data?')
    other = page.context.new_page()
    other.route('https://**', lambda route:route.abort())
    other.goto(page.url)
    open_tool(other,'responses')
    page.locator('#author-response').fill('Original tab.')
    other.locator('#author-response').fill('Other tab.')
    expect(other.locator('#responses [role=status]')).to_contain_text('其他页面已更新回复')
    assert 'Other tab.' in download(other,'导出备份')
    other.close()
    page.reload()
    open_tool(page,'responses')
    expect(page.locator('#author-response')).to_have_value('Original tab.')
