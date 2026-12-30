"""Amounts and dates on screen: R$ 1.234,56 and 30/12/2026 in Portuguese, unchanged in English."""
import json
import re
import shutil
from datetime import datetime

import pytest

from core import i18n
from core.config import APP_ROOT
from core.money import show_money
from tests.test_client_file_portuguese import visible
from tests.test_entry_forms_portuguese import FORMS, add, cid  # noqa: F401,F811
from tests.test_outside_review_editing import DOM, node

needs_node = pytest.mark.skipif(not shutil.which('node'), reason='needs node')


@pytest.mark.parametrize('amount, thousands, english, portuguese', [
    (1234.5, False, 'R$1234.50', 'R$\u00a01.234,50'), (1234.5, True, 'R$1,234.50', 'R$\u00a01.234,50'),
    (-10, False, 'R$-10.00', '-R$\u00a010,00'), (0, False, 'R$0.00', 'R$\u00a00,00'),
    (None, True, 'R$0.00', 'R$\u00a00,00'), ('', False, 'R$0.00', 'R$\u00a00,00'), (1234567.89, True, 'R$1,234,567.89', 'R$\u00a01.234.567,89'),
    (-0.001, False, 'R$-0.00', 'R$\u00a00,00')])
def test_an_amount(amount, thousands, english, portuguese):
    assert show_money(amount, 'R$', thousands) == english
    i18n.set_language('pt_BR')
    assert show_money(amount, 'R$', thousands) == portuguese


def pages(client, app_db, cid, add):  # noqa: F811
    """Text of every translated screen with amounts and dates, in the language in use."""
    app_db.set_setting('currency', 'BRL')
    entry = add('item', base_price='1000', tax_rate='5.5', fee='1055', guardian1_amount='1000', guardian2_amount='55')
    add('session', base_fee='1200', fee='1200')
    when = int(datetime(2026, 6, 10).timestamp())
    app_db.add_entry({'client_id': None, 'class': 'income', 'ledger_type': 'income', 'ledger_date': when,
                      'source': 'Q', 'total_amount': 4321.5, 'tax_amount': 0, 'description': 'd', 'content': ''})
    client.post(f'/client/{cid}/item/{entry}', data={**FORMS['item'], 'item_date': '2026-06-11',
                                                     'base_price': '1100', 'tax_rate': '7.5', 'fee': '1182.5'})
    urls = {'file': f'/client/{cid}', 'item': f'/client/{cid}/item/{entry}', 'main': '/', 'ledger': '/ledger'}
    return {name: visible(client.get(url, follow_redirects=True).get_data(as_text=True)).replace('\u00a0', ' ')
            for name, url in urls.items()}


def test_screens_in_portuguese(client, app_db, cid, add):  # noqa: F811
    i18n.set_language('pt_BR')
    text = pages(client, app_db, cid, add)
    for name, shown in (('file', '10/06/2026'), ('file', 'R$ 1.200,00'), ('file', 'R$ 1.100,00'), ('file', '7,5%'),
                        ('file', 'R$ 2.382,50'), ('main', 'R$ 2.382,50'), ('ledger', '10/06/2026'), ('ledger', 'R$ 4.321,50'),
                        ('item', 'R$ 1.000,00 → R$ 1.100,00'), ('item', '10/06/2026 → 11/06/2026'), ('item', '5,50% → 7,50%')):
        assert shown in text[name], (name, shown)
    for name, page in text.items():
        assert not re.search(r'\d{4}-\d\d-\d\d|R\$ ?[\d,]*\.\d\d(?!\d)', page), name


def test_screens_in_english(client, app_db, cid, add):  # noqa: F811
    text = pages(client, app_db, cid, add)
    for name, shown in (('file', '2026-06-10'), ('file', 'R$1200.00'), ('file', '7.5%'), ('file', 'R$2,382.50'),
                        ('main', 'R$2382.50'), ('ledger', '2026-06-10'), ('ledger', 'R$4321.50'),
                        ('item', 'R$1000.00 → R$1100.00'), ('item', '2026-06-10 → 2026-06-11'), ('item', '5.50% → 7.50%')):
        assert shown in text[name], (name, shown)


@pytest.mark.parametrize('kind', FORMS)
def test_what_a_form_sends_keeps_the_stored_formats(client, cid, add, kind):  # noqa: F811
    i18n.set_language('pt_BR')
    page = client.get(f'/client/{cid}/{kind}/{add(kind)}').get_data(as_text=True)
    values = re.findall(r'<input[^>]*?value="([^"]*)"', page, re.S)
    assert '2026-06-10' in values and not [v for v in values if re.fullmatch(r'[\d/]*/\d+|\d+,\d\d', v)]


def scripts(language, body):
    i18n.set_language(language)
    return node(DOM + f'''window.TRANSLATIONS = {json.dumps(i18n.script_catalog())}; window.CURRENCY_SYMBOL = 'R$';
        document.documentElement = {{lang: '{i18n.html_lang()}'}};''' + body)


@needs_node
@pytest.mark.parametrize('language, shown', [
    ('en', ['R$1234.50', 'R$-10.00', 'R$0.00', '3.00', 'R$1,234,567.80']),
    ('pt_BR', ['R$\u00a01.234,50', '-R$\u00a010,00', 'R$\u00a00,00', '3,00', 'R$\u00a01.234.567,80'])])
def test_amounts_in_scripts(language, shown):
    assert scripts(language, """
        eval(load('ledger_report') + ';globalThis.report = formatCurrency');
        console.log(JSON.stringify([money(1234.5), money(-10), money(0), decimalText(3), report(-1234567.8)]));""") == shown


@needs_node
@pytest.mark.parametrize('term, found', [
    ('4.321,50', [4321.5]), ('4321,50', [4321.5]), ('4321,5', [4321.5]), ('r$ 4.321', [4321.5]), ('R$ 4321,50', [4321.5]),
    ('4321.5', [4321.5]), ('4321,51', []), ('12,50', [12.5]), ('12.500', [12500]), ('\\', [])])
def test_ledger_search_takes_amounts_as_shown(client, app_db, term, found):
    i18n.set_language('pt_BR')
    app_db.set_setting('currency', 'BRL')
    amounts = [4321.5, 12.5, 12500]
    for amount in amounts:
        app_db.add_entry({'client_id': None, 'class': 'income', 'ledger_type': 'income', 'source': 'Q', 'content': '',
                          'ledger_date': int(datetime(2026, 6, 10).timestamp()), 'total_amount': amount, 'tax_amount': 0})
    rows = re.findall(r'data-amount="([^"]*)"', client.get('/ledger').get_data(as_text=True))
    shown = scripts('pt_BR', f"""
        const rows = {json.dumps(rows)}.map(amount => {{ const row = new El(); row.dataset = {{description: '', amount}};
            row.closest = () => null; return row; }});
        document.querySelectorAll = s => s.includes('entry-row') ? rows : [];
        document.querySelector = () => null; get('search-input').value = {json.dumps(term)};
        const readAmount = eval('(' + load('shared_utils').match(/function readAmount[^]*?\\n}}/)[0] + ')');
        eval(load('ledger') + ';searchEntries()');
        console.log(JSON.stringify(rows.filter(r => r.style.display !== 'none').map(r => parseFloat(r.dataset.amount))));""")
    assert len(rows) == 3 and sorted(shown) == sorted(found)


@pytest.mark.parametrize('language, day, fee', [('en', '2026-06-10', 'R$12.50'), ('pt_BR', '10/06/2026', 'R$ 12,50')])
def test_other_screens(client, app_db, cid, language, day, fee):  # noqa: F811
    i18n.set_language(language)
    app_db.set_setting('currency', 'BRL')
    when = int(datetime(2026, 6, 10, 9, 5).timestamp())
    connection = app_db.connect()
    connection.execute("UPDATE clients SET waitlisted_at=?, type_id=(SELECT id FROM client_types WHERE name='Inactive') WHERE id=?", (when, cid))
    connection.execute("""INSERT INTO entries (client_id, class, description, created_at, modified_at) VALUES (?, 'statement', 'S', ?, ?)""", (cid, when, when))
    connection.execute("""INSERT INTO statement_portions (statement_entry_id, client_id, amount_due, amount_paid, status, created_at)
                          VALUES (last_insert_rowid(), ?, 12.5, 0, 'sent', ?)""", (cid, when))
    portion = connection.execute('SELECT max(id) FROM statement_portions').fetchone()[0]
    connection.commit()

    def text(url):
        return visible(client.get(url).get_data(as_text=True)).replace('\u00a0', ' ')
    statements = text('/statements/')
    assert fee in statements and day in statements
    assert client.get(f'/statements/payment-proposal?portion_id={portion}').get_json()['portions'][0]['date'] == day
    assert day in text('/wait-list')
    app_db.archive_and_delete_client(cid)
    connection.execute('UPDATE archived_clients SET deleted_at=?', (when,))
    connection.commit()
    assert f'{day} 09:05' in text('/deleted-clients')


def test_scripts_and_pages_never_build_an_amount_themselves():
    for path in [*(APP_ROOT / 'web/static/js').glob('*.js'), *(APP_ROOT / 'web/templates').rglob('*.html')]:
        found = re.findall(r'CURRENCY_SYMBOL\}?\$\{|CURRENCY_SYMBOL \+ \w+\.toFixed|currency_symbol \}\}\{\{', path.read_text(encoding='utf-8'))
        assert not found, path.name


@pytest.mark.parametrize('setting, stored, shown', [
    ('24h', '2:30 PM', '14:30'), ('24h', '12:05 AM', '00:05'), ('24h', '14:30', '14:30'), ('24h', 'around 2', 'around 2'),
    ('12h', '2:30 PM', '2:30 PM'), ('12h', '14:30', '2:30 PM'), ('12h', '09:05', '9:05 AM'), ('12h', '2:30', '2:30')])
def test_times_in_the_client_file_follow_the_setting(client, app_db, cid, add, setting, stored, shown):  # noqa: F811
    app_db.set_setting('time_format', setting)
    entry = add('session', session_time=stored)
    text = visible(client.get(f'/client/{cid}').get_data(as_text=True))
    assert f' {shown} ' in text and (shown == stored or f' {stored} ' not in text)
    assert app_db.get_entry(entry)['session_time'] == stored


@needs_node
@pytest.mark.parametrize('language, shown', [('en', 'September 30, 2026'), ('pt_BR', '30 de setembro de 2026')])
def test_statement_range_date(language, shown):
    assert scripts(language, """
        eval(load('pickers') + ';globalThis.PICKER_CONFIG = PICKER_CONFIG');
        eval(load('outstanding_statements') + ';globalThis.range = formatRangeDate');
        console.log(JSON.stringify(range('2026-09-30')));""") == shown


@pytest.mark.parametrize('language, stored, shown', [
    ('en', '2026-06-10T09:00:00', '(2026-06-10)'), ('pt_BR', '2026-06-10T09:00:00', '(10/06/2026)'),
    ('pt_BR', 'unknown', '(unknown)')])
def test_date_of_a_restored_backup(client, language, stored, shown):
    i18n.set_language(language)
    client.application.config['RESTORE_COMPLETED'] = {'original_date': stored}
    try:
        client.get('/logout')
        assert shown in visible(client.get('/login').get_data(as_text=True))
    finally:
        client.application.config.pop('RESTORE_COMPLETED')
