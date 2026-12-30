"""A long service or item name stays in its own column of a statement and a client report."""
from io import BytesIO

import pytest
from pypdf import PdfReader

from pdf.generator import generate_client_report_pdf
from tests.test_entry_forms_portuguese import add, cid  # noqa: F401
from tests.test_statement_pdf_portuguese import issue  # noqa: F401

LONG = 'Psicoterapia cognitivo-comportamental de casal e família (online)'
TAXED = {'base_fee': '100', 'tax_rate': '5', 'fee': '105'}


def drawn(document):
    """Each piece of text as it is drawn (a line, at most), and all the text on one line."""
    pages = PdfReader(document).pages
    pieces = [piece for page in pages for piece in page.get_contents().get_data().decode('latin-1').split('Tj')]
    return pieces, ' '.join(' '.join(page.extract_text() for page in pages).split())


def documents(client, app_db, cid, portion):  # noqa: F811
    yield BytesIO(client.get(f'/statements/view-pdf/{portion}').data)
    for status in (False, True):
        yield generate_client_report_pdf(app_db, cid, include_fees=True, include_payment_status=status)


@pytest.mark.parametrize('amounts', [{}, TAXED])
def test_a_long_name_wraps(client, app_db, cid, issue, amounts):  # noqa: F811
    portion = issue('en', service=LONG, **amounts)
    for document in documents(client, app_db, cid, portion):
        pieces, text = drawn(document)
        assert LONG in text
        assert not [piece for piece in pieces if 'Psicoterapia' in piece and 'online' in piece]


def test_a_short_name_is_drawn_as_before(client, app_db, cid, issue):  # noqa: F811
    portion = issue('en', service='Couples therapy, 90 minutes')
    for document in documents(client, app_db, cid, portion):
        assert any('Couples therapy, 90 minutes' in piece for piece in drawn(document)[0])


@pytest.mark.parametrize('name', ['palavra ' * 700, 'x' * 5000])
def test_a_name_longer_than_a_page_still_prints(client, app_db, cid, issue, name):  # noqa: F811
    portion = issue('en', service=name.strip())
    for document in documents(client, app_db, cid, portion):
        text = drawn(document)[1]
        assert text.count('palavra') == name.count('palavra') and text.count('x') >= name.count('x')


def test_a_name_stays_on_the_same_page_as_its_amount(client, app_db, cid, issue):  # noqa: F811
    portion = issue('en', service=LONG)
    for _ in range(45):     # the page ends at a different point of a row in each document
        app_db.connect().execute("""INSERT INTO entries (client_id, class, description, created_at, modified_at, item_date, fee, statement_id)
            SELECT client_id, 'item', service, created_at, modified_at, session_date, 50, statement_id
            FROM entries WHERE class = 'session'""")
        app_db.connect().commit()
        for document in documents(client, app_db, cid, portion):
            for page in PdfReader(document).pages:
                text = ' '.join(page.extract_text().split())
                assert text.count('Psicoterapia') == text.count('(online)') == text.count('2026-06-10')
