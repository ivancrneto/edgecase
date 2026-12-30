"""Statement PDFs, their email and what they save, in the language each statement was issued in."""
import re
from datetime import datetime
from io import BytesIO

import pytest
from pypdf import PdfReader

from core import i18n
from core.billing import read_statement_name, statement_name
from core.money import show_money
from tests.test_entry_forms_portuguese import add, cid  # noqa: F401
from tests.test_outside_review_editing import node
from tests.test_statements_portuguese import RANGE, needs_node

A4, LETTER = (595, 842), (612, 792)
ATTESTATION = 'I attest that I have performed the services listed above.'
ATESTO = 'Declaro que prestei os serviços listados acima.'


@pytest.fixture
def issue(client, app_db, cid, add):  # noqa: F811
    """issue(language) -> the portion of a new one-payer statement; the app stays in that language."""
    def make(language, dates=RANGE, day='2026-06-10', **session):
        i18n.set_language(language)
        app_db.connect().execute("UPDATE entries SET is_minor=0 WHERE class='profile'")
        app_db.connect().commit()
        app_db.set_setting('currency', 'BRL')
        amounts = {'fee': '1234.5', 'base_fee': '1234.5', **session}
        app_db.lock_entry(add('session', date=day, **amounts))
        answer = client.post('/statements/generate', json={'client_ids': [cid], **dates}).get_json()
        assert answer['count'] == 1
        return app_db.connect().execute('SELECT max(id) FROM statement_portions').fetchone()[0]
    return make


def name_of(app_db, portion):
    return app_db.connect().execute('SELECT description FROM entries WHERE id = (SELECT statement_entry_id '
                                    'FROM statement_portions WHERE id = ?)', (portion,)).fetchone()[0]


def pdf(client, portion):
    """The statement's text, on one line, and its paper size."""
    page = PdfReader(BytesIO(client.get(f'/statements/view-pdf/{portion}').data)).pages[0]
    return ' '.join(page.extract_text().replace('\u00a0', ' ').split()), (int(page.mediabox.width), round(page.mediabox.height))


def test_names():
    assert statement_name('X', 'en') == 'Statement X' and statement_name('X', 'pt_BR') == 'Extrato de X'
    for active in ('en', 'pt_BR'):
        i18n.set_language(active)
        assert read_statement_name('Statement June 2026') == ('en', 'June 2026')
        assert read_statement_name('Extrato de junho de 2026') == ('pt_BR', 'junho de 2026')
        assert read_statement_name('Something else') == ('en', 'Something else')
        assert read_statement_name(None) == ('en', '')


@pytest.mark.parametrize('language, one, two', [
    ('en', 'Statement June 2026', 'Statement July - August 2026'),
    ('pt_BR', 'Extrato de junho de 2026', 'Extrato de julho a agosto de 2026')])
def test_a_new_statement_is_named_in_the_active_language(app_db, issue, language, one, two):
    assert name_of(app_db, issue(language)) == one
    later = issue(language, {'start_date': '2026-07-01', 'end_date': '2026-08-31'}, '2026-07-10')
    assert name_of(app_db, later) == two


def test_formats_take_a_language():
    i18n.set_language('pt_BR')
    day = datetime(2026, 12, 30)
    assert i18n.short_date(day, 'en') == '2026-12-30' and i18n.long_date(day, 'en') == 'December 30, 2026'
    assert i18n.weekday_date(day, 'en') == 'Wednesday December 30, 2026'
    assert i18n.weekday_date(day) == 'quarta-feira, 30 de dezembro de 2026'
    assert i18n.decimal_text(1234.5, thousands=True, language='en') == '1,234.50'
    assert show_money(-1234.5, '$', thousands=True, language='en') == '$-1,234.50'
    i18n.set_language('en')
    assert i18n.short_date(day, 'pt_BR') == '30/12/2026' and i18n.decimal_text(1234.5, language='pt_BR') == '1.234,50'
    assert show_money(1234.5, 'R$', language='pt_BR') == 'R$\u00a01.234,50'


def test_a_statement_keeps_its_language_whatever_the_app_uses(client, issue):
    english = issue('en')
    i18n.set_language('en')
    before = pdf(client, english)
    portuguese = issue('pt_BR', {'start_date': '2026-07-01', 'end_date': '2026-07-31'}, '2026-07-10')
    after = pdf(client, portuguese)
    assert pdf(client, english) == before and before[1] == LETTER
    for words in ('Date Service Duration Fee', '2026-06-10 Psicoterapia 50 mins. R$1,234.50', 'TOTAL R$1,234.50',
                  i18n.weekday_date(datetime.now(), 'en'), 'Therapist Signature'):
        assert words in before[0], words
    assert after[1] == A4
    for words in ('Data Serviço Duração Valor', '10/07/2026 Psicoterapia 50 min R$ 1.234,50', 'TOTAL R$ 1.234,50',
                  i18n.weekday_date(datetime.now(), 'pt_BR'), 'Assinatura'):
        assert words in after[0], words
    assert after[0].count('Data') == 2 and 'Date' not in after[0]      # the table's and the signature's
    i18n.set_language('en')
    assert pdf(client, portuguese) == after


def test_an_unfamiliar_name_is_english_on_letter(client, app_db, issue):
    portion = issue('pt_BR')
    app_db.connect().execute("UPDATE entries SET description = 'Fatura 7' WHERE class = 'statement'")
    app_db.connect().commit()
    text, size = pdf(client, portion)
    assert size == LETTER and 'Date Service Duration Fee' in text


def test_tax_previous_balance_and_credit(client, app_db, issue):
    first = issue('pt_BR')
    client.post(f'/statements/mark-sent/{first}?skip_email=1', json={})
    taxed = issue('pt_BR', {'start_date': '2026-07-01', 'end_date': '2026-07-31'}, '2026-07-10',
                  base_fee='100', tax_rate='5', fee='105')
    text, _ = pdf(client, taxed)
    for words in ('Data Serviço Duração Valor Imposto', 'R$ 100,00 R$ 5,00', 'Subtotal R$ 100,00', 'Imposto R$ 5,00',
                  'Cobranças deste extrato R$ 105,00', 'Saldo anterior R$ 1.234,50', 'TOTAL A PAGAR R$ 1.339,50'):
        assert words in text, words
    client.post('/statements/record-payment', json={'portion_id': first, 'payment_amount': 1500, 'payment_date': '2026-07-20',
                                                    'allocations': [{'portion_id': first, 'amount': 1234.5}]})
    credited = issue('pt_BR', {'start_date': '2026-08-01', 'end_date': '2026-08-31'}, '2026-08-10')
    assert 'Crédito aplicado -R$ 265,50' in pdf(client, credited)[0]


def test_a_consultation(client, app_db, issue):
    portion = issue('pt_BR')
    app_db.connect().execute("UPDATE entries SET service = 'Session', is_consultation = 1 WHERE class = 'session'")
    app_db.connect().commit()
    assert 'Consulta inicial' in pdf(client, portion)[0]


@pytest.mark.parametrize('saved, english, portuguese', [
    (None, ATTESTATION, ATESTO), (ATTESTATION, ATTESTATION, ATESTO), ('Save', 'Save', 'Save'), ('', '', '')])
def test_the_attestation(client, app_db, issue, saved, english, portuguese):
    """Its default is translated; what the user wrote, or erased, is not. ('Save' is a text the catalog has.)"""
    app_db.set_setting('include_attestation', 'true')
    if saved is not None:
        app_db.set_setting('attestation_text', saved)
    stored = app_db.get_setting('attestation_text')
    texts = [pdf(client, issue('en'))[0], pdf(client, issue('pt_BR', {'start_date': '2026-07-01', 'end_date': '2026-07-31'},
                                                           '2026-07-10'))[0]]
    assert english in texts[0] and ATESTO not in texts[0]
    assert portuguese in texts[1] and ATTESTATION not in texts[1] and (ATESTO in texts[1]) == (portuguese == ATESTO)
    assert app_db.get_setting('attestation_text') == stored


def test_settings_shows_the_translated_attestation(client, app_db):
    page = client.get('/settings').get_data(as_text=True)
    assert 'attestation-note' not in re.sub('<script.*?</script>', '', page, flags=re.S) and ATESTO not in page
    i18n.set_language('pt_BR')
    page = client.get('/settings').get_data(as_text=True)
    assert ATESTO in re.search(r'<small[^>]*id="attestation-note".*?</small>', page, re.S)[0]
    assert ATTESTATION in re.search(r'<textarea id="attestation_text".*?</textarea>', page, re.S)[0]
    assert client.get('/api/statement_settings').get_json()['attestation_text'] == ATTESTATION


@needs_node
def test_the_note_shows_only_beside_an_untouched_attestation(client):
    """As the page loads, then as it is typed in. An erased attestation stays erased."""
    i18n.set_language('pt_BR')
    assert 'oninput="updateAttestationNote()"' in re.search(
        r'<textarea id="attestation_text"[^>]*>', client.get('/settings').get_data(as_text=True))[0]
    assert node('''
        const source = require('fs').readFileSync('web/static/js/settings.js', 'utf8'), seen = [], page = {};
        const take = name => source.match(new RegExp('function ' + name + '[^]*?\\n}'))[0];
        globalThis.document = {getElementById: id => page[id] ??= {style: {}, value: ''}};
        globalThis.window = {setChoicesValue() {}};
        globalThis.toggleEmailFromField = globalThis.toggleAttestationText = globalThis.updateColorPreview = globalThis.updateColorSwatchSelection = () => {};
        const [load, update] = eval(`${take('updateAttestationNote')} ${take('loadStatementSettings')} [loadStatementSettings, updateAttestationNote]`);
        (async () => {
            for (const saved of ['A', 'B', '']) {
                page.attestation_text = {value: 'A', defaultValue: 'A'};
                globalThis.fetch = async () => ({json: async () => ({attestation_text: saved})});
                load(); await new Promise(done => setTimeout(done, 5));
                seen.push([page.attestation_text.value, page['attestation-note'].style.display]);
            }
            page.attestation_text.value = 'A'; update(); seen.push(page['attestation-note'].style.display);
            console.log(JSON.stringify(seen));
        })();''') == [['A', 'block'], ['B', 'none'], ['', 'none'], 'block']


def sent_record(app_db, cid):  # noqa: F811
    entry = max(app_db.get_client_entries(cid, 'communication'), key=lambda e: e['id'])
    note = app_db.connect().execute('SELECT description, filename FROM attachments WHERE entry_id = ?', (entry['id'],)).fetchone()
    return entry['description'], entry['content'], *note


@pytest.mark.parametrize('app_language', ['en', 'pt_BR'])
def test_the_email_and_its_record_follow_the_statement(client, app_db, cid, issue, app_language):  # noqa: F811
    app_db.set_setting('statement_email_body', 'Texto meu.')
    july = {'start_date': '2026-07-01', 'end_date': '2026-07-31'}
    english, portuguese = issue('en'), issue('pt_BR', july, '2026-07-10')
    i18n.set_language(app_language)
    mail = client.get(f'/statements/email-preview/{english}').get_json()
    assert mail['subject'] == 'Statement for June 2026'
    assert mail['body'] == 'Dear Ana,\n\nPlease find attached your statement for June 2026.\n\nTexto meu.'
    assert client.post(f'/statements/mark-sent/{english}', json={}).get_json()['attach_note'] == '[Please attach the downloaded PDF]'
    record = sent_record(app_db, cid)
    assert record[:3] == ('Statement Sent - June 2026', mail['body'], 'Statement for June 2026')
    mail = client.get(f'/statements/email-preview/{portuguese}').get_json()
    assert mail['subject'] == 'Extrato de julho de 2026'
    assert mail['body'] == 'Olá, Ana!\n\nSegue em anexo o seu extrato de julho de 2026.\n\nTexto meu.'
    assert client.post(f'/statements/mark-sent/{portuguese}', json={}).get_json()['attach_note'] == '[Anexe o PDF baixado]'
    record = sent_record(app_db, cid)
    assert record[:3] == ('Extrato enviado - julho de 2026', mail['body'], 'Extrato de julho de 2026')
    assert re.fullmatch(r'Statement_P-1_\d{8}\.pdf', record[3])


def test_viewing_without_sending(client, app_db, cid, issue):  # noqa: F811
    portion = issue('pt_BR')
    i18n.set_language('en')
    client.post(f'/statements/mark-sent/{portion}?skip_email=1', json={})
    assert sent_record(app_db, cid)[:2] == ('Extrato gerado - junho de 2026', 'Extrato gerado: junho de 2026.')


def test_a_write_off_note(client, app_db, cid, issue):  # noqa: F811
    portion = issue('pt_BR')
    client.post('/statements/write-off', json={'portion_id': portion, 'reason': 'billing_error', 'note': 'nota'})
    entry = app_db.get_client_entries(cid, 'communication')[0]
    assert entry['description'] == 'Baixa no extrato - Erro de cobrança'
    assert entry['content'] == ('**Extrato:** Extrato de junho de 2026\n\n**Valor da baixa:** R$\u00a01.234,50\n\n'
                                '**Motivo:** Erro de cobrança\n\n**Observação:** nota')


@needs_node
def test_the_mailto_line_comes_from_the_server():
    assert node('''
        const source = require('fs').readFileSync('web/static/js/outstanding_statements.js', 'utf8');
        const code = source.match(/function triggerMailtoEmail[^]*?\\n}/)[0], opened = [];
        globalThis.window = {pywebview: {api: {open_external_url: url => opened.push(url), download_file() {}}}, location: {reload() {}}};
        globalThis.setTimeout = run => run();
        eval('(' + code + ')')({subject: 'S', body: 'B', recipient_email: 'a@b.c', portion_id: 1, attach_note: '[Anexe o PDF baixado]'});
        console.log(JSON.stringify(decodeURIComponent(opened[0])));''') == 'mailto:a@b.c?subject=S&body=B\n\n[Anexe o PDF baixado]'


def test_the_client_report_and_airlock_records_stay_as_they_are(client, app_db, cid, issue):  # noqa: F811
    from pdf.airlock_records import _doc
    from pdf.generator import StatementPDFGenerator, generate_client_report_pdf
    app_db.set_setting('include_attestation', 'true')
    issue('pt_BR')
    assert StatementPDFGenerator(app_db).language == 'en' and _doc(app_db, 'T', '')
    page = PdfReader(generate_client_report_pdf(app_db, cid)).pages[0]
    assert int(page.mediabox.width) == LETTER[0] and 'Therapist Signature' in page.extract_text() and ATTESTATION in page.extract_text()


def test_the_table_lines_up_with_the_client_name_on_both_papers(client, issue):
    """A4 is narrower than Letter, and the table is as wide as Letter's margins allow."""
    for language, dates, day, heading in (('en', RANGE, '2026-06-10', 'Date'),
                                          ('pt_BR', {'start_date': '2026-07-01', 'end_date': '2026-07-31'}, '2026-07-10', 'Data')):
        page = PdfReader(BytesIO(client.get(f'/statements/view-pdf/{issue(language, dates, day)}').data)).pages[0]
        left = {}
        page.extract_text(visitor_text=lambda text, cm, tm, *_: left.setdefault(text.strip(), cm[4] + tm[4]))
        assert left[heading] == pytest.approx(left['Ana Silva'], abs=0.5), language
