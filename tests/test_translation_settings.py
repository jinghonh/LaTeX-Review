import sys
from threading import Thread

import pytest

from latex_review import translation_settings as prefs
from latex_review.serve import create_server
from test_live_translation import paper
from test_translation import provider, translation_report, _wait


@pytest.mark.skipif(sys.platform != 'darwin', reason='macOS Keychain')
@pytest.mark.parametrize('live', [True, False])
def test_web_settings(tmp_path, translation_report, provider, isolated_browser, monkeypatch, live):
    from keyring.backends.macOS import Keyring
    saved = {}
    monkeypatch.setattr(Keyring, 'get_password', lambda self, service, account: saved.get(account))
    monkeypatch.setattr(Keyring, 'set_password', lambda self, service, account, key: saved.update({account: key}))
    config, calls, _, _ = provider
    report = translation_report[0].directory
    output = paper(tmp_path)[1] if live else report
    with create_server(output) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            page = isolated_browser.new_page()
            page.set_default_timeout(5000)
            page.goto(f'http://127.0.0.1:{server.server_port}/report.html', wait_until='domcontentloaded')
            page.click('#translation-settings')
            page.fill('[name=base_url]', config.base_url)
            page.fill('[name=api_key]', 'mock-secret')
            page.click('.fetch-models')
            page.select_option('[aria-label=可用模型]', 'model-B')
            page.select_option('[name=reasoning_effort]', 'high')
            page.click('dialog.translation-preferences [type=submit]')
            page.wait_for_selector('dialog.translation-preferences', state='hidden')
            page.click('#translate-all')
            _wait(lambda: bool(server.translation.results))
            assert calls[0]['authorization'] == 'Bearer mock-secret'
            assert calls[0]['body']['model'] == 'model-B'
            assert calls[0]['body']['reasoning_effort'] == 'high'
            page.click('#translation-settings')
            assert not page.input_value('[name=api_key]')
            assert 'mock-secret' not in prefs.preferences().read_text()
            assert 'mock-secret' not in page.content()
            page.fill('[name=api_key]', 'other-secret')
            page.fill('[name=base_url]', config.base_url + '/other')
            assert not page.input_value('[name=api_key]')
            page.click('.fetch-models')
            page.get_by_text('请为此 Base URL 输入 API Key。').wait_for()
            with create_server(report) as other:
                assert other.translation.config.model == 'model-B'
                assert other.translation.snapshot()['available']
        finally:
            server.shutdown()


def test_settings_preserve_rules_and_separate_effort_cache():
    from latex_review.translation import TranslationConfig, cache_key

    default = TranslationConfig('https://example.org/v1', 'model', glossary={'gain': '增益'})
    body = prefs.settings(default)
    body['base_url'] += '/chat/completions'
    current = prefs.configured(body, default)
    assert current.glossary == default.glossary
    unit = {'sentences': []}
    assert cache_key(unit, current) == cache_key(unit, default)
    high = prefs.configured(dict(body, reasoning_effort='high'), default)
    assert cache_key(unit, high) != cache_key(unit, current)
    with pytest.raises(ValueError):
        prefs.configured(dict(body, reasoning_effort='invalid'), default)
    with pytest.raises(ValueError):
        prefs.configured(dict(body, base_url='http://example.org/v1'), default)


def test_openai_root(monkeypatch):
    from io import BytesIO
    from unittest.mock import Mock

    opener = Mock()
    def fetch(request, timeout):
        assert request.full_url == 'https://api.openai.com/v1/models'
        return BytesIO(b'{"data":[{"id":"example"}]}')

    opener.open.side_effect = fetch
    monkeypatch.setattr(prefs, 'build_opener', lambda handler: opener)
    for suffix in ('', '/', '/v1', '/v1/chat/completions'):
        body = {'base_url': 'https://api.openai.com' + suffix, 'model': 'example'}
        assert prefs.models(body, 'test') == ['example']
        assert prefs.configured(body, None).endpoint == 'https://api.openai.com/v1/chat/completions'
    assert prefs._address({'base_url': 'https://example.org'}) == 'https://example.org'


@pytest.mark.parametrize('code, hint', [(401, '认证失败'), (404, '找不到模型列表接口')])
def test_model_error(monkeypatch, code, hint):
    from unittest.mock import Mock
    from urllib.error import HTTPError

    opener = Mock()
    opener.open.side_effect = HTTPError('https://example.org/models', code, 'sensitive', {}, None)
    monkeypatch.setattr(prefs, 'build_opener', lambda handler: opener)
    with pytest.raises(prefs.TranslationError, match=hint) as error:
        prefs.models({'base_url': 'https://example.org'}, 'test')
    assert 'sensitive' not in str(error.value)
