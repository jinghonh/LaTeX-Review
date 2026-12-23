"""引用浮框在持续预览、双稿报告中的交互。"""
import pytest
import struct
import zlib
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
\begin{equation}\label{eq:target}''' + ' + '.join(f'x_{{{i}}}^{{2}}' for i in range(1,25)) + r'''=y\end{equation}
\begin{figure}\caption{Result chart}\label{fig:result}\end{figure}
\begin{table}\caption{Sample data}\label{tab:sample}
\begin{tabular}{cccccccccccc}One&Two&Three&Four&Five&Six&Seven&Eight&Nine&Ten&Eleven&Twelve\\\end{tabular}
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
    # The popup may overlap the first line. Click exposed text in this same
    # paragraph without making Playwright scroll its top behind the sticky bar.
    point = panel.locator('p').filter(has_text='Filler text.').first.evaluate('''p=>{
        const rect=p.getBoundingClientRect();
        for(let y=Math.max(0,rect.top)+10;y<Math.min(innerHeight,rect.bottom);y+=20){
          for(let x=rect.left+8;x<rect.right;x+=30)
            if(p.contains(document.elementFromPoint(x,y)))return [x,y];
        }
    }''')
    assert point, 'the popup must leave surrounding prose accessible'
    page.mouse.click(*point)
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
    expect(popup.locator('td').first).to_have_text('One')
    expect(popup.locator('td').nth(11)).to_have_text('Twelve')
    assert popup.evaluate('e => e.scrollWidth <= e.clientWidth')
    assert popup.locator('.node-table').evaluate('e => e.scrollWidth <= e.clientWidth')
    link.click()
    expect(popup).to_contain_text('Target heading')
    expect(popup).to_contain_text('First paragraph')
    expect(popup).not_to_contain_text('Second paragraph')
    assert not popup.locator('[id],a,[data-cite-key],[data-node-id]').count()
    expect(link).to_be_in_viewport()
    page.keyboard.press('Escape')
    expect(popup).to_be_hidden()
    page.keyboard.press('Tab')
    expect(popup).to_contain_text('x_{1}')
    assert popup.evaluate('e => e.scrollWidth <= e.clientWidth')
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


def _write_solid_png(path, width=1600, height=1100):
    """Write a large valid PNG without adding an image dependency to tests."""
    row = b'\x00' + b'\x70\xb0\x80' * width
    raw = zlib.compress(row * height, 9)

    def chunk(kind, value):
        return (struct.pack('>I', len(value)) + kind + value +
                struct.pack('>I', zlib.crc32(kind + value) & 0xffffffff))

    path.write_bytes(b'\x89PNG\r\n\x1a\n' +
                     chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)) +
                     chunk(b'IDAT', raw) + chunk(b'IEND', b''))


def test_large_image_popup_keeps_its_side_while_scrolling(tmp_path, browser_page):
    for side in ('old', 'new'):
        root = tmp_path / side
        root.mkdir()
        _write_solid_png(root / 'large.png')
        (root / 'main.tex').write_text(r'''\documentclass{article}
\usepackage{graphicx}
\begin{document}
See the large image \ref{fig:large}.
\begin{figure}
\includegraphics[width=12cm]{large.png}
\caption{Large image}
\label{fig:large}
\end{figure}
''' + ('Additional text for scrolling. ' * 200) + r'''
\end{document}''', encoding='utf-8')
    with resolve_sources(entry='main.tex', old_dir=tmp_path / 'old', new_dir=tmp_path / 'new') as pair:
        old, new = parse_project(pair.old.expand()), parse_project(pair.new.expand())
        report = write_report(old, new, compare_projects(old, new), tmp_path / 'report',
                              pdf_converter='', single_file=True)
    page = browser_page
    page.goto(report.html.as_uri())
    panel = page.locator('.preview-side[data-side=new]')
    link = panel.locator('[data-ref-key="fig:large"]')
    link.evaluate("node => node.scrollIntoView({block: 'center'})")
    link.dispatch_event('click')
    popup = page.locator('#reference-preview')
    expect(popup).to_be_visible()
    placement = popup.get_attribute('data-placement')
    assert placement in {'above', 'below'}
    for _ in range(8):
        page.evaluate('window.scrollBy(0, 24)')
        page.wait_for_timeout(25)
        if popup.is_visible():
            assert popup.get_attribute('data-placement') == placement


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
