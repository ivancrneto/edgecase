"""The login page in Portuguese, and unchanged in English."""
import html
import re
import shutil
import subprocess

import pytest

from core import i18n
from web.blueprints import auth


@pytest.fixture
def login(bare_client, monkeypatch):
    """login(language, first_run, data=None) -> the page, as the reader sees it."""
    monkeypatch.setattr('flask_wtf.csrf.validate_csrf', lambda *a, **k: None)

    def page(language, first_run, data=None):
        i18n.set_language(language)
        monkeypatch.setattr(auth, 'is_first_run', lambda: first_run)
        r = bare_client.post('/login', data=data) if data else bare_client.get('/login')
        assert r.status_code == 200
        return html.unescape(r.get_data(as_text=True))
    return page


def test_login_page_in_portuguese(login):
    page = login('pt_BR', first_run=False)
    for text in ('<html lang="pt-BR">', 'Desbloquear',
                 'Digite sua senha mestra para continuar'):
        assert text in page
    for text in ('Unlock', 'Enter your master password'):
        assert text not in page


def test_first_run_in_portuguese(login):
    page = login('pt_BR', first_run=True)
    for text in ('Criar senha mestra', 'Confirmar senha', 'Use pelo menos 12 caracteres.'):
        assert text in page


def test_login_page_in_english_is_unchanged(login):
    page = login('en', first_run=False)
    for text in ('<html lang="en">', 'Unlock Database', 'Enter your master password to continue'):
        assert text in page


def test_lockout_in_portuguese(login, monkeypatch):
    monkeypatch.setattr(auth, '_check_rate_limit', lambda: (True, 90))
    page = login('pt_BR', first_run=False)
    for text in ('Muitas tentativas incorretas.', '<span id="countdown">90</span>',
                 'let remaining = 90;'):
        assert text in page


@pytest.mark.parametrize('password, confirm, error', [
    ('a-long-password', 'another-password', 'As senhas não coincidem'),
    ('short', 'short', 'A senha deve ter pelo menos 12 caracteres')])
def test_errors_in_portuguese(login, password, confirm, error):
    page = login('pt_BR', first_run=True,
                 data={'password': password, 'confirm_password': confirm})
    assert f'<div class="error">{error}</div>' in page


@pytest.mark.parametrize('language, error', [
    ('pt_BR', 'Senha incorreta'),
    ('en', 'Database error: Invalid master password.')])
def test_wrong_password(login, monkeypatch, language, error):
    """The usual refusal: a current install, whose key file rejects the password."""
    from core import encryption_v3 as v3
    v3.write_keyinfo(v3.build_keyinfo(
        v3.new_master(), 'the-right-password', v3.generate_recovery_key()))
    monkeypatch.setattr(auth, '_login_attempts', {})
    page = login(language, first_run=False, data={'password': 'wrong'})
    assert f'<div class="error">{error}</div>' in page


@pytest.mark.skipif(not shutil.which('node'), reason='needs node')
@pytest.mark.parametrize('first_run', [True, False])
@pytest.mark.parametrize('lockout', [0, 90])
def test_no_translation_can_break_the_login_scripts(
        bare_client, monkeypatch, first_run, lockout, tmp_path):
    from web.app import app
    awkward = "d'água </script> \"%(n)s\""
    monkeypatch.setitem(app.jinja_env.globals, 'gettext', lambda text: awkward)
    monkeypatch.setitem(app.jinja_env.globals, '_', lambda text: awkward)
    monkeypatch.setitem(app.jinja_env.globals, 'ngettext', lambda s, p, n: awkward)
    monkeypatch.setattr(auth, 'is_first_run', lambda: first_run)
    monkeypatch.setattr(auth, '_check_rate_limit', lambda: (bool(lockout), lockout))
    page = bare_client.get('/login').get_data(as_text=True)
    scripts = re.findall(r'<script>(.*?)</script>', page, re.S)
    assert len(scripts) == (2 if first_run else 1)
    for script in scripts:
        assert '&#39;' not in script      # the reader would see it as written
        file = tmp_path / 'script.js'
        file.write_text(script, encoding='utf-8')
        subprocess.run(['node', '--check', str(file)], check=True)
