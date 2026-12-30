"""The client file and Add Client in Portuguese."""
import html
import json
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

import pytest

from core import i18n

STATIC = Path(__file__).resolve().parent.parent / 'web' / 'static' / 'js'
NOW = int(datetime.now().replace(hour=12).timestamp())


def shown_texts(page):
    """Every piece of text on the page, and the ones in its placeholders and tooltips."""
    page = re.sub(r'<(script|style)\b.*?</\1>|<!--.*?-->', '', page, flags=re.S)
    found = re.findall(r'>([^<]+)<', page) + re.findall(r'(?:title|placeholder)="([^"]+)"', page)
    return [' '.join(html.unescape(text).split()) for text in found]


def visible(page):
    return ' '.join(' '.join(shown_texts(page)).split())


@pytest.fixture
def client_id(app_db):
    """A client with one entry of each kind, a link and a credit."""
    type_id = app_db.get_all_client_types()[0]['id']
    ids = [app_db.add_client({'file_number': f'P-{n}', 'first_name': name, 'last_name': 'Silva',
                              'type_id': type_id}) for n, name in enumerate(('Ana', 'Bia'))]
    app_db.create_link_group(ids, 'couples', 50, {})
    entries = [
        {'class': 'session', 'session_date': NOW, 'fee': 150, 'duration': 50, 'locked': 1},
        {'class': 'session', 'session_date': NOW, 'duration': 50},
        {'class': 'session', 'session_date': NOW, 'is_consultation': 1, 'locked': 1},
        {'class': 'communication', 'comm_date': NOW, 'comm_recipient': 'to_client', 'comm_type': 'phone'},
        {'class': 'communication', 'comm_date': NOW, 'comm_recipient': 'internal_note',
         'comm_type': 'administrative'},
        {'class': 'absence', 'absence_date': NOW, 'format': 'family', 'fee': 10},
        {'class': 'item', 'item_date': NOW, 'base_price': 10, 'tax_rate': 5, 'fee': 10.5},
        {'class': 'upload', 'upload_date': NOW},
        {'class': 'profile', 'is_minor': 1, 'guardian1_name': 'Zé', 'phone': '1'},
    ]
    for n, entry in enumerate(entries):
        entry_id = app_db.add_entry({'client_id': ids[0], 'description': f'd{n}', **entry})
        if entry.get('locked'):
            app_db.lock_entry(entry_id)
    return ids[0]


def test_client_file_in_portuguese(client, client_id):
    i18n.set_language('pt_BR')
    text = visible(client.get(f'/client/{client_id}').get_data(as_text=True))
    month = i18n.gettext(datetime.now().strftime('%B')).capitalize()
    for portuguese in ('Histórico de sessões', '2 sessões, 1 consulta inicial, 1 falta neste ano',
                       'Filtro: 6 tipos', '8 registros', month, 'Rascunho', 'Para o cliente',
                       'Nota interna', 'Administrativo', 'Telefone', 'Família', '0 arquivo',
                       'Vínculo: Casal', 'Menor de idade', 'Ativo'):
        assert portuguese in text, portuguese


def test_no_english_is_left(client, client_id, app_db):
    """Whatever reads the same in both languages is a name, a number or on this list."""
    empty = app_db.add_client({'file_number': 'P-9', 'first_name': 'Ana', 'last_name': 'Silva',
                               'type_id': app_db.get_all_client_types()[0]['id']})

    def texts(url, language):
        i18n.set_language(language)
        response = client.get(url)
        assert response.status_code == 200
        return set(shown_texts(response.get_data(as_text=True)))

    for url in (f'/client/{client_id}', f'/client/{empty}', '/add_client'):
        same = {text for text in texts(url, 'en') & texts(url, 'pt_BR')
                if re.search('[A-Za-z]{2}', text)}
        assert same <= {'Item', '50 min', '- min', 'Info', 'Ana Silva', 'Bia Silva', 'Backup'}, url


def test_english_values_stay_in_the_page_for_scripts(client, client_id):
    i18n.set_language('pt_BR')
    page = client.get(f'/client/{client_id}').get_data(as_text=True)
    assert sorted(re.findall(r'data-class="(\w+)"', page)) == [
        'absence', 'communication', 'communication', 'consultation', 'item',
        'session', 'session', 'upload']


def test_a_choice_the_app_does_not_know_is_shown_as_saved(client, app_db, client_id):
    app_db.add_entry({'client_id': client_id, 'class': 'communication', 'comm_date': NOW,
                      'description': 'x', 'comm_recipient': 'to_<b>', 'comm_type': 'fax'})
    i18n.set_language('pt_BR')
    page = client.get(f'/client/{client_id}').get_data(as_text=True)
    assert 'To &lt;B&gt;' in page and 'Fax' in page


def test_redacted_entry(client, app_db, client_id):
    entry_id = app_db.add_entry({'client_id': client_id, 'class': 'session', 'session_date': NOW,
                                 'description': 'secret'})
    app_db.lock_entry(entry_id)
    assert app_db.redact_entry(entry_id, 'wrong file')
    assert '[REDACTED]' in visible(client.get(f'/client/{client_id}').get_data(as_text=True))
    i18n.set_language('pt_BR')
    text = visible(client.get(f'/client/{client_id}').get_data(as_text=True))
    assert '[SUPRIMIDO]' in text and '[REDACTED]' not in text


@pytest.mark.parametrize('settings, form, message', [
    ({}, {}, 'Informe o número do prontuário.'),
    ({}, {'file_number': 'P-0'}, 'O número de prontuário P-0 já existe. Escolha outro.'),
    ({'file_number_format': 'date-initials'}, {'last_name': ' '},
     'Informe o nome e o sobrenome para gerar o número do prontuário.')])
def test_add_client_errors(client, app_db, client_id, settings, form, message):
    for key, value in settings.items():
        app_db.set_setting(key, value)
    i18n.set_language('pt_BR')
    response = client.post('/add_client', data={'first_name': 'Ana', 'last_name': 'Silva',
                                                'type_id': '1', **form})
    assert message in visible(response.get_data(as_text=True))


@pytest.mark.skipif(not shutil.which('node'), reason='needs node')
@pytest.mark.parametrize('language, button', [('en', 'Filter: %s type%s ▾'),
                                              ('pt_BR', 'Filtro: %s tipo%s ▾')])
@pytest.mark.parametrize('chosen, expected', [
    (['session'], ['session', 'consultation']),
    (['consultation'], ['consultation']),
    (['upload', 'item'], ['upload', 'item']),
    (['absence'], ['absence']),
    (['communication'], ['communication'])])
def test_the_type_filter_works_in_both_languages(language, button, chosen, expected):
    i18n.set_language(language)
    source = ''.join((STATIC / name).read_text(encoding='utf-8')
                     for name in ('shared_utils.js', 'client_file.js'))
    script = f"""
        const kinds = ['session', 'consultation', 'communication', 'absence', 'item', 'upload'];
        const rows = kinds.map(kind => ({{dataset: {{class: kind}}, style: {{}},
            querySelector: () => ({{textContent: kind}})}}));
        const chosen = {json.dumps(chosen)}.map(value => ({{value, addEventListener() {{}}}}));
        const button = {{}};
        const document = {{
            addEventListener() {{}},
            getElementById: id => id === 'class-filter-button' ? button : null,
            querySelectorAll: s => s.startsWith('tr[') ? rows : s.includes(':checked') ? chosen
                : s.includes('checkbox') ? kinds.map(() => ({{addEventListener() {{}}}})) : []}};
        const sessionStorage = {{setItem() {{}}, getItem() {{}}}};
        const window = {{TRANSLATIONS: {json.dumps(i18n.script_catalog())}, addEventListener() {{}}}};
        {source}
        applyEntryFilter();
        console.log(JSON.stringify([button.textContent,
            rows.filter(r => r.style.display === '').map(r => r.dataset.class)]));"""
    text, left = json.loads(subprocess.run(['node', '-e', script], capture_output=True,
                                           text=True, check=True).stdout)
    assert text == button % (len(chosen), 's' if len(chosen) > 1 else '')
    assert sorted(left) == sorted(expected)
