"""The entry forms (session, communication, absence, item, upload) in Portuguese."""
import io
import json
import re
import shutil
import subprocess

import pytest

from core import i18n
from tests.test_client_file_portuguese import STATIC, shown_texts, visible
from tests.test_outside_review_editing import DOM, node

needs_node = pytest.mark.skipif(not shutil.which('node'), reason='needs node')

FORMS = {
    'session': {'date': '2026-06-10', 'session_time': '10:00 AM', 'modality': 'in-person',
                'format': 'individual', 'service': 'Psicoterapia', 'duration': '50',
                'base_fee': '100', 'tax_rate': '0', 'fee': '100', 'content': 'Texto.'},
    'communication': {'date': '2026-06-10', 'comm_time': '10:00 AM', 'description': 'd',
                      'recipient': 'to_client', 'comm_type': 'email', 'content': 'Texto.'},
    'absence': {'date': '2026-06-10', 'absence_time': '10:00 AM', 'description': 'd',
                'format': 'individual', 'base_fee': '10', 'tax_rate': '0', 'fee': '10', 'content': 'Texto.'},
    'item': {'item_date': '2026-06-10', 'item_time': '10:00 AM', 'description': 'd', 'base_price': '10',
             'tax_rate': '0', 'fee': '10', 'content': 'Texto.'},
    'upload': {'date': '2026-06-10', 'upload_time': '10:00 AM', 'description': 'd', 'content': 'Texto.'},
}


@pytest.fixture
def cid(client, app_db):
    """A client with two guardians, so that every part of the item form shows."""
    cid = app_db.add_client({'file_number': 'P-1', 'first_name': 'Ana', 'last_name': 'Silva',
                             'type_id': app_db.get_all_client_types()[0]['id']})
    app_db.add_entry({'client_id': cid, 'class': 'profile', 'is_minor': 1, 'guardian1_name': 'Rosa',
                      'has_guardian2': 1, 'guardian2_name': 'Rui', 'guardian1_pays_percent': 60,
                      'guardian2_pays_percent': 40})
    return cid


@pytest.fixture
def add(client, app_db, cid):
    """add(kind, **changes) -> the new entry's id, saved through its form."""
    def make(kind, **changes):
        data = {**FORMS[kind], **changes}
        if kind == 'upload':
            data.update({'files[]': (io.BytesIO(b'x'), 'a.txt'), 'file_descriptions[]': 'nota'})
        response = client.post(f'/client/{cid}/{kind}', data=data, content_type='multipart/form-data')
        assert response.status_code == 302, response.get_data(as_text=True)
        return max(e['id'] for e in app_db.get_client_entries(cid, kind))
    return make


def in_both(client, url):
    """What reads the same in English and in Portuguese on a page."""
    texts = []
    for language in ('en', 'pt_BR'):
        i18n.set_language(language)
        response = client.get(url)
        assert response.status_code == 200
        texts.append(set(shown_texts(response.get_data(as_text=True))))
    return {text for text in texts[0] & texts[1] if re.search('[A-Za-z]{2}', text)}


NAMES = {'OK', 'Total', 'Backup', 'Item', 'AI Scribe', 'Ana Silva', 'Normal', 'Individual',
         'Texto.', 'Rosa', 'Rui', 'a.txt', 'nota', '(0.0 KB)'}


@pytest.mark.parametrize('kind', FORMS)
def test_no_english_is_left(client, app_db, cid, add, kind):
    assert in_both(client, f'/client/{cid}/{kind}') <= NAMES
    entry_id = add(kind)
    page = f'/client/{cid}/{kind}/{entry_id}'
    assert in_both(client, page) <= NAMES | {'Sessão 1'}
    add(kind, description='e')      # so that Prev and Next have somewhere to go
    if kind != 'upload':
        app_db.connect().execute('UPDATE entries SET statement_id = 1 WHERE id = ?', (entry_id,))
        app_db.connect().commit()
        assert in_both(client, page) <= NAMES | {'Sessão 1'}


@pytest.mark.parametrize('kind', FORMS)
def test_what_the_form_sends_is_the_same_in_both_languages(client, cid, add, kind):
    """A translated option value would be saved in place of the English code."""
    entry_id = add(kind)
    for url in (f'/client/{cid}/{kind}', f'/client/{cid}/{kind}/{entry_id}'):
        sent = []
        for language in ('en', 'pt_BR'):
            i18n.set_language(language)
            page = re.sub(r'<script.*?</script>', '', client.get(url).get_data(as_text=True), flags=re.S)
            sent.append([re.findall(r'\b(name|value)="([^"]*)"', tag)
                         for tag in re.findall(r'<(?:input|option|select|textarea|button)\b[^>]*>', page)])
        assert any(sent[0]) and sent[0] == sent[1], url


def test_a_hostile_name_is_escaped_on_every_page(client, app_db, cid, add):
    entry_id = add('communication')
    app_db.update_client(cid, {'first_name': '<img src=x>%(name)s', 'file_number': '<b>1'})
    client.post(f'/client/{cid}/redact/{entry_id}', data={'reason': 'motivo longo'})
    i18n.set_language('pt_BR')
    # Inactive, so that the profile has its dialog to delete the client
    inactive = next(t['id'] for t in app_db.get_all_client_types() if t['name'] == 'Inactive')
    app_db.update_client(cid, {'type_id': inactive, 'retention_days': 30})
    assert 'delete-confirm-modal' in client.get(f'/client/{cid}/profile').get_data(as_text=True)
    for page in ('', '/profile', f'/redacted/{entry_id}', *(f'/{kind}' for kind in FORMS)):
        text = client.get(f'/client/{cid}{page}').get_data(as_text=True)
        assert '&lt;img src=x&gt;' in text and '<img src=x>' not in text and '<b>1' not in text, page


def test_the_file_number_stands_apart_from_its_label(client, cid):
    i18n.set_language('pt_BR')
    for page in ('', *(f'/{kind}' for kind in FORMS)):
        assert 'Prontuário P-1' in visible(client.get(f'/client/{cid}{page}').get_data(as_text=True)), page


def test_a_draft_and_a_redacted_entry(client, app_db, cid, add):
    draft = add('session', save_draft='1')
    assert in_both(client, f'/client/{cid}/session/{draft}') <= NAMES | {'Session 1'}
    entry = add('communication')
    i18n.set_language('pt_BR')
    refused = client.post(f'/client/{cid}/redact/{entry}', data={'reason': ''})
    assert refused.get_data(as_text=True) == 'Informe o motivo da supressão'
    client.post(f'/client/{cid}/redact/{entry}', data={'reason': 'motivo longo'})
    assert in_both(client, f'/client/{cid}/redacted/{entry}') <= {*NAMES, 'motivo longo'}


# --- What is saved into a session -----------------------------------------------------

def descriptions(app_db, cid):
    return [s['description'] for s in sorted(app_db.get_client_entries(cid, 'session'),
                                             key=lambda s: (s['session_date'], s['id']))]


def test_new_sessions_are_named_in_the_language_in_use(app_db, cid, add):
    i18n.set_language('pt_BR')
    add('session')
    add('session', date='2026-06-11', is_pro_bono='on')
    add('session', date='2026-06-12', is_consultation='on')
    assert descriptions(app_db, cid) == ['Sessão 1', 'Sessão 2 (Pro bono)', 'Consulta inicial']


@pytest.mark.parametrize('first, then, names', [
    ('en', 'pt_BR', ['Sessão 1', 'Session 2', 'Session 3 (Pro Bono)']),
    ('pt_BR', 'en', ['Session 1', 'Sessão 2', 'Sessão 3 (Pro bono)'])])
def test_renumbering_keeps_each_sessions_language(client, app_db, cid, add, first, then, names):
    i18n.set_language(first)
    session = add('session')
    add('session', date='2026-06-11', is_pro_bono='on')
    i18n.set_language(then)
    add('session', date='2026-06-01')
    assert descriptions(app_db, cid) == names
    # An amendment, too
    changed = {**FORMS['session'], 'content': 'Outro.'}
    assert client.post(f'/client/{cid}/session/{session}', data=changed).status_code == 302
    assert descriptions(app_db, cid) == names


def test_a_session_becomes_a_consultation_and_back_in_its_own_language(client, app_db, cid, add):
    session = add('session')
    i18n.set_language('pt_BR')
    url = f'/client/{cid}/session/{session}'
    client.post(url, data={**FORMS['session'], 'is_consultation': 'on'})
    assert descriptions(app_db, cid) == ['Consultation']
    client.post(url, data=FORMS['session'])
    assert descriptions(app_db, cid) == ['Session 1']


def test_a_billed_session_keeps_its_name(client, app_db, cid, add):
    session = add('session')
    app_db.connect().execute('UPDATE entries SET statement_id = 1 WHERE id = ?', (session,))
    app_db.connect().commit()
    i18n.set_language('pt_BR')
    client.post(f'/client/{cid}/session/{session}', data={**FORMS['session'], 'content': 'Outro.'})
    assert app_db.get_entry(session)['content'] == 'Outro.'
    assert descriptions(app_db, cid) == ['Session 1']


def test_leaving_the_wait_list_is_recorded_in_portuguese(client, app_db, cid, add):
    profile = app_db.get_profile_entry(cid)['id']
    app_db.connect().execute('UPDATE entries SET locked = 1 WHERE id = ?', (profile,))
    app_db.connect().execute("UPDATE clients SET waitlisted_at = 1, waitlist_note = 'tarde' WHERE id = ?", (cid,))
    app_db.connect().commit()
    i18n.set_language('pt_BR')
    client.post(f'/wait-list/{cid}/remove')
    record = app_db.get_edit_history(profile)[-1]
    assert record['description'] == 'Lista de espera: Removido'
    assert record['previous'][0]['label'] == i18n.gettext('Wait List Note', 'pt_BR') != 'Wait List Note'


def test_history_and_attachments(client, app_db, cid, add):
    i18n.set_language('pt_BR')
    entry = add('upload')
    client.post(f'/client/{cid}/upload/{entry}', content_type='multipart/form-data',
                data={**FORMS['upload'], 'files[]': (io.BytesIO(b'x'), 'b.txt')})
    attachment = app_db.get_attachments(entry)[0]
    client.post(f"/attachment/{attachment['id']}/delete")
    lines = [edit['description'] for edit in app_db.get_edit_history(entry)]
    assert lines[0] == 'Arquivos adicionados: b.txt' and lines[1].startswith('Arquivo excluído: ')
    session = add('session')
    client.post(f'/client/{cid}/session/{session}', data={**FORMS['session'], 'modality': 'telephone'})
    assert app_db.get_edit_history(session)[-1]['description'] == 'Modalidade: Presencial → Telefone'


def test_refused_saves(client, cid):
    i18n.set_language('pt_BR')
    for change, message in (({'item_date': '31/12/2026'}, 'Data inválida'),
                            ({'guardian1_amount': '1'}, 'Informe a parte dos dois responsáveis'),
                            ({'guardian1_amount': '1', 'guardian2_amount': '2'},
                             'As partes dos responsáveis somam 3,00, mas o item custa 10,00.')):
        response = client.post(f'/client/{cid}/item', data={**FORMS['item'], **change})
        assert response.status_code == 400 and message in visible(response.get_data(as_text=True))


# --- Scripts --------------------------------------------------------------------------

def run(script, data=None):
    return node(DOM + f'window.TRANSLATIONS = {json.dumps(i18n.script_catalog())};' + script, data)


SESSION = """
    get('session-data').dataset = {isEdit: 'false', nextSessionNumber: '7'};
    get('fee-sources-data').textContent = JSON.stringify({profileFees: {base: 1, tax: 0, total: 1}, linkGroups: {}});
    get('service').value = opts;
    window.setChoicesValue = () => {};
    const fetch = async () => ({json: async () => ({})});
    eval(load('session') + ';globalThis.fees = updateFeesForFormat; globalThis.missing = showFormValidationModal');
"""


@needs_node
@pytest.mark.parametrize('language, name, session, source', [
    ('en', 'Consultation', 'Session 7', 'Source: Profile'),
    ('pt_BR', 'Consulta inicial', 'Sessão 7', 'Origem: Perfil')])
def test_session_script(language, name, session, source):
    i18n.set_language(language)
    shown = run(SESSION + """
        const box = get('is_consultation'), seen = [];
        const click = on => { box.checked = on; box.dispatchEvent(new Event('change'));
            seen.push(get('service').value, get('session-number-display').textContent); };
        click(true); click(false);
        fees('individual'); seen.push(get('fee-source').textContent);
        fees('couples'); seen.push(get('missing-link-message').textContent);
        get('form-validation-modal').classList = {add() {}};
        missing(['X']); seen.push(get('form-validation-fields').textContent);
        console.log(JSON.stringify(seen));""", 'Psicoterapia')
    assert shown[:5] == [name, name, 'Psicoterapia', session, source]
    if language == 'en':
        assert shown[5:] == [
            'This client is not in a Couples link group. To bill couples sessions, you need to '
            'create a link group with the "Couples" format first.', 'Please complete: X.']
    else:
        assert '"Casal"' in shown[5] and shown[6] == 'Preencha: X.'


@needs_node
@pytest.mark.parametrize('saved', ['Consultation', 'Consulta inicial'])
def test_unticking_a_saved_consultation_clears_its_name_in_either_language(saved):
    i18n.set_language('pt_BR')
    assert run("get('is_consultation').checked = true;" + SESSION + """
        const box = get('is_consultation');
        box.checked = false; box.dispatchEvent(new Event('change'));
        console.log(JSON.stringify(get('service').value));""", saved) == ''


@needs_node
def test_a_service_named_like_the_consultation_survives_ticking_the_box():
    i18n.set_language('pt_BR')
    assert run(SESSION + """
        const box = get('is_consultation');
        for (const on of [true, false]) { box.checked = on; box.dispatchEvent(new Event('change')); }
        console.log(JSON.stringify(get('service').value));""", 'Consulta inicial') == 'Consulta inicial'


@needs_node
@pytest.mark.parametrize('language, date, month, days, placeholder', [
    ('en', 'December 5, 2026', 'Dec', 'Su', 'Select date'),
    ('pt_BR', '5 de dezembro de 2026', 'dez', 'dom', 'Escolha a data')])
def test_date_picker(language, date, month, days, placeholder):
    i18n.set_language(language)
    shown = run("""
        const Picker = eval(load('pickers') + ';DatePicker');
        const picker = Object.create(Picker.prototype);
        picker.selectedDate = new Date(2026, 11, 5); picker.displayValue = {classList: {add() {}, remove() {}}};
        picker.updateDisplay(); const shown = [picker.displayValue.textContent];
        const config = eval(load('pickers') + ';PICKER_CONFIG');
        shown.push(config.months[11], config.daysOfWeek[0], config.months.length);
        picker.selectedDate = null; picker.updateDisplay(); shown.push(picker.displayValue.textContent);
        console.log(JSON.stringify(shown));""")
    assert shown == [date, month, days, 12, placeholder]


@needs_node
def test_item_messages():
    i18n.set_language('pt_BR')
    shown = run("""
        document.documentElement.lang = 'pt-BR';
        get('item-data').dataset = {hasTwoGuardians: 'true', guardian1Percent: '50', isEdit: 'true'};
        const form = get('guardian1_amount').form = new El();
        const getTimeFormatSetting = () => '12h', initDatePicker = () => null;
        const initTimePicker = () => ({formatTime: () => ''});
        eval(load('item') + ';globalThis.shown = []; showValidationModal = m => globalThis.shown.push(m)');
        document.dispatchEvent(new Event('DOMContentLoaded'));
        get('guardian1_amount').value = '1'; get('guardian2_amount').value = '2'; get('fee').value = '10';
        form.dispatchEvent(new Event('submit', {cancelable: true}));
        console.log(JSON.stringify(globalThis.shown));""")
    assert shown == ['As partes dos responsáveis somam 3,00, mas o item custa 10,00. Informe a divisão de novo.']


@needs_node
def test_time_picker_and_file_rows():
    i18n.set_language('pt_BR')
    html = run("""
        const Picker = eval(load('pickers') + ';TimePicker');
        const picker = Object.create(Picker.prototype); picker.hour = 9; picker.minute = 5;
        picker.options = {format: '12h', minuteStep: 1}; const seen = [];
        for (const view of ['Hours', 'Minutes', 'AmPm']) {
            picker.dropdown = {}; picker[`render${view}View`](); seen.push(picker.dropdown.innerHTML); }
        const rows = get('file-inputs'); rows.appendChild = row => seen.push(row.innerHTML);
        document.createElement = () => new El(); document.querySelectorAll = () => [];
        eval(load('file-upload') + ';addNewFileRow()');
        console.log(JSON.stringify(seen.join(' ')));""")
    text = visible(html)
    for portuguese in ('Escolha a hora', 'Escolha os minutos', 'Minutos', 'AM ou PM?', 'Escolha o arquivo',
                       'Descrição (opcional)', 'Remover', 'Descrição breve'):
        assert portuguese in text, portuguese
    assert not re.search('Select|Choose|Hour|Remove ', text)


@needs_node
def test_scripts_still_parse_on_every_form(client, cid, tmp_path):
    """Translated text inside a page's own scripts must not break them."""
    i18n.set_language('pt_BR')
    for kind in FORMS:
        page = client.get(f'/client/{cid}/{kind}').get_data(as_text=True)
        for n, script in enumerate(re.findall(r'<script>(.*?)</script>', page, re.S)):
            file = tmp_path / f'{n}.js'
            file.write_text(script, encoding='utf-8')
            subprocess.run(['node', '--check', str(file)], check=True)
