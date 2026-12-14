import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / 'eval')]

from answers import correct, dates, numbers  # noqa: E402
from chunk import clean, pack  # noqa: E402
from index import fix  # noqa: E402


def test_fix_double_encoded_titles():
    assert fix('FURNIZIM ME AUTOBUSA PĂ‹R POLICINĂ‹') == 'FURNIZIM ME AUTOBUSA PËR POLICINË'
    assert fix('Dogana e Kosovës') == 'Dogana e Kosovës'


def test_numbers_in_any_format():
    for s in ['2,500.00 EUR', '2.500,00 €', '2 500 euro', '2500', '2.500.00']:
        assert 2500.0 in numbers(s), s


def test_citations_in_groups():
    import re
    text = 'Vlera është 2,500 EUR [1, 2] dhe afati [4][5].'
    found = sorted({int(n) for g in re.findall(r'\[([\d,\s]+)\]', text) for n in re.findall(r'\d+', g)})
    assert found == [1, 2, 4, 5]


def test_dates_numeric_and_named():
    for s in ['24.12.2026 ora 14:00', '24 December 2026', '24 dhjetor 2026']:
        assert (24, 12, 2026) in dates(s), s


def test_duration_does_not_match_longer_number():
    assert correct({'kind': 'duration', 'expect': 30}, 'Kontrata zgjat 30 ditë [2]', False)
    assert not correct({'kind': 'duration', 'expect': 30}, 'zgjat 300 ditë', False)


def test_buyer_matches_without_accents_or_case():
    assert correct({'kind': 'buyer', 'expect': 'Dogana e Kosovës'}, 'E ka shpallur DOGANA E KOSOVES [1]', False)


def test_refusal_is_correct_only_for_no_answer():
    assert correct({'kind': 'no_answer', 'expect': None}, "I couldn't find it", True)
    assert not correct({'kind': 'no_answer', 'expect': None}, 'The value is 5,000 EUR [1]', False)


def test_clean_drops_checkboxes_and_page_headers():
    t = clean('B05  Njoftimi per Kontrate PKQ 1 / 5\nPo \uf054 Jo \uf06f\nTeksti')
    assert 'PKQ 1 / 5' not in t and '\uf054' not in t and 'Teksti' in t


def test_pack_joins_bare_headings_and_splits_long_sections():
    out = pack([(1, 'NENI II: LËNDA'), (1, 'II.1) ' + 'x' * 300), (2, 'y\n' * 900)])
    assert out[0][1].startswith('NENI II: LËNDA\nII.1)')
    assert all(len(t) <= 1200 for _, t in out)
