"""The translation catalogs: safe in pages, complete, and up to date."""
import gettext as stdlib_gettext
import io
import re
import tomllib
from pathlib import Path

import pytest

pytest.importorskip('babel')

from babel.messages.mofile import write_mo
from babel.messages.pofile import read_po

from core import i18n
from tools import translations
from web.app import app

ROOT = Path(__file__).resolve().parent.parent
CODES = [code for code in i18n.LANGUAGES if code != 'en']
FOLDER = i18n.TRANSLATIONS_DIR / 'pt_BR' / 'LC_MESSAGES'


def render(source, **values):
    with app.test_request_context():
        return app.jinja_env.from_string(source).render(**values)


def catalog():
    with open(FOLDER / 'messages.po', 'rb') as f:
        return read_po(f, locale='pt_BR')


def pairs():
    """(English, Portuguese) for every translated text, plurals one by one."""
    for m in catalog():
        if m.id and isinstance(m.id, tuple):
            yield from ((m.id[min(i, 1)], s) for i, s in enumerate(m.string) if s)
        elif m.id and m.string:
            yield m.id, m.string


def test_text_and_values_are_escaped():
    out = render("{{ _('Hello %(n)s')|format(n=n) }}", n="<img src=x onerror=alert(1)>")
    assert '<img' not in out and '&lt;img' in out


def test_a_stored_value_is_never_markup():
    assert render("{{ _(x) }}", x='<b>') == '&lt;b&gt;'


def test_plain_percent_sign():
    assert render("{{ _('Percentage (%)') }}") == 'Percentage (%)'


def test_inline_script_text_cannot_end_the_script():
    out = render("{{ _(x)|tojson }}", x="don't </script>")
    assert '</script>' not in out and "'" not in out


def test_pages_know_the_language():
    from flask import render_template_string
    i18n.set_language('pt_BR')
    with app.test_request_context():
        assert render_template_string('{{ html_lang }}') == 'pt-BR'


def test_every_language_has_a_catalog():
    for code in CODES:
        assert (i18n.TRANSLATIONS_DIR / code / 'LC_MESSAGES' / 'messages.mo').exists()


def test_every_marked_text_is_in_the_catalog():
    missing = {m.id for m in translations.extract() if m.id} - {m.id for m in catalog() if m.id}
    assert not missing, 'run: venv/bin/python tools/translations.py'


def test_mo_matches_po():
    compiled = io.BytesIO()
    write_mo(compiled, catalog())
    compiled.seek(0)
    from_po = stdlib_gettext.GNUTranslations(compiled)._catalog
    with open(FOLDER / 'messages.mo', 'rb') as f:
        committed = stdlib_gettext.GNUTranslations(f)._catalog
    from_po.pop('', None)
    committed.pop('', None)
    assert committed == from_po, 'run: venv/bin/python tools/translations.py'


def test_portuguese_plural_rule():
    assert (catalog().num_plurals, catalog().plural_expr) == (2, 'n > 1')


def test_plurals_are_complete():
    for m in catalog():
        if isinstance(m.id, tuple):
            assert all(m.string) or not any(m.string), m.id


def test_placeholders_and_tags_match():
    for english, portuguese in pairs():
        placeholders = [sorted(re.findall(r'%\(\w+\)s', s)) for s in (english, portuguese)]
        assert placeholders[0] == placeholders[1], english
        tags = [set(re.findall(r'</?\w+[^>]*>', s)) for s in (english, portuguese)]
        assert tags[1] <= tags[0], english


def test_catalogs_are_packaged():
    project = tomllib.loads((ROOT / 'pyproject.toml').read_text(encoding='utf-8'))
    assert 'translations/**/*' in project['tool']['setuptools']['package-data']['web']
