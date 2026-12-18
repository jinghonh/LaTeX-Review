"""受保护静态报告的 WSGI 服务，运行于仅监听回环地址的 Gunicorn。

登录由 gpare.top 统一门户负责：nginx 对每个请求先向门户确认会话，通过后把账号放在
X-Portal-User 头里转发过来（客户端自带的同名头总会被 nginx 去掉）。本服务只认这个头。
"""
import mimetypes
import os
from pathlib import Path
import re
from urllib.parse import quote

SITE = Path(os.environ.get('LATEX_REVIEW_SITE', '/srv/latex-review/site'))
ORIGIN = 'https://reports.gpare.top'
PORTAL_LOGIN = 'https://gpare.top/login'


def login_url(path='/', query=''):
    try:
        raw = path.encode('latin-1')  # WSGI 的 PATH_INFO 是按 latin-1 解码的原始字节
    except UnicodeEncodeError:
        raw = b'/'
    target = ORIGIN + quote(raw, safe="/%:@!$&'()*+,;=-._~") + ('?' + query if query else '')
    if len(target) > 2048 or any(ord(c) < 32 or ord(c) == 127 for c in target):
        target = ORIGIN + '/'
    return PORTAL_LOGIN + '?return=' + quote(target, safe='')


def report_navigation(html):
    link = ('<nav aria-label="站点导航" style="margin-bottom:12px">'
            '<a id="site-report-home" href="/" style="display:inline-flex;align-items:center;'
            'gap:6px;padding:5px 10px;border:1px solid #acdec8;border-radius:6px;'
            'background:#e6f7ed;color:#146c55;font-size:12px;text-decoration:none;'
            'font-family:inherit">← 返回首页</a></nav>')
    marker = '<div class="report-identity">'
    if marker in html:
        return html.replace(marker, marker + link, 1)
    return re.sub(r'(<body\b[^>]*>)', lambda match: match[0] + link, html, count=1, flags=re.I)


def application(environ, start_response):
    headers = [('Cache-Control', 'private, no-store'), ('X-Content-Type-Options', 'nosniff')]
    def respond(status, body=b'', extra=()):
        start_response(status, [*headers, *extra, ('Content-Length', str(len(body)))])
        return [body] if environ['REQUEST_METHOD'] != 'HEAD' else []
    def redirect(target, extra=()):
        return respond('303 See Other', extra=[('Location', target), *extra])
    path = environ.get('PATH_INFO', '/')
    method = environ['REQUEST_METHOD']
    authenticated = bool(environ.get('HTTP_X_PORTAL_USER', '').strip())
    if path in {'/login', '/logout'}:
        # nginx 把这两个路径交给门户；直接到达这里时同样回到统一登录页。
        return redirect(login_url())
    if not authenticated:
        return redirect(login_url(path, environ.get('QUERY_STRING', '')))
    if method not in {'GET', 'HEAD'}:
        return respond('405 Method Not Allowed', extra=[('Allow', 'GET, HEAD')])
    try:
        path = path.encode('latin-1').decode('utf-8')
    except (UnicodeError, UnicodeEncodeError):
        pass
    relative = Path(path.lstrip('/'))
    root = SITE.resolve()
    destination = (root / relative).resolve()
    if any(part.startswith('.') for part in relative.parts) or not destination.is_relative_to(root):
        return respond('404 Not Found')
    if destination.is_dir():
        if not path.endswith('/'):
            return redirect(quote(path, safe='/') + '/')
        destination = destination / 'index.html'
    if not destination.is_file():
        return respond('404 Not Found')
    if destination.name == 'report.html':
        body = report_navigation(destination.read_text(encoding='utf-8')).encode('utf-8')
        return respond('200 OK', body, [('Content-Type', 'text/html; charset=utf-8')])
    stream = destination.open('rb')
    media = mimetypes.guess_type(destination.name)[0] or 'application/octet-stream'
    if media == 'text/html':
        media += '; charset=utf-8'
    start_response('200 OK', [*headers, ('Content-Type', media), ('Content-Length', str(os.fstat(stream.fileno()).st_size))])
    if method == 'HEAD':
        stream.close()
        return []
    wrapper = environ.get('wsgi.file_wrapper')
    if wrapper:
        return wrapper(stream, 65536)
    def chunks():
        try:
            while chunk := stream.read(65536):
                yield chunk
        finally:
            stream.close()
    return chunks()
