from hashlib import sha256
import json
import sys
from threading import Thread
from types import SimpleNamespace

import pytest

from latex_review import translation_settings as prefs
from latex_review.translation import TranslationConfig, _api_key, cache_key
from latex_review.serve import create_server
from test_live_translation import paper
from test_translation import provider, translation_report, _wait


@pytest.fixture
def keychain(monkeypatch):
    # Exercise the macOS HTTP paths and actual account hashing on Linux CI too.
    monkeypatch.setattr(prefs, 'supported', lambda: True)
    saved = {}

    class Keyring:
        def get_password(self, service, account):
            return saved.get(account)

        def set_password(self, service, account, key):
            saved[account] = key

    monkeypatch.setitem(sys.modules, 'keyring.backends.macOS', SimpleNamespace(Keyring=Keyring))
    return saved


@pytest.mark.parametrize('live', [True, False])
def test_web_settings(tmp_path, translation_report, provider, isolated_browser, keychain, live):
    config, calls, _, _ = provider
    report = translation_report[0].directory
    output = paper(tmp_path)[1] if live else report
    with create_server(output) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            page = isolated_browser.new_page()
            page.set_default_timeout(5000)
            page.goto(f'http://127.0.0.1:{server.server_port}/report.html', wait_until='domcontentloaded')
            if not live:
                page.click('#report-more > summary')
            page.click('#translation-settings')
            dialog = page.locator('dialog.translation-preferences')
            dialog.wait_for()
            assert 'blur(' in dialog.evaluate("node => getComputedStyle(node, '::backdrop').backdropFilter")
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
            if not live:
                page.click('#report-more > summary')
            page.click('#translation-settings')
            dialog.wait_for()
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


def test_switch_services_and_fetch_before_applying(translation_report, provider, isolated_browser, keychain):
    config, calls, _, _ = provider
    report = translation_report[0].directory
    with create_server(report, translation_config=config) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            page = isolated_browser.new_page(viewport={'width': 390, 'height': 740})
            page.set_default_timeout(5000)
            base = f'http://127.0.0.1:{server.server_port}/'
            page.goto(base + 'report.html', wait_until='domcontentloaded')
            dialog = page.locator('dialog.translation-preferences')
            picker = dialog.locator('[name=profile_id]')
            models = dialog.locator('[aria-label=可用模型]')

            def open_settings():
                page.click('#report-more > summary')
                page.click('#translation-settings')
                dialog.wait_for()

            def apply():
                dialog.get_by_text('保存并应用').click()
                dialog.wait_for(state='hidden')

            open_settings()
            assert page.input_value('[name=base_url]') == config.base_url
            page.fill('[name=profile_name]', '主服务')
            page.fill('[name=api_key]', 'mock-secret')
            page.click('.fetch-models')
            models.select_option('model-A')
            page.select_option('[name=reasoning_effort]', 'high')
            apply()
            open_settings()
            first = picker.input_value()
            assert first
            dialog.get_by_text('新增服务').click()
            assert not models.is_visible()
            assert all(not page.input_value(f'[name={field}]') for field in
                       ('base_url', 'model', 'api_key', 'reasoning_effort', 'profile_name'))
            page.fill('[name=profile_name]', '备用服务')
            page.fill('[name=base_url]', config.base_url + '/alternate')
            page.fill('[name=api_key]', 'second-secret')
            page.fill('[name=model]', 'other-model')
            apply()
            assert not calls
            page.click('#translate-all')
            _wait(lambda: len(server.translation.results) == 2)
            assert all(call['path'] == '/v1/alternate/chat/completions'
                       and call['authorization'] == 'Bearer second-secret'
                       and call['body']['model'] == 'other-model' for call in calls)
            open_settings()
            second = picker.input_value()
            assert second and second != first
            assert dialog.evaluate('el => el.scrollWidth <= el.clientWidth')
            page.fill('[name=api_key]', 'unsaved-secret')
            picker.select_option(first)
            assert not page.input_value('[name=api_key]')
            assert page.input_value('[name=base_url]') == config.base_url
            assert page.input_value('[name=model]') == 'model-A'
            assert page.input_value('[name=reasoning_effort]') == 'high'
            page.click('.fetch-models')
            models.wait_for()
            assert models.input_value() == 'model-A'
            assert server.translation.config.profile_id == second
            picker.select_option(second)
            assert not models.is_visible()
            assert page.input_value('[name=model]') == 'other-model'
            assert not page.input_value('[name=reasoning_effort]')
            picker.select_option(first)
            apply()
            assert not server.translation.results
            calls.clear()
            page.click('#translate-all')
            _wait(lambda: len(server.translation.results) == 2)
            assert all(call['path'] == '/v1/chat/completions'
                       and call['authorization'] == 'Bearer mock-secret'
                       and call['body']['model'] == 'model-A'
                       and call['body']['reasoning_effort'] == 'high' for call in calls)
            with create_server(report) as reopened:
                assert reopened.translation.config.profile_id == first
                assert _api_key(reopened.translation.config) == 'mock-secret'
                assert len(reopened.translation.results) == 2
            public = prefs.preferences().read_text() + page.content()
            for path in ('settings', 'status', 'export'):
                public += page.request.get(base + 'api/translation/' + path).text()
            for secret in ('mock-secret', 'second-secret', 'unsaved-secret'):
                assert secret not in public
        finally:
            server.shutdown()


def test_legacy_settings_and_same_url_credentials(keychain, provider):
    config, _, _, _ = provider
    legacy = prefs.settings(config)
    path = prefs.preferences()
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(legacy))
    keychain[sha256(config.base_url.encode()).hexdigest()] = 'old-secret'
    current = prefs.load_preferences(config)
    original = current.profile_id
    assert original and _api_key(current) == 'old-secret'
    assert cache_key({'sentences': []}, current) == cache_key({'sentences': []}, config)
    assert json.loads(path.read_text()) == legacy

    def save(body, key, default):
        selected = prefs.select_profile(body, key, default)
        updated = prefs.configured(selected, default)
        prefs.save_preferences(updated, key, selected['profile_name'])
        return updated

    new = dict(legacy, profile_id='', profile_name='第二个账号', model='model-B')
    with pytest.raises(prefs.TranslationError, match='API Key'):
        save(new, '', current)
    second = save(new, 'mock-secret', current)
    assert len(keychain) == 2
    assert prefs.models(prefs.select_profile({'profile_id': second.profile_id}, '', current), '') == ['model-A', 'model-B']
    assert _api_key(second) == 'mock-secret' and _api_key(current) == 'old-secret'
    restored = prefs.load_preferences(config)
    assert restored == second
    assert restored.max_retries == config.max_retries
    assert len(prefs.dialog_settings(restored)['profiles']) == 2
    with pytest.raises(prefs.TranslationError, match='API Key'):
        save(dict(new, profile_id=second.profile_id, base_url='https://example.org'), '', second)
    with pytest.raises(prefs.TranslationError, match='服务配置'):
        save(dict(new, profile_id='unknown'), 'not-saved', second)
    assert prefs.load_preferences(config) == second
    # Older report scripts only submit the three flat settings fields.
    edited = save(dict(legacy, model='another-model'), '', second)
    assert edited.profile_id == second.profile_id and _api_key(edited) == 'mock-secret'
    assert save({'profile_id': original}, '', edited) == current
    assert _api_key(prefs.load_preferences(config)) == 'old-secret'
    assert len(prefs.dialog_settings(current)['profiles']) == 2
    assert 'secret' not in path.read_text()


def test_failed_save_keeps_active_service(translation_report, provider, keychain, monkeypatch):
    from urllib.error import HTTPError
    from urllib.request import Request, urlopen

    config = prefs.configured(prefs.settings(provider[0]), None)
    prefs.save_preferences(config, 'old-secret')
    before = prefs.preferences().read_bytes()

    def cannot_save(self, service, account, key):
        raise OSError('private ' + key)

    monkeypatch.setattr(sys.modules['keyring.backends.macOS'].Keyring, 'set_password', cannot_save)
    with create_server(translation_report[0].directory) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            previous = server.translation
            body = dict(prefs.settings(config), profile_id='', model='new-model', api_key='new-secret')
            request = Request(f'http://127.0.0.1:{server.server_port}/api/translation/settings',
                              data=json.dumps(body).encode(), headers={'Content-Type': 'application/json',
                              'X-LaTeX-Review-Token': server.translation_token})
            with pytest.raises(HTTPError) as error:
                urlopen(request, timeout=5)
            assert error.value.code == 400
            message = json.load(error.value)['message']
            assert '钥匙串' in message and 'secret' not in message
            assert server.translation is previous and previous.snapshot()['available']
            assert prefs.preferences().read_bytes() == before
            assert _api_key(previous.config) == 'old-secret'
        finally:
            server.shutdown()
