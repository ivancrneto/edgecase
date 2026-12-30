"""The main screen, and what every page shares, in Portuguese."""
import html
import json
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

import pytest

from core import i18n, migrate_crypto
from web.app import app, backup_utils

STATIC = Path(__file__).resolve().parent.parent / 'web' / 'static' / 'js'


def visible(page):
    """The page's text as read: no scripts, styles or comments."""
    page = re.sub(r'<(script|style)\b.*?</\1>|<!--.*?-->', ' ', page, flags=re.S)
    return ' '.join(html.unescape(re.sub(r'<[^>]+>', ' ', page)).split())


@pytest.fixture
def main_screen(client, app_db):
    """main_screen(query='') -> the page's HTML, in Portuguese, with one client per type."""
    for n, client_type in enumerate(app_db.get_all_client_types()):
        app_db.add_client({'file_number': f'P-{n}', 'first_name': '<img src=x>',
                           'last_name': f'Silva{n}', 'type_id': client_type['id']})
    i18n.set_language('pt_BR')

    def page(query=''):
        response = client.get('/' + query)
        assert response.status_code == 200
        return response.get_data(as_text=True)
    return page


def all_types(app_db):
    return '&'.join(f"type={t['id']}" for t in app_db.get_all_client_types())


def test_main_screen_in_portuguese(main_screen, app_db):
    page = main_screen('?' + all_types(app_db))
    text = visible(page)
    assert '<html lang="pt-BR">' in page
    for portuguese in ('Clientes ativos', 'A faturar', 'Cobranças pendentes', 'Livro-caixa',
                       'Extratos', 'Gerenciar', 'Lista de espera', 'Filtro: 2 tipos',
                       'Ordenar: Sobrenome', 'Nunca', 'Sair'):
        assert portuguese in text
    for english in ('Clients', 'Unbilled', 'Ledger', 'Settings', 'Sort', 'Filter', 'Never',
                    'Paid', 'Overdue', 'Session', 'Server', 'Warning', 'Delete', 'Log'):
        assert not re.search(rf'\b{english}\b', text), english
    assert '<img src=x>' not in page


def test_only_the_default_type_names_are_translated(main_screen, app_db):
    text = visible(main_screen('?' + all_types(app_db)))
    assert 'Ativo' in text and 'Inativo' in text
    stored = [t['name'] for t in app_db.get_all_client_types()]
    assert sorted(stored) == ['Active', 'Inactive']

    app_db.add_client_type({'name': 'Statements', 'color': '#000', 'color_name': 'teal',
                            'bubble_color': '#fff', 'retention_period': 10})
    assert 'Statements' in visible(main_screen())


def test_unknown_sort_is_shown_as_typed(main_screen):
    assert 'Ordenar: Odd &lt;B&gt;' in main_screen('?sort=odd_<b>')


def test_empty_list_in_portuguese(client):
    i18n.set_language('pt_BR')
    assert 'Nenhum cliente ainda' in visible(client.get('/').get_data(as_text=True))


def test_banners_and_backup_warning(client, monkeypatch):
    monkeypatch.setattr(migrate_crypto, 'recovery_key_pending', lambda: True)
    monkeypatch.setattr(backup_utils, 'check_restore_pending', lambda: True)
    with client.session_transaction() as session:
        session['backup_warning'] = 'disk <full>'
    i18n.set_language('pt_BR')
    page = client.get('/').get_data(as_text=True)
    text = visible(page)
    for portuguese in ('Nenhuma chave de recuperação registrada.', 'Há uma restauração pendente',
                       'O backup automático falhou', 'disk <full>'):
        assert portuguese in text
    assert 'disk &lt;full&gt;' in page


def test_the_countdown_and_the_deletion_count_keep_their_places(client):
    """Scripts write into these two elements by id."""
    i18n.set_language('pt_BR')
    page = client.get('/').get_data(as_text=True)
    assert 'em <strong id="timeout-countdown">--</strong> segundos' in page
    assert 'permanentemente <strong id="delete-count"></strong>' in page


def test_the_clock_date(client):
    now = datetime.now()
    english = client.get('/').get_data(as_text=True)
    assert now.strftime(f'id="current-date">%B {now.day}, %Y<') in english
    i18n.set_language('pt_BR')
    portuguese = client.get('/').get_data(as_text=True)
    month = i18n.gettext(now.strftime('%B'))
    assert f'id="current-date">{now.day} de {month} de {now.year}<' in portuguese


def test_nothing_selected_for_deletion(client):
    i18n.set_language('pt_BR')
    r = client.post('/api/retention-delete', json={'client_ids': []})
    assert r.status_code == 400 and r.json['error'] == 'Nenhum cliente selecionado'


def run_main_view(script):
    """Run main_view.js with a pretend page; answers what the script prints."""
    catalog = json.dumps(i18n.script_catalog())
    source = ''.join((STATIC / name).read_text(encoding='utf-8')
                     for name in ('shared_utils.js', 'main_view.js'))
    page = f"""
        const elements = {{}};
        const element = id => elements[id] ||= {{style: {{}}, classList: {{add() {{}}, remove() {{}}}}}};
        const document = {{getElementById: element, addEventListener() {{}}, querySelectorAll: () => checked}};
        const window = {{TRANSLATIONS: {catalog}, addEventListener() {{}}}};
        let checked = [];
        function escape(text) {{ return String(text).replace(/&/g, '&amp;').replace(/</g, '&lt;'); }}
        {source}
        escapeHtml = escape;
        {script}"""
    return json.loads(subprocess.run(['node', '-e', page], capture_output=True, text=True,
                                     check=True).stdout)


@pytest.mark.skipif(not shutil.which('node'), reason='needs node')
@pytest.mark.parametrize('language, date, button, minor', [
    ('en', 'December 5, 2026', 'Delete Selected (2)', 'Minor'),
    ('pt_BR', '5 de dezembro de 2026', 'Excluir selecionados (2)', 'Menor de idade')])
def test_main_screen_script(language, date, button, minor):
    i18n.set_language(language)
    shown = run_main_view("""
        const RealDate = Date;
        Date = class extends RealDate { constructor() { super(2026, 11, 5, 14, 5); } };
        updateClock();
        checked = [{value: '1'}, {value: '2'}];
        updateDeleteButton();
        showRetentionModal([{id: 7, full_name: '<img src=x>', file_number: 'F', is_minor: true}]);
        deleteSelectedClients();
        console.log(JSON.stringify([elements['current-date'].textContent,
            elements['delete-selected-btn'].textContent, elements['retention-list'].innerHTML,
            pendingDeleteIds]));""")
    assert shown[0] == date
    assert shown[1] == button
    assert minor in shown[2] and '<img' not in shown[2]
    assert shown[3] == [1, 2]


@pytest.mark.skipif(not shutil.which('node'), reason='needs node')
def test_awkward_translations_do_not_break_the_page_scripts(client, monkeypatch, tmp_path):
    awkward = """d'água "x" </script> `${y}` \\ """
    monkeypatch.setitem(app.jinja_env.globals, '_', lambda text: awkward + text)
    page = client.get('/').get_data(as_text=True)
    scripts = [s for s in re.findall(r'<script>(.*?)</script>', page, re.S) if s.strip()]
    assert len(scripts) >= 8
    for n, script in enumerate(scripts):
        assert '&#39;' not in script and '&#34;' not in script
        file = tmp_path / f'{n}.js'
        file.write_text(script, encoding='utf-8')
        subprocess.run(['node', '--check', str(file)], check=True)
