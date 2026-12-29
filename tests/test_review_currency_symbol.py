"""The practice's currency symbol is used everywhere, not a hard-coded "$"."""
import json
import re
import time

import pytest


def test_edit_history_and_page_script_use_the_practice_currency(client, app_db):
    app_db.set_setting('currency', 'EUR')
    type_id = app_db.get_all_client_types()[0]['id']
    cid = app_db.add_client({'file_number': 'CS-1', 'first_name': 'A',
                             'last_name': 'B', 'type_id': type_id})
    eid = app_db.add_entry({'client_id': cid, 'class': 'absence',
                            'description': 'Late cancellation',
                            'absence_date': int(time.time()), 'base_fee': 50.0,
                            'fee': 50.0, 'locked': 1})

    client.post(f'/client/{cid}/absence/{eid}', data={
        'description': 'Late cancellation', 'date': time.strftime('%Y-%m-%d'),
        'base_fee': '60', 'fee': '60'})

    description = json.loads(app_db.get_entry(eid)['edit_history'])[0]['description']
    assert 'Total Fee: €50.00 → €60.00' in description
    assert '$' not in description

    page = client.get(f'/client/{cid}').get_data(as_text=True)
    assert 'window.CURRENCY_SYMBOL = "\\u20ac";' in page or \
        'window.CURRENCY_SYMBOL = "€";' in page


def test_dollar_practices_read_exactly_as_before(client, app_db):
    type_id = app_db.get_all_client_types()[0]['id']
    cid = app_db.add_client({'file_number': 'CS-2', 'first_name': 'A',
                             'last_name': 'B', 'type_id': type_id})
    eid = app_db.add_entry({'client_id': cid, 'class': 'absence',
                            'description': 'x', 'absence_date': int(time.time()),
                            'base_fee': 50.0, 'fee': 50.0, 'locked': 1})
    client.post(f'/client/{cid}/absence/{eid}', data={
        'description': 'x', 'date': time.strftime('%Y-%m-%d'),
        'base_fee': '1250', 'fee': '1250'})
    description = json.loads(app_db.get_entry(eid)['edit_history'])[0]['description']
    assert 'Total Fee: $50.00 → $1250.00' in description


def test_real_is_offered_with_a_note_about_old_statements(client):
    page = client.get('/settings').get_data(as_text=True)
    assert '<option value="BRL">R$ BRL - Brazilian Real</option>' in page
    assert 'does not convert amounts' in page


@pytest.mark.parametrize('code, symbol', [
    ('BRL', 'R$'), ('CAD', '$'), ('EUR', '€'), ('', '$'), ('XXX', '$')])
def test_symbol_filter_agrees_with_core_money(client, code, symbol):
    from web.app import app
    assert app.jinja_env.filters['currency_symbol'](code) == symbol


def test_no_page_shows_a_bare_dollar_sign(client, app_db):
    app_db.set_setting('currency', 'BRL')
    now = int(time.time())
    type_id = app_db.get_all_client_types()[0]['id']
    cid = app_db.add_client({'file_number': 'CS-3', 'first_name': 'A',
                             'last_name': 'B', 'type_id': type_id})
    for entry in (
            {'class': 'profile', 'session_total': 150.0},
            {'class': 'session', 'session_date': now, 'duration': 50, 'fee': 150.0},
            {'class': 'absence', 'absence_date': now, 'fee': 50.0},
            {'class': 'item', 'item_date': now, 'base_price': 80.0,
             'tax_rate': 10.0, 'fee': 88.0}):
        app_db.add_entry({'client_id': cid, 'description': 'x', **entry})
    statement_id = app_db.add_entry({'client_id': cid, 'class': 'statement',
                                     'description': 'x', 'statement_total': 288.0})
    conn = app_db.connect()
    conn.execute("""INSERT INTO statement_portions
        (statement_entry_id, client_id, amount_due, status, date_sent, created_at)
        VALUES (?, ?, 288.0, 'sent', ?, ?)""", (statement_id, cid, now, now))
    conn.commit()

    pages = {url: client.get(url).get_data(as_text=True) for url in (
        f'/client/{cid}', f'/client/{cid}/profile', '/statements/',
        '/ledger/report')}

    for amount in ('R$150.00', 'R$50.00', 'R$88.00', 'R$80.00 +'):
        assert amount in pages[f'/client/{cid}']
    assert 'R$150.00' in pages[f'/client/{cid}/profile']
    assert 'R$288.00' in pages['/statements/']
    assert 'R$0.00' in pages['/ledger/report']
    for url, page in pages.items():
        assert re.findall(r'(?<!R)\$\d', page) == [], url
