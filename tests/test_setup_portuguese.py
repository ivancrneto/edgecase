"""First setup, the encryption upgrade and the recovery key, in Portuguese."""
import html
import json
import re
import shutil
import subprocess

import pytest
from flask import render_template

from core import i18n, migrate_crypto
from web.app import app
from web.blueprints import auth

KEY = 'ABCDE-FGHIJ-KLMNO'
SCREENS = {
    'setup': ('upgrading.html', {'migrate_token': 't', 'first_run': True}),
    'upgrade': ('upgrading.html', {'migrate_token': 't', 'first_run': False}),
    'key': ('recovery_key.html', {'recovery_key': KEY, 'token': 't'}),
    'expired': ('recovery_key.html', {'expired': True, 'pending': True}),
    'confirmed': ('recovery_key.html', {'expired': True, 'pending': False}),
}
needs_node = pytest.mark.skipif(not shutil.which('node'), reason='needs node')


def render(screen, language):
    i18n.set_language(language)
    template, values = SCREENS[screen]
    with app.test_request_context():
        return render_template(template, **values)


def script(page):
    return re.findall(r'<script>(.*?)</script>', page, re.S)[-1]


@pytest.mark.parametrize('screen', SCREENS)
def test_no_text_is_left_in_english(screen):
    def texts(language):
        page = re.sub(r'<(script|style)\b.*?</\1>|<!--.*?-->', '', render(screen, language), flags=re.S)
        return {' '.join(html.unescape(text).split()) for text in re.findall(r'>([^<]+)<', page)}

    english, portuguese = texts('en'), texts('pt_BR')
    assert {t for t in english & portuguese if re.search('[A-Za-z]{2}', t)} <= {KEY}
    assert '<html lang="pt-BR">' in render(screen, 'pt_BR')


@needs_node
@pytest.mark.parametrize('screen', ['setup', 'upgrade', 'key'])
def test_awkward_translations_do_not_break_the_scripts(screen, monkeypatch, tmp_path):
    awkward = """d'água "x" </script> \\ """
    monkeypatch.setitem(app.jinja_env.globals, '_', lambda text: awkward + text)
    source = script(render(screen, 'en'))
    assert '&#39;' not in source and '&#34;' not in source
    (tmp_path / 'page.js').write_text(source, encoding='utf-8')
    subprocess.run(['node', '--check', str(tmp_path / 'page.js')], check=True)


def run(source):
    return json.loads(subprocess.run(['node', '-e', source], capture_output=True, text=True,
                                     check=True).stdout)


ENGLISH_FILE = """EdgeCase Equalizer recovery key
Created: DATE

ABCDE-FGHIJ-KLMNO

This key opens your practice file WITHOUT the master password.
Anyone who has it has full access to your client records.

Keep it somewhere private and separate from your password —
the way you would keep a spare key to your office. A downloaded
copy sitting in Downloads is not that place; move it somewhere
secure, or print it, and delete the download.

If it is ever lost or exposed, issue a new one from Settings,
which immediately retires this one.
"""


@needs_node
@pytest.mark.parametrize('language', ['en', 'pt_BR'])
def test_the_downloaded_key_file(language):
    text = run("""
        const made = {}, handlers = {};
        const element = id => made[id] ||= {textContent: id === 'recovery-key-value' ? ' %s ' : '',
            closest: () => null, click() {}, addEventListener(_e, f) { handlers[id] = f; }};
        const document = {getElementById: element, createElement: () => element('link'),
            body: {appendChild() {}, removeChild() {}}};
        const window = {addEventListener() {}};
        let file;
        Blob = class { constructor(parts) { file = parts[0]; } };
        URL = {createObjectURL: () => '', revokeObjectURL() {}};
        setTimeout = () => {};
        %s
        handlers['download-recovery-key']();
        console.log(JSON.stringify(file.replace(/\\d{4}-\\d\\d-\\d\\d/, 'DATE')));
        """ % (KEY, script(render('key', language))))
    if language == 'en':
        assert text == ENGLISH_FILE
    else:
        assert text.splitlines()[1:4] == ['Criada em: DATE', '', KEY]
        assert 'SEM a senha mestra' in text
        assert not re.search(r'\b(key|password|Settings|Created)\b', text)


def events(client, token):
    body = client.get(f'/migrate/stream?token={token}').get_data(as_text=True)
    return [json.loads(line[6:])['message'] for line in body.splitlines() if line.startswith('data: ')]


def test_setup_progress_and_failures(bare_client, monkeypatch):
    i18n.set_language('pt_BR')
    assert events(bare_client, 'stale') == ['O tempo para concluir esta etapa expirou. Entre novamente.']

    def fail(password):
        raise RuntimeError('disk 100% full')
    monkeypatch.setattr(migrate_crypto, 'migrate_to_v3', fail)
    monkeypatch.setattr(migrate_crypto, 'install_crypto_version', lambda: 2)
    working, failed = events(bare_client, auth._store_migration_handoff('p'))
    assert 'não feche o aplicativo' in working
    assert 'disk 100% full' in failed and 'Seus dados não foram alterados' in failed

    monkeypatch.setattr(migrate_crypto, 'install_crypto_version', lambda: 3)
    _working, failed = events(bare_client, auth._store_migration_handoff('p'))
    assert 'disk 100% full' in failed and 'Seus registros estão seguros' in failed


def test_the_key_must_be_confirmed(client):
    i18n.set_language('pt_BR')
    page = client.post('/recovery-key', data={'token': auth._store_recovery_handoff(KEY)})
    assert 'Confirme que você salvou sua chave de recuperação.' in page.get_data(as_text=True)
