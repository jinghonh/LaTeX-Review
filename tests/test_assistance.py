"""Consent, excerpt scoping and evidence checks using a loopback-only model fixture."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from threading import Event, Thread

import pytest

from latex_review.assistance import destination, review
from latex_review.serve import create_server
from latex_review.translation import TranslationConfig, TranslationError
from test_report_reading import browser_page
from test_revision_tools import build, open_tool, add_comment

expect = pytest.importorskip('playwright.sync_api').expect


@contextmanager
def server_context(server):
    with server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            yield f'http://127.0.0.1:{server.server_port}'
        finally:
            server.shutdown()
            thread.join()


@pytest.fixture
def model(monkeypatch):
    monkeypatch.setenv('REVIEW_TEST', 'fake-review-key')
    gate = Event()
    gate.set()
    calls = []
    behavior = {}

    class Provider(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            assert self.headers['Authorization'] == 'Bearer fake-review-key'
            assert self.path == '/v1/chat/completions'
            payload = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            calls.append(payload)
            gate.wait(5)
            if behavior.get('failed'):
                self.send_error(500, 'private provider error')
                return
            src = json.loads(payload['messages'][1]['content'])
            evidence = [{'id': s['id'], 'quote': s['text'][:50]} for s in src[:10]]
            if behavior.get('invented'):
                evidence[0]['quote'] = 'invented source text'
            item = {'title': 'Review this change', 'text': 'MODEL-ONLY <img src=x onerror=alert(1)>',
                    'evidence': evidence}
            data = json.dumps({'choices': [{'message': {'content': json.dumps({'items': [item]})}}]}).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    with server_context(ThreadingHTTPServer(('127.0.0.1', 0), Provider)) as base:
        cfg = TranslationConfig(base+'/v1', 'local-test', 'REVIEW_TEST', timeout=6,
                                instructions='PRIVATE-INSTRUCTION', glossary={'secret': 'PRIVATE-GLOSSARY'})
        yield cfg, calls, behavior, gate
        gate.set()


@pytest.fixture
def browser_model(build, browser_page, model):
    config, calls, behavior, gate = model
    p = browser_page
    p.set_default_timeout(4500)
    errors = []
    p.on('pageerror', lambda e: errors.append(str(e)))
    with server_context(create_server(build().directory, translation_config=config)) as base:
        p.goto(base+'/report.html')
        p.wait_for_function("window.reviewAnnotationDeliveryReady")
        yield p, calls, behavior, gate
        gate.set()
    assert not errors


def test_review_input_boundaries_and_rejected_evidence(model):
    cfg, calls, behavior, _ = model
    payload = {'mode': 'summary', 'sources': [{'id': 'N1', 'text': 'test data'}],
               'target': destination(cfg)['target'], 'confirmed': True}
    for override in [{'confirmed': False}, {'target': 'changed'}, {'mode': 'draft'}, {'sources': []},
                     {'sources': payload['sources']*2}, {'notes': 'do not send'},
                     {'sources': [{'id': 'N1', 'text': 'x'*20001}]},
                     {'mode': 'tasks', 'sources': [{'id': 'R', 'text': 'draft'}]}]:
        with pytest.raises(TranslationError):
            review(cfg, {**payload, **override})
    assert not calls
    behavior['invented'] = True
    with pytest.raises(TranslationError, match='已拦截'):
        review(cfg, payload)
    behavior['failed'] = True
    with pytest.raises(TranslationError) as error:
        review(cfg, payload)
    assert 'private provider error' not in str(error.value)
    assert len(calls) == 2


def send(p):
    p.locator('#assist-enable').check()
    p.locator('#assist-send').click()
    expect(p.locator('.assist-results article')).to_have_count(1)
    expect(p.locator('#assist-enable')).not_to_be_checked()


@pytest.mark.parametrize('width', [390, 1320])
def test_consent_preview_literal_evidence_and_return(browser_model, width):
    p, calls, behavior, _ = browser_model
    p.set_viewport_size({'width': width, 'height': 844})
    open_tool(p, 'assist')
    expect(p.locator('#assist-destination')).to_contain_text('local-test')
    expect(p.locator('#assist-send')).to_be_disabled()
    p.locator('#assist-enable').check()
    p.locator('#assist-mode').select_option('intent')
    expect(p.locator('#assist-enable')).not_to_be_checked()
    assert not calls
    send(p)
    assert len(calls) == 1 and 'PRIVATE-' not in str(calls[0])
    assert [s['text'] for s in json.loads(calls[0]['messages'][1]['content'])] == p.locator('.assist-preview article div').all_text_contents()
    expect(p.locator('.assist-results img')).to_have_count(0)
    assert 'MODEL-ONLY' not in p.evaluate('reviewAnnotationDelivery.exportHTML()')
    assert p.locator('#assist').evaluate('d=>d.scrollWidth<=d.clientWidth')
    p.locator('.assist-cite').first.click()
    p.locator('.revision-return button').first.click()
    expect(p.locator('.assist-results')).to_contain_text('MODEL-ONLY')
    p.get_by_role('button', name='转为协作任务').click()
    assert not p.evaluate('reviewTeamData.snapshot().length')
    expect(p.locator('#team textarea')).to_have_value('MODEL-ONLY <img src=x onerror=alert(1)>')
    p.keyboard.press('Escape')
    open_tool(p, 'assist')
    behavior['invented'] = True
    p.locator('#assist-enable').check()
    p.locator('#assist-send').click()
    expect(p.locator('#assist [role=status]')).to_contain_text('已拦截')
    expect(p.locator('.assist-results article')).to_have_count(0)
    assert len(calls) == 2


def test_tasks_match_draft_and_response_review(browser_model):
    p, calls, _, _ = browser_model
    open_tool(p, 'responses')
    add_comment(p, 'Reviewer 1\n1. Explain the data changes.')
    p.get_by_role('button', name='AI 辅助', exact=True).click()
    send(p)
    assert json.loads(calls[-1]['messages'][1]['content']) == [{'id':'Q', 'text':'Explain the data changes.'}]
    p.get_by_role('button', name='加入待补修改').click()
    assert p.evaluate("reviewResponses.snapshot().entries[0].tasks.length") == 1
    p.get_by_role('button', name='AI 辅助', exact=True).click()
    mode = p.locator('#assist-mode')
    mode.select_option('draft')
    expect(p.locator('#assist-send')).to_be_disabled()
    mode.select_option('match')
    send(p)
    p.locator('.assist-results .assist-actions button').last.click()
    assert p.evaluate("reviewResponses.snapshot().entries[0].links.length") == 1
    p.get_by_role('button', name='AI 辅助', exact=True).click()
    mode.select_option('draft')
    send(p)
    assert not p.evaluate("reviewResponses.snapshot().entries[0].reply")
    p.get_by_role('button', name='填入回复草稿').click()
    expect(p.locator('#author-response')).to_have_value('MODEL-ONLY <img src=x onerror=alert(1)>')
    p.get_by_role('button', name='AI 辅助', exact=True).click()
    mode.select_option('check')
    send(p)
    assert any(s['id'] == 'R' for s in json.loads(calls[-1]['messages'][1]['content']))
    assert p.evaluate("reviewResponses.snapshot().entries[0].state") != 'done'


def test_language_bilingual_and_stop(browser_model):
    p, calls, _, gate = browser_model
    open_tool(p, 'assist')
    mode = p.locator('#assist-mode')
    mode.select_option('language')
    send(p)
    data = json.loads(calls[-1]['messages'][1]['content'])
    assert len(data) == 1 and data[0]['id'].startswith('N')
    mode.select_option('bilingual')
    expect(p.locator('#assist-enable')).to_be_disabled()
    p.keyboard.press('Escape')
    p.evaluate("""() => {
      const c=reviewRevision.getChanges().find(c=>c.after);
      reviewArchive.merge({translations:[{id:'new-'+c.after.id,label:'原文',text:'测试译文'}]});
    }""")
    open_tool(p, 'assist')
    mode.select_option('bilingual')
    send(p)
    assert json.loads(calls[-1]['messages'][1]['content'])[-1]['text'] == '测试译文'
    mode.select_option('summary')
    gate.clear()
    p.locator('#assist-enable').check()
    p.locator('#assist-send').click()
    p.locator('#assist-stop').click()
    gate.set()
    expect(p.locator('#assist [role=status]')).to_contain_text('已停止等待')
    expect(p.locator('.assist-results article')).to_have_count(0)


def test_static_and_unconfigured_do_not_send(build, browser_page):
    p = browser_page
    report = build()
    p.goto(report.single_html.as_uri())
    open_tool(p, 'assist')
    expect(p.locator('#assist-destination')).to_contain_text('静态报告')
    expect(p.locator('#assist-enable')).to_be_disabled()
    with server_context(create_server(report.directory)) as base:
        p.goto(base+'/report.html')
        open_tool(p, 'assist')
        expect(p.locator('#assist-destination')).to_contain_text('尚未配置')
        expect(p.locator('#assist-send')).to_be_disabled()


def test_only_selected_excerpt_is_shared(browser_model):
    p, calls, _, _ = browser_model
    p.evaluate("""() => {
      const unit=reviewAnnotations.getContent().units.find(u=>u.kind==='text' && u.text.includes('held-out'));
      const root=document.querySelector(unit.selector);
      const range=reviewAnnotations.coordinates(root).range(0,8);
      getSelection().removeAllRanges(); getSelection().addRange(range);
      root.dispatchEvent(new MouseEvent('mouseup',{bubbles:true}));
    }""")
    p.get_by_role('button', name='检查选文', exact=True).click()
    expect(p.locator('#assist-mode')).to_have_value('language')
    send(p)
    assert json.loads(calls[0]['messages'][1]['content']) == [{'id':'P1', 'text':'Accuracy'}]


def test_figure_metadata_excluded_from_both_exports(browser_page, tmp_path):
    from test_proofing import make_report
    p = browser_page
    p.goto(make_report(tmp_path).single_html.as_uri())
    open_tool(p, 'assist')
    p.locator('.assist-picker .assist-actions button').click()
    if not p.locator('.assist-list :checked').count():
        p.locator('.assist-picker .assist-actions button').click()
    text = p.locator('.assist-preview').inner_text()
    assert 'Validation results' in text
    assert 'plot.png' not in text and 'main.tex' not in text and '原文位置' not in text
    p.keyboard.press('Escape')
    open_tool(p, 'team')
    p.get_by_role('button', name='＋ 新建任务').click()
    p.get_by_label('任务标题').fill('Check axis')
    p.get_by_label('关联主变更').select_option(index=1)
    p.get_by_role('button',name='保存任务').click()
    p.get_by_role('button',name='导出与分享').click()
    p.get_by_label('包含关联原文节选').check()
    text = p.locator('.team-brief').inner_text()
    assert 'Validation results' in text and 'main.tex' not in text and 'plot.png' not in text
