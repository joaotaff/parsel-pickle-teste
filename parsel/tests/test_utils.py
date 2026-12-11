import re

import pytest

from parsel.utils import extract_regex, flatten, iflatten, shorten, _is_listlike


def test_flatten_and_iflatten():
    assert flatten([[[1, 2, 3], (42, None)], [4, 5], [6], 7, (8, 9, 10)]) == [
        1,
        2,
        3,
        42,
        None,
        4,
        5,
        6,
        7,
        8,
        9,
        10,
    ]
    assert flatten(["foo", "bar"]) == ["foo", "bar"]
    assert flatten(["foo", ["baz", 42], "bar"]) == ["foo", "baz", 42, "bar"]
    assert list(iflatten([[1, 2], (3, 4)])) == [1, 2, 3, 4]
    # generator input
    assert list(iflatten((x for x in range(3)))) == [0, 1, 2]


def test_is_listlike():
    assert _is_listlike("foo") is False
    assert _is_listlike(5) is False
    assert _is_listlike(b"foo") is False
    assert _is_listlike([b"foo"]) is True
    assert _is_listlike((b"foo",)) is True
    assert _is_listlike({}) is True
    assert _is_listlike(set()) is True
    assert _is_listlike((x for x in range(3))) is True
    assert _is_listlike(range(5)) is True


def test_extract_regex_named_group():
    # named group "extract"
    assert extract_regex(r"(?P<extract>\d+)", "a123b") == ["123"]
    # named group missing -> empty
    assert extract_regex(r"(?P<extract>\d+)", "abc") == []
    # named group present but None (optional group)
    rx = re.compile(r"(?P<extract>\d+)?")
    # matches empty string at start; group is None
    assert extract_regex(rx, "abc") == []


def test_extract_regex_numbered_and_full():
    # multiple numbered groups flattened
    assert extract_regex(r"(\d+)-(\w+)", "1-a 2-b") == ["1", "a", "2", "b"]
    # no groups returns full match
    assert extract_regex(r"\d+", "a1b22") == ["1", "22"]
    # compiled regex accepted
    assert extract_regex(re.compile(r"(\d+)"), "x9y") == ["9"]


def test_extract_regex_replace_entities():
    text = "a &amp; b &lt; c &quot; d"
    # default replaces entities except lt/amp
    # regex with no groups returns the full match; re.findall includes the
    # trailing empty match for .*
    assert extract_regex(r"(.*)", text) == ['a &amp; b &lt; c " d', ""]
    # keep entities as-is when disabled
    assert extract_regex(r"(.*)", text, replace_entities=False) == [text, ""]


def test_shorten():
    assert shorten("hello", 10) == "hello"
    assert shorten("hello world", 8) == "hello..."
    # width not greater than suffix length
    assert shorten("hello", 2, suffix="...") == ".."
    assert shorten("hello", 0, suffix="...") == ""
    with pytest.raises(ValueError, match="width must be equal or greater than 0"):
        shorten("hello", -1)
