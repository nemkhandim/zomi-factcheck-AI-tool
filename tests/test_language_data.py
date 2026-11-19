"""Contract tests: the language data files and the code that reads them must agree.

These read the REAL files in data/ - they fail if a header is wrong or rows are shifted,
which happened once (dictionary.csv lost its part_of_speech header column).
"""
import csv

from factcheck import config, language_helper

DICT_COLUMNS = ["zomi", "english", "part_of_speech", "category"]


def _rows(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.reader(f))


def test_dictionary_header_has_the_five_columns():
    header = [h.strip() for h in _rows(config.DICTIONARY_PATH)[0]]
    assert header == DICT_COLUMNS


def test_every_dictionary_row_matches_the_header():
    rows = _rows(config.DICTIONARY_PATH)
    bad = [n for n, r in enumerate(rows[1:], start=2) if r and len(r) != len(DICT_COLUMNS)]
    assert not bad, f"rows with the wrong number of values (line numbers): {bad[:10]}"


def test_prompt_shows_part_of_speech_and_no_fake_examples():
    language_helper.reload()
    block = language_helper.context_block("lungno", "zomi->english")
    assert "[noun]" in block            # part of speech reaches the translation prompt
    assert "e.g. health" not in block   # the category is not shown as a usage example


def test_checker_can_read_the_dictionary():
    from tools.check_language_data import DATA, FILES, load
    rows, problems = load(DATA / "dictionary.csv", FILES["dictionary.csv"])
    assert rows, "the checker read 0 rows"
    assert not any("header is missing" in p for p in problems)

def test_grammar_notes_reach_the_prompt():
    language_helper.reload()
    block = language_helper.context_block("lungno", "zomi->english")
    assert "ZOMI GRAMMAR" in block          # fails if grammar() is missing or grammar.md is empty