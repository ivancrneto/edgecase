"""Typing amounts with a comma, in Portuguese; refusing what isn't an amount, in every language."""
import json
import re
import shutil

import pytest

from core import i18n
from core.config import APP_ROOT
from tests.test_entry_forms_portuguese import FORMS, add, cid  # noqa: F401
from tests.test_outside_review_editing import DOM, node

needs_node = pytest.mark.skipif(not shutil.which('node'), reason='needs node')

# A stand-in for the browser's input: `raw` is what the user sees.
PAGE = DOM + r"""
class HTMLInputElement extends El {
    constructor(attributes = {}) {
        super(); delete this.value; this.raw = ''; this.type = 'number'; this.dataset = {};
        this.classList = {add: name => { this.className = name; }}; this.defaultValue = attributes.raw; Object.assign(this, attributes);
    }
    get value() { return this.raw; }
    set value(text) { this.raw = text; }
    setCustomValidity(message) { this.message = message; }
}
document.documentElement = {lang: opts.lang};
const helpers = load('shared_utils').match(/\/\/ TYPED AMOUNTS[^]*?(?=\/\/ =+\n\/\/ THREE-WAY)/)[0];
eval('// ' + helpers + ';globalThis.localizeAmounts = localizeAmounts; globalThis.readAmount = readAmount');
const field = (raw, attributes) => {
    const input = new HTMLInputElement({raw, name: 'fee', form: new El(), ...attributes});
    document.querySelectorAll = () => [input];
    localizeAmounts();
    return input;
};
"""


def run(script, lang='pt-BR', **opts):
    i18n.set_language('en' if lang == 'en' else 'pt_BR')
    return node(PAGE.replace("eval('// '", f"window.TRANSLATIONS = {json.dumps(i18n.script_catalog())};eval('// '")
                + script, {'lang': lang, **opts})


@needs_node
@pytest.mark.parametrize('typed, read', [
    ('150,50', '150.50'), ('1.234,56', '1234.56'), ('150.50', '150.50'), ('1.5', '1.5'),
    ('1.234', '1234'), ('1.234.567', '1234567'), ('1234', '1234'), ('150,', '150'), (',5', '.5'),
    ('-10,50', '-10.50'), ('-1.234,5', '-1234.5'), (' 80 ', '80'), ('', ''), ('0,5', '0.5'),
    ('0.500', None), ('150,505', None), ('1,234.56', None), ('12.34.56', None), ('1.23,45', None),
    ('abc', None), ('1e3', None), ('R$ 10', None), ('10 20', None), ('-', None), (',', None), ('.', None)])
def test_reading_an_amount(typed, read):
    assert run('console.log(JSON.stringify(readAmount(opts.typed)));', typed=typed) == read


@needs_node
@pytest.mark.parametrize('typed, read', [
    ('9,975', '9.975'), ('9.975', '9.975'), ('1.234', '1.234'), ('5', '5'), ('1.234,5', None), ('-5', None)])
def test_a_tax_rate_has_no_thousands(typed, read):
    assert run('console.log(JSON.stringify(readAmount(opts.typed, true)));', typed=typed) == read


@needs_node
def test_scripts_and_the_server_see_a_dot_and_the_user_sees_a_comma():
    shown = run(r"""
        const input = field('150.00', {placeholder: '0.00', min: '0'}), seen = [input.raw, input.value, input.placeholder,
            input.type, input.inputMode, input.className];
        input.value = '1234.50'; seen.push(input.raw);
        const send = raw => { input.raw = raw; const sent = new Map([['fee', raw]]);
            const event = new Event('formdata'); event.formData = sent; input.form.dispatchEvent(event); return sent.get('fee'); };
        seen.push(send('1.234,56'), send('abc'), send(''));
        console.log(JSON.stringify(seen));""")
    assert shown == ['150,00', '150.00', '0,00', 'text', 'decimal', 'amount', '1234,50', '1234.56', 'abc', '']


@needs_node
def test_what_is_not_an_amount_is_refused_visibly():
    shown = run(r"""
        const seen = [], input = field('5.00', {min: '0', max: '100'});
        for (const raw of ['abc', '-1', '100,01', '100', '']) { input.raw = raw; input.dispatchEvent(new Event('input')); seen.push(input.message); }
        input.raw = 'abc'; input.dispatchEvent(new Event('input')); seen.push(input.value); input.value = '3.00'; seen.push(input.message);
        const price = field('-5.00'); price.raw = '-7,5'; price.dispatchEvent(new Event('input')); seen.push(price.message, price.inputMode ?? null);
        console.log(JSON.stringify(seen));""")
    assert shown == ['Informe um valor como 150,50.', 'O valor mínimo é 0.', 'O valor máximo é 100.', '', '', '', '', '', None]


@needs_node
def test_english_fields_are_left_alone():
    assert run("const i = field('150.00', {}); console.log(JSON.stringify([i.raw, i.type]));", lang='en') == ['150.00', 'number']


# --- The server -----------------------------------------------------------------------

@pytest.mark.parametrize('bad', ['150,50', 'abc', 'nan', '1_000', '1e99'])
@pytest.mark.parametrize('kind, fields', [
    ('session', ('base_fee', 'tax_rate', 'fee')), ('absence', ('base_fee', 'tax_rate', 'fee')),
    ('item', ('base_price', 'tax_rate', 'fee', 'guardian1_amount'))])
def test_an_entry_never_saves_an_unreadable_amount(client, app_db, cid, kind, fields, bad):  # noqa: F811
    for field in fields:
        response = client.post(f'/client/{cid}/{kind}', data={**FORMS[kind], field: bad})
        assert response.status_code == 400 and bad in response.get_data(as_text=True), field
    assert not app_db.get_client_entries(cid, kind)


def test_a_profile_never_saves_an_unreadable_amount(client, app_db, cid):  # noqa: F811
    for field in ('session_base', 'session_tax_rate', 'session_total', 'guardian1_amount'):
        response = client.post(f'/client/{cid}/profile', data={
            'first_name': 'Ana', 'last_name': 'Silva', 'file_number': 'P-1',
            'type_id': app_db.get_client(cid)['type_id'], field: '1,5'})
        assert response.status_code == 400 and '1,5' in response.get_data(as_text=True), field


def test_blank_amounts_keep_their_meaning(client, app_db, cid, add):  # noqa: F811
    entry = app_db.get_entry(add('item', guardian1_amount='', guardian2_amount=' '))
    assert (entry['fee'], entry['guardian1_amount']) == (10, None)


@pytest.mark.parametrize('kind', ['income', 'expense'])
def test_the_ledger_refuses_an_unreadable_amount(client, app_db, kind):
    data = {'year': '2026', 'month': '6', 'day': '1', 'date': '2026-06-01', 'source': 'Quem', 'payee_name': 'Quem', 'total_amount': '12.50'}
    for field in ('total_amount', 'tax_amount'):
        response = client.post(f'/ledger/{kind}', data={**data, field: '1,5'})
        assert response.status_code == 400 and '1,5' in response.get_data(as_text=True)
    assert not app_db.get_all_ledger_entries() and 'Quem' not in app_db.get_distinct_payor_sources()


def test_settings_and_link_groups_refuse_an_unreadable_amount(client, app_db, cid):  # noqa: F811
    assert client.post('/api/practice_info', json={'consultation_fee': '1,5'}).status_code == 400
    assert client.post('/api/practice_info', json={'consultation_fee': ''}).get_json()['success']
    other = app_db.add_client({'file_number': 'P-2', 'first_name': 'B', 'last_name': 'C',
                               'type_id': app_db.get_client(cid)['type_id']})
    fees = {str(c): {'base_fee': 10, 'tax_rate': 0, 'total_fee': 10} for c in (cid, other)}
    group = {'client_ids': [cid, other], 'format': 'couples', 'session_duration': 50, 'member_fees': fees}
    bad = {**group, 'member_fees': {**fees, str(cid): {**fees[str(cid)], 'total_fee': '1,5'}}}
    assert client.post('/links/add', json=bad).status_code == 400
    assert client.post('/links/add', json=group).status_code < 300
    group_id = app_db.get_all_link_groups()[0]['id']
    assert client.post(f'/links/{group_id}/edit', json=bad).status_code == 400


@pytest.mark.parametrize('kind', ['income', 'expense'])
def test_editing_the_ledger_refuses_an_unreadable_amount(client, app_db, kind):
    data = {'year': '2026', 'month': '6', 'day': '1', 'date': '2026-06-01', 'source': 'Quem', 'payee_name': 'Quem', 'total_amount': '12.50'}
    client.post(f'/ledger/{kind}', data=data)
    entry = app_db.get_all_ledger_entries()[0]
    for field in ('total_amount', 'tax_amount'):
        assert client.post(f'/ledger/{kind}/{entry["id"]}', data={**data, field: '1,5'}).status_code == 400
    assert app_db.get_all_ledger_entries()[0]['total_amount'] == 12.5


# --- The pages and scripts that turn it on ----------------------------------------------

@pytest.mark.parametrize('language, kind', [('en', 'number'), ('pt_BR', 'text')])
def test_every_page_sends_its_amount_fields_ready(client, cid, language, kind):  # noqa: F811
    """Safari drops a typed fee on Back if a script changes the field's type."""
    i18n.set_language(language)
    urls = [f'/client/{cid}/{page}' for page in ('profile', 'session', 'absence', 'item')]
    for url in urls + ['/ledger/income', '/ledger/expense', '/statements/', '/settings']:
        page = client.get(url).get_data(as_text=True)
        fields = [tag for tag in re.findall(r'<input[^>]*>', page) if 'step="0.01"' in tag]
        assert fields and all(f'type="{kind}"' in tag for tag in fields), url
        assert all('data-rate' in tag for tag in fields if re.search(r'id="[^"]*tax(_rate)?"', tag)), url
        assert re.search(r'shared_utils\.js[^>]*></script>\s*<script>localizeAmounts\(\);', page), url


@needs_node
def test_a_value_the_browser_restored_stays_as_typed():
    assert run(r"""
        const seen = [];
        for (const raw of ['1.234,56', '200,75', 'abc']) { const i = field(raw, {defaultValue: '0.00'}); seen.push(i.raw, i.value, !!i.message); }
        console.log(JSON.stringify(seen));""") == ['1.234,56', '1234.56', False, '200,75', '200.75', False, 'abc', '', True]


@needs_node
def test_a_tax_rate_is_sent_with_the_two_decimals_shown():
    assert run(r"""
        const input = field('', {}); input.dataset.rate = ''; input.raw = '9,975';
        const event = new Event('formdata'); event.formData = new Map([['fee', '9,975']]); input.form.dispatchEvent(event);
        console.log(JSON.stringify(event.formData.get('fee')));""") == '9.97'


@needs_node
def test_fields_added_later_are_set_up_and_unreadable_ones_refused():
    shown = run(r"""
        const seen = [], bad = {value: '', validity: {customError: true}, reportValidity: () => { seen.push('refused'); return false; }};
        const fees = get('member-fees-container');
        globalThis.fetch = () => { seen.push('sent'); return new Promise(() => {}); };
        const part = (file, name) => { const text = load(file); const at = text.search(new RegExp(`^(async )?function ${name}\\(`, 'm'));
            return text.slice(at, text.indexOf('\n}\n', at) + 2); };
        const resolveEventButton = () => null; document.querySelectorAll = () => [];
        get('payment-amount').validity = bad.validity; get('payment-amount').reportValidity = bad.reportValidity;
        eval(part('outstanding_statements', 'confirmPayment') + ';confirmPayment()');
        for (const id of ['base', 'tax', 'total']) get('consultation-' + id).reportValidity = () => true;
        get('consultation-total').reportValidity = bad.reportValidity;
        eval(part('settings', 'savePracticeInfo') + ';savePracticeInfo()');
        const format = eval('(' + part('add_edit_link_group', 'formatToTwoDecimals') + ')');
        for (const validity of [{customError: true}, {badInput: true}, {stepMismatch: true}]) {
            const input = {value: '9.975', validity, checkValidity: () => false}; format(input); seen.push(input.value); }
        const selectedClients = [], allClientsData = [], existingGroupData = null; selectedClients.push(1);
        globalThis.localizeAmounts = root => seen.push(root === fees ? 'fees' : 'other');
        eval(part('add_edit_link_group', 'updateMemberFees') + ';updateMemberFees()');
        console.log(JSON.stringify(seen));""")
    assert shown == ['refused', 'refused', '9.975', '9.975', '9.97', 'fees']


def test_payment_rows_are_set_up():
    script = (APP_ROOT / 'web/static/js/outstanding_statements.js').read_text(encoding='utf-8')
    rows = script.index('class="allocation-input')
    assert 'localizeAmounts(tbody);' in script[rows:script.index('\n}\n', rows)]
