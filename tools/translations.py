"""Update the translation catalogs from the code. Needs Babel (requirements-dev.txt).

    venv/bin/python tools/translations.py

Run it after adding or rewording text in _(), gettext() or ngettext(), or in t()
or tn() in a script (not inside a backtick string: it isn't found there), fill in
the empty msgstr lines in web/translations/*/LC_MESSAGES/messages.po, and run
it again to compile them. Reworded English loses its translation until then.
"""
import io
from datetime import datetime, timezone
from pathlib import Path

from babel.messages.catalog import Catalog
from babel.messages.extract import extract_from_file
from babel.messages.mofile import write_mo
from babel.messages.pofile import read_po, write_po

ROOT = Path(__file__).resolve().parent.parent
TRANSLATIONS = ROOT / 'web' / 'translations'
KEYWORDS = {'_': None, 'gettext': None, 'ngettext': (1, 2)}
SCRIPT_KEYWORDS = {'t': None, 'tn': (1, 2)}


def extract() -> Catalog:
    """Every text marked for translation in the code, the templates and the scripts."""
    python = [ROOT / 'desktop.py']
    for folder in ('core', 'web', 'utils', 'pdf', 'ai'):
        python += (ROOT / folder).rglob('*.py')
    sources = [(path, 'python', KEYWORDS, {}) for path in python]
    sources += [(path, 'jinja2', KEYWORDS, {'silent': 'false'})
                for path in (ROOT / 'web' / 'templates').rglob('*.html')]
    sources += [(path, 'javascript', SCRIPT_KEYWORDS, {})
                for path in (ROOT / 'web' / 'static' / 'js').glob('*.js')
                if not path.name.endswith('.min.js')]
    found = Catalog()
    for path, method, keywords, options in sorted(sources, key=lambda source: source[0]):
        for _line, message, _comments, _context in extract_from_file(
                method, path, keywords=keywords, options=options):
            found.add(message)
    return found


def update(po: Path) -> None:
    """Bring one .po file up to date and compile the .mo beside it."""
    # The header is kept as written: Babel would add dates, a translator's
    # name and its own plural rule, which changes between versions.
    header = po.read_text(encoding='utf-8').split('\n\n', 1)[0].strip()
    locale = po.parent.parent.name
    with open(po, 'rb') as f:
        catalog = read_po(f, locale=locale)
    catalog.update(extract(), no_fuzzy_matching=True)
    body = io.BytesIO()
    write_po(body, catalog, no_location=True, omit_header=True,
             sort_output=True, ignore_obsolete=True)
    messages = body.getvalue().decode('utf-8').strip()
    po.write_text(header + '\n' + (f'\n{messages}\n' if messages else ''), encoding='utf-8')

    with open(po, 'rb') as f:
        catalog = read_po(f, locale=locale)
    # Fixed dates, so the same text always compiles to the same file.
    catalog.creation_date = catalog.revision_date = datetime(2026, 1, 1, tzinfo=timezone.utc)
    catalog.last_translator = ''
    with open(po.with_suffix('.mo'), 'wb') as f:
        write_mo(f, catalog)
    todo = sum(1 for m in catalog if m.id and not (
        all(m.string) if isinstance(m.string, tuple) else m.string))
    print(f'{locale}: {len(catalog)} texts, {todo} still to translate')


if __name__ == '__main__':
    for path in sorted(TRANSLATIONS.glob('*/LC_MESSAGES/messages.po')):
        update(path)
