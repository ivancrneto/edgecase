"""The app's language: one choice for the whole app, kept outside the database."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from core import i18n


def test_english_until_a_language_is_chosen():
    assert i18n.get_language() == 'en'
    assert i18n.gettext('Unlock') == 'Unlock'
    assert i18n.html_lang() == 'en'


def test_choice_survives_a_restart():
    i18n.set_language('pt_BR')
    i18n._language = None                       # as after a restart
    assert i18n.get_language() == 'pt_BR'
    assert i18n.html_lang() == 'pt-BR'


@pytest.mark.parametrize('content', [b'', b'xx', b'../../etc', b'\xff\xfe\x00'])
def test_an_unusable_file_means_english(content):
    i18n.language_file().write_bytes(content)
    assert i18n.get_language() == 'en'


def test_unknown_language_is_refused_and_nothing_changes():
    with pytest.raises(ValueError):
        i18n.set_language('xx')
    assert i18n.get_language() == 'en' and not i18n.language_file().exists()


def test_failed_write_keeps_the_old_language(monkeypatch, tmp_path):
    blocker = tmp_path / 'a-file'
    blocker.write_text('')
    monkeypatch.setattr(i18n, 'language_file', lambda: blocker / 'language')
    with pytest.raises(OSError):
        i18n.set_language('pt_BR')
    assert i18n.get_language() == 'en'


def test_blank_stays_blank_in_every_language():
    assert i18n.gettext('', 'pt_BR') == '' and i18n.gettext('', 'en') == ''


def test_untranslated_text_is_english():
    assert i18n.gettext('No such text', 'pt_BR') == 'No such text'
    assert i18n.ngettext('%(n)s cat', '%(n)s cats', 2, 'pt_BR') == '%(n)s cats'


def test_asking_for_another_language_does_not_switch():
    i18n.gettext('Unlock', 'pt_BR')
    assert i18n.get_language() == 'en'


def test_settings_offers_the_languages(client):
    page = client.get('/settings').get_data(as_text=True)
    assert '<option value="en" selected>English</option>' in page
    assert '<option value="pt_BR">Português (tradução em andamento)</option>' in page


def test_choosing_portuguese(client):
    assert client.post('/api/language', json={'language': 'pt_BR'}).json == {'success': True}
    assert i18n.get_language() == 'pt_BR'


@pytest.mark.parametrize('body', [
    {'language': 'xx'}, {}, {'language': None}, {'language': ['pt_BR']}, []])
def test_a_bad_choice_is_refused(client, body):
    r = client.post('/api/language', json=body)
    assert r.status_code == 400 and r.json['success'] is False
    assert i18n.get_language() == 'en'


def test_a_failed_save_is_reported(client, monkeypatch):
    def full(code):
        raise OSError('disk full')
    monkeypatch.setattr(i18n, 'set_language', full)
    r = client.post('/api/language', json={'language': 'pt_BR'})
    assert r.status_code == 500 and r.json['success'] is False
    assert 'disk full' in r.json['error']


def test_logged_out_cannot_change_it(bare_client, monkeypatch):
    monkeypatch.setattr('flask_wtf.csrf.validate_csrf', lambda *a, **k: None)
    bare_client.post('/api/language', json={'language': 'pt_BR'})
    assert i18n.get_language() == 'en'


@pytest.mark.skipif(not shutil.which('node'), reason='needs node')
@pytest.mark.parametrize('reply, shown', [
    ("async () => ({json: async () => ({success: true})})", 'pt_BR'),
    ("async () => ({json: async () => ({success: false, error: 'disk full'})})", 'en'),
    ("async () => { throw new Error('offline'); }", 'en')])
def test_the_selector_shows_the_saved_language(client, reply, shown):
    page = client.get('/settings').get_data(as_text=True)
    saved = re.search(r'<select id="language"[^>]* data-saved="(\w+)"', page)
    assert saved and saved[1] == 'en'
    source = (Path(__file__).parent.parent / 'web/static/js/settings.js').read_text(encoding='utf-8')
    function = re.search(r'async function saveLanguage\(\) \{.*?\n\}\n', source, re.S)[0]
    script = f"""
        const select = {{value: 'pt_BR', dataset: {{saved: 'en'}}}};
        const document = {{getElementById: () => select}};
        const window = {{setChoicesValue: (id, value) => {{ select.value = value; }}}};
        const messages = [];
        const showMessage = text => messages.push(text), showSectionStatus = () => {{}};
        const fetch = {reply};
        {function}
        saveLanguage().then(() => console.log(JSON.stringify(
            [select.value, select.dataset.saved, messages.length])));"""
    out = subprocess.run(['node', '-e', script], capture_output=True, text=True, check=True).stdout
    assert json.loads(out) == [shown, shown, 0 if shown == 'pt_BR' else 1]
