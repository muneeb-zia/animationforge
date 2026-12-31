"""Word timing when whisper writes a spoken number in digits (services/audio/align.py): a narrator says "eighteen forty-five",
whisper writes "1845", and every line with a year used to be reported as fluffed (Roanoke, Franklin, 2026-11)."""

from __future__ import annotations

import pytest

from services.audio.align import fit_words, spelled

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(("token", "said"), [
    ("1845.", ["eighteen", "forty", "five"]), ("1590", ["fifteen", "ninety"]), ("1908", ["nineteen", "oh", "eight"]),
    ("1900", ["nineteen", "hundred"]), ("2014", ["twenty", "fourteen"]), ("2005", ["two", "thousand", "and", "five"]),
    ("105", ["one", "hundred", "and", "five"]), ("12,262", ["twelve", "thousand", "two", "hundred", "and", "sixty", "two"]),
    ("Terra", ["terra"]),
])
def test_numbers_are_spelled_the_way_a_narrator_says_them(token, said):
    assert spelled(token) == said


def heard(*words_and_times):
    return [{"text": w, "start": s, "end": e} for w, s, e in words_and_times]


def test_a_year_in_digits_matches_the_scripts_words_and_keeps_its_spelling():
    words, share = fit_words("England, eighteen forty-five.", heard(("England,", 0.0, 0.5), ("1845.", 0.6, 1.6)), 1.8)
    assert share == 1.0
    assert [w["text"] for w in words] == ["England,", "eighteen", "forty-five."]   # captions show the script's words
    assert words[1]["start"] == 0.6 and words[2]["end"] == 1.6


def test_a_real_mishearing_still_counts_as_not_heard():
    _, share = fit_words("to Terror in twenty sixteen", heard(("to", 0, 0.2), ("Terra", 0.2, 0.6), ("in", 0.6, 0.7), ("2016", 0.7, 1.4)), 1.5)
    assert share == pytest.approx(4 / 5)


@pytest.mark.parametrize(("script", "written"), [("The nine eleven's line just stopped.", "The 911's line just stopped."), ("born as the nine oh one.", "born as the 901."),
                                                 ("in the nineteen eighties", "in the 1980s"), ("a flight of nine hundred and eleven miles", "a flight of 911 miles")])
def test_a_number_is_read_the_way_the_script_says_it(script, written):
    """The Porsche film: "911's" matched nothing, and a clear line was reported as fluffed."""
    heard = [{"start": i / 2, "end": i / 2 + 0.5, "text": w} for i, w in enumerate(written.split())]
    assert fit_words(script, heard, len(heard) / 2)[1] == 1.0


def test_a_decimal_is_heard_and_its_words_share_its_time():
    """The Moon film cut 0.8 s early: whisper wrote "2, 11.2" for "too. Eleven point two" and all three words landed on the "too"."""
    heard = [{"start": s, "end": e, "text": t} for s, e, t in ((0.0, 0.5, "record"), (0.5, 1.2, "2,"), (1.2, 2.1, "11.2"), (2.1, 2.5, "miles"))]
    words, share = fit_words("record too. Eleven point two miles", heard, 2.5)
    at = {w["text"]: (w["start"], w["end"]) for w in words}
    assert at["Eleven"] == (1.2, 1.5) and at["point"] == (1.5, 1.8) and at["two"] == (1.8, 2.1)
    assert at["too."] == (0.5, 1.2) and share > 0.8
