"""引用浮框在持续预览、双稿报告中的交互。"""
import pytest
expect = pytest.importorskip('playwright.sync_api').expect

from latex_review import compare_projects, parse_project, resolve_sources, write_report
from latex_review.contract import ComparisonSource
from latex_review.live import build
from latex_review.sources import ProjectSource
from test_report_reading import browser_page


@pytest.fixture(params=['report', 'live'])
def references(request, tmp_path, browser_page):
    for side in ('old', 'new'):
        root = tmp_path / side
        root.mkdir()
        (root / 'main.tex').write_text(r'''\documentclass{article}
\begin{document}
See \cite{alpha,beta,missing} and \ref{sec:target}, \eqref{eq:target}, \ref{absent}, \ref{fig:result} and \ref{tab:sample}.

''' + ('Filler text. ' * 300) + r'''

\section{Target heading}\label{sec:target}
First paragraph with \cite{alpha}.

Second paragraph.
\begin{equation}\label{eq:target}x+12=30\end{equation}
\begin{figure}\caption{Result chart}\label{fig:result}\end{figure}
\begin{table}\caption{Sample data}\label{tab:sample}
\begin{tabular}{cc}One&Two\\\end{tabular}
\end{table}
\bibliography{refs}
\end{document}''')
        (root / 'refs.bib').write_text(
            '@article{alpha, title={' + side + ' paper}, author={Author}, year={1999}}\n'
            '@article{beta, title={Other paper}}\n'
            '@article{unused, title={Private title}}')
    output = tmp_path / 'report'
    if request.param == 'live':
        output.mkdir()
        build(ProjectSource('new', tmp_path / 'new', 'main.tex',
                            ComparisonSource('directory', str(tmp_path / 'new'))), output)
    else:
        with resolve_sources(entry='main.tex', old_dir=tmp_path / 'old', new_dir=tmp_path / 'new') as pair:
            old, new = parse_project(pair.old.expand()), parse_project(pair.new.expand())
            write_report(old, new, compare_projects(old, new), output, pdf_converter='', single_file=True)
    path = output / ('report-single.html' if request.param == 'report' else 'report.html')
    assert 'Private title' not in path.read_text()
    browser_page.goto(path.as_uri())
    return browser_page


def test_hover_pin_switch_and_leave(references):
    page = references
    panel = page.locator('.preview-side[data-side=new]')
    popup = page.locator('#reference-preview')
    alpha = panel.locator('[data-cite-key=alpha]').first
    beta = panel.locator('[data-cite-key=beta]')
    alpha.hover()
    expect(popup).to_contain_text('new paper')
    expect(popup).to_contain_text('Author · 1999')
    popup.hover()
    page.wait_for_timeout(250)
    expect(popup).to_be_visible()
    beta.hover()
    expect(popup).to_contain_text('Other paper')
    page.mouse.move(1, 1)
    expect(popup).to_be_hidden()
    alpha.click()
    beta.hover()
    page.wait_for_timeout(300)
    expect(popup).to_contain_text('new paper')
    beta.click()
    expect(popup).to_contain_text('Other paper')
    popup.locator('strong').click()
    expect(popup).to_be_visible()
    panel.locator('[data-cite-key=missing]').click()
    expect(popup).to_contain_text('未找到对应文献')
    expect(popup.locator('button')).to_be_hidden()
    panel.locator('[data-ref-key=absent]').click()
    expect(popup).to_contain_text('未找到引用目标')
    panel.get_by_text('Filler text.', exact=False).first.click(position={'x': 5, 'y': 10})
    expect(popup).to_be_hidden()
    if page.locator('#layout-mode').count():
        page.locator('#layout-mode').select_option('compare')
        page.locator('.preview-side[data-side=old] [data-cite-key=alpha]').first.click()
        expect(popup).to_contain_text('old paper')


def test_cross_reference_navigation(references):
    page = references
    panel = page.locator('.preview-side[data-side=new]')
    popup = page.locator('#reference-preview')
    link = panel.locator('[data-ref-key="sec:target"]')
    panel.locator('[data-ref-key="fig:result"]').click()
    expect(popup.locator('figcaption')).to_contain_text('Result chart')
    panel.locator('[data-ref-key="tab:sample"]').click()
    expect(popup.locator('.table-caption')).to_contain_text('Sample data')
    expect(popup.locator('td')).to_have_text(['One', 'Two'])
    link.click()
    expect(popup).to_contain_text('Target heading')
    expect(popup).to_contain_text('First paragraph')
    expect(popup).not_to_contain_text('Second paragraph')
    assert not popup.locator('[id],a,[data-cite-key],[data-node-id]').count()
    expect(link).to_be_in_viewport()
    page.keyboard.press('Escape')
    expect(popup).to_be_hidden()
    page.keyboard.press('Tab')
    expect(popup).to_contain_text('x+12=30')
    page.keyboard.press('Enter')
    page.mouse.move(1, 1)
    expect(popup).to_be_visible()
    page.evaluate('window.scrollTo(0, document.body.scrollHeight)')
    expect(popup).to_be_hidden()
    link.click()
    popup.locator('button').click()
    expect(panel.locator('.node-section > h2')).to_be_in_viewport()
    expect(popup).to_be_hidden()
    panel.locator('[data-cite-key=beta]').click()
    popup.locator('button').click()
    expect(panel.locator('[data-bib-key=beta]')).to_be_focused()


def test_touch_preview_and_reveal_filtered_bibitem(tmp_path, isolated_browser):
    for side in ('old', 'new'):
        root = tmp_path / side
        root.mkdir()
        (root / 'main.tex').write_text(r'''\documentclass{article}
\begin{document}
''' + side + r''' citation \cite{book}.

Some context.

More content.
\begin{thebibliography}{9}
\bibitem{book} A handwritten reference with a long title for small screens.
\end{thebibliography}
\end{document}''')
    with resolve_sources(entry='main.tex', old_dir=tmp_path / 'old', new_dir=tmp_path / 'new') as pair:
        old, new = parse_project(pair.old.expand()), parse_project(pair.new.expand())
        report = write_report(old, new, compare_projects(old, new), tmp_path / 'report', pdf_converter='')
    page = isolated_browser.new_page(viewport={'width': 390, 'height': 844}, has_touch=True)
    page.route('https://**', lambda route: route.abort())
    page.goto(report.html.as_uri())
    page.locator('#reading-mode').select_option('context')
    panel = page.locator('.preview-side[data-side=new]')
    entry = panel.locator('.node-bibliography_entry')
    expect(entry).to_be_hidden()
    panel.locator('[data-cite-key=book][aria-controls="reference-preview"]').tap()
    popup = page.locator('#reference-preview')
    expect(popup).to_contain_text('A handwritten reference')
    expect(popup).to_be_in_viewport(ratio=1)
    expect(entry).to_be_hidden()
    popup.locator('button').tap()
    expect(entry).to_be_in_viewport()
    expect(popup).to_be_hidden()
    expect(page.locator('#reading-mode')).to_have_value('context')
