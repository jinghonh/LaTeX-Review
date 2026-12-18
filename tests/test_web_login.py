"""受保护报告：只认 nginx 在门户确认会话后注入的 X-Portal-User，未登录跳到统一登录页。"""
import importlib.util
import io
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

spec = importlib.util.spec_from_file_location('review_web', Path(__file__).resolve().parents[1] / 'deploy/web.py')
web = importlib.util.module_from_spec(spec)
spec.loader.exec_module(web)

PORTAL = {'HTTP_X_PORTAL_USER': 'jinghong'}


@pytest.fixture
def app(tmp_path, monkeypatch):
    site = tmp_path / 'site'
    site.mkdir()
    (site / 'index.html').write_text('private portal')
    (site / 'image.png').write_bytes(b'private image')
    monkeypatch.setattr(web, 'SITE', site)
    return site


def request(path='/', method='GET', extra=None, data=''):
    status_headers = []
    path, _, query = path.partition('?')
    body = data.encode()
    env = {'PATH_INFO': path, 'QUERY_STRING': query, 'REQUEST_METHOD': method,
           'CONTENT_LENGTH': str(len(body)), 'wsgi.input': io.BytesIO(body), **(extra or {})}
    result = web.application(env, lambda status, headers: status_headers.extend([status, headers]))
    content = b''.join(result)
    if hasattr(result, 'close'):
        result.close()
    return status_headers[0], status_headers[1], content


def return_target(headers):
    location = dict(headers)['Location']
    assert location.startswith('https://gpare.top/login?return=')
    return parse_qs(urlsplit(location).query)['return'][0]


def test_protected_pages_and_assets_redirect_to_portal(app):
    for path in ['/', '/image.png', '/bue-br/latest/report.html?x=1']:
        status, headers, body = request(path)
        assert status == '303 See Other'
        assert return_target(headers) == 'https://reports.gpare.top' + path
        assert b'private' not in body
    for blank in ['', ' ']:
        assert request('/', extra={'HTTP_X_PORTAL_USER': blank})[0] == '303 See Other'


def test_portal_header_grants_access(app):
    assert request('/', extra=PORTAL)[2] == b'private portal'
    assert request('/image.png', extra=PORTAL)[2] == b'private image'
    assert request('/image.png', 'POST', PORTAL)[0] == '405 Method Not Allowed'


def test_own_login_and_logout_are_gone(app):
    for path, method in [('/login', 'GET'), ('/login', 'POST'), ('/logout', 'POST')]:
        status, headers, body = request(path, method, data='username=reviewer&password=x')
        assert status == '303 See Other'
        assert return_target(headers) == 'https://reports.gpare.top/'
        assert not any(name == 'Set-Cookie' for name, _ in headers)
    # Old session cookies mean nothing now.
    assert request('/', extra={'HTTP_COOKIE': '__Host-review-session=session.9999999999.x.y'})[0] == '303 See Other'


def test_return_target_is_encoded_and_bounded(app):
    raw = '/论文/report.html'.encode('utf-8').decode('latin-1')
    _, headers, _ = request(raw)
    assert return_target(headers) == 'https://reports.gpare.top/%E8%AE%BA%E6%96%87/report.html'
    _, headers, _ = request('/' + 'a' * 3000)
    assert return_target(headers) == 'https://reports.gpare.top/'


def test_authenticated_path_escape_is_blocked(app, tmp_path):
    (tmp_path / 'secret').write_text('secret')
    (app / 'escape').symlink_to(tmp_path / 'secret')
    assert request('/../secret', extra=PORTAL)[0] == '404 Not Found'
    assert request('/escape', extra=PORTAL)[0] == '404 Not Found'
    assert request('/.hidden', extra=PORTAL)[0] == '404 Not Found'
    assert request('/image.png', 'HEAD', PORTAL)[2] == b''


def test_published_report_has_home_navigation_and_matching_head_length(app):
    release = app / 'bue-br/releases/test'
    release.mkdir(parents=True)
    original = '<html><body><header><div class="report-identity">Report title</div></header><main>Private report</main></body></html>'
    (release / 'report.html').write_text(original)
    (app / 'bue-br/latest').symlink_to('releases/test', target_is_directory=True)
    for path in ['/bue-br/latest/report.html', '/bue-br/releases/test/report.html']:
        status, headers, body = request(path, extra=PORTAL)
        assert status == '200 OK'
        assert '<a id="site-report-home" href="/"' in body.decode()
        assert '返回首页' in body.decode()
        assert int(dict(headers)['Content-Length']) == len(body)
        head_status, head_headers, head_body = request(path, 'HEAD', PORTAL)
        assert head_status == '200 OK' and head_body == b''
        assert dict(head_headers)['Content-Length'] == str(len(body))
    assert (release / 'report.html').read_text() == original
    assert request('/bue-br/latest/report.html')[0] == '303 See Other'
