"""The client's profile, edit history and refused saves in Portuguese."""
import json
import re
import shutil
import subprocess

import pytest

from core import i18n
from core.db.edit_history import earlier_text
from tests.test_client_file_portuguese import STATIC, shown_texts, visible
from web.blueprints.entries.saving import FIELDS, describe

needs_node = pytest.mark.skipif(not shutil.which('node'), reason='needs node')


@pytest.fixture
def profile_page(client, app_db):
    """profile_page(type_name) -> (url, form) of a client with a saved profile."""
    types = {t['name']: t['id'] for t in app_db.get_all_client_types()}

    def make(type_name='Active'):
        cid = app_db.add_client({'file_number': f'P-{type_name}', 'first_name': 'Ana',
                                 'last_name': 'Silva', 'type_id': types[type_name]})
        form = {'first_name': 'Ana', 'last_name': 'Silva', 'file_number': f'P-{type_name}',
                'email': 'ana@example.com', 'phone': '(11) 91234-5678', 'text_number': 'cell',
                'preferred_contact': 'email', 'session_total': '150.00', 'is_minor': '1',
                'guardian1_name': 'Rosa', 'additional_info': 'Texto antigo.'}
        if type_name == 'Inactive':
            app_db.snapshot_retention_on_inactive(cid, 30)
            app_db.set_client_waitlist(cid, True, 'nota')
        assert client.post(f'/client/{cid}/profile', data=form).status_code == 302
        return f'/client/{cid}/profile', form
    return make


@pytest.mark.parametrize('type_name', ['Active', 'Inactive'])
def test_no_english_is_left(client, profile_page, type_name):
    url, form = profile_page(type_name)
    client.post(url, data={**form, 'email': 'outra@example.com'})

    def texts(language):
        i18n.set_language(language)
        response = client.get(url)
        assert response.status_code == 200
        return set(shown_texts(response.get_data(as_text=True)))

    same = {text for text in texts('en') & texts('pt_BR') if re.search('[A-Za-z]{2}', text)}
    assert same <= {'OK', 'Total', 'Backup', 'Ana Silva', 'Texto antigo.', 'https://meet.google.com/...',
                    'Email: ana@example.com → outra@example.com'}


def test_inactive_client_dates(client, profile_page):
    url, _form = profile_page('Inactive')
    i18n.set_language('pt_BR')
    text = visible(client.get(url).get_data(as_text=True))
    assert re.search(r'na lista de espera \(desde \d\d de [a-zç]+ de \d{4}\)', text)
    assert re.search(r'Exclusão prevista: \d\d de [a-zç]+ de \d{4}', text)


def test_changes_are_recorded_in_portuguese(client, app_db, profile_page):
    url, form = profile_page()
    i18n.set_language('pt_BR')
    changed = {**form, 'email': 'outra@example.com', 'preferred_contact': 'call_cell',
               'additional_info': '', 'phone': '', 'home_phone': '(11) 3123-4567',
               'session_total': '180.00'}
    changed.pop('is_minor')
    assert client.post(url, data=changed).status_code == 302
    cid = int(url.split('/')[2])
    edit = app_db.get_edit_history(app_db.get_profile_entry(cid)['id'])[-1]
    for line in ('E-mail: ana@example.com → outra@example.com', 'Celular: Apagado',
                 'Telefone residencial: Adicionado', 'Contato preferido: E-mail → Ligar para o celular',
                 'Informações adicionais: Apagado', 'Menor de idade: Não'):
        assert line in edit['description'].split('; ')
    assert ('Informações adicionais', 'Texto antigo.') in earlier_text(edit)
    page = visible(client.get(url).get_data(as_text=True))
    assert 'Informações adicionais antes desta alteração' in page


def test_history_saved_in_either_language_reads_in_the_other():
    for language, word in (('en', 'Cleared'), ('pt_BR', 'Apagado')):
        for reading in i18n.LANGUAGES:
            i18n.set_language(reading)
            edit = {'description': f'X: {word}', 'previous': [{'field': 'x', 'label': 'X', 'value': 'old'}]}
            assert earlier_text(edit) == [('X', 'old')], (language, reading)


def test_english_history_keeps_saved_choices_as_they_were():
    lines, _ = describe('profile', {'preferred_contact': 'email'}, {'preferred_contact': 'call_cell'})
    assert lines == ['Preferred Contact: email → call_cell']


def test_every_history_label_is_translated():
    i18n.set_language('pt_BR')
    alike = {'Total'}
    for fields in FIELDS.values():
        for _column, label, _kind, *empty in fields:
            for text in (label, *empty):
                assert i18n.gettext(text) != text or text in alike, text


@pytest.mark.parametrize('change, message', [
    ({'file_number': ' '}, 'Informe o número do prontuário.'),
    ({'file_number': 'P-Inactive'}, 'O número de prontuário P-Inactive pertence, ou já pertenceu'),
    ({'has_guardian2': '1', 'guardian2_name': 'Zé', 'guardian1_amount': '50', 'guardian2_amount': '40'},
     'As porcentagens dos responsáveis somam 90%.')])
def test_refused_saves(client, profile_page, change, message):
    profile_page('Inactive')
    url, form = profile_page()
    i18n.set_language('pt_BR')
    response = client.post(url, data={**form, 'additional_info': 'x' * 40, **change})
    text = visible(response.get_data(as_text=True))
    assert response.status_code == 400
    assert 'Isto não foi salvo' in text and message in text and 'para você copiar' in text


def test_a_form_that_is_out_of_date(client, profile_page):
    url, form = profile_page()
    i18n.set_language('pt_BR')
    response = client.post(url, data={**form, 'email': 'x@example.com', 'revision': 'old'})
    assert response.status_code == 409
    assert 'Isto foi alterado em outro lugar' in visible(response.get_data(as_text=True))


def run_profile(script):
    source = ''.join((STATIC / name).read_text(encoding='utf-8')
                     for name in ('shared_utils.js', 'profile.js'))
    page = f"""
        const elements = {{}}, listeners = [];
        const element = id => elements[id] ||= {{value: '', style: {{}}, dataset: {{}}, checked: false,
            addEventListener(kind, run) {{ (this.on ||= {{}})[kind] = run; }}, querySelectorAll: () => [],
            setSelectionRange() {{}}}};
        const phone = element('phone');
        phone.value = {json.dumps('11 91234 5678')};
        const document = {{documentElement: {{lang: {json.dumps(i18n.html_lang())}}},
            getElementById: element, addEventListener() {{}},
            querySelectorAll: s => s === '.phone-input' ? [phone] : []}};
        const window = {{CURRENCY_SYMBOL: 'R$', TRANSLATIONS: {json.dumps(i18n.script_catalog())},
                         setChoicesValue() {{}}, addEventListener() {{}}}};
        {source}
        {script}"""
    return json.loads(subprocess.run(['node', '-e', page], capture_output=True, text=True,
                                     check=True).stdout)


@needs_node
@pytest.mark.parametrize('language, typed', [('en', '(119) 123-4567'), ('pt_BR', '1191234567')])
def test_phones_are_kept_when_opened_and_grouped_only_in_english(language, typed):
    i18n.set_language(language)
    assert run_profile("""
        const opened = phone.value;
        phone.value = '1191234567'; phone.on.input.call(phone);
        console.log(JSON.stringify([opened, phone.value,
            validatePhone('(11) 91234-5678 ramal 12'), validatePhone('1234 ramal 567890')]));""") == [
        '11 91234 5678', typed, True, False]


@needs_node
def test_profile_script_in_portuguese():
    i18n.set_language('pt_BR')
    errors, day, amounts = run_profile("""
        phone.value = '123';
        element('preferred_contact').value = 'text';
        element('profile-form').on.submit.call(element('profile-form'),
            {preventDefault() {}, stopPropagation() {}});
        const errors = element('validation-errors').innerHTML;
        element('dob_year').value = '2023'; element('dob_month').value = '02'; element('dob_day').value = '30';
        updateDOB();
        const day = element('validation-errors').innerHTML;
        element('session_total').value = '100'; element('guardian1_amount').value = '60';
        element('has_guardian2').checked = true; element('guardian2_amount').value = '40';
        updateGuardianAmountsDisplay();
        console.log(JSON.stringify([errors, day, element('guardian-amounts-display').innerHTML]));""")
    assert '• Celular: informe de 10 a 15 dígitos' in errors and 'Mensagem de texto' in errors
    assert 'fevereiro de 2023 tem só 28 dias' in day
    assert 'Responsável principal (60%):</strong> R$\xa060,00' in amounts
    assert 'Segundo responsável (40%):</strong> R$\xa040,00' in amounts
