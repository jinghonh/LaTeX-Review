"""Interactive page/figure/table proofs and private submission checks."""
import json

import pytest

from latex_review import compare_projects, parse_project, resolve_sources, write_report
from latex_review.compilation import CompileStatus
from latex_review.local_history import _readonly_html
from latex_review.visual import _layout_warnings, _png
from test_report_reading import browser_page
from test_revision_flow import upload, wait_ready
from test_revision_tools import build, download, open_tool
from test_review_checklist import create_thread

expect = pytest.importorskip('playwright.sync_api').expect

PAPER = r"""\documentclass{article}
\begin{document}
\section{Evaluation}
TODO private-example. Results are reported on the test set.

\begin{figure}
\includegraphics{plot.png}
\caption{Validation results}\label{fig:scores}
\end{figure}

\begin{table}
\caption{Model scores}\label{tab:comparison}
\begin{tabular}{lrr}
Method & Accuracy (\%) & F1\\
Baseline & 80.0 & 0.720\\
Ours & 94.8 & 0.913\\
\end{tabular}
\end{table}
\end{document}"""


def status(side, result):
    return CompileStatus(side, result, 'pdflatex', 0, None, f'compiled/{side}/compile.log', None, None)


def make_report(root, old='success', new='success'):
    out = root/'out'
    states = (status('old', old), status('new', new))
    rendering = dict(comparable=old == new == 'success', pairs=[], changes={},
                     warnings={'new': ['横向溢出 2 pt · 源码行 5–6'] if new == 'success' else None})
    for i, state in enumerate(states):
        image = _png(32, 16, bytes([255, 0, 255, i*255])*128)
        folder = root/state.side
        folder.mkdir()
        (folder/'plot.png').write_bytes(image)
        text = PAPER if not i else PAPER.replace('94.8', '93.2').replace('0.913', '0.892')
        (folder/'main.tex').write_text(text)
        rendering[state.side] = []
        if state.status == 'success':
            name = 'pages/' + state.side + '/0001.png'
            (out/name).parent.mkdir(parents=True)
            (out/name).write_bytes(image)
            rendering[state.side].append(name)
    with resolve_sources(entry='main.tex', old_dir=root/'old', new_dir=root/'new') as pair:
        a, b = parse_project(pair.old.expand()), parse_project(pair.new.expand())
        diff = compare_projects(a, b)
        if rendering['comparable']:
            rendering['pairs'].append(dict(old=1, new=1, kind='changed', image=None, difference=0.25))
            rendering['changes'][diff.document.changes[0].id] = {
                s: {'page': 1, 'reason': '确定'} for s in ('old', 'new')}
        return write_report(a, b, diff, out, rendering=rendering, statuses=states,
                            single_file=True, pdf_converter='')


def test_log_summaries_are_bounded_and_exclude_raw_source(tmp_path):
    source = status('new', 'success')
    assert _layout_warnings(tmp_path, source) is None
    path = tmp_path/source.log
    path.parent.mkdir(parents=True)
    path.write_text(r"Overfull \hbox (77pt too wide) outside TeX log")
    assert _layout_warnings(tmp_path, source) is None
    path.write_text(r"""--- TeX log ---
Overfull \hbox (2.5pt too wide) in paragraph at lines 7--9 /private/path
Overfull \vbox (1pt too high) private wording
LaTeX Warning: There were undefined citations.
""")
    assert _layout_warnings(tmp_path, source) == ['横向溢出 2.5 pt · 源码行 7–9', '纵向溢出 1 pt', '存在未解析的文献引用']
    assert _layout_warnings(tmp_path, status('new', 'failed')) is None
    path.write_text('--- TeX log ---\n' + 'Overfull \\hbox (9pt too wide) confidential\n'*120)
    assert len(_layout_warnings(tmp_path, source)) == 101


@pytest.mark.parametrize('width', [1280, 390])
def test_proof_modes_table_and_cross_navigation(browser_page, tmp_path, width):
    p = browser_page
    errors = []
    p.on('pageerror', lambda e: errors.append(str(e)))
    p.set_viewport_size(dict(width=width, height=860))
    p.goto(make_report(tmp_path).single_html.as_uri())
    sel = p.locator
    initial = sel('#review-progress').inner_text()
    open_tool(p, 'inspect')
    expect(sel('.proof-links button').first).to_contain_text('修改 #1')
    sel('.proof-links button').first.click()
    expect(sel('.revision-return')).to_be_visible()
    sel('.revision-return button').first.click()
    sel('[data-inspect-group=figure]').click()
    sel('#inspect input[type=search]').fill('fig:scores')
    expect(sel('.proof-surface img')).to_have_count(2)
    for mode in ('wipe', 'overlay'):
        sel('[data-proof-mode='+mode+']').click()
        sel('.proof-controls input').press('ArrowRight')
        expect(sel('.proof-controls input')).to_be_visible()
    sel('[aria-label="对照缩放"]').select_option('150')
    assert sel('.proof-surface').evaluate('e=>e.clientWidth>e.parentElement.clientWidth')
    sel('[data-proof-mode=diff]').click()
    expect(sel('.proof-surface canvas')).to_be_visible()
    expect(sel('.proof-surface')).to_contain_text('25.00%')
    sel('.proof-mark').click()
    sel('[data-inspect-group=table]').click()
    expect(sel('.proof-values')).to_contain_text('-1.6 个百分点')
    expect(sel('.proof-values')).to_contain_text('-0.021')
    sel('.proof-values button').last.click()
    expect(sel('td.proof-active')).to_have_count(2)
    sel('.proof-mark').click()
    sel('[aria-label="对照筛选"]').select_option('todo')
    expect(sel('.proof-area')).to_contain_text('没有匹配')
    assert sel('#inspect').evaluate('e=>e.scrollWidth<=e.clientWidth')
    sel('#inspect .revision-close').click()
    assert sel('#review-progress').inner_text() == initial
    p.reload()
    open_tool(p, 'preflight')
    for group in ('figure', 'table'):
        expect(sel('[data-preflight='+group+']')).to_have_attribute('data-state', 'done')
    expect(sel('[data-preflight=pages]')).to_have_attribute('data-state', 'review')
    assert not errors


@pytest.mark.parametrize('old,new,compile_state', [('skipped', 'success', 'done'), ('success', 'failed', 'action')])
def test_single_side_preview_never_infers_insertions(browser_page, tmp_path, old, new, compile_state):
    p = browser_page
    p.goto(make_report(tmp_path, old, new).single_html.as_uri())
    open_tool(p, 'preflight')
    expect(p.locator('[data-preflight=compile]')).to_have_attribute('data-state', compile_state)
    expect(p.locator('[data-preflight=pages]')).to_have_attribute('data-state', 'unknown')
    p.locator('[data-preflight=pages] button').click()
    expect(p.locator('#inspect nav')).to_contain_text('单侧预览')
    expect(p.locator('.proof-surface img')).to_have_count(1)
    expect(p.locator('[data-proof-mode=diff]')).to_be_disabled()


def test_preflight_export_and_readonly(browser_page, tmp_path):
    p = browser_page
    report = make_report(tmp_path)
    p.goto(report.single_html.as_uri())
    p.wait_for_function("window.reviewAnnotations?.isReady()")
    open_tool(p, 'preflight')
    expect(p.locator('[data-preflight=consistency]')).to_have_attribute('data-state', 'unknown')
    p.locator('[data-preflight=consistency] button').click()
    p.locator('#consistency .revision-close').click()
    open_tool(p, 'preflight')
    expect(p.locator('[data-preflight=consistency]')).not_to_have_attribute('data-state', 'unknown')
    p.locator('[data-preflight=manual-format] input').check()
    p.locator('#preflight [data-filter=action]').click()
    p.locator('[data-preflight=layout] summary').click()
    expect(p.locator('[data-preflight=layout]')).to_contain_text('横向溢出 2 pt')
    exported = download(p, '导出清单')
    assert '[x] 投稿格式与可读性' in exported and '新稿占位文字' in exported and 'private-example' not in exported
    p.locator('#preflight [data-filter=all]').click()
    p.locator('[data-preflight=placeholders] summary').click()
    p.locator('[data-preflight=placeholders] button').first.click()
    expect(p.locator('.revision-return')).to_be_visible()
    p.reload()
    open_tool(p, 'preflight')
    expect(p.locator('[data-preflight=manual-format] input')).to_be_checked()
    p.wait_for_function('window.reviewAnnotationDeliveryReady===true')
    portable = p.evaluate('reviewAnnotationDelivery.exportHTML()')
    assert 'id="preflight"' not in portable and 'id="source-batch"' not in portable
    copy = tmp_path/'share.html'
    copy.write_text(portable)
    p.goto(copy.as_uri())
    expect(p.locator('#inspect')).to_have_count(1)
    expect(p.locator('.change-card button.proof-direct', has_text='打开表格对照')).to_have_count(1)
    frozen = tmp_path/'readonly.html'
    frozen.write_text(_readonly_html(report.single_html.read_text()))
    p.goto(frozen.as_uri())
    expect(p.locator('#open-preflight')).to_be_hidden()
    expect(p.locator('#source-batch')).to_have_count(0)
    open_tool(p, 'inspect')
    expect(p.locator('.proof-mark')).to_have_count(0)


def test_absent_compilation_and_merged_table(build, browser_page):
    p = browser_page
    table = PAPER.replace('Method & Accuracy (\\%) & F1', r'\multicolumn{3}{c}{Results}')
    p.goto(build(table, table.replace('94.8', '96.0')).single_html.as_uri())
    open_tool(p, 'preflight')
    expect(p.locator('[data-preflight=compile]')).to_have_attribute('data-state', 'unknown')
    expect(p.locator('[data-preflight=assets]')).to_have_attribute('data-state', 'action')
    p.locator('#preflight .revision-close').click()
    open_tool(p, 'inspect')
    p.locator('[data-inspect-group=pages]').click()
    expect(p.locator('.proof-area')).to_contain_text('没有可预览')
    p.locator('[data-inspect-group=table]').click()
    expect(p.locator('.proof-grid td[colspan="3"]')).to_have_count(2)
    expect(p.locator('.proof-values button')).to_have_count(0)


def test_static_suggestions_and_checks_backup(browser_page, tmp_path):
    p = browser_page
    url = make_report(tmp_path).single_html.as_uri()
    p.goto(url)
    wait_ready(p)
    create_thread(p, 'TODO', 'PRIVATE-TASK', 'Replace me')
    open_tool(p, 'preflight')
    p.locator('[data-preflight=patch] button').click()
    expect(p.locator('#source-batch')).to_contain_text('仅可查看建议')
    expect(p.locator('#source-batch ins')).to_contain_text('Replace me')
    expect(p.locator('#patch-apply')).to_be_hidden()
    p.keyboard.press('Escape')
    open_tool(p, 'preflight')
    p.locator('[data-preflight=manual-identity] input').check()
    p.locator('[data-preflight=pages] button').click()
    p.locator('.proof-mark').click()
    p.locator('.proof-links button', has_text='返回提交前检查').click()
    expect(p.locator('[data-preflight=pages]')).to_have_attribute('data-state', 'done')
    assert 'PRIVATE-TASK' not in download(p, '导出清单')
    p.keyboard.press('Escape')
    open_tool(p, 'backup')
    backup = json.loads(download(p, '导出私人备份'))
    assert len(backup['parts']['checks']['proofs']) == 2
    with p.context.browser.new_context() as other:
        clean = other.new_page()
        clean.route('https://**', lambda r: r.abort())
        clean.goto(url)
        wait_ready(clean)
        open_tool(clean, 'backup')
        upload(clean, backup)
        clean.get_by_role('button', name='确认恢复').click()
        expect(clean.locator('#backup [role=status]')).to_contain_text('已恢复')
        clean.reload()
        wait_ready(clean)
        open_tool(clean, 'preflight')
        expect(clean.locator('[data-preflight=manual-identity] input')).to_be_checked()
        expect(clean.locator('[data-preflight=pages]')).to_have_attribute('data-state', 'done')
