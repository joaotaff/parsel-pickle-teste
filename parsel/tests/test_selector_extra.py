import pickle
import warnings
from unittest import mock

import pytest
from lxml import etree

from parsel import Selector, SelectorList
from parsel.selector import (
    JSONPathError,
    _compile_jsonpath,
    _get_root_and_type_from_bytes,
    _get_root_and_type_from_text,
    _jsonpath_backend,
    create_root_node,
    _root_from_decoded_body,
)


def test_selectorlist_getstate_not_pickleable():
    with pytest.raises(TypeError, match="can't pickle SelectorList"):
        pickle.dumps(SelectorList())


def test_selector_getstate_not_pickleable():
    sel = Selector(text="<p>x</p>")
    with pytest.raises(TypeError, match="can't pickle Selector"):
        pickle.dumps(sel)


def test_create_root_node_non_utf8_body_decodes():
    # non-utf8 encoding with body only triggers the decoded-body path
    body = "<p>café</p>".encode("latin-1")
    root = create_root_node("", etree.HTMLParser, body=body, encoding="latin-1")
    # should parse and contain the text
    text = "".join(root.itertext())
    assert "caf" in text


def test_create_root_node_utf8_body_strips_null_and_whitespace():
    root = create_root_node("", etree.HTMLParser, body=b"  \x00<p>x</p>\x00  ")
    assert root.xpath("//p/text()") == ["x"]


def test_create_root_node_empty_body_and_text_returns_html():
    root = create_root_node("", etree.HTMLParser, body=b"", encoding="utf-8")
    assert root.tag == "html"


def test_create_root_node_huge_tree_warning():
    # simulate parser.error_log containing huge-tree message when huge_tree=False
    fake_err = type("E", (), {"message": "parser error : use XML_PARSE_HUGE option", "type": 0})()

    class DummyParser:
        def __init__(self, recover=True, encoding=None, huge_tree=True):
            self.error_log = [fake_err]

    def fake_fromstring(body, parser=None, base_url=None):
        # return a real element; parser is our DummyParser
        return etree.HTML("<p>x</p>")

    with mock.patch("parsel.selector.etree.fromstring", side_effect=fake_fromstring):
        with pytest.warns(UserWarning, match="Input data is too big"):
            create_root_node("<p>x</p>", DummyParser, huge_tree=False)


def test_create_root_node_xml_syntax_error_reraised_for_text():
    # malformed XML with text input should raise
    class DummyParser:
        def __init__(self, *a, **k):
            self.error_log = []
    with mock.patch("parsel.selector.etree.fromstring", side_effect=etree.XMLSyntaxError("bad", 1, 1, 1)):
        with pytest.raises(etree.XMLSyntaxError):
            create_root_node("<r><a></r>", DummyParser, huge_tree=True)


def test_create_root_node_encoding_error_path_non_utf8_invalid_bytes():
    # bytes that are invalid for declared encoding and produce encoding errors
    # in lxml should be recovered via _root_from_decoded_body
    # UTF-16 declared as utf-8-ish odd case is tricky; use latin-1 declaration mismatch
    body = b"\xff\xfe<r>bad</r>"
    # encoding says utf-8 but bytes invalid; parser will report encoding error and
    # code should fall back to decoded body.
    root = create_root_node("", etree.XMLParser, body=body, encoding="utf-8", huge_tree=True)
    # should return some root (recovered)
    assert root is not None


def test_selector_text_type_json_text_and_get_on_bool_number():
    # bool/number root values - get() should stringify specially
    sel_true = Selector(root=True, type="text")
    # root True but type text means get() returns root directly
    assert sel_true.get() is True

    # For html/xml element returning bool/number via xpath, get() handles it.
    sel = Selector(text="<p>1</p>")
    # xpath that returns boolean/number gives Selector with those roots
    # count() returns float in lxml
    num = sel.xpath("count(//p)")
    # number result -> stringified
    assert num.get() in ("1", "1.0")
    bool_res = sel.xpath("boolean(//p)")
    assert bool_res.get() == "1"
    bool_false = sel.xpath("boolean(//nope)")
    assert bool_false.get() == "0"


def test_selector_xpath_on_text_selector_with_dot_variants():
    sel = Selector(text="  spaced  ", type="text")
    # dot query on text type goes through html-root path
    res = sel.xpath(".")
    assert "spaced" in res.get()
    # non-dot query on text type
    res2 = sel.xpath("//body")
    assert len(res2) == 1


def test_selector_json_data_from_string_root():
    # when root is a JSON string, _json_data should load it
    sel = Selector(text='{"a": 1}', type="json")
    assert sel._json_data() == {"a": 1}


def test_selector_json_data_from_html_script_text():
    # type json but root is an lxml element (e.g. script content) - uses root.text
    sel = Selector(text="<script>{\"a\": 1}</script>", type="html")
    # force json-ish access by calling internal method
    data = sel._json_data()
    # root.text is None for html root here; _load_json_or_none(None) -> None
    assert data is None


def test_selector_xpath_dot_on_string_root_non_element():
    # When root is a plain string but selector type is html/xml-like, xpath '.' special-cases
    sel = Selector(root="just text", type="html")
    out = sel.xpath(".")
    assert out.getall() == ["just text"]
    # non-dot query on string root returns empty
    assert sel.xpath("//p").getall() == []


def test_selector_json_data_from_element_text():
    # _json_data only reads root.text when type is html/xml (not json)
    root = etree.fromstring(b'<root>{"a": 2}</root>')
    sel = Selector(root=root, type="xml")
    # force into the html/xml branch by making type 'xml' but calling _json_data
    assert sel._json_data() == {"a": 2}
    # when type is json, it returns root as-is
    sel2 = Selector(root={"a": 2}, type="json")
    assert sel2._json_data() == {"a": 2}


def test_selector_xpath_boolean_number_stringify():
    sel = Selector(text="<p>1</p><p>2</p>")
    # number
    assert sel.xpath("count(//p)").get() == "2.0"
    # boolean true/false
    assert sel.xpath("boolean(//p)").get() == "1"
    assert sel.xpath("boolean(//nope)").get() == "0"
    # string result
    assert sel.xpath("string(//p)").get() == "1"


def test_drop_xml_root_raises():
    sel = Selector(text="<root><a>1</a></root>", type="xml")
    root_sel = sel.css("root")[0]
    with pytest.raises(Exception, match="no parent"):
        root_sel.drop()


def test_drop_xml_tail_to_parent_text():
    # when dropped element is first child, tail goes to parent.text
    sel = Selector(text="<root><a>1</a>TAIL<b>2</b></root>", type="xml")
    a = sel.xpath("//a")[0]
    a.drop()
    # TAIL should remain in serialized output
    got = sel.get()
    assert "TAIL" in got
    assert "<a>" not in got


def test_drop_xml_tail_appended_to_previous_sibling():
    sel = Selector(text="<root><a>1</a><b>2</b>TAIL<c>3</c></root>", type="xml")
    b = sel.xpath("//b")[0]
    b.drop()
    got = sel.get()
    assert "TAIL" in got
    assert "<b>" not in got


def test_remove_namespaces_removes_attribute_namespaces():
    xml = b'''<root xmlns:ns="http://ex.com/ns" ns:id="1" id="2"><ns:a ns:x="y">t</ns:a></root>'''
    sel = Selector(body=xml, type="xml")
    sel.remove_namespaces()
    # namespaced attribute should be un-namespaced
    assert sel.xpath("//a/@x").get() == "y"
    # element accessible without ns
    assert sel.xpath("//a/text()").get() == "t"


def test_selectorlist_xpath_warns_once_for_nested():
    sel = Selector(text="<div><p><span>1</span></p><p><span>2</span></p></div>")
    ps = sel.css("p")
    # should warn (at least once) when absolute xpath used on list
    with pytest.warns(Warning):
        ps.xpath("//span")


def test_jsonpath_backend_python_jsonpath_selected(monkeypatch):
    # simulate jsonpath_rfc9535 missing so python-jsonpath path is used
    import builtins
    real_import = builtins.__import__

    def fake_import(name, *a, **k):
        if name == "jsonpath_rfc9535":
            raise ImportError("nope")
        return real_import(name, *a, **k)

    # clear caches
    _jsonpath_backend.cache_clear()
    _compile_jsonpath.cache_clear()
    monkeypatch.setattr(builtins, "__import__", fake_import)
    try:
        compile_q, run_q, err = _jsonpath_backend()
        # should use jsonpath package
        compiled = compile_q("$.a")
        assert run_q(compiled, {"a": 1}) == [1]
    finally:
        _jsonpath_backend.cache_clear()
        _compile_jsonpath.cache_clear()


def test_jsonpath_backend_none_available(monkeypatch):
    import builtins
    real_import = builtins.__import__

    def fake_import(name, *a, **k):
        if name in ("jsonpath_rfc9535", "jsonpath"):
            raise ImportError("nope")
        return real_import(name, *a, **k)

    # cover the fallback branch
    assert fake_import("math", globals(), locals(), (), 0)

    _jsonpath_backend.cache_clear()
    _compile_jsonpath.cache_clear()
    monkeypatch.setattr(builtins, "__import__", fake_import)
    try:
        with pytest.raises(ImportError, match="jsonpath-rfc9535 or python-jsonpath"):
            _jsonpath_backend()
    finally:
        _jsonpath_backend.cache_clear()
        _compile_jsonpath.cache_clear()


def test_create_root_node_recover_bytes_with_encoding_errors():
    # invalid utf-8 bytes with body only should be recovered (encoding error path)
    # Use a sequence that is invalid UTF-8
    body = b"<p>ok\xff\xfe</p>"
    root = create_root_node("", etree.HTMLParser, body=body, encoding="utf-8")
    assert root is not None
    # invalid xml bytes with encoding errors
    body2 = b"<r>ok\xff\xfe</r>"
    root2 = create_root_node("", etree.XMLParser, body=body2, encoding="utf-8")
    assert root2 is not None


def test_selectorlist_xpath_warn_breaks_on_first_warning():
    # first element is nested (warns), second also nested; break should be hit
    sel = Selector(text="<div><p><span>1</span></p><p><span>2</span></p></div>")
    ps = sel.css("p")
    # ensure there are 2 nested selectors
    assert len(ps) == 2
    with pytest.warns(Warning) as rec:
        ps.xpath("//span/text()")
    # at least one warning emitted
    assert any("Absolute XPath" in str(w.message) for w in rec)


def test_drop_xml_no_tail_noop_branch():
    # element with no tail exercises the branch where tail is falsy
    sel = Selector(text="<root><a>1</a><b>2</b></root>", type="xml")
    a = sel.xpath("//a")[0]
    a.drop()
    assert sel.xpath("//a").getall() == []
    assert sel.xpath("//b/text()").getall() == ["2"]


def test_create_root_node_body_only_utf8_path_returns_root():
    # body-only utf-8 path (line 141/146 normal)
    root = create_root_node("", etree.HTMLParser, body=b"<p>hello</p>", encoding="utf-8")
    assert root.xpath("//p/text()") == ["hello"]


def test_create_root_node_returns_minimal_html_when_root_none():
    # force fromstring to return None once? hard to trigger naturally;
    # instead mock fromstring to return None to hit line 161-162.
    class DummyParser:
        def __init__(self, *a, **k):
            self.error_log = []
    with mock.patch("parsel.selector.etree.fromstring", side_effect=[None, etree.HTML("<html/>")]) as m:
        root = create_root_node("<p>x</p>", DummyParser)
    assert root.tag == "html"
    assert m.call_count == 2


def test_selector_bool_dunder_nonzero_alias():
    # __nonzero__ alias points to __bool__
    sel = Selector(text="<p>x</p>")
    assert sel.__nonzero__() is True
    empty = Selector(text="<p></p>")
    # empty paragraph stringifies to element markup; bool depends on get()
    # just ensure method is callable
    assert isinstance(empty.__nonzero__(), bool)


def test__jsonpath_backend_rfc9535_path(monkeypatch):
    # simulate rfc9535 available
    fake_mod = mock.MagicMock()
    fake_env = mock.MagicMock()
    fake_compiled = mock.MagicMock()
    fake_compiled.find.return_value.values.return_value = [42]
    fake_env.compile.return_value = fake_compiled
    fake_mod.JSONPathEnvironment.return_value = fake_env
    fake_mod.JSONPathError = Exception

    import sys
    _jsonpath_backend.cache_clear()
    _compile_jsonpath.cache_clear()
    monkeypatch.setitem(sys.modules, "jsonpath_rfc9535", fake_mod)
    try:
        compile_q, run_q, err = _jsonpath_backend()
        compiled = compile_q("$.a")
        assert run_q(compiled, {"a": 1}) == [42]
    finally:
        _jsonpath_backend.cache_clear()
        _compile_jsonpath.cache_clear()
        sys.modules.pop("jsonpath_rfc9535", None)


def test_compile_jsonpath_runtime_error(monkeypatch):
    # cover the runtime error wrapping in find()
    _jsonpath_backend.cache_clear()
    _compile_jsonpath.cache_clear()

    def fake_backend():
        def compile_q(q):
            return q
        def run_q(compiled, data):
            raise ValueError("boom")
        return compile_q, run_q, ValueError

    monkeypatch.setattr("parsel.selector._jsonpath_backend", fake_backend)
    _compile_jsonpath.cache_clear()
    fn = _compile_jsonpath("$.a")
    with pytest.raises(JSONPathError, match="boom"):
        fn({"a": 1})
    _compile_jsonpath.cache_clear()
