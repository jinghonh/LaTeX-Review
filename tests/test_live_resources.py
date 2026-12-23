"""Resource regressions at the live CLI, browser and managed service boundaries."""
import subprocess
import sys


def test_preview_entry_does_not_load_validators_before_validation():
    subprocess.run([sys.executable, '-c',
                    "import sys, latex_review.live, latex_review.local_service; "
                    "assert 'jsonschema' not in sys.modules"], check=True)


def test_live_external_staging_reuses_unchanged_pdf_and_checks_tool_each_build(tmp_path, monkeypatch):
    from latex_review import live, ProjectSource, ComparisonSource
    from latex_review.report_directory import report_directory
    from latex_review.visual import _png
    root = tmp_path / 'paper'
    root.mkdir()
    monkeypatch.setenv('XDG_CACHE_HOME', str(tmp_path / 'caches'))
    entry = root / 'main.tex'
    entry.write_text(r'\begin{document}' + ''.join(
        r'\begin{figure}\includegraphics{' + name + r'}\end{figure}' for name in ('a.pdf', 'b.pdf'))
        + r'\end{document}')
    for name in ('a.pdf', 'b.pdf'):
        (root / name).write_bytes(b'%PDF-' + name.encode())
    log = tmp_path / 'calls'
    png = tmp_path / 'sample.png'
    png.write_bytes(_png(1, 1, b'x'))
    tool = tmp_path / 'pdftoppm'
    tool.write_text(f"""#!/bin/sh
echo "$1" >> "{log}"
if [ "$1" = -v ]; then echo version; exit 0; fi
for last do :; done
cp "{png}" "$last.png"
""")
    tool.chmod(0o700)
    monkeypatch.setattr(live, '_pdf_converters', lambda *_: (('pdftoppm', str(tool)),))
    source = ProjectSource('new', root, 'main.tex', ComparisonSource('directory', str(root)))
    for i in range(3):
        if i == 2:
            (root / 'b.pdf').write_bytes(b'%PDF-updated')
        with report_directory(tmp_path / 'output') as stage:
            live.build(source, stage.directory, i+1)
    assert log.read_text().splitlines() == ['-v', '-f', '-f', '-v', '-v', '-f']


def test_resident_compact_content_and_combined_status_preserve_full_api(tmp_path):
    import gzip
    import json
    from urllib.request import urlopen, Request
    from latex_review import local_client, live
    from test_local_core import paper
    root, entry = paper(tmp_path)
    entry.write_text(r'\begin{document}' + ('Text ' * 60 + '.\n\n') * 30 + r'\end{document}')
    result = local_client.ensure(live.prepare_request(entry, root=root))
    base = result['url'] + '/worker/'
    with urlopen(base+'api/annotations/content') as response:
        full = json.load(response)
    headers = {'Accept-Encoding': 'gzip', 'X-LaTeX-Review-Content': 'shared-text-v1'}
    with urlopen(Request(base+'api/annotations/content', headers=headers)) as response:
        assert response.headers['Content-Encoding'] == 'gzip'
        data = json.loads(gzip.decompress(response.read()))
    raw = data.pop('raw_texts')
    for u in data['units']:
        u['raw_latex'] = raw[u['raw_latex']]
    assert data == full
    with urlopen(base+'api/reading-status') as response:
        state = json.load(response)
    assert state['generation'] == result['generation']
    assert state['live']['revision'] == 1
    assert state['annotations']['version_id'] == full['version_id']
    assert state['jobs'] == []


def test_reading_page_polls_only_combined_status_and_skips_empty_reconciliation(tmp_path, isolated_browser):
    from latex_review import local_client, live
    from test_local_core import paper
    root, entry = paper(tmp_path)
    result = local_client.ensure(live.prepare_request(entry, root=root))
    page = isolated_browser.new_page()
    page.route('https://**', lambda route: route.abort())
    calls = []
    page.on('request', lambda r: calls.append((r.method, r.url)))
    page.goto(result['url'])
    page.frames[1].wait_for_function('window.reviewAnnotationDeliveryReady')
    assert not any(m == 'POST' for m, _ in calls)
    calls.clear()
    page.wait_for_timeout(3400)
    assert 1 <= len(calls) <= 3
    assert all(url.endswith('/api/reading-status') for _, url in calls)


def test_save_skips_unrelated_and_identical_content_but_discovers_missing_input(tmp_path):
    import json
    import time
    from latex_review import local_client, live
    from test_local_core import paper
    root, entry = paper(tmp_path)
    entry.write_text(r'\begin{document}Read.\input{future}\end{document}')
    request = live.prepare_request(entry, root=root, poll_files=True)
    local_client.ensure(request)
    from pathlib import Path
    report = Path(request['output'])
    def revision():
        return json.loads((report/'live-status.json').read_text())['revision']
    first = revision()
    (root/'unrelated.txt').write_text('Ignored')
    entry.write_bytes(entry.read_bytes())
    time.sleep(1.8)
    assert revision() == first
    (root/'future.tex').write_text('Now available.')
    deadline = time.monotonic() + 6
    while time.monotonic() < deadline:
        try:
            if revision() > first:
                break
        except FileNotFoundError:
            pass
        time.sleep(.05)
    assert 'Now available.' in (report/'report.html').read_text()


def test_stopped_worker_reclaims_private_job_files_without_losing_history(tmp_path):
    from latex_review import local_client, live
    from latex_review.local_paths import state_directory
    from test_local_core import paper, wait_until
    root, entry = paper(tmp_path)
    request = live.prepare_request(entry, root=root)
    first = local_client.ensure(request)
    jobs = state_directory() / 'jobs'
    unrelated = jobs / 'test.recipe.json'
    unrelated.write_text('unowned')
    op = local_client.request(f"/api/v1/papers/{request['paper_id']}/live/stop", {})
    wait_until(lambda: local_client.request('/api/v1/operations/'+op['operation_id'])['state']=='ready')
    assert unrelated.read_text() == 'unowned'
    assert list(jobs.iterdir()) == [unrelated]
    assert local_client.request('/api/v1/operations/'+first['operation_id'])['state']=='ready'


def test_live_text_update_keeps_dom_and_uses_new_annotation_coordinates(tmp_path, isolated_browser):
    from latex_review import local_client, live
    from test_local_core import paper
    root, entry = paper(tmp_path)
    body = r'\begin{document}\section{Heading}First sentence.' + '\n\nKeep this.\\end{document}'
    entry.write_text(body)
    result = local_client.ensure(live.prepare_request(entry, root=root))
    page = isolated_browser.new_page()
    page.route('https://**', lambda route: route.abort())
    page.goto(result['url']+'/worker/report.html')
    page.wait_for_function('window.reviewAnnotationDeliveryReady')
    old = page.evaluate('''() => {
        window.stable = document.querySelector('.node-section');
        return reviewAnnotations.getContent().version_id;
    }''')
    entry.write_text(body.replace('First sentence.', 'Second 😃 sentence.'))
    page.wait_for_function("document.querySelector('main').textContent.includes('Second')", timeout=8000)
    page.wait_for_function('window.reviewAnnotationDeliveryReady && reviewAnnotations.isReady()')
    assert page.evaluate("window.stable === document.querySelector('.node-section')")
    assert page.evaluate("reviewAnnotations.getContent().version_id") != old
    assert page.evaluate("reviewSearch.find('Second').length === 1 && !reviewSearch.find('First').length")
    assert page.evaluate('''() => {
        const node=document.querySelector('.node-paragraph .review-sentence').firstChild;
        getSelection().setBaseAndExtent(node,7,node,9);
        const s=reviewAnnotations.selection(), c=reviewAnnotations.getContent();
        return reviewAnnotationDelivery.anchor(c,s).quote;
    }''') == '😃'
    entry.write_text(body.replace('Heading', 'Changed heading'))
    page.wait_for_function("document.querySelector('main').textContent.includes('Changed heading')", timeout=8000)
    assert page.evaluate('!window.stable')


def test_same_url_image_is_revalidated_and_replaced(tmp_path, isolated_browser):
    from latex_review import local_client, live
    from latex_review.visual import _png
    from test_local_core import paper
    root, entry = paper(tmp_path)
    entry.write_text(r'\begin{document}\begin{figure}\includegraphics{a.png}\end{figure}\end{document}')
    image = root / 'a.png'
    image.write_bytes(_png(1, 1, b'x'))
    result = local_client.ensure(live.prepare_request(entry, root=root))
    page = isolated_browser.new_page()
    page.goto(result['url']+'/worker/report.html', wait_until='domcontentloaded')
    page.wait_for_function("document.querySelector('main img')?.naturalWidth===1")
    page.wait_for_function('window.reviewAnnotationDeliveryReady')
    image.write_bytes(_png(2, 1, b'xx'))
    page.wait_for_function("document.querySelector('main img')?.naturalWidth===2", timeout=10000)


def test_external_style_and_empty_save_under_metadata_poll(tmp_path):
    from latex_review import local_client, live
    from test_local_core import paper, wait_until
    from pathlib import Path
    import json
    root, entry = paper(tmp_path)
    request = live.prepare_request(entry, root=root, poll_files=True)
    local_client.ensure(request)
    status = Path(request['output']) / 'live-status.json'
    (root/'custom.cls').write_text('local class')
    wait_until(lambda: status.exists() and json.loads(status.read_text())['revision'] > 1)


def test_retired_operations_still_return_same_receipt(tmp_path, monkeypatch):
    from latex_review import local_service, live
    from latex_review.local_paths import state_directory
    from test_local_core import paper
    import logging
    root, entry = paper(tmp_path)
    request = dict(live.prepare_request(entry, root=root), request_id='retry-me')
    monkeypatch.setattr(local_service.Slot, '_run', lambda self: None)
    manager = local_service.Manager(state_directory(), 8765, logging.getLogger(__name__))
    try:
        first = manager.ensure(request['paper_id'], 'live', request)
        slot = manager.slots[(request['paper_id'], 'live')]
        op = slot.queue.popleft()
        op.update(state='failed', message='original')
        manager.record_operation(op)
        for i in range(260):
            manager.operation(slot, 'stop', str(i), state='ready')
        assert first['operation_id'] not in manager.operations
        retry = manager.ensure(request['paper_id'], 'live', request)
        assert retry['operation_id'] == first['operation_id']
        assert retry['message'] == 'original'
        assert not slot.queue
    finally:
        manager.close()


def test_entry_logs_each_request_once_and_retains_failures(tmp_path):
    from latex_review import local_client
    from latex_review.local_paths import state_directory
    from urllib.error import HTTPError
    from urllib.request import urlopen
    import pytest
    endpoint = local_client.start()
    with pytest.raises(HTTPError) as error:
        urlopen(f"http://127.0.0.1:{endpoint['port']}/missing-log-check")
    assert error.value.code == 404
    log = (state_directory() / 'entry.log').read_text()
    assert log.count('entry_started') == log.count('GET /missing-log-check') == 1


def test_cached_paragraph_does_not_retain_plastex_or_per_character_objects():
    from latex_review import preview
    raw = 'Ordinary prose with words. ' * 25 + r'\textbf{emphasis} and $x+1$.'
    tree = preview._parse_dom(raw)
    def nodes(node):
        yield node
        for child in node.children:
            yield from nodes(child)
    assert all(type(n.raw) is str and type(n.name) is str for n in nodes(tree))
    assert len(list(nodes(tree))) < 20
    assert preview._parse_dom(raw) is tree
    preview.release_dom_cache()
    assert preview._parse_dom(raw) is not tree


def test_image_cache_identity_follows_bytes_across_promotions(tmp_path):
    from latex_review import local_client, live
    from latex_review.visual import _png
    from test_local_core import paper
    from pathlib import Path
    from urllib.error import HTTPError
    from urllib.request import urlopen, Request
    import pytest
    root, entry = paper(tmp_path)
    request = live.prepare_request(entry, root=root)
    base = local_client.ensure(request)['url'] + '/worker/'
    asset = Path(request['output'])/'test-image.png'
    asset.write_bytes(_png(1, 1, b'a'))
    with urlopen(base+asset.name) as response:
        tag = response.headers['ETag']
        assert tag and response.read() == asset.read_bytes()
    other = asset.with_suffix('.tmp')
    other.write_bytes(asset.read_bytes())
    other.replace(asset)
    check = Request(base+asset.name, headers={'If-None-Match':tag})
    with pytest.raises(HTTPError) as status:
        urlopen(check)
    assert status.value.code == 304
    asset.write_bytes(_png(1, 1, b'b'))
    with urlopen(check) as response:
        assert response.headers['ETag'] != tag
        assert response.read() == asset.read_bytes()


def test_live_image_variants_preserve_original_and_cache_identity(tmp_path):
    from io import BytesIO
    from pathlib import Path
    from urllib.error import HTTPError
    from urllib.request import Request, urlopen
    from PIL import Image
    import pytest
    from latex_review import local_client, live
    from test_local_core import paper
    root, entry = paper(tmp_path)
    request = live.prepare_request(entry, root=root)
    base = local_client.ensure(request)['url'] + '/worker/'
    output = Path(request['output'])
    for folder in ['assets/new', 'previews/new']:
        path = output/folder/'figure.png'
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.new('RGBA', (1600, 800), (238, 60, 90, 127)).save(path)
        url = base + folder + '/figure.png'
        with urlopen(url) as response:
            original = response.headers['ETag']
            assert response.read() == path.read_bytes()
        with urlopen(url+'?preview=640') as response:
            tag = response.headers['ETag']
            assert tag and tag != original
            preview = Image.open(BytesIO(response.read()))
            assert preview.size == (640, 320) and preview.mode == 'RGBA'
        with urlopen(url+'?preview=800') as response:
            assert response.headers['ETag'] not in (tag, original)
            assert Image.open(BytesIO(response.read())).width == 800
        check = Request(url+'?preview=640', headers={'If-None-Match':tag})
        with pytest.raises(HTTPError) as status:
            urlopen(check)
        assert status.value.code == 304
        for suffix in ['', '?preview=7', '?preview=640&preview=480']:
            with urlopen(url+suffix) as response:
                assert response.read() == path.read_bytes()
        Image.new('RGB', (50, 25)).save(path)
        with urlopen(check) as response:
            assert response.headers['ETag'] != tag and response.read() == path.read_bytes()

    # Preserve the browser's own handling of orientation, animation and invalid data.
    path = output/'assets/new/rotated.jpg'
    image = Image.new('RGB', (1600, 800))
    orientation = Image.Exif()
    orientation[274] = 6
    image.save(path, exif=orientation)
    animated = path.with_suffix('.png')
    image.save(animated, save_all=True, append_images=[Image.new('RGB', (1600, 800), 'red')])
    for source in (path, animated):
        with urlopen(base + 'assets/new/' + source.name + '?preview=480') as response:
            assert response.read() == source.read_bytes()
    path.write_bytes(b'invalid jpeg')
    with urlopen(base + 'assets/new/rotated.jpg?preview=480') as response:
        assert response.read() == path.read_bytes()


def test_adaptive_live_images_resize_print_and_export_at_original_resolution(tmp_path, isolated_browser):
    from PIL import Image
    from latex_review import local_client, live
    from test_local_core import paper
    root, entry = paper(tmp_path)
    entry.write_text(r'\begin{document}\begin{figure}\includegraphics{figure.png}\end{figure}\end{document}')
    Image.new('RGB', (1600, 800), 'blue').save(root/'figure.png')
    url = local_client.ensure(live.prepare_request(entry, root=root))['url'] + '/worker/report.html'
    page = isolated_browser.new_page(viewport={'width': 450, 'height': 640})
    page.add_init_script('window.print=()=>window.printWidth=document.querySelector("main img").naturalWidth')
    page.goto(url)
    page.wait_for_function('window.reviewAnnotationDeliveryReady')
    img = page.locator('main .asset-card img')
    img.evaluate('e=>e.decode()')
    assert img.get_attribute('src') == 'assets/new/figure.png'
    assert img.evaluate('e=>[e.currentSrc.endsWith("?preview=480"),e.naturalWidth]') == [True, 480]
    page.set_viewport_size({'width': 1330, 'height': 840})
    page.wait_for_function('document.querySelector("main img").naturalWidth > 480', timeout=4000)
    assert img.evaluate('e=>e.clientWidth<=e.naturalWidth && e.naturalWidth<1600')
    saved = tmp_path/'annotated.html'
    saved.write_text(page.evaluate('reviewAnnotationDelivery.exportHTML()'))
    page.evaluate('window.print()')
    assert page.evaluate('printWidth') == 1600
    page.goto(saved.as_uri())
    img.evaluate('e=>e.decode()')
    assert img.get_attribute('srcset') is None
    assert img.evaluate("e=>e.currentSrc.startsWith('data:image/png') && e.naturalWidth===1600")
    retina = isolated_browser.new_page(viewport={'width': 1330, 'height': 840}, device_scale_factor=2)
    retina.goto(url)
    retina.wait_for_function('window.reviewAnnotationDeliveryReady')
    retina.locator('main img').evaluate('e=>e.decode()')
    assert retina.locator('main img').evaluate('e=>e.naturalWidth===1600 && e.clientWidth*devicePixelRatio>=1600')

    fallback = isolated_browser.new_page(viewport={'width': 450, 'height': 640})
    fallback.route('**/figure.png?preview=*', lambda route: route.abort())
    fallback.goto(url)
    fallback.wait_for_function('document.querySelector("main img")?.naturalWidth===1600', timeout=4000)
    assert fallback.locator('main img').evaluate('e=>e.currentSrc===e.src')
