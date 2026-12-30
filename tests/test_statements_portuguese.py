"""The statements screen, its windows and its error messages in Portuguese."""
import json
import re
import shutil
from datetime import datetime

import pytest

from core import i18n
from tests.test_client_file_portuguese import shown_texts, visible
from tests.test_entry_forms_portuguese import add, cid  # noqa: F401
from tests.test_outside_review_editing import DOM, node

needs_node = pytest.mark.skipif(not shutil.which('node'), reason='needs node')
RANGE = {'start_date': '2026-06-01', 'end_date': '2026-06-30'}


@pytest.fixture
def portion(client, app_db, cid, add):  # noqa: F811
    """One statement portion per status, for the same client."""
    app_db.connect().execute("UPDATE entries SET is_minor=0 WHERE class='profile'")    # one payer
    app_db.connect().commit()
    ids = []
    for status in ('ready', 'sent', 'partial'):
        app_db.lock_entry(add('session', fee='50', base_fee='50'))
        client.post('/statements/generate', json={'client_ids': [cid], **RANGE})
        portion_id = app_db.connect().execute('SELECT max(id) FROM statement_portions').fetchone()[0]
        app_db.connect().execute('UPDATE statement_portions SET status=? WHERE id=?', (status, portion_id))
        app_db.connect().commit()
        ids.append(portion_id)
    return dict(zip(('ready', 'sent', 'partial'), ids))


def test_the_page_in_portuguese(client, app_db, portion):
    empty_and_full = []
    for language in ('en', 'pt_BR'):
        i18n.set_language(language)
        empty_and_full.append(set(shown_texts(client.get('/statements/').get_data(as_text=True))))
    text = visible(client.get('/statements/').get_data(as_text=True))
    for portuguese in ('Extratos em aberto', 'Gerar novos extratos', 'Buscar a faturar', 'pronto', 'enviado', 'parcial',
                       'Registrar pagamento', 'Dar baixa no extrato', 'Incobrável', 'Revise o e-mail antes de enviar'):
        assert portuguese in text, portuguese
    same = {words for words in empty_and_full[0] & empty_and_full[1] if re.search('[A-Za-z]{2}', words)}
    assert same <= {'Ana Silva', 'P-1', 'OK', 'EdgeCase Equalizer', 'Backup', 'Status'}
    page = client.get('/statements/').get_data(as_text=True)
    assert sorted(re.findall(r'data-status="(\w+)"', page)) == ['partial', 'ready', 'sent'] and 'value="billing_error"' in page


def test_the_empty_page(client, app_db):
    i18n.set_language('pt_BR')
    assert 'Nenhum extrato em aberto' in visible(client.get('/statements/').get_data(as_text=True))


def test_refusals(client, app_db, cid, portion):  # noqa: F811
    i18n.set_language('pt_BR')
    pay = {'portion_id': portion['sent'], 'payment_amount': 10, 'payment_date': '2026-06-10'}

    def split(*amounts):
        return {**pay, 'allocations': [{'portion_id': portion['sent'], 'amount': amount} for amount in amounts]}
    for url, data, message in (
            ('generate', {'client_ids': []}, 'Nenhum cliente selecionado'),
            ('generate', {'client_ids': [cid], 'start_date': 'x', 'end_date': 'y'}, 'Data inválida'),
            ('generate', {'client_ids': [cid], 'start_date': '2026-07-01', 'end_date': '2026-06-01'},
             'A data final é anterior à data inicial.'),
            (f'mark-sent/{portion["sent"]}', {}, 'Este extrato já foi tratado. Recarregue a página para ver a situação dele.'),
            ('mark-sent/999', {}, 'Extrato não encontrado'),
            ('record-payment', {}, 'Faltam campos obrigatórios'),
            ('record-payment', {**pay, 'payment_amount': -1}, 'O valor do pagamento deve ser maior que zero'),
            ('record-payment', {**pay, 'payment_date': 'x'}, 'Data de pagamento inválida'),
            ('record-payment', split(-1), 'O valor aplicado não pode ser negativo'),
            ('record-payment', split(5, 5), 'O mesmo extrato aparece duas vezes'),
            ('record-payment', split(20), 'O total aplicado é maior que o pagamento'),
            ('record-payment', {**split(60), 'payment_amount': 60}, 'O valor aplicado é maior que o valor em aberto de um extrato'),
            ('reverse-payment', {'entry_id': 999}, 'Registro não encontrado'),
            ('write-off', {'portion_id': 999, 'reason': 'waived'}, 'Extrato não encontrado')):
        answer = client.post(f'/statements/{url}', json=data)
        assert answer.status_code >= 400 and answer.get_json()['error'].startswith(message), (url, answer.get_json())
    client.post('/statements/write-off', json={'portion_id': portion['sent'], 'reason': 'waived'})
    again = client.post('/statements/write-off', json={'portion_id': portion['sent'], 'reason': 'waived'})
    assert again.get_json()['error'] == 'Já foi dada baixa neste extrato.'


def test_older_unbilled_entries_show_the_date_as_the_language_does(client, app_db, add):  # noqa: F811
    app_db.lock_entry(add('session'))
    url = '/statements/find-unbilled?start=2026-07-01&end=2026-07-31'
    assert client.get(url).get_json()['earlier_unbilled'] == {'count': 1, 'earliest': '2026-06-10'}
    i18n.set_language('pt_BR')
    assert client.get(url).get_json()['earlier_unbilled'] == {'count': 1, 'earliest': '10/06/2026'}


def billing(client, app_db, cid, add, language):  # noqa: F811
    """Everything a round of billing saves, for a client with two guardians."""
    i18n.set_language(language)
    saved = []
    rows = app_db.connect().execute
    for reason in ('uncollectible', 'waived', 'billing_error', 'other'):
        app_db.lock_entry(add('session', fee='100', base_fee='100', description='x'))
        assert client.post('/statements/generate', json={'client_ids': [cid], **RANGE}).get_json()['count'] == 1
        first, second = [row[0] for row in rows('SELECT id FROM statement_portions ORDER BY id DESC LIMIT 2')][::-1]
        saved.append(client.get(f'/statements/email-preview/{first}').get_json())
        client.post(f'/statements/mark-sent/{first}?skip_email=1', json={})
        client.post(f'/statements/mark-sent/{second}', json={})
        paid = client.post('/statements/record-payment', json={'portion_id': first, 'payment_amount': 10, 'payment_date': '2026-06-20'})
        assert paid.get_json()['success']
        assert client.post('/statements/write-off', json={'portion_id': first, 'reason': reason, 'note': 'n'}).get_json()['success']
    saved += [tuple(row) for row in rows("""SELECT class, description, content, comm_recipient, comm_type, source, total_amount
                                            FROM entries WHERE class NOT IN ('session', 'profile') ORDER BY id""")]
    saved += [tuple(row) for row in rows('SELECT guardian_number, amount_due, amount_paid, status, write_off_reason FROM statement_portions ORDER BY id')]
    return saved


@pytest.fixture
def both_languages(client, app_db, cid, add):  # noqa: F811
    result = {}
    for language in ('en', 'pt_BR'):
        result[language] = billing(client, app_db, cid, add, language)
        connection = app_db.connect()
        for table in ('payment_allocations', 'statement_portions', 'attachments'):
            connection.execute(f'DELETE FROM {table}')
        connection.execute("DELETE FROM entries WHERE class != 'profile'")
        connection.commit()
    return result


def test_billing_saves_the_same_in_both_languages_apart_from_its_words(both_languages):
    # The ledger's own words are still English; 'Guardian 1' in them must always be.
    for language, expected in (
            ('en', ('Statement June 2026', 'Client Payment (Guardian 1)', 'Statement Written Off - Billing Error',
                    '**Amount Written Off:** $50.00', '**Returned to Credit:** $10.00', 'Statement Sent')),
            ('pt_BR', ('Extrato de junho de 2026', 'Client Payment (Guardian 1)', 'Baixa no extrato - Erro de cobrança',
                       '**Valor da baixa:** $\xa050,00', '**Devolvido ao crédito:** $\xa010,00', 'Extrato enviado'))):
        for words in expected:
            assert repr(words)[1:-1] in str(both_languages[language]), words

    def without_words(saved):
        return [(row[0], *row[3:]) if isinstance(row, tuple) and len(row) == 7 else row for row in saved if not isinstance(row, dict)]
    assert without_words(both_languages['pt_BR']) == without_words(both_languages['en'])


def test_the_filters_and_reasons_keep_their_values(client):
    i18n.set_language('pt_BR')
    page = client.get('/statements/').get_data(as_text=True)
    calls = re.findall(r"""data-value="(\w+)" onclick='setFilter\((".*?"), (".*?")\); return false;'""", page)
    assert [(value, json.loads(sent), json.loads(label)) for value, sent, label in calls] == [
        ('all', 'all', 'Todos'), ('ready', 'ready', 'Prontos'), ('sent', 'sent', 'Enviados'), ('partial', 'partial', 'Parciais')]
    reasons = re.search(r'<select id="writeoff-reason".*?</select>', page, re.S)[0]
    assert re.findall(r'value="(\w*)"', reasons) == ['', 'uncollectible', 'waived', 'billing_error', 'other']


def test_the_payer_is_named_in_portuguese(client, app_db, cid, add):  # noqa: F811
    app_db.lock_entry(add('session', fee='100', base_fee='100'))
    client.post('/statements/generate', json={'client_ids': [cid], **RANGE})
    portion_id = app_db.connect().execute('SELECT id FROM statement_portions WHERE guardian_number=1').fetchone()[0]
    i18n.set_language('pt_BR')
    assert client.get(f'/statements/payment-proposal?portion_id={portion_id}').get_json()['payer_label'] == 'Responsável 1'


def test_mail_permission_message():
    from web.blueprints.statements.delivery import describe_applescript_failure
    i18n.set_language('pt_BR')
    assert 'Privacidade e Segurança > Automação' in describe_applescript_failure('error (-1743)')


def script(language, body):
    i18n.set_language(language)
    return node(DOM + f'''window.TRANSLATIONS = {json.dumps(i18n.script_catalog())}; window.CURRENCY_SYMBOL = 'R$';
        document.documentElement = {{lang: '{i18n.html_lang()}'}};
        const escapeHtml = x => String(x).replace(/</g, '&lt;'), localizeAmounts = () => {{}}, resolveEventButton = () => null;
        const withButtonDisabled = (b, run) => run(), said = [], showMessage = x => said.push(x);
        const inputs = {{}}; document.querySelectorAll = s => inputs[s] || [];
        get('payment-amount').validity = {{}}; get('success-modal').classList = get('payment-modal').classList =
            get('allocation-summary').classList = get('writeoff-modal').classList = {{add() {{}}, remove() {{}}}};
        const PICKER_CONFIG = {{monthsFull: ['January', 'February', 'March', 'April', 'May', 'June', 'July'].map(m => t(m))}};
        const settle = () => new Promise(done => setTimeout(done, 5));
        let reply; globalThis.fetch = async () => ({{ok: !reply.error, json: async () => reply}});
        eval(load('outstanding_statements') + `;Object.assign(globalThis, {{findUnbilled, generateStatements, updateAllocationSummary,
            renderPayerLine, renderAllocationRows, confirmPayment, toggleWriteOffNote, confirmWriteOff, showSuccessModal}})`);
        (async () => {{ {body} }})();''')


UNBILLED = """
    get('start_date').value = '2026-06-01'; get('end_date').value = '2026-07-31';
    const seen = [], box = get('unbilled-results'), look = async () => { findUnbilled(); await settle(); seen.push(box.innerHTML); };
    reply = {clients: [{id: 1, name: 'A<b', file_number: '1', inactive: true, unbilled_total: 5}], earlier_unbilled: {count: 1, earliest: 'D'}}; await look();
    reply = {clients: [], earlier_unbilled: {count: 2, earliest: 'D'}}; await look(); reply = {error: 'x<y'}; await look();
    get('end_date').value = '2026-05-01'; await look(); console.log(JSON.stringify(seen));"""
GENERATE = """
    get('start_date').value = get('end_date').value = '2026-06-01'; const seen = [], text = get('success-message');
    generateStatements(); seen.push(text.textContent); inputs['.client-checkbox:checked'] = [{value: '1'}];
    for (reply of [{success: true, count: 1}, {success: true, count: 2, portion_count: 3},
                   {success: true, count: 1, portion_count: 2, skipped: [{name: 'Bia', total: -40}]}, {error: 'E'}]) {
        generateStatements(); await settle(); seen.push(text.textContent); }
    console.log(JSON.stringify([...seen, ...said]));"""
PAYMENT = """
    const seen = [], row = {value: '10', validity: {}, dataset: {owing: '50', portionId: '1'}}; inputs['.allocation-input'] = [row];
    for (const amount of ['5', '20', '10', '']) { get('payment-amount').value = amount; updateAllocationSummary(); seen.push(get('allocation-summary').textContent); }
    renderPayerLine({client_name: 'Ana', file_number: '1', payer_label: 'G', credit: 3}); seen.push(get('payment-payer').textContent);
    renderAllocationRows({portions: []}); seen.push(get('allocation-rows').innerHTML);
    const pay = async (amount, value) => { get('payment-amount').value = amount; row.value = value; confirmPayment(); await settle(); };
    const error = get('payment-error');
    await pay('', '1'); seen.push(error.textContent); await pay('5', '-1'); seen.push(error.textContent); await pay('99', '60'); seen.push(error.textContent);
    await pay('5', '10'); seen.push(error.textContent); await pay('20', '10'); seen.push(error.innerHTML);
    reply = {success: true, credit: 10}; await pay('20', '10'); seen.push(get('success-message').textContent, get('success-title').textContent);
    console.log(JSON.stringify(seen));"""
WRITE_OFF = """
    const seen = []; confirmWriteOff(); seen.push(get('writeoff-error').textContent);
    for (const reason of ['uncollectible', 'billing_error', 'waived', 'other']) {
        get('writeoff-reason').value = reason; toggleWriteOffNote(); seen.push(get('writeoff-hint').textContent); }
    confirmWriteOff(); seen.push(get('writeoff-error').textContent); get('writeoff-note').value = 'n';
    reply = {success: true}; confirmWriteOff(); await settle(); seen.push(get('success-message').textContent); console.log(JSON.stringify(seen));"""


@needs_node
def test_finding_unbilled():
    some, none, failed, inverted = script('pt_BR', UNBILLED)
    assert '1 registro a faturar anterior a este período (o mais antigo é de D).' in some and 'A&lt;b' in some
    assert 'Clientes com sessões a faturar (1)' in some and '1 · Inativo' in some and 'Gerar extratos' in some
    assert '2 registros a faturar anteriores a este período' in none and 'Nenhuma sessão a faturar' in none
    assert 'x&lt;y' in failed
    assert 'A data final (1 de maio de 2026) é anterior à data inicial (1 de junho de 2026).' in inverted


@needs_node
def test_generating():
    assert script('pt_BR', GENERATE) == [
        'Selecione pelo menos um cliente', '1 extrato gerado', '2 extratos gerados (3 partes)',
        '1 extrato gerado (2 partes). Nenhum extrato para Bia (-R$\u00a040,00): os créditos são maiores que as cobranças neste '
        'período. Esses registros continuam pendentes de cobrança e vão aparecer no próximo extrato que os incluir.',
        '1 extrato gerado (2 partes). Nenhum extrato para Bia (-R$\u00a040,00): os créditos são maiores que as cobranças neste '
        'período. Esses registros continuam pendentes de cobrança e vão aparecer no próximo extrato que os incluir.', 'Erro: E']


@needs_node
def test_paying():
    shown = [' '.join(text.replace('\u00a0', ' ').split()) for text in script('pt_BR', PAYMENT)]
    assert shown[:6] == [
        'Foram aplicados R$ 10,00, mais que os R$ 5,00 recebidos.',
        'R$ 10,00 aplicados · R$ 10,00 ficam como crédito na conta do cliente.', 'R$ 10,00 aplicados de R$ 10,00.', '',
        'Ana (1) — G · R$ 3,00 de crédito em conta',
        '<tr><td colspan="3" class="allocation-empty"> Nada em aberto: o valor inteiro ficará como crédito. </td></tr>']
    assert shown[6:10] == ['Informe o valor recebido.', 'O valor aplicado a um extrato não pode ser negativo.',
                           'Um dos valores aplicados é maior que o valor em aberto do extrato.',
                           'A soma dos valores aplicados é maior que o pagamento recebido.']
    assert shown[10].startswith('<strong>O valor recebido é R$ 20,00, mas só R$ 10,00 foram aplicados a extratos.</strong>')
    assert '<em>Valor recebido</em>' in shown[10] and 'Confirmar' in shown[10]
    assert shown[11:] == ['Pagamento registrado. R$ 10,00 ficam como crédito na conta do cliente.', 'Pronto']


@needs_node
def test_a_statement_name_is_shown_as_text():
    assert '&lt;b>' in script('pt_BR', """renderAllocationRows({portions: [{description: '<b>', date: 'd', amount_owing: 1, proposed: 1, portion_id: 1}]});
        console.log(JSON.stringify(get('allocation-rows').innerHTML));""")


@needs_node
def test_writing_off():
    assert script('pt_BR', WRITE_OFF) == [
        'Escolha um motivo', 'Nada será lançado no livro-caixa. O valor não pago nunca foi contado como receita.',
        'Os registros podem ser corrigidos e cobrados de novo. O que já foi pago volta para o crédito do cliente.',
        'A dívida será encerrada. Nada será lançado no livro-caixa.', 'Informe uma explicação. Nada será lançado no livro-caixa.',
        'Informe uma explicação', 'Baixa registrada']
