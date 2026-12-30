"""The t() and tn() helpers that scripts translate with."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from core import i18n

STATIC = Path(__file__).resolve().parent.parent / 'web' / 'static' / 'js'
CATALOG = {
    'Never': 'Nunca',
    'Percentage (%)': 'Porcentagem (%)',
    'Hello %(name)s, %(n)s%%': 'Olá %(name)s, %(n)s%%',
    '%(n)s file': ['%(n)s arquivo', '%(n)s arquivos'],
}

needs_node = pytest.mark.skipif(not shutil.which('node'), reason='needs node')


def run(expression, catalog=CATALOG):
    source = (STATIC / 'shared_utils.js').read_text(encoding='utf-8')
    script = (f'const window = {{TRANSLATIONS: {json.dumps(catalog)}}};\n{source}\n'
              f'console.log(JSON.stringify({expression}));')
    return json.loads(subprocess.run(['node', '-e', script], capture_output=True,
                                     text=True, check=True).stdout)


@needs_node
@pytest.mark.parametrize('expression, portuguese, english', [
    ("t('Never')", 'Nunca', 'Never'),
    ("t('Not in the catalog')", 'Not in the catalog', 'Not in the catalog'),
    ("t('Percentage (%)')", 'Porcentagem (%)', 'Percentage (%)'),
    ("t('Hello %(name)s, %(n)s%%', {name: '$& %(n)s', n: 5})",
     'Olá $& %(n)s, 5%', 'Hello $& %(n)s, 5%'),
    ("[0, 1, 2].map(n => tn('%(n)s file', '%(n)s files', n, {n}))",
     ['0 arquivo', '1 arquivo', '2 arquivos'], ['0 files', '1 file', '2 files'])])
def test_scripts_translate(expression, portuguese, english):
    assert run(expression) == portuguese
    assert run(expression, None) == english


def test_scripts_get_the_active_catalog(client):
    assert i18n.script_catalog() is None
    assert 'window.TRANSLATIONS = null;' in client.get('/').get_data(as_text=True)

    i18n.set_language('pt_BR')
    texts = i18n.script_catalog()
    assert '' not in texts, 'the catalog header is not a translation'
    assert texts['Unlock'] == 'Desbloquear'
    assert texts['%(n)s more character needed.'] == [
        'Falta %(n)s caractere.', 'Faltam %(n)s caracteres.']
    page = client.get('/').get_data(as_text=True)
    assert '"Unlock": "Desbloquear"' in page
    assert page.index('window.TRANSLATIONS') < page.index('js/shared_utils.js')


def test_pages_open_without_the_compiled_catalog(client, monkeypatch, tmp_path):
    """A package built without messages.mo shows English, and Settings still opens."""
    i18n.set_language('pt_BR')
    monkeypatch.setattr(i18n, 'TRANSLATIONS_DIR', tmp_path)
    i18n._catalog.cache_clear()
    try:
        assert client.get('/').status_code == client.get('/settings').status_code == 200
    finally:
        i18n._catalog.cache_clear()


def test_text_in_scripts_is_collected():
    """Babel misses some calls, such as a t() inside another t()'s values."""
    pytest.importorskip('babel')
    from tools import translations
    collected = {i for m in translations.extract() for i in (m.id if isinstance(m.id, tuple) else [m.id])}
    for path in STATIC.glob('*.js'):
        if path.name.endswith('.min.js'):
            continue
        source = re.sub(r'/\*.*?\*/', '', path.read_text(encoding='utf-8'), flags=re.S)
        for _quote, text in re.findall(r"""\btn?\((['"])(.*?)(?<!\\)\1""", source):
            assert text in collected, f'{path.name}: put this text in a variable first: {text}'


def test_no_script_translates_inside_a_backtick_string():
    """tools/translations.py can't see it there, so it would stay in English."""
    for path in STATIC.glob('*.js'):
        if not path.name.endswith('.min.js'):
            assert not re.search(r'\$\{[^}]*\btn?\(', path.read_text(encoding='utf-8')), path.name
