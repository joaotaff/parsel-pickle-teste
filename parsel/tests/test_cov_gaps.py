import warnings
from unittest import mock

import pytest
from lxml import etree

from parsel import Selector, SelectorList
from parsel.selector import (
    JSONPathError,
    _compile_jsonpath,
    _jsonpath_backend,
    create_root_node,
)


def test_csstranslator_attr_on_descendant_wildcard_and_unsafe_name():
    # cover XPathExpr.__str__ branches for attribute when path endswith '::*/*'
    # and when attribute name is not safe.
    from parsel.csstranslator import XPathExpr
    from cssselect.xpath import XPathExpr as OriginalXPathExpr

    # line 41: when rendered path ends with '::*/*' and attribute is set, trim trailing '*'
    base = XPathExpr.from_xpath(OriginalXPathExpr(path="descendant-or-self::*", element="*"))
    base.attribute = "href"
    with mock.patch.object(OriginalXPathExpr, "__str__", return_value="descendant-or-self::*/*"):
        s = str(base)
    assert s == "descendant-or-self::*/@href"

    # unsafe attribute name triggers literal/name() branch (line 45-46)
    base2 = XPathExpr.from_xpath(OriginalXPathExpr(path="descendant-or-self::a", element="a"))
    base2.attribute = "foo bar"
    s2 = str(base2)
    assert "attribute::*[name() = " in s2

    # attribute on wildcard-star path (line 41) with unsafe name (45-46)
    base3 = XPathExpr.from_xpath(OriginalXPathExpr(path="descendant-or-self::*", element="*"))
    base3.attribute = "1bad"
    with mock.patch.object(OriginalXPathExpr, "__str__", return_value="descendant-or-self::*/*"):
        s3 = str(base3)
    assert "attribute::*[name() = " in s3


def test_selector_json_data_string_root():
    # _json_data returns parsed json when root is a string
    sel = Selector(text='{"a": 1}')
    sel.type = "json"
    sel.root = '{"a": 1}'
    assert sel._json_data() == {"a": 1}


def test_selectorlist_xpath_empty_absolute_no_loop():
    sl = SelectorList([])
    # absolute xpath on empty list: loop not entered (239->242)
    assert sl.xpath("//p") == []


def test_selectorlist_xpath_mixed_nested_and_not_nested():
    sel = Selector(text="<div><p><span>1</span></p></div><p><span>2</span></p>")
    # build a list mixing a non-nested selector-like case? harder.
    # Instead: two nested selectors, first warns and breaks? we need 240->239 (no warn) then continue.
    # A non-nested selector is one whose root has no parent.
    top = sel.css("div")  # top-level elements
    # top-level elements have parents (html/body) in parsed doc; so they warn.
    # To get non-nested: use selector from root element directly
    root_sel = Selector(text="<p><span>1</span></p>")
    # root_sel.root is <html>..; selecting 'p' gives element with parent
    # Make a Selector whose root has no parent
    from lxml import etree
    el = etree.fromstring(b"<p>1</p>")
    s1 = Selector(root=el)  # no parent
    s2 = Selector(root=el)  # no parent
    sl = SelectorList([s1, s2])
    # absolute xpath on list where _warn_if_nested returns False (not nested) -> 240->239
    with warnings.catch_warnings(record=True) as rec:
        warnings.simplefilter("always")
        res = sl.xpath("/p")
    assert not [w for w in rec if "Absolute XPath" in str(w.message)]
    assert len(res) == 2


def test_drop_xml_no_tail_branch():
    # no tail -> 968->974
    sel = Selector(text="<root><a>1</a><b>2</b></root>", type="xml")
    a = sel.xpath("//a")[0]
    assert a.root.tail is None
    a.drop()
    assert sel.xpath("//a").getall() == []


def test_create_root_node_encoding_error_falls_through_to_decoded_body():
    # cover 148->150: XMLSyntaxError raised, but text is falsy and parser has encoding error
    # so it should NOT re-raise; then line 150 sees encoding error and returns decoded body.
    class DummyParser:
        def __init__(self, *a, **k):
            self.error_log = []

    real = etree.fromstring
    calls = {"n": 0}

    def fake_fromstring(body, parser=None, base_url=None):
        calls["n"] += 1
        if calls["n"] == 1:
            raise etree.XMLSyntaxError("bad", 1, 1, 1)
        # fallback path decodes and reparses as text; let it succeed
        return real(b"<p>fallback</p>")

    with mock.patch("parsel.selector.etree.fromstring", side_effect=fake_fromstring):
        with mock.patch("parsel.selector._has_encoding_error", return_value=True):
            root = create_root_node("", DummyParser, body=b"\xff", encoding="utf-8")
    assert root.tag == "p"
    assert calls["n"] == 2


def test_create_root_node_huge_tree_warning_no_match_branch():
    # cover 156->155: error log contains an entry that does NOT match huge tree message
    fake_err_other = type("E", (), {"message": "some other error", "type": 0})()
    fake_err_huge = type("E", (), {"message": "parser error : use XML_PARSE_HUGE option", "type": 0})()

    class DummyParser:
        def __init__(self, recover=True, encoding=None, huge_tree=True):
            self.error_log = [fake_err_other, fake_err_huge]

    def fake_fromstring(body, parser=None, base_url=None):
        return etree.HTML("<p>x</p>")

    with mock.patch("parsel.selector.etree.fromstring", side_effect=fake_fromstring):
        with pytest.warns(UserWarning, match="Input data is too big"):
            create_root_node("<p>x</p>", DummyParser, huge_tree=False)


def test_jsonpath_backend_rfc9535_available(monkeypatch):
    # cover 485-486
    fake_mod = mock.MagicMock()
    fake_env = mock.MagicMock()
    fake_compiled = mock.MagicMock()
    fake_compiled.find.return_value.values.return_value = [99]
    fake_env.compile.return_value = fake_compiled
    fake_mod.JSONPathEnvironment.return_value = fake_env
    fake_mod.JSONPathError = Exception

    import sys
    _jsonpath_backend.cache_clear()
    _compile_jsonpath.cache_clear()
    monkeypatch.setitem(sys.modules, "jsonpath_rfc9535", fake_mod)
    try:
        compile_q, run_q, err = _jsonpath_backend()
        assert compile_q("$.x") is fake_compiled
        assert run_q(fake_compiled, {"x": 1}) == [99]
    finally:
        _jsonpath_backend.cache_clear()
        _compile_jsonpath.cache_clear()
        sys.modules.pop("jsonpath_rfc9535", None)


def test_compile_jsonpath_runtime_error(monkeypatch):
    # cover 520-521
    _jsonpath_backend.cache_clear()
    _compile_jsonpath.cache_clear()

    def fake_backend():
        def compile_q(q):
            return q
        def run_q(compiled, data):
            raise RuntimeError("boom")
        return compile_q, run_q, RuntimeError

    monkeypatch.setattr("parsel.selector._jsonpath_backend", fake_backend)
    _compile_jsonpath.cache_clear()
    fn = _compile_jsonpath("$.a")
    with pytest.raises(JSONPathError, match="boom"):
        fn({"a": 1})
    _compile_jsonpath.cache_clear()


def test_selector_bool():
    # cover 998
    sel = Selector(text="<p>hello</p>")
    assert bool(sel.css("p")) is True
    assert bool(sel.css("nope")) is False
    # direct
    assert sel.__bool__() is True
