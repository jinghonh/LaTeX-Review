import json
from io import BytesIO
from threading import Thread
from unittest.mock import Mock

import pytest

from latex_review import terminology as terms
from latex_review.serve import create_server
from latex_review.translation import TranslationError, validate_translation
from test_live_translation import paper
from test_translation import provider, translation_report, _wait


def test_protection_order_plural_and_format():
    rows = terms.validate([['flow', '流', 'lock'], ['path flow', '路径流量', 'lock'],
                           ['UE', '', 'keep'], ['operator', '算子', 'prefer']])
    unit = {'sentences': [{'number': 1, 'text': 'Path flows [[LR_0]] UE operator',
                           'protected': [{'token': '[[LR_0]]', 'kind': 'math', 'latex': '$x$'}]}]}
    protected = terms.protect(unit, rows)
    s = protected['sentences'][0]
    assert s['text'] == '[[LR_1]] [[LR_0]] [[LR_2]] operator'
    assert s['hints'] == {'operator': '算子'}
    assert terms.restore(protected, [s['text']]) == ['路径流量 [[LR_0]] UE operator']
    with pytest.raises(TranslationError):
        validate_translation(protected, {'sentences': [{'id': 1, 'text': '[[LR_0]] [[LR_2]]'}]})
    assert not list(terms.matches('overflow cue ue', rows))


def test_extract_is_scoped_and_filters_hallucinated_terms(provider, monkeypatch):
    opener = Mock()
    rows = [['flow', '流量', 'lock'], ['absent', '不存在', 'lock']]
    opener.open.return_value = BytesIO(json.dumps({'choices': [{'message': {'content': json.dumps(rows)}}]}).encode())
    monkeypatch.setattr(terms, 'build_opener', lambda *_: opener)
    result, _, _ = terms.extract([{'sentences': [{'text': 'A flow.'}], 'private': 'secret'}], provider[0])
    assert result == rows[:1]
    assert b'secret' not in opener.open.call_args.args[0].data


@pytest.mark.parametrize('live', [True, False])
def test_edit_audit_and_local_repair(tmp_path, translation_report, provider, isolated_browser, monkeypatch, live):
    config, calls, _, _ = provider
    output = paper(tmp_path)[1] if live else translation_report[0].directory
    cache = tmp_path / 'cache'
    source = 'Editable content' if live else 'large gain'
    monkeypatch.setattr(terms, 'extract', lambda *args: ([[source, '候选', 'lock']], {}, .5))
    with create_server(output, translation_config=config, cache_directory=cache) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            page = isolated_browser.new_page()
            page.set_default_timeout(6000)
            page.route('https://**', lambda route: route.abort())
            page.goto(f'http://127.0.0.1:{server.server_port}/report.html')
            page.click('#translate-all')
            session = server.translation
            _wait(lambda: len(session.results) == len(session.keys))
            count = len(calls)
            if not live:
                page.click('#report-more > summary')
            page.click('#translation-terms')
            page.click('[data-action=extract]')
            page.fill('[aria-label=中文译法]', '专业译名')
            page.click('[data-action=save]')
            page.locator('.paper-terms details summary').click()
            page.click('[data-action=repair]')
            _wait(lambda: len(calls) == count + 1 and session.glossary('list', {})['report'][0]['hits'] == 1)
            assert len(calls) == count + 1
            if not live:
                page.click('#report-more > summary')
            page.click('#translation-terms')
            page.get_by_text('1 / 1', exact=True).first.wait_for()
            assert page.input_value('[aria-label=中文译法]') == '专业译名'
        finally:
            server.shutdown()
    with create_server(output, translation_config=config, cache_directory=cache) as reopened:
        assert reopened.translation.glossary('list', {})['report'][0]['hits'] == 1


def test_restore_spacing_is_local_to_terms():
    unit = {'sentences': [{'text': 'flow', 'protected': []}]}
    protected = terms.protect(unit, [['flow', '流量', 'lock']])
    assert terms.restore(protected, ['总 [[LR_0]] 的变化 x y']) == ['总流量的变化 x y']


def test_paper_cache_does_not_leak_between_reports(tmp_path, provider, translation_report):
    from latex_review.translation_session import TranslationSession
    report = translation_report[0].directory
    cache = tmp_path / 'shared'
    other = tmp_path / 'other'
    other.mkdir()
    (other / 'translation-units.json').write_bytes((report / 'translation-units.json').read_bytes())
    session = TranslationSession(report, provider[0], cache)
    rows = [['gain', '增益', 'lock']]
    try:
        session.glossary('save', {'terms': rows, 'previous': []})
        with pytest.raises(TranslationError):
            session.glossary('save', {'terms': [], 'previous': []})
        session.submit(list(session.units))
        _wait(lambda: len(session.results) == 2)
    finally:
        session.close()
    another = TranslationSession(other, provider[0], cache)
    try:
        assert another.glossary('list', {}) == {'terms': [], 'report': []}
        assert not another.results
    finally:
        another.close()
