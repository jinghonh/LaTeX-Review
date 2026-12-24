"""The complete DOM remains searchable while formula tasks yield and finish."""
from pathlib import Path
from test_annotation_delivery_browser import chrome


def document(count=120):
    script=Path(__file__).parents[1].joinpath('src/latex_review/math_render.js').read_text()
    return '<body><script>window.print=()=>window.printed=document.querySelectorAll(".math-tex mjx-container").length</script><p id="math-status"></p>'+''.join(f'<span class="math-tex">x_{i}</span>' for i in range(count))+'<script>'+script+'</script></body>'


def _copy_and_paste(page):
    page.keyboard.press('ControlOrMeta+c')
    page.evaluate('() => document.body.appendChild(document.createElement("textarea")).focus()')
    page.keyboard.press('ControlOrMeta+v')
    return page.evaluate('''() => {
        const field = document.activeElement;
        field.remove();
        return field.value;
    }''')


def test_copy_rendered_report_formula_and_mixed_selection(chrome, tmp_path):
    from latex_review import compare_projects, parse_project, resolve_sources, write_report

    equation = '\\begin{equation}\n\\label{eq:sum}x_1+x_2=y\n\\end{equation}'
    sentence = r'Start $x_1^2$ and \(\frac{1}{2}\) end.'
    for side in ('old', 'new'):
        root = tmp_path / side
        root.mkdir()
        (root / 'main.tex').write_text(
            r'\documentclass{article}\newcommand{\vct}[1]{\mathbf{#1}}\begin{document}' + '\n'
            + (sentence if side == 'new' else 'Before $z$.') + '\n\n'
            + r'See \eqref{eq:sum} and $\vct{a} < b$.' + '\n' + equation + '\n' + r'\end{document}')
    with resolve_sources(entry='main.tex', old_dir=tmp_path / 'old', new_dir=tmp_path / 'new') as pair:
        old, new = parse_project(pair.old.expand()), parse_project(pair.new.expand())
        report = write_report(old, new, compare_projects(old, new), tmp_path / 'report', single_file=True)

    page = chrome.new_page()
    page.route('**/tex-chtml.js', lambda route: route.fulfill(content_type='text/javascript', body="""
        MathJax.startup.promise = Promise.resolve();
        MathJax.tex2chtmlPromise = async () => {
            const math = document.createElement('mjx-container');
            math.innerHTML = '<mjx-math>glyphs</mjx-math><mjx-assistive-mml>duplicate</mjx-assistive-mml>';
            return math;
        };
    """))
    page.goto(report.single_html.as_uri())
    page.evaluate('reviewMath.complete()')
    panel = page.locator('.preview-side[data-side=new]')
    paragraph = panel.locator('.node-paragraph > p').first
    paragraph.locator('mjx-math').first.click()
    assert _copy_and_paste(page) == '$x_1^2$'
    paragraph.evaluate('p => getSelection().selectAllChildren(p)')
    assert _copy_and_paste(page) == sentence
    # A backwards selection from inside the rendered fraction into ordinary text.
    paragraph.evaluate('''p => {
        const sentence = p.querySelector('.review-sentence');
        const end = sentence.querySelectorAll('mjx-math')[1].firstChild;
        getSelection().setBaseAndExtent(end, 2, sentence.firstChild, 2);
    }''')
    assert _copy_and_paste(page) == r'art $x_1^2$ and \(\frac{1}{2}\)'
    panel.locator('.macro-placeholder mjx-math').first.click()
    assert _copy_and_paste(page) == r'$\vct{a} < b$'
    panel.locator('.node-equation mjx-math').first.click()
    assert _copy_and_paste(page) == equation
    panel.locator('[data-ref-key="eq:sum"]').first.click()
    page.locator('#reference-preview mjx-math').click()
    assert _copy_and_paste(page) == equation
    page.keyboard.press('Escape')
    page.locator('#layout-mode').select_option('compare')
    page.locator('.preview-side[data-side=old] .node-paragraph mjx-math').first.click()
    assert _copy_and_paste(page) == '$z$'


def test_copy_dynamic_and_offline_math_leaves_other_selections_native(chrome):
    page = chrome.new_page()
    page.set_content(document(0))
    page.evaluate('''() => {
        document.body.insertAdjacentHTML('beforeend',
          '<main><p>Alpha <span class="math-tex" data-annotation-latex="$a$">a</span></p>' +
          '<div hidden><span class="math-tex">hidden</span></div>' +
          '<details><summary></summary><span class="math-tex">collapsed</span></details>' +
          '<div class="change-anchor">review controls</div>' +
          '<p>Beta <span class="math-tex" data-annotation-latex="$b$" data-fallback-src="data:,">b</span></p></main>' +
          '<textarea></textarea><div contenteditable="true">editor</div>');
    }''')
    # The selected source can be replaced with an image before the user copies.
    page.locator('[data-fallback-src]').click()
    page.evaluate('mathDependencyFailed()')
    page.evaluate('reviewMath.complete()')
    assert page.locator('.math-tex img').count() == 1
    assert _copy_and_paste(page) == '$b$'
    page.locator('main').evaluate('main => getSelection().selectAllChildren(main)')
    assert _copy_and_paste(page) == 'Alpha $a$\nBeta $b$'
    assert page.evaluate('''() => {
        const nativeCopy = target => target.dispatchEvent(new ClipboardEvent('copy', {
            bubbles: true, cancelable: true, clipboardData: new DataTransfer()
        }));
        const p = document.querySelector('main p');
        getSelection().selectAllChildren(p.firstChild);
        if (!nativeCopy(p)) return false;
        getSelection().selectAllChildren(p);
        return nativeCopy(document.querySelector('textarea')) && nativeCopy(document.querySelector('[contenteditable]'));
    }''')


def test_batches_dynamic_source_translation_and_print(chrome):
    page=chrome.new_page()
    page.add_init_script('window.print=()=>window.printed=document.querySelectorAll(".math-tex mjx-container").length')
    page.goto('about:blank')
    page.set_content(document())
    page.evaluate('''()=>{window.MathJax={startup:{promise:Promise.resolve()},tex2chtmlPromise:async latex=>{const start=performance.now();while(performance.now()-start<2){}const node=document.createElement('mjx-container');node.textContent=latex;return node;}};window.heartbeat=0;setInterval(()=>heartbeat++,1);mathDependencyReady();}''')
    assert page.locator('.math-tex').count()==120
    page.wait_for_function("document.querySelector('#math-status').dataset.state==='ready'")
    assert page.evaluate('heartbeat')>4
    assert page.locator('.math-tex mjx-container').count()==120
    page.evaluate('''()=>{const node=document.querySelector('.math-tex');node.textContent='changed';const translated=document.createElement('span');translated.className='math-tex';translated.textContent='translated';document.body.append(translated);}''')
    page.wait_for_function("document.querySelector('.math-tex mjx-container').textContent==='changed'&&document.querySelectorAll('.math-tex mjx-container').length===121")
    result=page.evaluate('reviewMath.complete()');assert result['total']==121 and result['errors']==0
    page.evaluate('window.print()')
    assert page.evaluate('printed')==121
    assert page.pdf().startswith(b'%PDF')
    page.close()


def test_offline_keeps_source_and_completes(chrome):
    page=chrome.new_page();page.set_content(document(80));page.evaluate('mathDependencyFailed()')
    result=page.evaluate('reviewMath.complete()')
    assert result['failed'] and result['errors']==80
    assert page.locator('.math-tex').last.text_content()=='x_79'
    assert page.locator('.math-tex.preview-unavailable').count()==80
    assert '保留公式原文' in page.locator('#math-status').text_content()
    page.close()


def test_native_print_preserves_pending_source_and_warns(chrome):
    page=chrome.new_page();page.set_content(document(40))
    page.evaluate('window.dispatchEvent(new Event("beforeprint"))')
    assert page.locator('.review-print-warning').is_visible()
    assert page.locator('.math-tex').last.text_content()=='x_39'
    page.evaluate('window.dispatchEvent(new Event("afterprint"))')
    assert page.locator('.review-print-warning').count()==0
    page.close()


def test_source_changes_while_math_extension_is_loading(chrome):
    page=chrome.new_page();page.set_content(document(1))
    page.evaluate("""()=>{window.MathJax={startup:{promise:Promise.resolve()},tex2chtmlPromise:async latex=>{if(!window.released)await new Promise(resolve=>window.release=()=>{window.released=true;resolve();});const n=document.createElement('mjx-container');n.textContent=latex;return n;}};mathDependencyReady();}""")
    page.wait_for_function('Boolean(window.release)')
    page.evaluate("document.querySelector('.math-tex').textContent='latest';release()")
    page.evaluate('reviewMath.complete()')
    assert page.locator('.math-tex mjx-container').text_content()=='latest'
    page.close()


def test_stylesheet_refreshes_after_batches_for_tagged_layouts(chrome):
    # tex2chtml does not insert CSS for newly used structures such as \tag tables.
    page=chrome.new_page();page.set_content(document(30))
    page.evaluate("""()=>{window.updates=0;window.MathJax={startup:{promise:Promise.resolve(),document:{clear(){},updateDocument(){updates++;let s=document.getElementById('MJX-CHTML-styles');if(!s){s=document.createElement('style');s.id='MJX-CHTML-styles';document.head.append(s);}s.textContent='mjx-mtd{display:table-cell}';}}},tex2chtmlPromise:async latex=>{const n=document.createElement('mjx-container');n.textContent=latex;return n;}};mathDependencyReady();}""")
    page.evaluate('reviewMath.complete()')
    assert page.evaluate('updates')>=1
    assert 'mjx-mtd' in page.locator('#MJX-CHTML-styles').text_content()
    page.close()


def test_stylesheet_refresh_failure_keeps_rendered_formulas(chrome):
    page=chrome.new_page();page.set_content(document(5))
    page.evaluate("""()=>{window.MathJax={startup:{promise:Promise.resolve(),document:{updateDocument(){throw Error('style failure');}}},tex2chtmlPromise:async latex=>{const n=document.createElement('mjx-container');n.textContent=latex;return n;}};mathDependencyReady();}""")
    result=page.evaluate('reviewMath.complete()')
    assert result['errors']==0 and page.locator('.math-tex mjx-container').count()==5
    assert page.evaluate("reviewRenderDiagnostics.some(d=>d.kind==='math-style')")
    page.close()


def test_tagged_display_equations_do_not_scroll_vertically(chrome,tmp_path):
    # MathJax's clipped assistive MathML is laid out natively and can be taller than the CHTML output.
    from latex_review.contract import ComparisonSource
    from latex_review.preview import render_preview
    from latex_review.sources import ProjectSource
    from latex_review.structure import parse_project
    (tmp_path/'main.tex').write_text(r'\documentclass{article}\begin{document}\begin{equation}\sum_{i=1}^n x_i^2=\int_0^1 f(x)\,dx\end{equation}\begin{equation}a=b\end{equation}\end{document}')
    project=parse_project(ProjectSource('new',tmp_path,'main.tex',ComparisonSource('directory',str(tmp_path))).expand())
    (tmp_path/'preview.html').write_text(render_preview(None,project).html)
    page=chrome.new_page();page.goto((tmp_path/'preview.html').as_uri())
    page.wait_for_function("document.querySelector('#math-status').dataset.state==='ready'",timeout=45000)
    equations=page.locator('.node-equation:has(mjx-container)')
    assert equations.count()==2
    for index in range(2):
        equation=equations.nth(index);equation.hover();page.mouse.wheel(0,200)
        assert equation.evaluate('n=>n.scrollTop')==0
    page.close()


def test_multline_stays_compact_on_wide_and_narrow_pages(chrome, tmp_path):
    from latex_review.contract import ComparisonSource
    from latex_review.preview import render_preview
    from latex_review.sources import ProjectSource
    from latex_review.structure import parse_project

    source = r'''\documentclass{article}\begin{document}
\begin{multline}
D_{e_k}\varphi_m(\omega)\approx\\
\frac{\varphi_m(\cos\varepsilon\,\omega+\sin\varepsilon\,e_k)-\varphi_m(\cos\varepsilon\,\omega-\sin\varepsilon\,e_k)}{2\varepsilon},
\tag{16}\end{multline}
\end{document}'''
    (tmp_path / 'main.tex').write_text(source)
    project = parse_project(ProjectSource('new', tmp_path, 'main.tex',
                            ComparisonSource('directory', str(tmp_path))).expand())
    report = tmp_path / 'preview.html'
    style = Path(__file__).parents[1].joinpath('src/latex_review/report.css').read_text()
    report.write_text(render_preview(None, project).compose(style=style))
    page = chrome.new_page(viewport={'width': 2400, 'height': 800})
    try:
        page.goto(report.as_uri())
        page.wait_for_function("document.querySelector('#math-status').dataset.state==='ready'", timeout=45000)
        equation = page.locator('.node-equation')
        original = equation.locator('.math-tex').get_attribute('data-annotation-math-source')
        for width in (2400, 1280, 390):
            page.set_viewport_size({'width': width, 'height': 800})
            left = equation.locator('mjx-mtr mjx-mtd > mjx-msub').first.bounding_box()
            fraction = equation.locator('mjx-mlabeledtr mjx-mfrac').bounding_box()
            assert abs(fraction['x'] - left['x']) < 100
            assert fraction['y'] > left['y']
            assert equation.locator('[id="mjx-eqn:16"]').count() == 1
            assert equation.locator('.math-tex').get_attribute('data-annotation-math-source') == original
            assert equation.evaluate('n => n.scrollHeight <= n.clientHeight + 1'), equation.evaluate('''n => ({
                width: innerWidth, fonts: document.fonts.status, client: n.clientHeight, scroll: n.scrollHeight,
                assistiveHeight: n.querySelector('mjx-assistive-mml')?.getBoundingClientRect().height
            })''')
            assert equation.locator('mjx-container').evaluate('''node => {
                const r = node.getBoundingClientRect(), host = node.closest(".node-equation").getBoundingClientRect();
                return r.top >= host.top && r.bottom <= host.bottom;
            }''')
            assistive = equation.locator('mjx-assistive-mml')
            assert assistive.locator('math').count() == 1
            assert assistive.get_attribute('aria-hidden') != 'true'
            assert assistive.text_content().strip()
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    finally:
        page.close()


def test_long_live_paper_prioritizes_visible_formulas_and_print_drains_rest(chrome):
    page = chrome.new_page()
    page.set_content(document(280).replace('<body>', '<body class="live-view"><style>.math-tex{display:block;height:80px}</style>'))
    page.evaluate("""()=>{window.MathJax={startup:{promise:Promise.resolve()},tex2chtmlPromise:async text=>{
        const math=document.createElement('mjx-container');math.textContent=text;return math;
    }};mathDependencyReady()}""")
    page.wait_for_function("document.querySelector('.math-tex mjx-container')")
    page.wait_for_timeout(400)
    assert page.locator('mjx-container').count() < 200
    page.locator('.math-tex').last.scroll_into_view_if_needed()
    page.locator('.math-tex').last.locator('mjx-container').wait_for(state='attached', timeout=3000)
    page.evaluate('reviewMath.complete()')
    assert page.locator('mjx-container').count() == 280


def test_fast_scroll_skips_transient_math_and_renders_on_return(chrome):
    page = chrome.new_page(viewport={'width': 900, 'height': 600})
    html = document(320).replace('<body>', '<body class="live-view"><style>.math-tex{display:block;height:80px}</style>')
    page.set_content(html)
    page.evaluate("""()=>{window.MathJax={startup:{promise:Promise.resolve()},tex2chtmlPromise:async text=>{
        const math=document.createElement('mjx-container');math.textContent=text;return math;
    }};mathDependencyReady()}""")
    formulas = page.locator('.math-tex')
    formulas.first.locator('mjx-container').wait_for(state='attached')
    page.evaluate("""async()=>{
        for(let y=800;y<=16000;y+=800){
          scrollTo(0,y);
          await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
        }
    }""")
    formulas.nth(202).locator('mjx-container').wait_for(state='attached', timeout=3500)
    assert formulas.nth(100).locator('mjx-container').count() == 0
    assert formulas.nth(100).text_content() == 'x_100'
    formulas.nth(100).scroll_into_view_if_needed()
    formulas.nth(100).locator('mjx-container').wait_for(state='attached', timeout=3500)
    page.evaluate('window.print()')
    assert page.evaluate('printed') == 320


def _live_paper_with_distant_math(tmp_path, body):
    from latex_review.live import build, ProjectSource, ComparisonSource
    entry = tmp_path / 'main.tex'
    entry.write_text(r'\begin{document}' + 'Opening paragraph. ' * 800 + '\n\n' + body + r'\end{document}')
    report = tmp_path / 'report'
    report.mkdir()
    build(ProjectSource('new', tmp_path, entry.name, ComparisonSource('directory', str(tmp_path))), report)
    return (report / 'report.html').as_uri()


def test_live_reader_loads_math_once_on_demand_and_print_waits(tmp_path, chrome):
    url = _live_paper_with_distant_math(tmp_path, 'The result is $x+1$. Another result $x+2$.')
    calls = []
    def engine(route):
        calls.append(route.request.url)
        route.fulfill(content_type='text/javascript', body="""MathJax.startup.promise=Promise.resolve();
          MathJax.tex2chtmlPromise=async text=>{
            const n=document.createElement('mjx-container');n.textContent=text;return n;
          };""")

    def open_paper():
        page = chrome.new_page(viewport={'width': 900, 'height': 600})
        page.route('**/tex-chtml.js', engine)
        page.add_init_script('window.print=()=>window.printed=document.querySelectorAll("mjx-container").length')
        page.goto(url, wait_until='networkidle')
        return page

    page = open_paper()
    math = page.locator('main .math-tex')
    assert math.count() == 2 and not calls
    math.first.scroll_into_view_if_needed()
    math.last.locator('mjx-container').wait_for(state='attached', timeout=4000)
    assert len(calls) == 1
    page.evaluate('window.print()')
    assert page.evaluate('printed') == 2 and len(calls) == 1
    page.close()
    # A new tab starts at the top. Reload would restore the previous formula.
    page = open_paper()
    assert len(calls) == 1
    page.evaluate('window.print()')
    assert page.evaluate('printed') == 2 and len(calls) == 2


def test_live_prioritize_offscreen_load_failure_preserves_sources(tmp_path, chrome):
    url = _live_paper_with_distant_math(tmp_path, 'Each $x+1$. ' * 130)
    page = chrome.new_page(viewport={'width': 900, 'height': 600})
    calls = []
    def fail(route):
        calls.append(route.request.url)
        route.abort()
    page.route('**/tex-chtml.js', fail)
    page.goto(url, wait_until='networkidle')
    assert not calls
    page.locator('main .math-tex').last.evaluate('el=>reviewMath.prioritize(el)')
    page.wait_for_function('document.querySelector("#math-status").dataset.state==="failed"', timeout=5000)
    result = page.evaluate('reviewMath.complete()')
    assert result == {'errors': 130, 'total': 130, 'failed': True}
    assert len(calls) == 1 and page.locator('.math-tex.preview-unavailable').all_text_contents() == ['x+1'] * 130
