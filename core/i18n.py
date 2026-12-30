"""The app's language.

One language for the whole app, kept in a small file outside the database,
because the login page needs it before the database is open. English is the
text in the code; other languages are gettext catalogs in web/translations,
made with tools/translations.py.
"""
import gettext as _stdlib_gettext
import os
from functools import lru_cache

from core.config import APP_ROOT, get_state_dir

LANGUAGES = {
    'en': 'English',
    'pt_BR': 'Português (tradução em andamento)',
}
TRANSLATIONS_DIR = APP_ROOT / 'web' / 'translations'

_language = None    # None until the file has been read


def language_file():
    """Where the choice is kept. Resolved when called, like get_state_dir."""
    return get_state_dir() / 'language'


def get_language() -> str:
    """The app's language code; English if none was chosen or the file is unusable."""
    global _language
    if _language is None:
        try:
            code = language_file().read_text(encoding='utf-8').strip()
        except (OSError, ValueError):
            code = 'en'
        _language = code if code in LANGUAGES else 'en'
    return _language


def set_language(code: str) -> None:
    """Save the choice, then use it. If saving fails, the language stays as it was."""
    global _language
    if code not in LANGUAGES:
        raise ValueError(f'Unknown language: {code!r}')
    path = language_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_text(code, encoding='utf-8')
    os.replace(temporary, path)
    _language = code


@lru_cache(maxsize=None)
def _catalog(code):
    if code == 'en':
        return _stdlib_gettext.NullTranslations()
    return _stdlib_gettext.translation('messages', TRANSLATIONS_DIR, [code], fallback=True)


def gettext(message: str, language: str | None = None) -> str:
    """The text in the app's language, or in ``language``; English if untranslated."""
    if not message:     # gettext answers '' with the catalog's header
        return message
    return _catalog(language or get_language()).gettext(message)


def ngettext(singular: str, plural: str, n: int, language: str | None = None) -> str:
    """Like gettext, choosing the singular or plural for ``n``."""
    return _catalog(language or get_language()).ngettext(singular, plural, n)


def script_catalog() -> dict | None:
    """The active translations for t() and tn() in shared_utils.js; None in English.
    A plural is listed under its singular, as [singular, plural]."""
    code = get_language()
    if code == 'en':
        return None
    texts = {}
    for key, text in getattr(_catalog(code), '_catalog', {}).items():    # none without the .mo file
        if isinstance(key, tuple):
            texts.setdefault(key[0], [None, None])[key[1]] = text
        elif key:       # '' is the catalog's header
            texts[key] = text
    return texts


def long_date(date, language: str | None = None) -> str:
    """December 05, 2026, or 05 de dezembro de 2026."""
    return gettext('%(month)s %(day)s, %(year)s', language) % {
        'month': gettext(date.strftime('%B'), language), 'day': f'{date:%d}', 'year': date.year}


def weekday_date(date, language: str | None = None) -> str:
    """Saturday December 05, 2026, or sábado, 05 de dezembro de 2026."""
    weekday = (gettext('Monday', language), gettext('Tuesday', language), gettext('Wednesday', language),
               gettext('Thursday', language), gettext('Friday', language), gettext('Saturday', language),
               gettext('Sunday', language))[date.weekday()]
    return gettext('%(weekday)s %(date)s', language) % {'weekday': weekday, 'date': long_date(date, language)}


def short_date(date, language: str | None = None) -> str:
    """2026-12-05, or 05/12/2026. For showing only: forms, scripts and file
    names keep the first."""
    return date.strftime('%Y-%m-%d' if (language or get_language()) == 'en' else '%d/%m/%Y')


def decimal_text(number, places: int = 2, thousands: bool = False, language: str | None = None) -> str:
    """1234.50, or 1.234,50. English groups thousands only when asked."""
    if (language or get_language()) == 'en':
        return f'{number:,.{places}f}' if thousands else f'{number:.{places}f}'
    return f'{number:,.{places}f}'.translate({ord(','): '.', ord('.'): ','})


def html_lang() -> str:
    """The language as the HTML lang attribute writes it."""
    return get_language().replace('_', '-')
